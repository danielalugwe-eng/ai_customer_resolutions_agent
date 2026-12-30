"""Run the real API on a throwaway SQLite stand-in, for browser and owner testing.

    backend/.venv/Scripts/python.exe -m qa.session_005.serve_standin --staff juniper:you@example.com

Everything is deleted when it stops. It is not PostgreSQL; see standin.py for what that means.
While it runs, type commands in this window:
    ship REFERENCE [UTC time]       move an order to shipped
    deliver REFERENCE [UTC time]    move an order to delivered (ships it first if needed)
    staff SHOP EMAIL                add a staff account; you choose the password
    manager SHOP EMAIL              make a staff account a Manager, who can approve refunds
    quit
"""

import argparse
import getpass
import json
import os
import sys
import tempfile
import threading
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

import uvicorn  # noqa: E402
from retail.cli import set_manager_access  # noqa: E402
from retail.errors import BusinessError  # noqa: E402
from retail.schemas import LoginInput  # noqa: E402
from retail.seed import seed_additions  # noqa: E402

from qa.session_005.standin import move_order, provision_staff, standin_app  # noqa: E402


def practice_shop(path: Path, inspector: bool, origins: list[str], *, all_products: bool):
    """The stand-in shop with its first 18 products, or with all 26."""
    app, engine = standin_app(path, inspector, origins)
    if all_products:
        seed_additions(engine)
    return app, engine


def add_staff(engine, slug: str, email: str, password: str | None) -> None:
    if password is None:
        password = getpass.getpass(f"Choose a password for {email} (12-128 characters): ")
        if getpass.getpass("Type it again: ") != password:
            raise ValueError("The passwords do not match")
    body = LoginInput(email=email, password=password)  # same rules as sign-in
    provision_staff(engine, slug, str(body.email), body.password)


def clock(text: str | None) -> datetime:
    if not text:
        return datetime.now(UTC)
    moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if moment.tzinfo is None:
        raise ValueError("Give the time with a UTC offset, for example 2026-11-01T10:00:00Z")
    return moment


def handle(engine, line: str) -> dict:
    words = line.split()
    command, args = (words[0].lower(), words[1:]) if words else ("", [])
    if command in {"ship", "deliver"} and args:
        reference = args[0].upper()
        slug = reference.split("-", 1)[0].lower()
        at = clock(args[1] if len(args) > 1 else None)
        if command == "deliver":
            try:
                move_order(engine, slug, reference, "shipped", at)
            except BusinessError as error:
                if error.code != "INVALID_TRANSITION":
                    raise
        state = "shipped" if command == "ship" else "delivered"
        return {"order": reference, "state": move_order(engine, slug, reference, state, at)}
    if command == "staff" and len(args) == 2:
        add_staff(engine, args[0], args[1], None)
        return {"staff": args[1], "shop": args[0]}
    if command == "manager" and len(args) == 2:
        set_manager_access(engine, args[0], args[1], True)
        return {"manager": args[1], "shop": args[0]}
    raise ValueError(
        "Unknown command. Use: ship REF [time], deliver REF [time], staff SHOP EMAIL, "
        "manager SHOP EMAIL, quit"
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--origin", action="append", default=[])
    parser.add_argument("--no-inspector", action="store_true")
    parser.add_argument(
        "--all-products",
        action="store_true",
        help="Show all 26 products. Without it, the 18 that the older browser tests expect.",
    )
    parser.add_argument("--staff", action="append", default=[], metavar="SHOP:EMAIL")
    parser.add_argument(
        "--staff-password-env",
        metavar="NAME",
        help="Read staff passwords from this environment variable (for automated tests).",
    )
    args = parser.parse_args()
    origins = args.origin or ["http://127.0.0.1:5173", "http://localhost:5173"]
    with tempfile.TemporaryDirectory(prefix="standin-") as folder:
        app, engine = practice_shop(
            Path(folder) / "standin.db",
            not args.no_inspector,
            origins,
            all_products=args.all_products,
        )
        for item in args.staff:
            slug, email = item.split(":", 1)
            password = os.environ[args.staff_password_env] if args.staff_password_env else None
            add_staff(engine, slug, email, password)
        server = uvicorn.Server(
            uvicorn.Config(
                app, host="127.0.0.1", port=args.port, access_log=False, log_level="warning"
            )
        )
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        print(
            json.dumps(
                {
                    "ready": f"http://127.0.0.1:{args.port}",
                    "database": "temporary SQLite stand-in, deleted on exit (not PostgreSQL)",
                    "inspector": not args.no_inspector,
                    "staff_accounts": len(args.staff),
                }
            ),
            flush=True,
        )
        try:
            for line in sys.stdin:
                if line.strip().lower() in {"quit", "exit"}:
                    break
                if not line.strip():
                    continue
                try:
                    print(json.dumps({"ok": handle(engine, line)}), flush=True)
                except (BusinessError, ValueError) as error:
                    message = error.message if isinstance(error, BusinessError) else str(error)
                    print(json.dumps({"error": message}), flush=True)
        except KeyboardInterrupt:
            pass
        server.should_exit = True
        thread.join(timeout=10)
        engine.dispose()
    print("Stopped. The temporary database was deleted.", flush=True)


if __name__ == "__main__":
    main()
