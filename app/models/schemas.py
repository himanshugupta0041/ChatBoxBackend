from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class ContactData(BaseModel):
    name: str = ""
    phone: str = ""
    email: str = ""
    company: str = ""


class ChatMessage(BaseModel):
    id: str
    role: Literal["user", "assistant", "system"]
    content: str
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    attachment_type: Literal["image", "audio", "none"] = "none"
    attachment_url: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class SessionState(BaseModel):
    session_id: str
    title: str = "New Chat"
    messages: list[ChatMessage] = Field(default_factory=list)
    pending_card_image_url: str | None = None
    pending_contact: ContactData | None = None
    sheet_row_id: str | None = None
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)


class SessionSummary(BaseModel):
    session_id: str
    title: str
    created_at: datetime
    updated_at: datetime
    message_count: int = 0


class CreateSessionRequest(BaseModel):
    title: str = "New Chat"


class ChatRequest(BaseModel):
    message: str = ""
    session_id: str


class AgentResponse(BaseModel):
    session_id: str
    reply: str
    contact: ContactData | None = None
    is_duplicate: bool = False
    sheet_row_id: str | None = None
    audio_url: str | None = None
