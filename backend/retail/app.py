import asyncio
import hashlib
import hmac
import logging
import time
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager, nullcontext
from datetime import UTC, datetime
from threading import Lock
from typing import Annotated, Any
from uuid import UUID, uuid4

from fastapi import Depends, FastAPI, Header, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import Engine, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session
from starlette.exceptions import HTTPException
from starlette.middleware.base import RequestResponseEndpoint

from retail import (
    auth,
    catalogue,
    commerce,
    item_cancellation,
    item_return,
    manager,
    messages,
    orders,
    policy_desk,
    privacy,
    refund_flow,
    staff_access,
    support,
)
from retail.agents import DeterministicProvider, unobserved
from retail.database import (
    REQUESTS_WITH_A_CONNECTION,
    make_engine,
    refuse_account_without_row_rules,
    set_merchant,
)
from retail.errors import BusinessError
from retail.inspector import ExecutionInspector
from retail.model_providers import InterpretedMessage, ModelRuntime
from retail.models import (
    AuditEvent,
    AuthLimit,
    Merchant,
    Order,
    Product,
    ProductImage,
    SessionRecord,
    User,
)
from retail.schemas import (
    NO_CONTROLS,
    CartInput,
    CheckoutInput,
    DeleteAccountInput,
    Input,
    ItemCancelInput,
    ItemReturnInput,
    LoginInput,
    MessagesReadInput,
    PolicyApprovalInput,
    PolicyDraftInput,
    PriceInput,
    ProductNameInput,
    ProfileInput,
    RefundCheckInput,
    RefundPayInput,
    RefundRequestInput,
    RegisterInput,
    TransitionInput,
)
from retail.settings import Settings, get_settings
from retail.support_models import AgentRun
from retail.support_schemas import (
    ConversationInput,
    InspectorScenarioInput,
    MessageInput,
    StaffCaseMessageInput,
)

logger = logging.getLogger("retail")


async def connection_turn(request: Request) -> AsyncIterator[None]:
    """Wait for a connection here, where waiting does not occupy a worker thread.

    A request gives its thread back between its steps but keeps its connection. If waiting
    requests took all the threads, none that hold a connection could continue.
    """
    async with request.app.state.connection_turns:
        yield


@contextmanager
def transaction(request: Request) -> Iterator[Session]:
    with Session(request.app.state.engine, expire_on_commit=False) as db, db.begin():
        yield db


def database(
    request: Request, _: Annotated[None, Depends(connection_turn, scope="function")]
) -> Iterator[Session]:
    with transaction(request) as db:
        yield db


Database = Annotated[Session, Depends(database, scope="function")]


def merchant_context(request: Request, slug: str, db: Database) -> tuple[Session, Merchant]:
    merchant = db.scalar(select(Merchant).where(Merchant.slug == slug))
    if merchant is None:
        raise BusinessError(404, "NOT_FOUND", "Merchant is unavailable.")
    set_merchant(db, merchant.id)
    return db, merchant


Context = Annotated[tuple[Session, Merchant], Depends(merchant_context, scope="function")]


@contextmanager
def own_transaction(request: Request, slug: str) -> Iterator[tuple[Session, Merchant]]:
    """The same context for an endpoint that must let go of the database in between."""
    with transaction(request) as db:
        yield merchant_context(request, slug, db)


def rate_limit(
    request: Request,
    merchant: Merchant,
    settings: Settings,
    email: str | None = None,
    page: str = "customer",
) -> None:
    """Count tries per network address and, at sign-in, per account: an address can be faked."""
    count_try(request, merchant, settings, request.client.host if request.client else "local")
    # Each page has its own count, so the public one cannot lock staff out of theirs.
    if email is not None:
        count_try(request, merchant, settings, f"{page}:{email.strip().lower()}")


