"""Chat session and message persistence.

Transactional persistence only. Agent orchestration lives in the `agentic`
package; this module just records what happened so a conversation survives a
refresh and traces can be inspected afterwards.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from backend.app.db.models import ChatMessage, ChatSession

#: Trim to keep one turn's stored trace bounded.
MAX_STORED_TRACE_EVENTS = 100
MAX_CONTEXT_MESSAGES = 12
TITLE_LENGTH = 80


def new_id() -> str:
    return str(uuid.uuid4())


def get_session(db: Session, session_id: str) -> ChatSession | None:
    return db.scalars(
        select(ChatSession).where(ChatSession.id == session_id)
    ).one_or_none()


def ensure_session(
    db: Session, session_id: str | None, *, first_message: str, user_id: str | None = None
) -> ChatSession:
    """Return the existing session, or create one titled from the first message."""
    if session_id:
        existing = get_session(db, session_id)
        if existing is not None:
            return existing
    session = ChatSession(
        id=session_id or new_id(),
        user_id=user_id,
        title=first_message.strip()[:TITLE_LENGTH] or "New conversation",
    )
    db.add(session)
    db.flush()
    return session


def add_message(
    db: Session,
    *,
    session_id: str,
    role: str,
    content: str,
    run_id: str | None = None,
    route: str | None = None,
    candidates: list[dict[str, Any]] | None = None,
    trace: list[dict[str, Any]] | None = None,
    recommendations: dict[str, Any] | None = None,
) -> ChatMessage:
    message = ChatMessage(
        id=new_id(),
        session_id=session_id,
        role=role,
        content=content,
        run_id=run_id,
        route=route,
        candidates=candidates or [],
        trace=(trace or [])[:MAX_STORED_TRACE_EVENTS],
        recommendations=recommendations or {},
    )
    db.add(message)
    db.flush()
    return message


def list_messages(db: Session, session_id: str) -> list[ChatMessage]:
    return list(
        db.scalars(
            select(ChatMessage)
            .where(ChatMessage.session_id == session_id)
            .order_by(ChatMessage.created_at, ChatMessage.id)
        ).all()
    )


def conversation_context(
    db: Session, session_id: str, *, limit: int = MAX_CONTEXT_MESSAGES
) -> list[dict[str, Any]]:
    """Return a bounded, oldest-first context window for the next agent turn."""
    recent = list(
        db.scalars(
            select(ChatMessage)
            .where(ChatMessage.session_id == session_id)
            .order_by(ChatMessage.created_at.desc(), ChatMessage.id.desc())
            .limit(limit)
        ).all()
    )
    return [
        {"role": message.role, "content": message.content, "route": message.route}
        for message in reversed(recent)
    ]


def load_session_with_messages(db: Session, session_id: str) -> ChatSession | None:
    return db.scalars(
        select(ChatSession)
        .where(ChatSession.id == session_id)
        .options(selectinload(ChatSession.messages))
    ).one_or_none()
