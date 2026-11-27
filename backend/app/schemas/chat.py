from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

Role = Literal["user", "assistant"]


class ChatRequest(BaseModel):
    """One user turn. Omit session_id to start a new conversation."""

    message: str = Field(min_length=1, max_length=2000)
    session_id: str | None = Field(default=None, max_length=36)


class TraceEventResponse(BaseModel):
    run_id: str
    node: str
    agent: str
    event_type: str
    status: str
    timestamp: str
    duration_ms: float | None = None
    message: str | None = None
    data: dict[str, Any] = Field(default_factory=dict)


class CandidateResponse(BaseModel):
    """A grounded catalog candidate. Prices are historical dataset values."""

    parent_asin: str
    title: str
    store: str | None = None
    main_category: str | None = None
    historical_price: float | None = None
    average_rating: float | None = None
    rating_number: int | None = None
    image_url: str | None = None
    source: str | None = None
    score: float = 0.0
    price_unknown: bool = False
    match_reasons: list[str] = Field(default_factory=list)
    # Present on the recommend route, where the candidate has been ranked.
    score_components: dict[str, float] = Field(default_factory=dict)
    labels: list[str] = Field(default_factory=list)
    reasons: list[str] = Field(default_factory=list)
    evidence_refs: list[str] = Field(default_factory=list)


class ExcludedCandidateResponse(BaseModel):
    """A candidate a hard constraint removed before ranking, and why."""

    parent_asin: str
    title: str | None = None
    reason: str
    detail: str | None = None


class RecommendationResponse(BaseModel):
    """The ranking behind a recommend turn, with its scoring made explicit."""

    explanation: str = ""
    sort_method: str = ""
    weights: dict[str, float] = Field(default_factory=dict)
    data_freshness: str = ""
    excluded: list[ExcludedCandidateResponse] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class PendingApprovalResponse(BaseModel):
    """A cart change the assistant has proposed and is waiting on a person to decide.

    It carries no credential. The approval token stays on the server, and deciding is done
    by an authenticated call to ``POST /api/chat/{session_id}/approval``.
    """

    action_id: str
    preview: dict[str, Any]
    expires_at: str


class WebResultResponse(BaseModel):
    title: str
    url: str
    store: str
    image_url: str | None = None
    price: float | None = None
    rating: float | None = None
    rating_number: int | None = None
    snippet: str = ""
    labels: list[str] = Field(default_factory=list)
    remaining_budget: float | None = None


class ChoiceResponse(BaseModel):
    label: str
    message: str


class ApprovalRequest(BaseModel):
    decision: Literal["approve", "reject"]


class ChatResponse(BaseModel):
    session_id: str
    run_id: str
    route: str
    reply: str
    #: On the recommend route these are the ranked picks, in ranked order.
    candidates: list[CandidateResponse] = Field(default_factory=list)
    candidate_total: int = 0
    recommendation: RecommendationResponse | None = None
    budget: dict[str, Any] = Field(default_factory=dict)
    reviews: dict[str, Any] = Field(default_factory=dict)
    trace: list[TraceEventResponse] = Field(default_factory=list)
    degraded: list[str] = Field(default_factory=list)
    pending_approval: PendingApprovalResponse | None = None
    #: Live web results (each with a link to the store) when the shopper chose the web.
    web_results: list[WebResultResponse] = Field(default_factory=list)
    comparison: dict[str, Any] | None = None
    #: Quick-reply buttons offered with the reply, e.g. catalog or live web.
    choices: list[ChoiceResponse] = Field(default_factory=list)
    #: Set only by the approval endpoint: approved, declined or failed.
    approval_resolution: str | None = None


class ChatMessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    role: Role
    content: str
    run_id: str | None
    route: str | None
    candidates: list
    trace: list[TraceEventResponse] = Field(default_factory=list)
    recommendations: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class ChatHistoryResponse(BaseModel):
    session_id: str
    messages: list[ChatMessageResponse]
