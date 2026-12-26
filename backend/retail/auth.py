import hashlib
import hmac
import secrets
import time
from datetime import UTC, datetime, timedelta
from typing import Any

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from retail.errors import BusinessError
from retail.models import AuditEvent, Cart, Merchant, SessionRecord, User
from retail.settings import Settings

PASSWORDS = PasswordHasher()
DUMMY_HASH = PASSWORDS.hash("Fictional authentication timing comparison only.")


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def cookie_path(merchant: Merchant, staff: bool = False) -> str:
    return f"/api/v1/merchants/{merchant.slug}" + ("/staff" if staff else "")


def signed_csrf(settings: Settings) -> str:
    value = f"{secrets.token_urlsafe(32)}.{int(time.time())}"
    signature = hmac.new(
        settings.app_secret.get_secret_value().encode(), value.encode(), hashlib.sha256
    ).hexdigest()
    return f"{value}.{signature}"


def valid_csrf(value: str, settings: Settings) -> bool:
    if not value.isascii():
        return False
    parts = value.split(".")
    if len(parts) != 3:
        return False
    nonce, timestamp, signature = parts
    try:
        age = time.time() - int(timestamp)
    except ValueError:
        return False
    expected = hmac.new(
        settings.app_secret.get_secret_value().encode(),
        f"{nonce}.{timestamp}".encode(),
        hashlib.sha256,
    ).hexdigest()
    return len(nonce) >= 32 and 0 <= age <= 86400 and hmac.compare_digest(expected, signature)


def csrf_cookie(
    response: Response, merchant: Merchant, value: str, settings: Settings, staff: bool = False
) -> None:
    response.set_cookie(
        "retail_staff_csrf" if staff else "retail_csrf",
        value,
        max_age=86400,
        path=cookie_path(merchant, staff),
        httponly=True,
        secure=settings.cookie_secure,
        samesite="strict",
    )


def require_csrf(
    request: Request, settings: Settings, session: SessionRecord | None = None, staff: bool = False
) -> None:
    origin = request.headers.get("origin")
    cookie = request.cookies.get("retail_staff_csrf" if staff else "retail_csrf", "")
    header = request.headers.get("x-csrf-token", "")
    if (
        origin not in settings.allowed_origins
        or request.headers.get("sec-fetch-site") == "cross-site"
        or not cookie
        or not cookie.isascii()
        or not header.isascii()
        or not hmac.compare_digest(cookie, header)
        or not valid_csrf(header, settings)
        or (session is not None and not hmac.compare_digest(session.csrf_hash, digest(header)))
    ):
        raise BusinessError(403, "CSRF_REJECTED", "Refresh this page and try again.")


def session_user(
    db: Session, merchant: Merchant, request: Request, required: bool = True, staff: bool = False
) -> tuple[User, SessionRecord] | None:
    token = request.cookies.get("retail_staff_session" if staff else "retail_session")
    record = (
        None
        if not token
        else db.scalar(
            select(SessionRecord).where(
                SessionRecord.merchant_id == merchant.id, SessionRecord.token_hash == digest(token)
            )
        )
    )
    now = datetime.now(UTC)
    if record is None or record.revoked_at is not None or record.expires_at <= now:
        if required:
            raise BusinessError(401, "AUTH_REQUIRED", "Please sign in to continue.")
        return None
    query = select(User).where(User.id == record.user_id, User.merchant_id == merchant.id)
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        query = query.with_for_update().execution_options(populate_existing=True)
    user = db.scalar(query)
    allowed = {"staff"} if staff else {"customer", "demo"}
    if user is None or not user.active or user.kind != record.audience or user.kind not in allowed:
        # Like an expired session: it grants nothing, but it must not block the sign-in page.
        if not required:
            return None
        raise BusinessError(401, "AUTH_REQUIRED", "Please sign in to continue.")
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        db.refresh(record)
        if record.revoked_at is not None or record.expires_at <= datetime.now(UTC):
            raise BusinessError(401, "AUTH_REQUIRED", "Please sign in to continue.")
    return user, record


def user_dto(user: User) -> dict[str, Any]:
    return {
        "id": user.id,
        "merchant_id": user.merchant_id,
        "email": user.email,
        "display_name": user.display_name,
        "kind": user.kind,
    }


def begin_session(
    db: Session,
    merchant: Merchant,
    user: User,
    request: Request,
    response: Response,
    settings: Settings,
    staff: bool = False,
) -> dict[str, Any]:
    previous = session_user(db, merchant, request, required=False, staff=staff)
    if previous is not None:
        previous[1].revoked_at = datetime.now(UTC)
    token, csrf = secrets.token_urlsafe(48), signed_csrf(settings)
    record = SessionRecord(
        merchant_id=merchant.id,
        user_id=user.id,
        token_hash=digest(token),
        csrf_hash=digest(csrf),
        audience=user.kind,
        expires_at=datetime.now(UTC) + timedelta(hours=settings.session_hours),
    )
    db.add(record)
    response.set_cookie(
        "retail_staff_session" if staff else "retail_session",
        token,
        max_age=settings.session_hours * 3600,
        path=cookie_path(merchant, staff),
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
    )
    csrf_cookie(response, merchant, csrf, settings, staff)
    db.add(
        AuditEvent(
            merchant_id=merchant.id, actor_id=user.id, event="session.created", target_ref=user.id
        )
    )
    return {"user": user_dto(user), "csrf_token": csrf}


def verify_password(password: str, encoded: str) -> bool:
    try:
        return PASSWORDS.verify(encoded, password)
    except VerificationError:
        return False


def register_user(
    db: Session, merchant: Merchant, email: str, password: str, display_name: str
) -> User:
    normalized = email.strip().lower()
    if db.scalar(select(User.id).where(User.merchant_id == merchant.id, User.email == normalized)):
        raise BusinessError(
            409, "REGISTRATION_UNAVAILABLE", "Registration could not be completed. Try signing in."
        )
    name = display_name.strip()
    if not name:
        raise BusinessError(422, "INVALID_NAME", "Enter a display name.")
    user = User(
        merchant_id=merchant.id,
        email=normalized,
        password_hash=PASSWORDS.hash(password),
        display_name=name,
        kind="customer",
    )
    db.add(user)
    db.flush()
    db.add(Cart(merchant_id=merchant.id, customer_id=user.id))
    db.add(
        AuditEvent(
            merchant_id=merchant.id, actor_id=user.id, event="account.created", target_ref=user.id
        )
    )
    db.flush()
    return user


def login_user(
    db: Session, merchant: Merchant, email: str, password: str, staff: bool = False
) -> User:
    user = db.scalar(
        select(User).where(User.merchant_id == merchant.id, User.email == email.strip().lower())
    )
    encoded = DUMMY_HASH if user is None else user.password_hash
    verified = verify_password(password, encoded)
    if (
        user is None
        or not verified
        or not user.active
        or user.kind != ("staff" if staff else "customer")
    ):
        raise BusinessError(401, "INVALID_CREDENTIALS", "Email or password is incorrect.")
    return user


def create_demo(db: Session, merchant: Merchant) -> User:
    user = User(
        merchant_id=merchant.id,
        email=f"temporary-{secrets.token_hex(12)}@example.invalid",
        password_hash=PASSWORDS.hash(secrets.token_urlsafe(48)),
        display_name="Temporary shopper",
        kind="demo",
    )
    db.add(user)
    db.flush()
    db.add(Cart(merchant_id=merchant.id, customer_id=user.id))
    db.add(
        AuditEvent(
            merchant_id=merchant.id, actor_id=user.id, event="demo.created", target_ref=user.id
        )
    )
    return user
