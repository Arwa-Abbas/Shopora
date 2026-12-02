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
import os
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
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
        self._trace_context = {
            "run_id": f"gemini-{uuid.uuid4().hex}",
            "route": "unknown",
            "agent": "gemini",
        }
        self._langfuse = None
        self._langfuse_calls: list[dict[str, Any]] = []
        self._langfuse_started = datetime.now(UTC)
        self._langfuse_configured = bool(
            os.getenv("LANGFUSE_PUBLIC_KEY", "").strip()
            and os.getenv("LANGFUSE_SECRET_KEY", "").strip()
        )

    def set_trace_context(
        self,
        *,
        run_id: str | None = None,
        route: str | None = None,
        agent: str | None = None,
    ) -> None:
        """Set evaluation/request metadata for subsequent Gemini generations."""
        if run_id:
            self._trace_context["run_id"] = run_id
        if route:
            self._trace_context["route"] = route
        if agent:
            self._trace_context["agent"] = agent

    @staticmethod
    def _capture_content_enabled() -> bool:
        return (
            os.getenv("LANGFUSE_CAPTURE_CONTENT", "").strip().lower()
            in {"1", "true", "yes", "on"}
        )

    @contextmanager
    def trace_turn(
        self,
        *,
        run_id: str,
        session_id: str,
        user_id: str | None,
        message: str,
    ) -> Iterator[Any]:
        """Create a root observation and propagate turn identity to its children."""
        langfuse = self._get_langfuse()
        if langfuse is None:
            yield None
            return

        from langfuse import propagate_attributes

        capture_content = self._capture_content_enabled()
        with langfuse.start_as_current_observation(
            as_type="span",
            name="shopora-chat-turn",
            input={"message": message} if capture_content else None,
        ) as observation:
            attributes: dict[str, Any] = {
                "session_id": session_id,
                "metadata": {"run_id": run_id},
                "version": "0.1.0",
                "trace_name": "shopora-chat-turn",
            }
            if user_id:
                attributes["user_id"] = user_id
            with propagate_attributes(**attributes):
                yield observation

    def update_trace_turn_output(self, observation: Any, state: dict[str, Any]) -> None:
        if observation is None or not self._capture_content_enabled():
            return
        observation.update(
            output={
                "reply": state.get("reply"),
                "route": state.get("route"),
                "pending_approval": bool(state.get("pending_approval")),
            }
        )

    def _get_langfuse(self) -> Any | None:
        if not self._langfuse_configured:
            return None

        if self._langfuse is not None:
            return self._langfuse

        try:
            from langfuse import get_client

            self._langfuse = get_client()

        except Exception:
            import logging

            logging.getLogger(__name__).exception(
                "Failed to initialize Langfuse"
            )
            self._langfuse = None

        return self._langfuse

    @staticmethod
    def _trace_agent(payload: dict[str, Any]) -> str:
        system = payload.get("systemInstruction", {}).get("parts", [])
        system_text = " ".join(str(part.get("text", "")) for part in system).lower()
        generation = payload.get("generationConfig", {})
        if generation.get("responseMimeType") == "application/json":
            if "route" in str(generation.get("responseSchema", {})).lower():
                return "router"
        if "recommend" in system_text:
            return "recommendation"
        if "reply" in system_text or "assistant" in system_text:
            return "response"
        return "gemini"

    def _langfuse_summary(self) -> dict[str, Any]:
        """Return call/token totals and Langfuse-reported costs."""
        if not self._langfuse_configured:
            return {
                "configured": False,
                "calls": 0,
                "input_tokens": 0,
                "output_tokens": 0,
                "routes": {},
            }

        routes: dict[str, dict[str, Any]] = {}
        for call in self._langfuse_calls:
            route = str(call.get("route") or "unknown")
            item = routes.setdefault(
                route,
                {"calls": 0, "input_tokens": 0, "output_tokens": 0, "estimated_cost": None},
            )
            item["calls"] += 1
            item["input_tokens"] += int(call.get("input_tokens") or 0)
            item["output_tokens"] += int(call.get("output_tokens") or 0)

        client = self._get_langfuse()
        if client is not None:
            client.flush()
            cursor = None
            end_time = datetime.now(UTC)
            while True:
                observations = client.api.observations.get_many(
                    from_start_time=self._langfuse_started,
                    to_start_time=end_time,
                    fields="core,basic,usage",
                    limit=1000,
                    cursor=cursor,
                )
                for observation in getattr(observations, "data", []) or []:
                    metadata = getattr(observation, "metadata", {}) or {}
                    if isinstance(metadata, str):
                        try:
                            metadata = json.loads(metadata)
                        except json.JSONDecodeError:
                            metadata = {}
                    route = (
                        str(metadata.get("route") or "unknown")
                        if isinstance(metadata, dict)
                        else "unknown"
                    )
                    run_id = str(metadata.get("run_id") or "") if isinstance(metadata, dict) else ""
                    if run_id and not run_id.startswith("evaluation-"):
                        continue
                    cost = getattr(observation, "total_cost", None)
                    if cost is not None:
                        item = routes.setdefault(
                            route,
                            {
                                "calls": 0,
                                "input_tokens": 0,
                                "output_tokens": 0,
                                "estimated_cost": None,
                            },
                        )
                        item["estimated_cost"] = (
                            float(item["estimated_cost"] or 0) + float(cost)
                        )
                cursor = getattr(getattr(observations, "meta", None), "cursor", None)
                if not cursor:
                    break

            for item in routes.values():
                if item["estimated_cost"] is not None:
                    item["estimated_cost"] = round(item["estimated_cost"], 8)

        total_calls = sum(int(item["calls"]) for item in routes.values())
        input_tokens = sum(int(item["input_tokens"]) for item in routes.values())
        output_tokens = sum(int(item["output_tokens"]) for item in routes.values())
        total_cost = sum(
            float(item["estimated_cost"])
            for item in routes.values()
            if item["estimated_cost"] is not None
        )
        return {
            "configured": True,
            "calls": total_calls,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "estimated_cost": round(total_cost, 8) if routes and total_cost else None,
            "routes": routes,
        }

    def langfuse_summary(self) -> dict[str, Any]:
        """Public summary used by evaluation reporting."""
        return self._langfuse_summary()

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
        started = time.perf_counter()
        last_error: LLMError | None = None
        langfuse = self._get_langfuse()
        agent = self._trace_context["agent"]
        if agent == "gemini":
            agent = self._trace_agent(payload)
        metadata = {
            "run_id": self._trace_context["run_id"],
            "route": self._trace_context["route"],
            "agent": agent,
        }

        def send() -> tuple[dict[str, Any], str, int, int]:
            nonlocal last_error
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
                usage = self._usage(body)
                latency_ms = round((time.perf_counter() - started) * 1000, 2)
                input_tokens = int(usage.input_tokens or 0)
                output_tokens = int(usage.output_tokens or 0)
                self._langfuse_calls.append(
                    {
                        "model": model,
                        "run_id": metadata["run_id"],
                        "route": metadata["route"],
                        "agent": agent,
                        "latency_ms": latency_ms,
                        "input_tokens": input_tokens,
                        "output_tokens": output_tokens,
                    }
                )
                return body, model, input_tokens, output_tokens
            raise LLMError(
                "No configured Gemini model could serve this request "
                f"({', '.join(self._candidates)}). Last error: {last_error}"
            )

        if langfuse is None:
            body, _, _, _ = send()
            return body

        capture_content = self._capture_content_enabled()
        with langfuse.start_as_current_observation(
            as_type="generation",
            name=f"gemini-{agent}",
            model=self.model,
            model_parameters={
                "temperature": payload.get("generationConfig", {}).get("temperature", 0),
                "max_output_tokens": payload.get("generationConfig", {}).get(
                    "maxOutputTokens", 0
                ),
            },
            metadata=metadata,
            input=payload if capture_content else None,
            output=None,
        ) as generation:
            try:
                body, model, input_tokens, output_tokens = send()
            except LLMError as exc:
                generation.update(
                    level="ERROR",
                    status_message=str(exc),
                    metadata=metadata,
                )
                raise
            generation.update(
                model=model,
                output=body if capture_content else None,
                usage_details={
                    "input": input_tokens,
                    "output": output_tokens,
                    "total": input_tokens + output_tokens,
                },
                metadata=metadata,
            )
        return body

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
        self,
        *,
        system: str,
        user: str,
        temperature: float,
        max_output_tokens: int,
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
