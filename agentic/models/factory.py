"""Provider selection from configuration.

Returns ``None`` when no provider is configured. Agents treat that as "run the
deterministic path", which is why the whole workflow stays runnable and
testable without an API key or network access.
"""

from __future__ import annotations

from collections.abc import Sequence
from functools import lru_cache

from agentic.models.base import LLMError, LLMProvider
from agentic.models.gemini import DEFAULT_FALLBACK_MODELS, DEFAULT_MODEL, GeminiProvider

SUPPORTED_PROVIDERS = ("gemini",)


def _parse_models(raw: str | Sequence[str] | None) -> tuple[str, ...]:
    """Accept a comma-separated string or a sequence; drop blanks."""
    if raw is None:
        return ()
    items = raw.split(",") if isinstance(raw, str) else raw
    return tuple(item.strip() for item in items if item and item.strip())


def build_provider(
    *,
    provider: str,
    api_key: str,
    model: str,
    timeout_seconds: float,
    fallback_models: str | Sequence[str] | None = None,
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
    fallbacks = _parse_models(fallback_models) or DEFAULT_FALLBACK_MODELS
    return GeminiProvider(
        api_key=api_key,
        model=(model or DEFAULT_MODEL).strip(),
        fallback_models=fallbacks,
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
        fallback_models=settings.llm_fallback_models,
    )
