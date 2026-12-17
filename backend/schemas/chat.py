# schemas/chat.py
from pydantic import BaseModel, ConfigDict, Field
from typing import List, Literal, Optional
from datetime import datetime

MAX_CHAT_MESSAGE_LENGTH = 4000


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(..., max_length=10000)


class ChatRequest(BaseModel):
    message: str = Field(default="", max_length=MAX_CHAT_MESSAGE_LENGTH)
    prediction_context: Optional[dict] = None
    history: List[ChatMessage] = Field(default_factory=list)
    session_id: Optional[int] = None  # pass this to continue a session


class ChatResponse(BaseModel):
    reply: str
    history: List[ChatMessage]
    session_id: int  # always returned so frontend can save it


# ── Session list (for showing past chats) ─────────────────────────────────────
class ChatSessionSummary(BaseModel):
    id: int
    title: Optional[str]
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ChatHistoryResponse(BaseModel):
    sessions: List[ChatSessionSummary]
