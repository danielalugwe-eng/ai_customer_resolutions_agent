from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    StrictBool,
    StrictInt,
)

from retail.policy_desk import CONTENT_MAX_LENGTH, PolicyKey

# Control characters are refused: PostgreSQL cannot store NUL, and none belongs in typed text.
# In a name, so are characters that hide or turn the text around it.
NO_CONTROLS = r"^[^\x00-\x1f\x7f]*$"
DisplayName = Annotated[
    str,
    Field(
        min_length=1,
        max_length=80,
        pattern=r"^[^\x00-\x1f\x7f-\x9f\u200b\u2028-\u202e\u2066-\u2069\ufeff]+$",
    ),
]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


class LoginInput(Input):
    email: EmailStr
    password: str = Field(min_length=12, max_length=128)


class RegisterInput(LoginInput):
    display_name: DisplayName


class ProfileInput(Input):
    display_name: DisplayName


class DeleteAccountInput(Input):
    password: str = Field(min_length=12, max_length=128)


class CartInput(Input):
    quantity: Annotated[StrictInt, Field(ge=1, le=2147483647)]


class CheckoutInput(Input):
    cart_version: Annotated[StrictInt, Field(ge=1)]
    simulation_outcome: Literal["success", "failure"]


class TransitionInput(Input):
    to_state: Literal["shipped", "delivered"]
    stable_key: str = Field(min_length=16, max_length=100, pattern=r"^[A-Za-z0-9_-]+$")
    # The next step is planned after this time, so it must leave room in the calendar.
    logical_at: Annotated[AwareDatetime, Field(lt=datetime(9999, 1, 1, tzinfo=UTC))] | None = None


class RefundRequestInput(Input):
    order_reference: str = Field(min_length=1, max_length=40, pattern=NO_CONTROLS)
    amount_minor: Annotated[StrictInt, Field(ge=1, le=2147483647)]
    cause: Literal["change_of_mind", "shop_mistake"]
    reason: str = Field(max_length=300)
    request_id: UUID
    order_item_id: UUID | None = None


class RefundCheckInput(Input):
    approve: StrictBool
    note: str = Field(max_length=300)


class RefundPayInput(Input):
    idempotency_key: UUID


class MessagesReadInput(Input):
    ids: list[UUID] = Field(min_length=1, max_length=50)


class ItemCancelInput(Input):
    confirmed: StrictBool


class ItemReturnInput(Input):
    confirmed: StrictBool
    reason: str = Field(max_length=300)


class PriceInput(Input):
    price_minor: StrictInt = Field(ge=0, le=1_000_000)


class ProductNameInput(Input):
    name: DisplayName


class PolicyDraftInput(Input):
    policy_key: PolicyKey
    # A rule may have several lines, so only line breaks are allowed among control characters.
    content: str = Field(max_length=CONTENT_MAX_LENGTH, pattern=r"^[^\x00-\x09\x0b-\x1f\x7f]*$")


class PolicyApprovalInput(Input):
    # Empty means now.
    starts_at: Annotated[AwareDatetime, Field(lt=datetime(9999, 1, 1, tzinfo=UTC))] | None = None
