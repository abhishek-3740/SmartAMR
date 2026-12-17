# routes/chat.py
import logging
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from core.security import get_current_user
from db.database import get_db
from models.chat_history import ChatSession, ChatMessage as ChatMessageModel
from models.user import User
from schemas.chat import (
    ChatRequest, ChatResponse, ChatMessage,
    ChatHistoryResponse, ChatSessionSummary,
)
from services.chatbot import get_opening_message, chat_reply, generate_session_title

router = APIRouter(prefix="/chat", tags=["Chat"])

logger = logging.getLogger(__name__)


def _load_history_from_db(session: ChatSession) -> list[dict]:
    """Convert DB messages (ordered by created_at, id) to plain dicts."""
    ordered = sorted(
        session.messages,
        key=lambda msg: (
            msg.created_at is None,
            msg.created_at or datetime.min,
            msg.id or 0,
        ),
    )
    return [
        {"role": msg.role, "content": msg.content}
        for msg in ordered
    ]


def _add_messages(
    db: Session,
    session_id: int,
    messages: list[dict],
):
    """Stage a list of {role, content} dicts for insertion (caller commits)."""
    for msg in messages:
        db.add(ChatMessageModel(
            session_id=session_id,
            role=msg["role"],
            content=msg["content"],
        ))


@router.post("/start", response_model=ChatResponse)
def start_chat(
    request: ChatRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Start a new chat session and save it to DB.
    Returns session_id — frontend must save this for follow-up messages.
    """
    if not request.prediction_context:
        raise HTTPException(
            status_code=400,
            detail=(
                "prediction_context is required to start a chat. "
                "Run /predict/batch first and pass its response here."
            ),
        )

    context_results = request.prediction_context.get("results")
    if not isinstance(context_results, dict) or not context_results:
        raise HTTPException(
            status_code=400,
            detail=(
                "prediction_context must contain a non-empty 'results' object "
                "from /predict/batch."
            ),
        )
    if not all(isinstance(value, dict) for value in context_results.values()):
        raise HTTPException(
            status_code=400,
            detail="Each prediction_context.results entry must be an object.",
        )

    # Generate opening message; do not silently fabricate an assistant reply.
    try:
        opening = get_opening_message(request.prediction_context)
    except Exception as exc:
        logger.exception("[CHAT] Opening message failed")
        raise HTTPException(
            status_code=503,
            detail=f"Chat service unavailable: {exc}",
        )

    title = generate_session_title(request.prediction_context)

    session = ChatSession(
        user_id=current_user.id,
        title=title,
        prediction_context=request.prediction_context,
    )
    try:
        db.add(session)
        db.flush()
        _add_messages(db, session.id, [{"role": "assistant", "content": opening}])
        db.commit()
        db.refresh(session)
    except OperationalError:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        logger.exception("[CHAT] Failed to create chat session")
        raise HTTPException(status_code=503, detail="Could not create chat session.")

    history = [ChatMessage(role="assistant", content=opening)]

    return ChatResponse(
        reply=opening,
        history=history,
        session_id=session.id,
    )


@router.post("/message", response_model=ChatResponse)
def send_message(
    request: ChatRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Send a follow-up message.
    Pass session_id from /chat/start — history is loaded from DB automatically.
    """
    message = request.message.strip()
    if not message:
        raise HTTPException(status_code=400, detail="Message cannot be empty.")

    if not request.session_id:
        raise HTTPException(
            status_code=400,
            detail="session_id is required. Start a session with /chat/start first."
        )

    session = db.query(ChatSession).filter(
        ChatSession.id      == request.session_id,
        ChatSession.user_id == current_user.id,
    ).first()

    if not session:
        raise HTTPException(status_code=404, detail="Chat session not found.")

    history_dicts = _load_history_from_db(session)
    prediction_context = session.prediction_context

    try:
        reply = chat_reply(
            message=message,
            history=history_dicts,
            prediction_context=prediction_context,
        )
    except Exception as exc:
        logger.exception("[CHAT] LLM reply failed for session %s", session.id)
        raise HTTPException(
            status_code=503,
            detail=f"Chat service unavailable: {exc}",
        )

    try:
        _add_messages(db, session.id, [
            {"role": "user",      "content": message},
            {"role": "assistant", "content": reply},
        ])
        db.commit()
    except OperationalError:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        logger.exception("[CHAT] Failed to persist chat messages")
        raise HTTPException(status_code=503, detail="Could not save chat messages.")

    updated_history = [
        ChatMessage(role=m["role"], content=m["content"])
        for m in history_dicts
    ] + [
        ChatMessage(role="user",      content=message),
        ChatMessage(role="assistant", content=reply),
    ]

    return ChatResponse(
        reply=reply,
        history=updated_history,
        session_id=session.id,
    )


@router.get("/sessions", response_model=ChatHistoryResponse)
def get_sessions(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Get all past chat sessions for the current user.
    """
    sessions = db.query(ChatSession).filter(
        ChatSession.user_id == current_user.id
    ).order_by(ChatSession.created_at.desc(), ChatSession.id.desc()).all()

    return ChatHistoryResponse(
        sessions=[
            ChatSessionSummary(
                id=s.id,
                title=s.title,
                created_at=s.created_at,
            )
            for s in sessions
        ]
    )


@router.get("/sessions/{session_id}", response_model=ChatResponse)
def get_session_history(
    session_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Load a past chat session by ID — returns full message history.
    """
    session = db.query(ChatSession).filter(
        ChatSession.id      == session_id,
        ChatSession.user_id == current_user.id,
    ).first()

    if not session:
        raise HTTPException(status_code=404, detail="Chat session not found.")

    history = [
        ChatMessage(role=msg["role"], content=msg["content"])
        for msg in _load_history_from_db(session)
    ]
    last_reply = history[-1].content if history else ""

    return ChatResponse(
        reply=last_reply,
        history=history,
        session_id=session.id,
    )


@router.delete("/sessions/{session_id}")
def delete_session(
    session_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Delete a chat session and all its messages.
    """
    session = db.query(ChatSession).filter(
        ChatSession.id      == session_id,
        ChatSession.user_id == current_user.id,
    ).first()

    if not session:
        raise HTTPException(status_code=404, detail="Chat session not found.")

    try:
        db.query(ChatMessageModel).filter(
            ChatMessageModel.session_id == session_id
        ).delete(synchronize_session=False)
        db.delete(session)
        db.commit()
    except OperationalError:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        logger.exception("[CHAT] Failed to delete session %s", session_id)
        raise HTTPException(status_code=503, detail="Could not delete chat session.")

    return {"message": f"Session {session_id} deleted successfully."}
