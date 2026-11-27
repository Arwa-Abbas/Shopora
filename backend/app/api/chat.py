"""Chat endpoints backed by the LangGraph shopping workflow."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from agentic.agents.cart_agent import cart_reply
from agentic.models.base import LLMError
from agentic.models.factory import get_provider
from agentic.tools.registry import build_deps
from agentic.tools.web_tools import make_ddgs_search
from agentic.workflows.checkpoint import get_checkpointer
from agentic.workflows.shopping import ApprovalUnavailableError, resume_turn, run_turn
from backend.app.api.auth import get_current_user, get_optional_user
from backend.app.core.config import Settings, get_settings
from backend.app.db.models import User
from backend.app.db.session import get_db
from backend.app.schemas.chat import (
    ApprovalRequest,
    ChatHistoryResponse,
    ChatRequest,
    ChatResponse,
    PendingApprovalResponse,
    RecommendationResponse,
)
from backend.app.services import cart as cart_service
from backend.app.services import chat as chat_service
from backend.app.services import preferences as preference_service
from backend.app.services.cart_policy import CartActionError


def _web_cards(state: dict) -> list[dict]:
    """The ranked web results as cards: the same order the Recommendation agent produced."""
    budget = (state.get("budget_assessment") or {}).get("candidates", {})
    cards = []
    for item in state.get("ranked_candidates") or []:
        money = budget.get(item.get("parent_asin"), {})
        cards.append(
            {
                "title": item.get("title"),
                "url": item.get("url"),
                "store": item.get("store") or "",
                "image_url": item.get("image_url"),
                "price": item.get("historical_price"),
                "rating": item.get("average_rating"),
                "rating_number": item.get("rating_number"),
                "snippet": item.get("snippet") or "",
                "labels": item.get("labels") or [],
                "remaining_budget": money.get("remaining_budget"),
            }
        )
    return cards


def _web_search(settings: Settings):
    """The live web search tool, or ``None`` when the operator turned it off."""
    if not settings.web_search_enabled:
        return None
    return make_ddgs_search(
        region=settings.web_search_region, timeout=settings.web_search_timeout_seconds
    )


router = APIRouter(prefix="/chat", tags=["chat"])


@router.post("", response_model=ChatResponse)
def post_chat(
    payload: ChatRequest,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    user: Annotated[User | None, Depends(get_optional_user)],
) -> ChatResponse:
    """Run one conversational turn through the agent graph.

    Anonymous requests work as before. A signed-in request also loads the user's saved
    preferences and enables the approval-gated cart.
    """
    message = payload.message.strip()
    if not message:
        raise HTTPException(status_code=422, detail="Message cannot be blank")

    try:
        provider = get_provider()
    except LLMError as exc:
        # Misconfiguration is an operator error, not a user error.
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    session = chat_service.ensure_session(
        db, payload.session_id, first_message=message, user_id=user.id if user else None
    )
    if session.user_id is None and user is not None:
        session.user_id = user.id  # a conversation started before sign-in becomes theirs
    elif session.user_id != (user.id if user else None):
        # Same answer as a missing session, so ids cannot be probed.
        raise HTTPException(status_code=404, detail="Chat session not found")
    history = chat_service.conversation_context(db, session.id)
    chat_service.add_message(db, session_id=session.id, role="user", content=message)

    if user is None:
        deps = build_deps(
            db,
            provider=provider,
            max_results=settings.agent_max_results,
            search_web=_web_search(settings),
        )
        extra: dict = {}
    else:
        deps = build_deps(
            db,
            provider=provider,
            max_results=settings.agent_max_results,
            with_cart=True,
            cart_ttl_seconds=settings.cart_action_ttl_seconds,
            search_web=_web_search(settings),
        )
        extra = {
            "checkpointer": get_checkpointer(),
            "preferences": preference_service.get_preferences(db, user.id),
            "previous_candidates": chat_service.last_candidates(db, session.id),
        }
    state = run_turn(
        deps,
        message=message,
        session_id=session.id,
        user_id=session.user_id,
        history=history,
        **extra,
    )

    # A paused run has no reply yet: the change is proposed, not applied, and the person
    # decides through the approval endpoint.
    pending = state.get("pending_approval")
    reply = cart_reply(state.get("cart_outcome")) if pending else state.get("reply", "")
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
    elif route == "web":
        candidates = []  # web results travel as `web_results`, never as catalog candidates
    else:
        candidates = state.get("candidates", []) or []
    web_results = _web_cards(state) if route == "web" else []
    comparison = state.get("comparison", {}) or {}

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
            "pending_approval": pending or {},
            "web_results": web_results,
            "comparison": comparison if comparison.get("status") == "ok" else {},
            "choices": state.get("choices") or [],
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
        pending_approval=PendingApprovalResponse(**pending) if pending else None,
        web_results=web_results,
        comparison=persisted.get("comparison") or None,
        choices=persisted.get("choices", []),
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


@router.post("/{session_id}/approval", response_model=ChatResponse)
def decide_cart_approval(
    session_id: str,
    payload: ApprovalRequest,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> ChatResponse:
    """Approve or decline the cart change this conversation is waiting on.

    This is the human-in-the-loop step. The graph that paused when the change was proposed is
    resumed with the person's decision, and only an explicit ``approve`` applies it.
    """
    session = chat_service.get_session(db, session_id)
    if session is None or session.user_id != user.id:
        raise HTTPException(status_code=404, detail="Chat session not found")
    waiting = chat_service.latest_pending_approval(db, session_id)
    if waiting is None or not waiting.run_id:
        raise HTTPException(status_code=409, detail="No cart change is waiting for approval.")
    pending = waiting.recommendations["pending_approval"]

    deps = build_deps(
        db,
        provider=None,
        max_results=settings.agent_max_results,
        with_cart=True,
        cart_ttl_seconds=settings.cart_action_ttl_seconds,
    )
    try:
        state = resume_turn(
            deps,
            session_id=session_id,
            run_id=waiting.run_id,
            decision=payload.decision,
            checkpointer=get_checkpointer(),
        )
    except ApprovalUnavailableError as exc:
        # The paused run is gone (server restart or already decided). Make sure the dangling
        # change cannot be applied later, then tell the client to ask again.
        try:
            cart_service.cancel_action(db, user.id, pending["action_id"])
        except CartActionError:
            pass
        waiting.recommendations = {"approval": {**pending, "resolution": "lost"}}
        db.commit()
        raise HTTPException(
            status_code=409,
            detail="That approval is no longer available. Ask for the change again.",
        ) from exc

    outcome = state.get("cart_outcome", {}) or {}
    resolution = {
        "applied": "approved",
        "rejected": "declined",
    }.get(outcome.get("kind", ""), "failed")
    waiting.recommendations = {"approval": {**pending, "resolution": resolution}}

    reply = state.get("reply", "")
    trace = state.get("trace", []) or []
    chat_service.add_message(
        db,
        session_id=session_id,
        role="assistant",
        content=reply,
        run_id=state.get("run_id"),
        route="cart",
        trace=trace,
    )
    db.commit()  # also records an expiry the cart service flushed before refusing
    return ChatResponse(
        session_id=session_id,
        run_id=state.get("run_id", ""),
        route="cart",
        reply=reply,
        trace=trace,
        degraded=state.get("degraded", []),
        approval_resolution=resolution,
    )
