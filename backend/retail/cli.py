import argparse
import getpass
import json
import secrets
import time
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Engine, select, update
from sqlalchemy.orm import Session

from retail.auth import PASSWORDS
from retail.database import make_engine, set_merchant
from retail.models import AuditEvent, Merchant, SessionRecord, User
from retail.orders import advance_due, advance_order
from retail.privacy import cleanup_merchant
from retail.schemas import LoginInput
from retail.seed import seed_additions, seed_catalogue
from retail.settings import Settings, get_settings

OPERATOR_EMAIL = "simulation-operator@example.invalid"


def local_only(settings: Settings) -> None:
    if settings.environment not in {"local", "test"}:
        raise ValueError("This local demonstration CLI is disabled outside local/test environments")


def migration_engine(settings: Settings) -> Engine:
    if settings.migration_database_url is None:
        raise ValueError("MIGRATION_DATABASE_URL is required for this controlled operation")
    return make_engine(settings.migration_database_url.get_secret_value())


def scoped_merchant(db: Session, slug: str) -> Merchant:
    merchant = db.scalar(select(Merchant).where(Merchant.slug == slug))
    if merchant is None:
        raise ValueError("Unknown merchant; seed the reviewed catalogue first")
    set_merchant(db, merchant.id)
    return merchant


def provision_operator(engine: Engine, slug: str) -> str:
    with Session(engine) as db, db.begin():
        merchant = scoped_merchant(db, slug)
        operator = db.scalar(
            select(User).where(
                User.merchant_id == merchant.id,
                User.email == OPERATOR_EMAIL,
                User.kind == "staff",
                User.active.is_(True),
            )
        )
        if operator is None:
            operator = User(
                merchant_id=merchant.id,
                email=OPERATOR_EMAIL,
                kind="staff",
                active=True,
                display_name="Local simulation operator",
                password_hash=PASSWORDS.hash(secrets.token_urlsafe(48)),
            )
            db.add(operator)
            db.flush()
            db.add(
                AuditEvent(
                    merchant_id=merchant.id,
                    actor_id=operator.id,
                    event="simulation.operator_provisioned",
                    target_ref=operator.id,
                )
            )
        return operator.id


def set_staff_access(engine: Engine, slug: str, email: str, active: bool) -> str:
    """Switch a staff account off or on. While it is off, colleagues can take over its cases."""
    address = email.strip().lower()
    if address == OPERATOR_EMAIL:
        raise ValueError("The simulation operator is not a person's account")
    with Session(engine) as db, db.begin():
        merchant = scoped_merchant(db, slug)
        staff = db.scalar(
            select(User)
            .where(
                User.merchant_id == merchant.id,
                User.email == address,
                User.kind == "staff",
            )
            .with_for_update()
        )
        if staff is None:
            raise ValueError("This shop has no staff account with that address")
        changed = staff.active != active
        if changed or not active:
            # Also when it comes back: a sign-in may have been saved while the account went off.
            db.execute(
                update(SessionRecord)
                .where(
                    SessionRecord.merchant_id == merchant.id,
                    SessionRecord.user_id == staff.id,
                    SessionRecord.revoked_at.is_(None),
                )
                .values(revoked_at=datetime.now(UTC))
            )
        if changed:
            staff.active = active
            db.add(
                AuditEvent(
                    merchant_id=merchant.id,
                    event="staff.switched_on" if active else "staff.switched_off",
                    target_ref=staff.id,
                )
            )
        if staff.senior and not active:
            # Coming back does not restore the Manager role: the owner must grant it again.
            staff.senior = False
            db.add(
                AuditEvent(
                    merchant_id=merchant.id,
                    event="staff.manager_revoked",
                    target_ref=staff.id,
                )
            )
        return staff.id


def set_manager_access(engine: Engine, slug: str, email: str, senior: bool) -> str:
    """Give or remove the Manager role of a staff account. Only the owner runs this command."""
    address = email.strip().lower()
    if address == OPERATOR_EMAIL:
        raise ValueError("The simulation operator is not a person's account")
    with Session(engine) as db, db.begin():
        merchant = scoped_merchant(db, slug)
        staff = db.scalar(
            select(User)
            .where(
                User.merchant_id == merchant.id,
                User.email == address,
                User.kind == "staff",
            )
            .with_for_update()
        )
        if staff is None:
            raise ValueError("This shop has no staff account with that address")
        if senior and not staff.active:
            raise ValueError("This account is switched off: switch it on first")
        changed = staff.senior != senior
        if changed:
            staff.senior = senior
            db.add(
                AuditEvent(
                    merchant_id=merchant.id,
                    event="staff.manager_granted" if senior else "staff.manager_revoked",
                    target_ref=staff.id,
                )
            )
        return staff.id