def count_try(request: Request, merchant: Merchant, settings: Settings, source: str) -> None:
    bucket = int(time.time() // 300)
    key = hmac.new(
        settings.app_secret.get_secret_value().encode(),
        f"{merchant.id}:{source}:{bucket}".encode(),
        hashlib.sha256,
    ).hexdigest()
    # This separate transaction preserves a failed login's counter when its main transaction rolls back.
    with Session(request.app.state.engine) as db, db.begin():
        set_merchant(db, merchant.id)
        statement = insert(AuthLimit).values(
            key_hash=key, merchant_id=merchant.id, bucket=bucket, attempts=1
        )
        count = db.scalar(
            statement.on_conflict_do_update(
                index_elements=[AuthLimit.key_hash], set_={"attempts": AuthLimit.attempts + 1}
            ).returning(AuthLimit.attempts)
        )
    if count is not None and count > 20:
        raise BusinessError(429, "AUTH_THROTTLED", "Please wait a few minutes before trying again.")


def create_app(settings: Settings | None = None, engine: Engine | None = None) -> FastAPI:
    config = settings or get_settings()
    db_engine = engine or make_engine(config.database_url.get_secret_value())

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        with db_engine.connect() as connection:
            connection.execute(text("SELECT 1"))
            refuse_account_without_row_rules(connection)
        yield
        if engine is None:
            db_engine.dispose()

    app = FastAPI(
        title="Juniper & Harbor · Shop and support API",
        version="0.2.0",
        lifespan=lifespan,
        # Without this address the two documentation pages are switched off as well.
        openapi_url=None if config.environment == "production" else "/openapi.json",
    )
    app.state.engine = db_engine
    app.state.connection_turns = asyncio.Semaphore(REQUESTS_WITH_A_CONNECTION)
    app.state.settings = config
    app.state.model_runtime = ModelRuntime(config)
    answering: set[str] = set()
    answering_lock = Lock()
    # Settings refuse the inspector in production; it is also off unless explicitly enabled.
    inspector = (
        ExecutionInspector(app.state.model_runtime.mode)
        if config.support_inspector and config.environment in {"local", "test"}
        else None
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=config.allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Content-Type", "X-CSRF-Token", "Idempotency-Key"],
    )

    @app.middleware("http")
    async def safe_headers(request: Request, call_next: RequestResponseEndpoint) -> Response:
        request.state.correlation_id = str(uuid4())
        try:
            response = await call_next(request)
        except Exception:
            logger.exception(
                "request.unexpected_error correlation_id=%s", request.state.correlation_id
            )
            response = error_response(
                request, 500, "UNEXPECTED_ERROR", "Something went wrong. Please try again."
            )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Frame-Options"] = "DENY"
        if config.environment == "production":
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        return response

    def error_response(request: Request, status: int, code: str, message: str) -> JSONResponse:
        return JSONResponse(
            status_code=status,
            content={
                "error": {
                    "code": code,
                    "message": message,
                    "correlation_id": request.state.correlation_id,
                }
            },
        )

    @app.exception_handler(BusinessError)
    async def business_error(request: Request, error: BusinessError) -> JSONResponse:
        return error_response(request, error.status, error.code, error.message)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, error: RequestValidationError) -> JSONResponse:
        return error_response(
            request, 422, "INVALID_INPUT", "Check the request fields and try again."
        )

    @app.exception_handler(IntegrityError)
    async def integrity_error(request: Request, error: IntegrityError) -> JSONResponse:
        return error_response(
            request,
            409,
            "CONFLICT",
            "The operation conflicts with current records. Refresh and try again.",
        )

    @app.exception_handler(DBAPIError)
    async def database_error(request: Request, error: DBAPIError) -> JSONResponse:
        logger.error("database.operation_failed correlation_id=%s", request.state.correlation_id)
        return error_response(
            request,
            503,
            "DATABASE_UNAVAILABLE",
            "The operation could not complete. Try again with the same request key.",
        )

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, error: HTTPException) -> JSONResponse:
        return error_response(
            request, error.status_code, "UNAVAILABLE", "This operation is unavailable."
        )

    @app.get("/api/v1/health")
    def health(db: Database) -> dict[str, str]:
        db.execute(text("SELECT 1"))
        return {"status": "ok", "payments": "simulated"}

    @app.get("/api/v1/merchants")
    def merchants(db: Database) -> dict[str, Any]:
        rows = db.scalars(select(Merchant).order_by(Merchant.slug)).all()
        return {
            "items": [
                {"id": row.id, "slug": row.slug, "name": catalogue.shop_name(row)} for row in rows
            ]
        }

    prefix = "/api/v1/merchants/{slug}"

    @app.get(prefix + "/categories")
    def categories(context: Context) -> dict[str, Any]:
        db, merchant = context
        rows = db.scalars(
            select(Product.category)
            .where(Product.merchant_id == merchant.id)
            .distinct()
            .order_by(Product.category)
        ).all()
        return {
            "items": [
                {"id": value, "slug": value, "name": value.replace("_", " ").title()}
                for value in rows
            ]
        }

    @app.get(prefix + "/products")
    def products(
        context: Context,
        search: Annotated[str, Query(max_length=100, pattern=NO_CONTROLS)] = "",
        category: Annotated[str | None, Query(max_length=50, pattern=NO_CONTROLS)] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 24,
        offset: Annotated[int, Query(ge=0, le=10000)] = 0,
        sort: catalogue.ProductSort = "name",
    ) -> dict[str, Any]:
        db, merchant = context
        return catalogue.list_products(db, merchant, search.strip(), category, limit, offset, sort)

    @app.get(prefix + "/products/{product_id}")
    def product(product_id: UUID, context: Context) -> dict[str, Any]:
        db, merchant = context
        return catalogue.get_product(db, merchant, str(product_id))

    @app.get(prefix + "/images/{subject_id}")
    def product_image(subject_id: str, context: Context) -> FileResponse:
        db, merchant = context
        image = db.scalar(
            select(ProductImage).where(
                ProductImage.subject_id == subject_id, ProductImage.merchant_id == merchant.id
            )
        )
        if image is None:
            raise BusinessError(404, "NOT_FOUND", "Image is unavailable.")
        path = catalogue.image_asset_path(image)
        if path is None:
            raise BusinessError(404, "NOT_FOUND", "Image is unavailable.")
        return FileResponse(path, media_type="image/png")

    def session_state(
        request: Request, response: Response, context: tuple[Session, Merchant], staff: bool = False
    ) -> dict[str, Any]:
        db, merchant = context
        principal = auth.session_user(db, merchant, request, required=False, staff=staff)
        token = request.cookies.get("retail_staff_csrf" if staff else "retail_csrf", "")
        if not auth.valid_csrf(token, config):
            token = auth.signed_csrf(config)
        if principal is not None:
            principal[1].csrf_hash = auth.digest(token)
        auth.csrf_cookie(response, merchant, token, config, staff)
        return {"user": auth.user_dto(principal[0]) if principal else None, "csrf_token": token}

    @app.get(prefix + "/auth/csrf")
    def csrf(request: Request, response: Response, context: Context) -> dict[str, str]:
        return {"csrf_token": session_state(request, response, context)["csrf_token"]}

    @app.get(prefix + "/session")
    def session(request: Request, response: Response, context: Context) -> dict[str, Any]:
        return session_state(request, response, context)

    @app.post(prefix + "/auth/register", status_code=201)
    def register(
        body: RegisterInput, request: Request, response: Response, context: Context
    ) -> dict[str, Any]:
        db, merchant = context
        auth.require_csrf(request, config)
        rate_limit(request, merchant, config)
        user = auth.register_user(db, merchant, str(body.email), body.password, body.display_name)
        return auth.begin_session(db, merchant, user, request, response, config)

    @app.post(prefix + "/auth/login")
    def login(
        body: LoginInput, request: Request, response: Response, context: Context
    ) -> dict[str, Any]:
        db, merchant = context
        auth.require_csrf(request, config)
        rate_limit(request, merchant, config, str(body.email))
        user = auth.login_user(db, merchant, str(body.email), body.password)
        return auth.begin_session(db, merchant, user, request, response, config)

    @app.post(prefix + "/auth/demo", status_code=201)
    def demo(
        request: Request, response: Response, context: Context, body: Input | None = None
    ) -> dict[str, Any]:
        db, merchant = context
        auth.require_csrf(request, config)
        rate_limit(request, merchant, config)
        return auth.begin_session(
            db, merchant, auth.create_demo(db, merchant), request, response, config
        )

    def protected(
        request: Request,
        context: tuple[Session, Merchant],
        mutation: bool = False,
        staff: bool = False,
    ) -> tuple[User, SessionRecord]:
        db, merchant = context
        principal = auth.session_user(db, merchant, request, staff=staff)
        assert principal is not None
        if mutation:
            auth.require_csrf(request, config, principal[1], staff)
        return principal

    @app.post(prefix + "/auth/logout", status_code=204)
    def logout(request: Request, response: Response, context: Context) -> None:
        db, merchant = context
        user, record = protected(request, context, mutation=True)
        record.revoked_at = datetime.now(UTC)
        db.add(
            AuditEvent(
                merchant_id=merchant.id,
                actor_id=user.id,
                event="session.revoked",
                target_ref=user.id,
            )
        )
        response.delete_cookie(
            "retail_session",
            path=auth.cookie_path(merchant),
            httponly=True,
            secure=config.cookie_secure,
            samesite="lax",
        )
        response.delete_cookie(
            "retail_csrf",
            path=auth.cookie_path(merchant),
            httponly=True,
            secure=config.cookie_secure,
            samesite="strict",
        )

    @app.get(prefix + "/account")
    def account(request: Request, context: Context) -> dict[str, Any]:
        return auth.user_dto(protected(request, context)[0])

    @app.patch(prefix + "/account")
    def profile(body: ProfileInput, request: Request, context: Context) -> dict[str, Any]:
        user, _ = protected(request, context, mutation=True)
        name = body.display_name.strip()
        if not name:
            raise BusinessError(422, "INVALID_NAME", "Enter a display name.")
        user.display_name = name
        db, merchant = context
        db.add(
            AuditEvent(
                merchant_id=merchant.id,
                actor_id=user.id,
                event="account.profile_updated",
                target_ref=user.id,
            )
        )
        return auth.user_dto(user)

    @app.delete(prefix + "/account", status_code=204)
    def delete_account(
        body: DeleteAccountInput, request: Request, response: Response, context: Context
    ) -> None:
        user, _ = protected(request, context, mutation=True)
        db, merchant = context
        count_try(request, merchant, config, f"delete:{user.id}")
        privacy.anonymize_account(db, merchant, user, body.password)
        if inspector is not None:
            inspector.clear((merchant.id, user.id))
        response.delete_cookie(
            "retail_session",
            path=auth.cookie_path(merchant),
            httponly=True,
            secure=config.cookie_secure,
            samesite="lax",
        )
        response.delete_cookie(
            "retail_csrf",
            path=auth.cookie_path(merchant),
            httponly=True,
            secure=config.cookie_secure,
            samesite="strict",
        )

    @app.get(prefix + "/cart")
    def cart(request: Request, context: Context) -> dict[str, Any]:
        user, _ = protected(request, context)
        db, merchant = context
        return commerce.cart_dto(db, merchant, commerce.get_cart(db, merchant, user))

    @app.put(prefix + "/cart/items/{variant_id}")
    def put_cart_item(
        variant_id: UUID, body: CartInput, request: Request, context: Context
    ) -> dict[str, Any]:
        user, _ = protected(request, context, mutation=True)
        db, merchant = context
        return commerce.cart_dto(
            db, merchant, commerce.put_item(db, merchant, user, str(variant_id), body.quantity)
        )

    @app.delete(prefix + "/cart/items/{variant_id}")
    def delete_cart_item(variant_id: UUID, request: Request, context: Context) -> dict[str, Any]:
        user, _ = protected(request, context, mutation=True)
        db, merchant = context
        return commerce.cart_dto(
            db, merchant, commerce.remove_item(db, merchant, user, str(variant_id))
        )

    @app.post(prefix + "/checkouts")
    def checkout(
        body: CheckoutInput,
        request: Request,
        context: Context,
        idempotency_key: Annotated[
            str, Header(min_length=16, max_length=100, pattern=r"^[A-Za-z0-9_-]+$")
        ],
    ) -> dict[str, Any]:
        user, _ = protected(request, context, mutation=True)
        db, merchant = context
        return commerce.checkout(db, merchant, user, body, idempotency_key, config)

    @app.get(prefix + "/orders")
    def order_list(
        request: Request,
        context: Context,
        limit: Annotated[int, Query(ge=1, le=100)] = 24,
        offset: Annotated[int, Query(ge=0, le=10000)] = 0,
    ) -> dict[str, Any]:
        user, _ = protected(request, context)
        db, merchant = context
        rows = db.scalars(
            select(Order)
            .where(Order.merchant_id == merchant.id, Order.customer_id == user.id)
            .order_by(Order.created_at.desc(), Order.id)
            .limit(limit)
            .offset(offset)
        ).all()
        return {
            "items": [orders.order_dto(db, row) for row in rows],
            "limit": limit,
            "offset": offset,
        }

    @app.get(prefix + "/orders/{order_id}")
    def order_detail(order_id: UUID, request: Request, context: Context) -> dict[str, Any]:
        user, _ = protected(request, context)
        db, merchant = context
        return orders.order_dto(db, orders.owned_order(db, merchant, user, str(order_id)))

    @app.get(prefix + "/orders/{order_id}/cancellation")
    def order_cancellation_rules(
        order_id: UUID, request: Request, context: Context
    ) -> dict[str, Any]:
        user, _ = protected(request, context)
        db, merchant = context
        return item_cancellation.view(db, merchant.id, user, str(order_id), datetime.now(UTC))

    @app.post(prefix + "/orders/{order_id}/items/{item_id}/cancel")
    def order_item_cancel(
        order_id: UUID, item_id: UUID, body: ItemCancelInput, request: Request, context: Context
    ) -> dict[str, Any]:
        user, _ = protected(request, context, mutation=True)
        db, merchant = context
        return item_cancellation.cancel_item(
            db,
            merchant.id,
            user,
            str(order_id),
            str(item_id),
            confirmed=body.confirmed,
            now=datetime.now(UTC),
        )

    @app.get(prefix + "/orders/{order_id}/returns")
    def order_return_rules(order_id: UUID, request: Request, context: Context) -> dict[str, Any]:
        user, _ = protected(request, context)
        db, merchant = context
        return item_return.view(db, merchant.id, user, str(order_id), datetime.now(UTC))

    @app.post(prefix + "/orders/{order_id}/items/{item_id}/return")
    def order_item_return(
        order_id: UUID, item_id: UUID, body: ItemReturnInput, request: Request, context: Context
    ) -> dict[str, Any]:
        user, _ = protected(request, context, mutation=True)
        db, merchant = context
        return item_return.return_item(
            db,
            merchant.id,
            user,
            str(order_id),
            str(item_id),
            confirmed=body.confirmed,
            reason=body.reason,
            now=datetime.now(UTC),
        )

    @app.get(prefix + "/messages")
    def message_list(request: Request, context: Context) -> dict[str, Any]:
        user, _ = protected(request, context)
        return messages.list_for_customer(context[0], user)

    @app.get(prefix + "/messages/unread")
    def message_count(request: Request, context: Context) -> dict[str, int]:
        user, _ = protected(request, context)
        return {"unread": messages.unread(context[0], user)}

    @app.post(prefix + "/messages/read")
    def message_read(body: MessagesReadInput, request: Request, context: Context) -> dict[str, int]:
        user, _ = protected(request, context, mutation=True)
        return {"unread": messages.mark_read(context[0], user, [str(item) for item in body.ids])}

    @app.get(prefix + "/staff/auth/csrf")
    def staff_csrf(request: Request, response: Response, context: Context) -> dict[str, str]:
        return {"csrf_token": session_state(request, response, context, staff=True)["csrf_token"]}

    @app.get(prefix + "/staff/session")
    def staff_session(request: Request, response: Response, context: Context) -> dict[str, Any]:
        return session_state(request, response, context, staff=True)

    @app.post(prefix + "/staff/auth/login")
    def staff_login(
        body: LoginInput, request: Request, response: Response, context: Context
    ) -> dict[str, Any]:
        db, merchant = context
        auth.require_csrf(request, config, staff=True)
        rate_limit(request, merchant, config, str(body.email), page="staff")
        user = auth.login_user(db, merchant, str(body.email), body.password, staff=True)
        return auth.begin_session(db, merchant, user, request, response, config, staff=True)

    @app.post(prefix + "/staff/auth/logout", status_code=204)
    def staff_logout(request: Request, response: Response, context: Context) -> None:
        db, merchant = context
        user, record = protected(request, context, mutation=True, staff=True)
        record.revoked_at = datetime.now(UTC)
        db.add(
            AuditEvent(
                merchant_id=merchant.id,
                actor_id=user.id,
                event="staff.session_revoked",
                target_ref=user.id,
            )
        )
        response.delete_cookie(
            "retail_staff_session",
            path=auth.cookie_path(merchant, True),
            httponly=True,
            secure=config.cookie_secure,
            samesite="lax",
        )
        response.delete_cookie(
            "retail_staff_csrf",
            path=auth.cookie_path(merchant, True),
            httponly=True,
            secure=config.cookie_secure,
            samesite="strict",
        )

    @app.post(prefix + "/staff/orders/{order_id}/transitions")
    def staff_transition(
        order_id: UUID, body: TransitionInput, request: Request, context: Context
    ) -> dict[str, str]:
        actor, _ = protected(request, context, mutation=True, staff=True)
        db, merchant = context
        staff_access.require_staff_scope(actor, merchant)
        if config.environment not in {"local", "test"}:
            raise BusinessError(
                403, "SIMULATION_DISABLED", "Local fulfilment simulation is unavailable."
            )
        clock = body.logical_at or datetime.now(UTC)
        if clock.tzinfo is None:
            raise BusinessError(422, "INVALID_CLOCK", "Simulation time must include a UTC offset.")
        state = orders.advance_order(
            db, merchant, actor, str(order_id), body.to_state, body.stable_key, clock
        )
        return {"order_id": str(order_id), "state": state}

    @app.get(prefix + "/staff/cases")
    def staff_cases(
        request: Request, context: Context, offset: Annotated[int, Query(ge=0, le=2147483647)] = 0
    ) -> dict[str, Any]:
        actor, _ = protected(request, context, staff=True)
        db, merchant = context
        staff_access.require_staff_scope(actor, merchant)
        return support.list_staff_cases(db, merchant, actor, offset)

    @app.post(prefix + "/staff/cases/{conversation_id}/claim")
    def staff_case_claim(
        conversation_id: UUID, request: Request, context: Context
    ) -> dict[str, Any]:
        actor, _ = protected(request, context, mutation=True, staff=True)
        db, merchant = context
        return support.claim_case(db, merchant, actor, str(conversation_id))

    @app.get(prefix + "/staff/cases/{conversation_id}")
    def staff_case_detail(
        conversation_id: UUID, request: Request, context: Context
    ) -> dict[str, Any]:
        actor, _ = protected(request, context, staff=True)
        db, merchant = context
        return support.staff_case_detail(db, merchant, actor, str(conversation_id))

    @app.post(prefix + "/staff/cases/{conversation_id}/notes")
    def staff_case_note(
        conversation_id: UUID,
        body: StaffCaseMessageInput,
        request: Request,
        context: Context,
    ) -> dict[str, Any]:
        actor, _ = protected(request, context, mutation=True, staff=True)
        db, merchant = context
        message = (body.content, str(body.request_id))
        return support.record_staff_message(
            db, merchant, actor, str(conversation_id), *message, "note", config
        )

    @app.post(prefix + "/staff/cases/{conversation_id}/replies")
    def staff_case_reply(
        conversation_id: UUID,
        body: StaffCaseMessageInput,
        request: Request,
        context: Context,
    ) -> dict[str, Any]:
        actor, _ = protected(request, context, mutation=True, staff=True)
        db, merchant = context
        message = (body.content, str(body.request_id))
        return support.record_staff_message(
            db, merchant, actor, str(conversation_id), *message, "reply", config
        )

    @app.post(prefix + "/staff/cases/{conversation_id}/questions")
    def staff_case_question(
        conversation_id: UUID,
        body: StaffCaseMessageInput,
        request: Request,
        context: Context,
    ) -> dict[str, Any]:
        actor, _ = protected(request, context, mutation=True, staff=True)
        db, merchant = context
        message = (body.content, str(body.request_id))
        return support.record_staff_message(
            db, merchant, actor, str(conversation_id), *message, "question", config
        )

    @app.post(prefix + "/staff/cases/{conversation_id}/hand-back")
    def staff_case_hand_back(
        conversation_id: UUID, request: Request, context: Context
    ) -> dict[str, Any]:
        actor, _ = protected(request, context, mutation=True, staff=True)
        db, merchant = context
        return support.hand_back_case(db, merchant, actor, str(conversation_id))

    @app.get(prefix + "/staff/refunds")
    def staff_refunds(request: Request, context: Context) -> dict[str, Any]:
        actor, _ = protected(request, context, staff=True)
        db, merchant = context
        staff_access.require_staff_scope(actor, merchant)
        return refund_flow.list_refunds(db, merchant.id, actor)

    @app.post(prefix + "/staff/refunds", status_code=201)
    def staff_refund_request(
        body: RefundRequestInput, request: Request, context: Context
    ) -> dict[str, Any]:
        actor, _ = protected(request, context, mutation=True, staff=True)
        db, merchant = context
        staff_access.require_staff_scope(actor, merchant)
        order_id = refund_flow.order_id_for(db, merchant.id, body.order_reference.strip())
        return refund_flow.create_request(
            db,
            merchant.id,
            actor.id,
            order_id,
            body.amount_minor,
            body.cause,
            body.reason,
            datetime.now(UTC),
            str(body.request_id),
            str(body.order_item_id) if body.order_item_id else None,
        )

    @app.post(prefix + "/staff/refunds/{refund_id}/check")
    def staff_refund_check(
        refund_id: UUID, body: RefundCheckInput, request: Request, context: Context
    ) -> dict[str, Any]:
        actor, _ = protected(request, context, mutation=True, staff=True)
        db, merchant = context
        return refund_flow.check(
            db, merchant.id, actor.id, str(refund_id), body.approve, body.note, datetime.now(UTC)
        )

    @app.post(prefix + "/staff/refunds/{refund_id}/pay")
    def staff_refund_pay(
        refund_id: UUID, body: RefundPayInput, request: Request, context: Context
    ) -> dict[str, Any]:
        actor, _ = protected(request, context, mutation=True, staff=True)
        db, merchant = context
        if config.environment not in {"local", "test"}:
            raise BusinessError(403, "SIMULATION_DISABLED", "This payment option is unavailable.")
        return refund_flow.pay(
            db, merchant.id, actor.id, str(refund_id), str(body.idempotency_key), datetime.now(UTC)
        )

    @app.get(prefix + "/staff/manager/prices")
    def staff_manager_prices(request: Request, context: Context) -> dict[str, Any]:
        actor, _ = protected(request, context, staff=True)
        db, merchant = context
        staff_access.require_staff_scope(actor, merchant)
        return manager.price_list(db, merchant.id, actor)

    @app.post(prefix + "/staff/manager/prices/{variant_id}")
    def staff_manager_set_price(
        variant_id: UUID, body: PriceInput, request: Request, context: Context
    ) -> dict[str, Any]:
        actor, _ = protected(request, context, mutation=True, staff=True)
        db, merchant = context
        staff_access.require_staff_scope(actor, merchant)
        return manager.change_price(db, merchant.id, actor, str(variant_id), body.price_minor)

    @app.post(prefix + "/staff/manager/products/{product_id}/name")
    def staff_manager_rename_product(
        product_id: UUID, body: ProductNameInput, request: Request, context: Context
    ) -> dict[str, Any]:
        actor, _ = protected(request, context, mutation=True, staff=True)
        db, merchant = context
        staff_access.require_staff_scope(actor, merchant)
        return manager.rename_product(db, merchant.id, actor, str(product_id), body.name)

    @app.get(prefix + "/staff/manager/policies")
    def staff_manager_policies(request: Request, context: Context) -> dict[str, Any]:
        actor, _ = protected(request, context, staff=True)
        db, merchant = context
        staff_access.require_staff_scope(actor, merchant)
        return policy_desk.list_policies(db, merchant.id, actor, datetime.now(UTC))

    @app.post(prefix + "/staff/manager/policies", status_code=201)
    def staff_manager_draft_policy(
        body: PolicyDraftInput, request: Request, context: Context
    ) -> dict[str, Any]:
        actor, _ = protected(request, context, mutation=True, staff=True)
        db, merchant = context
        staff_access.require_staff_scope(actor, merchant)
        now = datetime.now(UTC)
        policy_desk.draft(db, merchant.id, actor, body.policy_key, body.content, now)
        return policy_desk.list_policies(db, merchant.id, actor, now)

    @app.post(prefix + "/staff/manager/policies/{policy_id}/approve")
    def staff_manager_approve_policy(
        policy_id: UUID, body: PolicyApprovalInput, request: Request, context: Context
    ) -> dict[str, Any]:
        actor, _ = protected(request, context, mutation=True, staff=True)
        db, merchant = context
        staff_access.require_staff_scope(actor, merchant)
        now = datetime.now(UTC)
        policy_desk.approve(db, merchant.id, actor, str(policy_id), body.starts_at, now)
        return policy_desk.list_policies(db, merchant.id, actor, now)

    @app.post(prefix + "/staff/manager/policies/{policy_id}/withdraw")
    def staff_manager_withdraw_policy(
        policy_id: UUID, request: Request, context: Context
    ) -> dict[str, Any]:
        actor, _ = protected(request, context, mutation=True, staff=True)
        db, merchant = context
        staff_access.require_staff_scope(actor, merchant)
        policy_desk.withdraw(db, merchant.id, actor, str(policy_id))
        return policy_desk.list_policies(db, merchant.id, actor, datetime.now(UTC))

    @app.get(prefix + "/staff/manager/overview")
    def staff_manager_overview(request: Request, context: Context) -> dict[str, Any]:
        actor, _ = protected(request, context, staff=True)
        db, merchant = context
        staff_access.require_staff_scope(actor, merchant)
        return manager.overview(
            db,
            merchant.id,
            actor,
            support_model_mode=config.support_model_mode,
            environment=config.environment,
            now=datetime.now(UTC),
        )

    @app.get(prefix + "/staff/outbox")
    def staff_outbox(request: Request, context: Context) -> dict[str, Any]:
        actor, _ = protected(request, context, staff=True)
        db, merchant = context
        staff_access.require_staff_scope(actor, merchant)
        return messages.outbox(db, merchant)

    @app.get(prefix + "/support/conversations")
    def support_list(
        request: Request, context: Context, offset: Annotated[int, Query(ge=0, le=2147483647)] = 0
    ) -> dict[str, Any]:
        user, _ = protected(request, context)
        db, merchant = context
        return support.list_conversations(
            db, merchant, user, offset, request.app.state.model_runtime.mode
        )

    @app.post(prefix + "/support/conversations", status_code=201)
    def support_create(
        body: ConversationInput, request: Request, context: Context
    ) -> dict[str, Any]:
        user, _ = protected(request, context, mutation=True)
        db, merchant = context
        return support.create_conversation(db, merchant, user, body.subject)

    @app.get(prefix + "/support/conversations/{conversation_id}")
    def support_detail(
        conversation_id: UUID,
        request: Request,
        context: Context,
        before_sequence: Annotated[int | None, Query(ge=1, le=2147483647)] = None,
    ) -> dict[str, Any]:
        user, _ = protected(request, context)
        db, merchant = context
        row = support.owned_conversation(db, merchant, user, str(conversation_id))
        return support.conversation_dto(db, merchant, user, row, before_sequence)

    @app.post(prefix + "/support/conversations/{conversation_id}/messages")
    def support_message(
        slug: str, conversation_id: UUID, body: MessageInput, request: Request
    ) -> dict[str, Any]:
        provider = request.app.state.model_runtime.new_provider(support.redact_message)
        message = (str(conversation_id), body.content, str(body.request_id), config)
        if provider.mode != DeterministicProvider.mode:
            # A model may take a minute. Nothing in the database is held or locked meanwhile,
            # and everything is checked again before the reply is saved.
            with own_transaction(request, slug) as context:
                user, _ = protected(request, context, mutation=True)
                db, merchant = context
                question = support.question_for_model(db, merchant, user, *message)
            if question is None:
                # If the chat changes before the next step, no model may be asked inside it.
                provider = DeterministicProvider()
            else:
                # One question at a time per customer, so a repeated or rapid message cannot
                # start a second, possibly paid, call. This holds within one server process.
                with answering_lock:
                    if user.id in answering:
                        raise BusinessError(
                            503,
                            "CHAT_BUSY",
                            "Your last message is still being answered. Try again in a moment.",
                        )
                    answering.add(user.id)
                try:
                    provider = InterpretedMessage(provider, *question)
                finally:
                    answering.discard(user.id)
        with own_transaction(request, slug) as context:
            user, _ = protected(request, context, mutation=True)
            db, merchant = context
            recording = (
                inspector.record(db, (merchant.id, user.id), str(conversation_id), body.content)
                if inspector is not None
                else nullcontext(unobserved)
            )
            with recording as observe:
                return support.send_message(db, merchant, user, *message, provider, observe)

    @app.post(prefix + "/support/conversations/{conversation_id}/reopen")
    def support_reopen(conversation_id: UUID, request: Request, context: Context) -> dict[str, Any]:
        user, _ = protected(request, context, mutation=True)
        db, merchant = context
        return support.reopen(db, merchant, user, str(conversation_id))

    @app.get(prefix + "/support/conversations/{conversation_id}/traces")
    def support_traces(conversation_id: UUID, request: Request, context: Context) -> dict[str, Any]:
        from datetime import timedelta

        user, _ = protected(request, context)
        db, merchant = context
        row = support.owned_conversation(db, merchant, user, str(conversation_id))
        runs = db.scalars(
            select(AgentRun)
            .where(
                AgentRun.merchant_id == merchant.id,
                AgentRun.customer_id == user.id,
                AgentRun.conversation_id == row.id,
                AgentRun.created_at >= datetime.now(UTC) - timedelta(days=30),
            )
            .order_by(AgentRun.created_at.desc(), AgentRun.id)
            .limit(50)
        ).all()
        return {
            "execution_mode": request.app.state.model_runtime.mode,
            "runs": [
                {
                    "id": run.id,
                    "request_id": run.request_id,
                    "created_at": run.created_at.astimezone(UTC).isoformat(),
                    "trace": run.trace,
                }
                for run in runs
            ],
        }

    if inspector is not None:

        @app.get(prefix + "/support/inspector")
        def inspector_events(request: Request, context: Context) -> dict[str, Any]:
            user, _ = protected(request, context)
            return inspector.snapshot((context[1].id, user.id))

        @app.put(prefix + "/support/inspector/scenario")
        def inspector_scenario(
            body: InspectorScenarioInput, request: Request, context: Context
        ) -> dict[str, Any]:
            user, _ = protected(request, context, mutation=True)
            return inspector.choose_scenario((context[1].id, user.id), body.scenario_id)

        @app.delete(prefix + "/support/inspector/events", status_code=204)
        def inspector_clear(request: Request, context: Context) -> None:
            user, _ = protected(request, context, mutation=True)
            inspector.clear((context[1].id, user.id))

    return app
