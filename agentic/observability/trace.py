"""Structured agent trace events.

Every node emits a `node_started` event, zero or more tool/LLM events, and a
terminating `node_completed` event carrying its duration. Events are plain JSON
dictionaries so they can be persisted, streamed over SSE, and rendered by the
dashboard trace panel without further conversion.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from time import perf_counter
from typing import Any, Literal

EventType = Literal[
    "run_started",
    "router_decision",
    "budget_assessed",
    "recommendation_ranked",
    "node_started",
    "node_completed",
    "tool_called",
    "tool_succeeded",
    "tool_failed",
    "llm_called",
    "llm_succeeded",
    "llm_failed",
    "approval_requested",
    "approval_resolved",
    "run_completed",
]

Status = Literal["ok", "error", "degraded", "pending"]

#: Keys that must never reach a trace event, which is persisted and shown in the UI.
_REDACTED_KEYS = frozenset({"api_key", "llm_api_key", "authorization", "password", "token"})


def _now() -> str:
    return datetime.now(UTC).isoformat()


def sanitize(data: dict[str, Any] | None) -> dict[str, Any]:
    """Drop secret-looking keys and bound the size of trace payloads."""
    if not data:
        return {}
    clean: dict[str, Any] = {}
    for key, value in data.items():
        if key.lower() in _REDACTED_KEYS:
            continue
        if isinstance(value, str) and len(value) > 500:
            value = value[:500] + "..."
        clean[key] = value
    return clean


def make_event(
    *,
    run_id: str,
    node: str,
    agent: str,
    event_type: EventType,
    status: Status = "ok",
    message: str | None = None,
    duration_ms: float | None = None,
    data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build one trace event."""
    return {
        "run_id": run_id,
        "node": node,
        "agent": agent,
        "event_type": event_type,
        "status": status,
        "timestamp": _now(),
        "duration_ms": round(duration_ms, 2) if duration_ms is not None else None,
        "message": message,
        "data": sanitize(data),
    }


@dataclass
class NodeTrace:
    """Collects the trace events emitted by a single graph node.

    Usage::

        trace = NodeTrace(run_id, node="catalog", agent="CatalogAgent")
        trace.add("tool_called", data={"tool": "search_catalog"})
        return {"candidates": rows, "trace": trace.finish()}
    """

    run_id: str
    node: str
    agent: str
    events: list[dict[str, Any]] = field(default_factory=list)
    _started: float = field(default_factory=perf_counter, init=False, repr=False)

    def __post_init__(self) -> None:
        self.events.append(
            make_event(
                run_id=self.run_id,
                node=self.node,
                agent=self.agent,
                event_type="node_started",
            )
        )

    def add(
        self,
        event_type: EventType,
        *,
        status: Status = "ok",
        message: str | None = None,
        data: dict[str, Any] | None = None,
    ) -> None:
        self.events.append(
            make_event(
                run_id=self.run_id,
                node=self.node,
                agent=self.agent,
                event_type=event_type,
                status=status,
                message=message,
                data=data,
            )
        )

    def elapsed_ms(self) -> float:
        return (perf_counter() - self._started) * 1000

    def finish(
        self,
        *,
        status: Status = "ok",
        message: str | None = None,
        data: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        """Close the node span and return every event it produced."""
        self.events.append(
            make_event(
                run_id=self.run_id,
                node=self.node,
                agent=self.agent,
                event_type="node_completed",
                status=status,
                message=message,
                duration_ms=self.elapsed_ms(),
                data=data,
            )
        )
        return self.events
