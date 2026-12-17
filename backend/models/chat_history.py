# models/chat_history.py
from sqlalchemy import Column, Integer, String, Text, ForeignKey, DateTime, JSON
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from db.database import Base


class ChatSession(Base):
    __tablename__ = "chat_sessions"

    id                 = Column(Integer, primary_key=True, index=True)
    user_id            = Column(Integer, ForeignKey("users.id"), nullable=False)
    prediction_id      = Column(Integer, ForeignKey("predictions.id"), nullable=True)
    title              = Column(String(200), nullable=True)   # auto-generated
    prediction_context = Column(JSON, nullable=True)          # stored batch result
    created_at         = Column(DateTime(timezone=True), server_default=func.now())

    messages = relationship(
        "ChatMessage",
        back_populates="session",
        order_by=lambda: (ChatMessage.created_at, ChatMessage.id),
    )
    user     = relationship("User")


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id         = Column(Integer, primary_key=True, index=True)
    session_id = Column(Integer, ForeignKey("chat_sessions.id"), nullable=False)
    role       = Column(String(50),  nullable=False)   # "user" or "assistant"
    content    = Column(Text,        nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    session = relationship("ChatSession", back_populates="messages")
