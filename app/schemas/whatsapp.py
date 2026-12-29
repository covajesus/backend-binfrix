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
    bot_enabled: bool = True

    model_config = {"from_attributes": True}


class WhatsAppMessageOut(BaseModel):
    id: str
    direction: str
    sender: str
    body: str
    message_type: str = "text"
    media_url: str = ""
    created_at: datetime | None = None

    model_config = {"from_attributes": True}


class WhatsAppThreadOut(BaseModel):
    conversation: WhatsAppConversationOut
    messages: list[WhatsAppMessageOut]


class WhatsAppReplyIn(BaseModel):
    body: str = Field(min_length=1, max_length=4000)


class WhatsAppConversationUpdate(BaseModel):
    bot_enabled: bool | None = None


class WhatsAppBotPromptOut(BaseModel):
    body: str
    version: int = 1
    updated_at: datetime | None = None


class WhatsAppBotPromptUpdate(BaseModel):
    body: str = Field(min_length=20, max_length=12000)


class WhatsAppBotFaqIn(BaseModel):
    question: str = Field(min_length=2, max_length=255)
    answer: str = Field(min_length=2, max_length=4000)
    sort_order: int = 0
    enabled: bool = True


class WhatsAppBotFaqOut(BaseModel):
    id: str
    question: str
    answer: str
    sort_order: int = 0
    enabled: bool = True
    created_at: datetime | None = None
    updated_at: datetime | None = None

    model_config = {"from_attributes": True}
