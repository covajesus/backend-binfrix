"""DTOs for Facebook and Instagram inboxes and posts."""

from datetime import datetime

from pydantic import BaseModel, Field


class SocialConversationOut(BaseModel):
    id: str
    channel: str
    thread_type: str = "message"
    external_user_id: str = ""
    post_id: str = ""
    contact_name: str = ""
    last_message: str = ""
    last_message_at: datetime | None = None
    message_count: int = 0
    needs_human: bool = False
    handoff_reason: str = ""
    bot_enabled: bool = True

    model_config = {"from_attributes": True}


class SocialMessageOut(BaseModel):
    id: str
    direction: str
    sender: str
    body: str
    message_type: str = "text"
    media_url: str = ""
    created_at: datetime | None = None

    model_config = {"from_attributes": True}


class SocialThreadOut(BaseModel):
    conversation: SocialConversationOut
    messages: list[SocialMessageOut]


class SocialReplyIn(BaseModel):
    body: str = Field(min_length=1, max_length=4000)


class SocialConversationUpdate(BaseModel):
    bot_enabled: bool | None = None


class SocialPostOut(BaseModel):
    id: str
    channel: str
    caption: str = ""
    media_url: str = ""
    permalink: str = ""
    created_at: str = ""
    comment_count: int = 0


class SocialCommentOut(BaseModel):
    id: str
    post_id: str
    author_name: str = ""
    author_id: str = ""
    body: str = ""
    created_at: str = ""
    can_reply: bool = True
