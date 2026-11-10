"""Verify LLM configuration from the command line.

    python -m agentic.models.check

Lists the models your key can actually use and sends one tiny prompt to the
configured model. Use it to confirm LLM_MODEL before running the chat API —
model IDs change between Gemini releases, and the API is the only authority.
"""

from __future__ import annotations

import sys

from agentic.models.base import LLMError
from agentic.models.gemini import API_ROOT, GeminiProvider


def list_models(api_key: str, timeout: float = 30.0) -> list[str]:
    import httpx

    response = httpx.get(
        f"{API_ROOT}/models",
        headers={"x-goog-api-key": api_key},
        params={"pageSize": 200},
        timeout=timeout,
    )
    response.raise_for_status()
    names = []
    for model in response.json().get("models", []):
        name = str(model.get("name", "")).removeprefix("models/")
        methods = model.get("supportedGenerationMethods") or []
        if name and (not methods or "generateContent" in methods):
            names.append(name)
    return sorted(names)


def main() -> int:
    from backend.app.core.config import get_settings

    settings = get_settings()
    provider_name = (settings.llm_provider or "none").lower()

    print(f"LLM_PROVIDER = {provider_name}")
    print(f"LLM_MODEL    = {settings.llm_model or '(unset)'}")
    print(f"LLM_API_KEY  = {'set' if settings.llm_api_key else 'MISSING'}")

    if provider_name in ("", "none", "off", "disabled"):
        print("\nProvider disabled. The workflow will use its deterministic fallback.")
        return 0
    if not settings.llm_api_key:
        print("\nERROR: LLM_API_KEY is empty.")
        return 1

    print("\nModels available to this key (generateContent):")
    try:
        names = list_models(settings.llm_api_key, settings.llm_timeout_seconds)
    except Exception as exc:  # noqa: BLE001 - diagnostic command
        print(f"  could not list models: {exc}")
        names = []
    for name in names:
        marker = "  <-- configured" if name == settings.llm_model else ""
        print(f"  {name}{marker}")

    if names and settings.llm_model and settings.llm_model not in names:
        print(
            f"\nWARNING: LLM_MODEL={settings.llm_model!r} is not in the list above. "
            "Set LLM_MODEL in .env to one of these IDs."
        )

    print("\nSending a one-word test prompt...")
    try:
        fallbacks = tuple(
            m.strip() for m in settings.llm_fallback_models.split(",") if m.strip()
        )
        provider = GeminiProvider(
            api_key=settings.llm_api_key,
            model=settings.llm_model,
            fallback_models=fallbacks,
            timeout_seconds=settings.llm_timeout_seconds,
        )
        print(f"Model chain: {' -> '.join(provider.models)}")
        result = provider.generate_text(
            system="Reply with exactly one word.",
            user="Say OK.",
            temperature=0.0,
            max_output_tokens=16,
        )
    except LLMError as exc:
        print(f"FAILED: {exc}")
        return 1
    print(f"OK: {result.text.strip()[:80]}  (model={result.model})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
