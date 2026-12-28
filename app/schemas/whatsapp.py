"""DTOs for the WhatsApp Cloud API inbox."""

from datetime import datetime

from pydantic import BaseModel, Field


class WhatsAppConversationOut(BaseModel):
    id: str
    phone: str
    contact_name: str = ""
    last_message: str = ""
    last_message_at: datetime | None = None
    message_count: int = 0
    needs_human: bool = False
    handoff_reason: str = ""

    model_config = {"from_attributes": True}


class WhatsAppMessageOut(BaseModel):
    id: str
    direction: str
    sender: str
    body: str
    message_type: str = "text"
    created_at: datetime | None = None

    model_config = {"from_attributes": True}


class WhatsAppThreadOut(BaseModel):
    conversation: WhatsAppConversationOut
    messages: list[WhatsAppMessageOut]


class WhatsAppReplyIn(BaseModel):
    body: str = Field(min_length=1, max_length=4000)
