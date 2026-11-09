"""Provider selection from configuration.

Returns ``None`` when no provider is configured. Agents treat that as "run the
deterministic path", which is why the whole workflow stays runnable and
testable without an API key or network access.
"""

from __future__ import annotations

from functools import lru_cache

from agentic.models.base import LLMError, LLMProvider
from agentic.models.gemini import DEFAULT_MODEL, GeminiProvider

SUPPORTED_PROVIDERS = ("gemini",)


def build_provider(
    *, provider: str, api_key: str, model: str, timeout_seconds: float
) -> LLMProvider | None:
    """Construct a provider, or ``None`` when disabled/misconfigured."""
    normalized = (provider or "none").strip().lower()
    if normalized in ("", "none", "off", "disabled"):
        return None
    if normalized != "gemini":
        raise LLMError(
            f"Unsupported LLM_PROVIDER {provider!r}; supported: {', '.join(SUPPORTED_PROVIDERS)}"
        )
    if not api_key:
        # Configured but unusable: fail loudly at startup rather than silently
        # degrading every turn.
        raise LLMError("LLM_PROVIDER=gemini requires LLM_API_KEY to be set in .env")
    return GeminiProvider(
        api_key=api_key,
        model=(model or DEFAULT_MODEL).strip(),
        timeout_seconds=timeout_seconds,
    )


@lru_cache(maxsize=1)
def get_provider() -> LLMProvider | None:
    """Application-wide provider built from settings."""
    from backend.app.core.config import get_settings

    settings = get_settings()
    return build_provider(
        provider=settings.llm_provider,
        api_key=settings.llm_api_key,
        model=settings.llm_model,
        timeout_seconds=settings.llm_timeout_seconds,
    )
