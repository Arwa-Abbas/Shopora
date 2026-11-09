"""Google Gemini provider over the Generative Language REST API.

Implemented with ``httpx`` rather than a vendor SDK to keep the dependency
surface small and the request shape explicit. Structured output uses Gemini's
native JSON mode (``responseMimeType`` + ``responseSchema``) so the router gets
parseable output instead of prose wrapped in code fences.
"""

from __future__ import annotations

import json
from typing import Any

from agentic.models.base import LLMError, LLMProvider, LLMResult, LLMUsage

API_ROOT = "https://generativelanguage.googleapis.com/v1beta"

#: Default model. Override with LLM_MODEL in .env; run
#: ``python -m agentic.models.check`` to list the IDs your key can actually use.
DEFAULT_MODEL = "gemini-3.1-flash-lite"


class GeminiProvider(LLMProvider):
    """Calls Gemini's ``generateContent`` endpoint."""

    name = "gemini"

    def __init__(
        self,
        *,
        api_key: str,
        model: str = DEFAULT_MODEL,
        timeout_seconds: float = 30.0,
    ) -> None:
        if not api_key:
            raise LLMError("Gemini provider requires an API key")
        self._api_key = api_key
        self.model = model
        self._timeout = timeout_seconds

    # -- internals -----------------------------------------------------------

    def _post(self, payload: dict[str, Any]) -> dict[str, Any]:
        import httpx

        url = f"{API_ROOT}/models/{self.model}:generateContent"
        try:
            response = httpx.post(
                url,
                headers={
                    "x-goog-api-key": self._api_key,
                    "Content-Type": "application/json",
                },
                json=payload,
                timeout=self._timeout,
            )
        except Exception as exc:  # network, DNS, timeout
            raise LLMError(f"Gemini request failed: {exc}") from exc

        if response.status_code != 200:
            # Surface the API's own message; it names a bad model id precisely.
            raise LLMError(
                f"Gemini returned HTTP {response.status_code}: {response.text[:300]}"
            )
        try:
            return response.json()
        except ValueError as exc:
            raise LLMError("Gemini returned a non-JSON body") from exc

    @staticmethod
    def _first_text(body: dict[str, Any]) -> str:
        candidates = body.get("candidates") or []
        if not candidates:
            feedback = body.get("promptFeedback", {})
            raise LLMError(f"Gemini returned no candidates (feedback={feedback})")
        parts = candidates[0].get("content", {}).get("parts") or []
        text = "".join(part.get("text", "") for part in parts).strip()
        if not text:
            finish = candidates[0].get("finishReason")
            raise LLMError(f"Gemini returned an empty response (finishReason={finish})")
        return text

    @staticmethod
    def _usage(body: dict[str, Any]) -> LLMUsage:
        meta = body.get("usageMetadata") or {}
        return LLMUsage(
            input_tokens=meta.get("promptTokenCount"),
            output_tokens=meta.get("candidatesTokenCount"),
        )

    def _payload(
        self, *, system: str, user: str, temperature: float, max_output_tokens: int
    ) -> dict[str, Any]:
        return {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": {
                "temperature": temperature,
                "maxOutputTokens": max_output_tokens,
            },
        }

    # -- LLMProvider ---------------------------------------------------------

    def generate_text(
        self, *, system: str, user: str, temperature: float, max_output_tokens: int
    ) -> LLMResult:
        payload = self._payload(
            system=system,
            user=user,
            temperature=temperature,
            max_output_tokens=max_output_tokens,
        )
        body = self._post(payload)
        return LLMResult(
            text=self._first_text(body),
            usage=self._usage(body),
            provider=self.name,
            model=self.model,
        )

    def generate_json(
        self,
        *,
        system: str,
        user: str,
        schema: dict[str, Any],
        temperature: float,
        max_output_tokens: int,
    ) -> dict[str, Any]:
        payload = self._payload(
            system=system,
            user=user,
            temperature=temperature,
            max_output_tokens=max_output_tokens,
        )
        payload["generationConfig"]["responseMimeType"] = "application/json"
        payload["generationConfig"]["responseSchema"] = schema
        text = self._first_text(self._post(payload))
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError as exc:
            raise LLMError(f"Gemini returned invalid JSON: {text[:200]}") from exc
        if not isinstance(parsed, dict):
            raise LLMError("Gemini returned JSON that is not an object")
        return parsed
