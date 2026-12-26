from uuid import UUID

from pydantic import Field

from retail.schemas import Input


class ConversationInput(Input):
    subject: str = Field(default="Customer support", min_length=1, max_length=120)


class MessageInput(Input):
    content: str = Field(min_length=1, max_length=2000)
    request_id: UUID


class InspectorScenarioInput(Input):
    scenario_id: str | None = Field(default=None, max_length=24)


class StaffCaseMessageInput(Input):
    content: str = Field(min_length=1, max_length=2000)
    request_id: UUID
