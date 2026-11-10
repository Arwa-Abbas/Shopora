"""Google Gemini provider over the Generative Language REST API.

Implemented with ``httpx`` rather than a vendor SDK to keep the dependency
surface small and the request shape explicit. Structured output uses Gemini's
native JSON mode (``responseMimeType`` + ``responseSchema``) so the router gets
parseable output instead of prose wrapped in code fences.

Model fallback: a primary model is tried first, and if the API reports that
model is unavailable for this key/endpoint (a new release renamed it, or the
key lacks access), the provider automatically retries with the configured
fallback models before giving up. This keeps the turn on the LLM path instead
of silently dropping to the deterministic template because of one stale model
id. The first model that works is remembered for the rest of the process.
"""

from __future__ import annotations

import json
from typing import Any

from agentic.models.base import LLMError, LLMProvider, LLMResult, LLMUsage

API_ROOT = "https://generativelanguage.googleapis.com/v1beta"

#: Default primary model. Override with LLM_MODEL in .env; run
#: ``python -m agentic.models.check`` to list the IDs your key can actually use.
DEFAULT_MODEL = "gemini-2.5-flash"

#: Tried in order when the primary model is unavailable. A 2.5 model is the
#: safe anchor: widely available for ``generateContent`` on current keys.
DEFAULT_FALLBACK_MODELS: tuple[str, ...] = (
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
    "gemini-2.0-flash",
)


class ModelUnavailableError(LLMError):
    """The requested model id is *permanently* unusable for this key/endpoint.

    A wrong or retired model id. Distinct from a generic :class:`LLMError` so
    the provider knows a different model might succeed, whereas a network
    failure or a malformed request would not. Once seen, this model is skipped
    for the rest of the process.
    """


class ModelBusyError(LLMError):
    """The model exists but is temporarily refusing work (overloaded, rate limited).

    Also a reason to try a different model, but a *transient* one: the
    preferred model is retried on the next turn rather than abandoned, because
    a spike in demand on one model says nothing about the next request.
    """


class GeminiProvider(LLMProvider):
    """Calls Gemini's ``generateContent`` endpoint with model fallback."""

    name = "gemini"

    def __init__(
        self,
        *,
        api_key: str,
        model: str = DEFAULT_MODEL,
        fallback_models: tuple[str, ...] | list[str] = (),
        timeout_seconds: float = 30.0,
    ) -> None:
        if not api_key:
            raise LLMError("Gemini provider requires an API key")
        self._api_key = api_key
        self._timeout = timeout_seconds
        # Ordered, de-duplicated candidate chain: primary first, then fallbacks.
        chain: list[str] = []
        for candidate in [model or DEFAULT_MODEL, *fallback_models]:
            name = (candidate or "").strip()
            if name and name not in chain:
                chain.append(name)
        self._candidates: tuple[str, ...] = tuple(chain)
        #: Index of the candidate currently in use (advanced on fallback).
        self._active = 0

    @property
    def model(self) -> str:
        """The model currently in use (the active candidate)."""
        return self._candidates[self._active]

    @property
    def models(self) -> tuple[str, ...]:
        """The full candidate chain, primary first."""
        return self._candidates

    # -- internals -----------------------------------------------------------

    @staticmethod
    def _is_model_busy(status_code: int) -> bool:
        """Is the model temporarily refusing work rather than missing?

        503 UNAVAILABLE is Gemini's "experiencing high demand"; 429 is quota or
        rate limiting. Another model often has headroom when one does not, so
        both are worth falling back on instead of dropping the whole turn onto
        the deterministic path.
        """
        return status_code in (429, 503)

    @staticmethod
    def _is_model_unavailable(status_code: int, detail: str) -> bool:
        """Does this HTTP error mean *this model id* is permanently wrong?"""
        if status_code == 404:
            return True
        if status_code in (400, 403):
            low = detail.lower()
            return any(
                phrase in low
                for phrase in (
                    "not found",
                    "not supported",
                    "unsupported",
                    "does not exist",
                    "unknown name",
                    "is not available",
                )
            )
        return False

    def _request(self, model: str, payload: dict[str, Any]) -> dict[str, Any]:
        import httpx

        url = f"{API_ROOT}/models/{model}:generateContent"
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
            detail = response.text[:300]
            if self._is_model_unavailable(response.status_code, detail):
                raise ModelUnavailableError(
                    f"model {model!r} unavailable (HTTP {response.status_code}): {detail}"
                )
            if self._is_model_busy(response.status_code):
                raise ModelBusyError(
                    f"model {model!r} is busy (HTTP {response.status_code}): {detail}"
                )
            # Surface the API's own message for any other failure.
            raise LLMError(f"Gemini returned HTTP {response.status_code}: {detail}")
        try:
            return response.json()
        except ValueError as exc:
            raise LLMError("Gemini returned a non-JSON body") from exc

    def _post(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Call the active model, falling back through the chain when a model
        cannot serve this request.

        ``_active`` tracks the first model not known to be *permanently* dead.
        A permanent failure advances it, so a wrong model id is tried once per
        process and then skipped. A transient failure (overloaded, rate limited)
        does not advance it, so the preferred model is retried next turn instead
        of being abandoned after one spike in demand.
        """
        last_error: LLMError | None = None
        for index in range(self._active, len(self._candidates)):
            model = self._candidates[index]
            try:
                body = self._request(model, payload)
            except ModelUnavailableError as exc:
                last_error = exc
                # Never ask this model again in this process.
                self._active = min(index + 1, len(self._candidates) - 1)
                continue
            except ModelBusyError as exc:
                last_error = exc
                continue
            return body
        raise LLMError(
            "No configured Gemini model could serve this request "
            f"({', '.join(self._candidates)}). Last error: {last_error}"
        )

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