def simulate(settings: Settings, args: argparse.Namespace) -> dict[str, Any]:
    local_only(settings)
    admin = migration_engine(settings)
    try:
        actor_id = provision_operator(admin, args.merchant)
    finally:
        admin.dispose()
    engine = make_engine(settings.database_url.get_secret_value())
    try:
        with Session(engine) as db, db.begin():
            merchant = scoped_merchant(db, args.merchant)
            actor = db.scalar(
                select(User).where(User.id == actor_id, User.merchant_id == merchant.id)
            )
            assert actor is not None
            clock = (
                datetime.fromisoformat(args.at.replace("Z", "+00:00"))
                if args.at
                else datetime.now(UTC)
            )
            if clock.tzinfo is None:
                raise ValueError("Simulation clock must include a UTC offset")
            if args.command == "simulate":
                state = advance_order(
                    db, merchant, actor, args.order, args.to_state, args.key, clock
                )
                return {"merchant": args.merchant, "order_id": args.order, "state": state}
            return {"merchant": args.merchant, "advanced": advance_due(db, merchant, actor, clock)}
    finally:
        engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="Controlled local fictional retail operations")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("seed")
    commands.add_parser("seed-additions")
    staff = commands.add_parser("provision-staff")
    staff.add_argument("--merchant", choices=["juniper", "harbor"], required=True)
    staff.add_argument("--email", required=True)
    access = commands.add_parser("staff-access")
    access.add_argument("--merchant", choices=["juniper", "harbor"], required=True)
    access.add_argument("--email", required=True)
    access.add_argument("--state", choices=["on", "off"], required=True)
    grant = commands.add_parser("grant-manager")
    grant.add_argument("--merchant", choices=["juniper", "harbor"], required=True)
    grant.add_argument("--email", required=True)
    revoke = commands.add_parser("revoke-manager")
    revoke.add_argument("--merchant", choices=["juniper", "harbor"], required=True)
    revoke.add_argument("--email", required=True)
    manual = commands.add_parser("simulate")
    manual.add_argument("--merchant", choices=["juniper", "harbor"], required=True)
    manual.add_argument("--order", required=True)
    manual.add_argument("--to-state", choices=["shipped", "delivered"], required=True)
    manual.add_argument("--key", required=True)
    manual.add_argument("--at")
    due = commands.add_parser("simulate-due")
    due.add_argument("--merchant", choices=["juniper", "harbor"], required=True)
    due.add_argument("--at")
    due.add_argument("--worker", action="store_true")
    cleanup = commands.add_parser("cleanup")
    cleanup.add_argument("--merchant", choices=["juniper", "harbor"], required=True)
    cleanup.add_argument("--at")
    cleanup.add_argument("--worker", action="store_true")
    args = parser.parse_args()
    settings = get_settings()
    local_only(settings)
    if args.command == "seed":
        engine = migration_engine(settings)
        try:
            print(json.dumps(seed_catalogue(engine), indent=2))
        finally:
            engine.dispose()
    elif args.command == "seed-additions":
        engine = migration_engine(settings)
        try:
            print(json.dumps(seed_additions(engine), indent=2))
        finally:
            engine.dispose()
    elif args.command == "provision-staff":
        password = getpass.getpass("New fictional staff password (12-128 characters): ")
        confirmation = getpass.getpass("Confirm staff password: ")
        if password != confirmation:
            raise ValueError("Passwords do not match")
        body = LoginInput(email=args.email, password=password)
        engine = migration_engine(settings)
        try:
            with Session(engine) as db, db.begin():
                merchant = scoped_merchant(db, args.merchant)
                email = str(body.email).strip().lower()
                existing = db.scalar(
                    select(User.id).where(User.merchant_id == merchant.id, User.email == email)
                )
                if existing is not None:
                    raise ValueError(
                        "An account already uses this address; existing roles are never changed here"
                    )
                operator = User(
                    merchant_id=merchant.id,
                    email=email,
                    kind="staff",
                    active=True,
                    display_name="Simulation staff",
                    password_hash=PASSWORDS.hash(password),
                )
                db.add(operator)
                db.flush()
                db.add(
                    AuditEvent(
                        merchant_id=merchant.id,
                        actor_id=operator.id,
                        event="simulation.staff_provisioned",
                        target_ref=operator.id,
                    )
                )
            print(json.dumps({"status": "staff_provisioned", "merchant": args.merchant}))
        finally:
            engine.dispose()
    elif args.command == "staff-access":
        engine = migration_engine(settings)
        try:
            set_staff_access(engine, args.merchant, args.email, args.state == "on")
            print(json.dumps({"status": f"staff_switched_{args.state}", "merchant": args.merchant}))
        finally:
            engine.dispose()
    elif args.command in {"grant-manager", "revoke-manager"}:
        engine = migration_engine(settings)
        try:
            granted = args.command == "grant-manager"
            set_manager_access(engine, args.merchant, args.email, granted)
            status = "manager_granted" if granted else "manager_revoked"
            print(json.dumps({"status": status, "merchant": args.merchant}))
        finally:
            engine.dispose()
    elif args.command == "cleanup":
        if args.worker and args.at:
            raise ValueError("Cleanup worker requires a live clock")
        engine = migration_engine(settings)
        try:
            while True:
                with Session(engine) as db, db.begin():
                    merchant = scoped_merchant(db, args.merchant)
                    clock = (
                        datetime.fromisoformat(args.at.replace("Z", "+00:00"))
                        if args.at
                        else datetime.now(UTC)
                    )
                    if clock.tzinfo is None:
                        raise ValueError("Cleanup clock must include a UTC offset")
                    result = cleanup_merchant(db, merchant, clock)
                if not args.worker or any(result.values()):
                    print(json.dumps(result), flush=True)
                if not args.worker:
                    break
                time.sleep(60)
        except KeyboardInterrupt:
            return
        finally:
            engine.dispose()
    elif args.command == "simulate-due" and args.worker:
        if args.at or settings.simulation_mode != "automatic":
            raise ValueError("Worker requires SIMULATION_MODE=automatic and a live clock")
        try:
            while True:
                result = simulate(settings, args)
                if result["advanced"]:
                    print(json.dumps(result), flush=True)
                time.sleep(5)
        except KeyboardInterrupt:
            return
    else:
        print(json.dumps(simulate(settings, args), indent=2))


if __name__ == "__main__":
    main()
