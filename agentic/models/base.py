"""Provider-agnostic LLM interface.

Agents depend on this protocol, never on a vendor SDK, so a provider can be
swapped in configuration alone. Providers do exactly two things: return free
text, or return JSON validated against a caller-supplied schema. All reasoning
about *what* to ask lives in the agents.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable


class LLMError(RuntimeError):
    """Raised when a provider cannot return a usable response.

    Agents catch this and fall back to deterministic behaviour rather than
    failing the user's turn.
    """


@dataclass(frozen=True)
class LLMUsage:
    """Token accounting for one call, when the provider reports it."""

    input_tokens: int | None = None
    output_tokens: int | None = None


@dataclass(frozen=True)
class LLMResult:
    text: str
    usage: LLMUsage = LLMUsage()
    provider: str = ""
    model: str = ""


@runtime_checkable
class LLMProvider(Protocol):
    """Minimal surface every provider implements."""

    name: str
    model: str

    def generate_text(
        self, *, system: str, user: str, temperature: float, max_output_tokens: int
    ) -> LLMResult:
        """Return free-form text."""
        ...

    def generate_json(
        self,
        *,
        system: str,
        user: str,
        schema: dict[str, Any],
        temperature: float,
        max_output_tokens: int,
    ) -> dict[str, Any]:
        """Return a JSON object conforming to ``schema``.

        Raises:
            LLMError: if the call fails or the payload is not valid JSON.
        """
        ...
