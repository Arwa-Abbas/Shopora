"""Agent dependencies and the tool registry.

The graph is built around an :class:`AgentDeps` bundle rather than importing a
database session or provider directly. That keeps the workflow pure with
respect to I/O: production binds real tools to a request-scoped session, and
tests inject fakes, so routing and orchestration are testable without a
database, a network, or an API key.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol

from sqlalchemy.orm import Session

from agentic.models.base import LLMProvider
from agentic.tools.catalog_tools import search_catalog as _search_catalog

#: (query, constraints, limit) -> (candidates, total_matches)
SearchCatalog = Callable[[str, dict[str, Any], int], "tuple[list[dict[str, Any]], int]"]


class SupportsSearch(Protocol):
    def __call__(
        self, query: str, constraints: dict[str, Any], limit: int
    ) -> tuple[list[dict[str, Any]], int]: ...


@dataclass(frozen=True)
class AgentDeps:
    """Everything the graph needs from the outside world."""

    search_catalog: SearchCatalog
    provider: LLMProvider | None = None
    max_results: int = 8

    @property
    def llm_enabled(self) -> bool:
        return self.provider is not None


def build_deps(
    db: Session, *, provider: LLMProvider | None = None, max_results: int = 8
) -> AgentDeps:
    """Bind the real catalog tools to a request-scoped database session."""

    def _search(
        query: str, constraints: dict[str, Any], limit: int
    ) -> tuple[list[dict[str, Any]], int]:
        return _search_catalog(db, query=query, constraints=constraints, limit=limit)

    return AgentDeps(search_catalog=_search, provider=provider, max_results=max_results)


#: Names an agent may reference in its prompt's ``allowed_tools``.
TOOL_NAMES: tuple[str, ...] = ("search_catalog", "fetch_product")
