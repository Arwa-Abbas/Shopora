"""Chat endpoints backed by the LangGraph shopping workflow."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from agentic.models.base import LLMError
from agentic.models.factory import get_provider
from agentic.tools.registry import build_deps
from agentic.workflows.shopping import run_turn
from backend.app.core.config import Settings, get_settings
from backend.app.db.session import get_db
from backend.app.schemas.chat import (
    ChatHistoryResponse,
    ChatRequest,
    ChatResponse,
    RecommendationResponse,
)
from backend.app.services import chat as chat_service

router = APIRouter(prefix="/chat", tags=["chat"])


@router.post("", response_model=ChatResponse)
def post_chat(
    payload: ChatRequest,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> ChatResponse:
    """Run one conversational turn through the agent graph."""
    message = payload.message.strip()
    if not message:
        raise HTTPException(status_code=422, detail="Message cannot be blank")

    try:
        provider = get_provider()
    except LLMError as exc:
        # Misconfiguration is an operator error, not a user error.
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    session = chat_service.ensure_session(db, payload.session_id, first_message=message)
    history = chat_service.conversation_context(db, session.id)
    chat_service.add_message(db, session_id=session.id, role="user", content=message)

    deps = build_deps(db, provider=provider, max_results=settings.agent_max_results)
    state = run_turn(
        deps,
        message=message,
        session_id=session.id,
        user_id=session.user_id,
        history=history,
    )

    reply = state.get("reply", "")
    trace = state.get("trace", []) or []
    route = state.get("route", "clarify")
    recommendations = state.get("recommendations", {}) or {}
    ranked = state.get("ranked_candidates", []) or []

    # On the recommend route the ranking is authoritative, so it is what the
    # client receives and stores. Returning retrieval order here would show the
    # user a different order than the explanation justifies, and when the
    # ranking rejected everything it would show over-budget items as results
    # while the reply says nothing matched. An empty ranking is a real answer;
    # `recommendation.excluded` carries the reasons.
    if route == "recommend" and recommendations:
        candidates = ranked
    else:
        candidates = state.get("candidates", []) or []

    # The ranking, budget flags and review evidence are persisted so a refresh
    # replays the same recommendation instead of re-running the agents.
    persisted = {
        key: value
        for key, value in {
            "recommendation": {
                field: recommendations.get(field)
                for field in (
                    "explanation",
                    "sort_method",
                    "weights",
                    "data_freshness",
                    "excluded",
                    "notes",
                )
                if recommendations.get(field) is not None
            }
            if recommendations
            else {},
            "budget": state.get("budget_assessment", {}) or {},
            "reviews": state.get("review_analyses", {}) or {},
        }.items()
        if value
    }

    chat_service.add_message(
        db,
        session_id=session.id,
        role="assistant",
        content=reply,
        run_id=state.get("run_id"),
        route=route,
        candidates=candidates,
        trace=trace,
        recommendations=persisted,
    )
    db.commit()

    return ChatResponse(
        session_id=session.id,
        run_id=state.get("run_id", ""),
        route=route,
        reply=reply,
        candidates=candidates,
        candidate_total=state.get("candidate_total", 0),
        recommendation=(
            RecommendationResponse(**persisted["recommendation"])
            if persisted.get("recommendation")
            else None
        ),
        budget=persisted.get("budget", {}),
        reviews=persisted.get("reviews", {}),
        trace=trace,
        degraded=state.get("degraded", []),
    )


@router.get("/{session_id}", response_model=ChatHistoryResponse)
def get_chat_history(
    session_id: str, db: Annotated[Session, Depends(get_db)]
) -> ChatHistoryResponse:
    """Return the stored turns of one conversation."""
    session = chat_service.get_session(db, session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Chat session not found")
    return ChatHistoryResponse(
        session_id=session_id,
        messages=chat_service.list_messages(db, session_id),
    )
