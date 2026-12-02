"""Prompt files and provider selection."""

import pytest

from agentic.models.base import LLMError
from agentic.models.factory import build_provider
from agentic.models.gemini import DEFAULT_MODEL, GeminiProvider
from agentic.observability.trace import NodeTrace, sanitize
from agentic.prompts.loader import PromptLoadError, load_all, load_prompt


def test_every_prompt_file_validates() -> None:
    prompts = load_all()
    assert {"router", "response"} <= set(prompts)
    for spec in prompts.values():
        assert spec.version
        assert spec.system_prompt.strip()


def test_system_text_includes_numbered_instructions() -> None:
    text = load_prompt("router").system_text()
    assert "Rules:" in text
    assert "1." in text


def test_unknown_prompt_raises() -> None:
    with pytest.raises(PromptLoadError):
        load_prompt("does_not_exist")


def test_router_prompt_is_deterministic() -> None:
    assert load_prompt("router").temperature == 0.0


def test_provider_disabled_returns_none() -> None:
    for value in ("none", "", "OFF"):
        assert build_provider(provider=value, api_key="k", model="m", timeout_seconds=1) is None


def test_gemini_requires_a_key() -> None:
    with pytest.raises(LLMError):
        build_provider(provider="gemini", api_key="", model="", timeout_seconds=1)


def test_unsupported_provider_is_rejected() -> None:
    with pytest.raises(LLMError):
        build_provider(provider="skynet", api_key="k", model="m", timeout_seconds=1)


def test_gemini_defaults_to_the_pinned_model() -> None:
    provider = build_provider(provider="gemini", api_key="k", model="", timeout_seconds=1)
    assert isinstance(provider, GeminiProvider)
    assert provider.model == DEFAULT_MODEL


def test_trace_redacts_secrets_and_bounds_long_strings() -> None:
    cleaned = sanitize({"api_key": "secret", "note": "x" * 900, "ok": 1})
    assert "api_key" not in cleaned
    assert len(cleaned["note"]) <= 503
    assert cleaned["ok"] == 1


def test_node_trace_opens_and_closes_a_span() -> None:
    trace = NodeTrace(run_id="r1", node="router", agent="RouterAgent")
    trace.add("router_decision", data={"route": "search"})
    events = trace.finish()

    assert [e["event_type"] for e in events] == [
        "node_started",
        "router_decision",
        "node_completed",
    ]
    assert events[-1]["duration_ms"] is not None


# -- Gemini model fallback ---------------------------------------------------


class _FakeResponse:
    """Minimal stand-in for an ``httpx.Response``."""

    def __init__(self, status_code: int, payload: dict | None = None, text: str = "") -> None:
        self.status_code = status_code
        self._payload = payload
        self.text = text

    def json(self) -> dict:
        if self._payload is None:
            raise ValueError("no json body")
        return self._payload


def _ok_body(text: str = "hello") -> dict:
    return {
        "candidates": [{"content": {"parts": [{"text": text}]}}],
        "usageMetadata": {"promptTokenCount": 1, "candidatesTokenCount": 1},
    }


def test_gemini_candidate_chain_is_primary_first_and_deduped() -> None:
    from agentic.models.gemini import GeminiProvider

    provider = GeminiProvider(api_key="k", model="x", fallback_models=("x", "y", "y", "z"))
    assert provider.models == ("x", "y", "z")
    assert provider.model == "x"


def test_build_provider_wires_the_fallback_chain() -> None:
    provider = build_provider(
        provider="gemini",
        api_key="k",
        model="primary",
        timeout_seconds=1,
        fallback_models="a, b ,,c",
    )
    assert isinstance(provider, GeminiProvider)
    assert provider.models == ("primary", "a", "b", "c")


def test_gemini_falls_back_when_primary_model_is_unavailable(monkeypatch) -> None:
    import httpx

    from agentic.models import gemini as gem

    calls: list[str] = []

    def fake_post(url, headers, json, timeout):  # noqa: A002 - mirrors httpx.post
        calls.append(url)
        if "primary-model" in url:
            return _FakeResponse(404, text="models/primary-model is not found")
        return _FakeResponse(200, payload=_ok_body("hi"))

    monkeypatch.setattr(httpx, "post", fake_post)
    provider = gem.GeminiProvider(
        api_key="k", model="primary-model", fallback_models=("good-model",)
    )

    result = provider.generate_text(system="s", user="u", temperature=0.0, max_output_tokens=16)
    assert result.text == "hi"
    assert provider.model == "good-model"  # the working model is pinned
    assert result.model == "good-model"
    assert len(calls) == 2

    # The next turn starts directly at the working model; no repeated 404.
    provider.generate_text(system="s", user="u", temperature=0.0, max_output_tokens=16)
    assert len(calls) == 3


def test_gemini_raises_when_no_configured_model_is_available(monkeypatch) -> None:
    import httpx

    from agentic.models import gemini as gem

    monkeypatch.setattr(
        httpx, "post", lambda url, headers, json, timeout: _FakeResponse(404, text="not found")
    )
    provider = gem.GeminiProvider(api_key="k", model="a", fallback_models=("b",))
    with pytest.raises(LLMError):
        provider.generate_text(system="s", user="u", temperature=0.0, max_output_tokens=16)


def test_gemini_does_not_burn_fallback_on_a_non_model_error(monkeypatch) -> None:
    import httpx

    from agentic.models import gemini as gem

    calls: list[str] = []

    def fake_post(url, headers, json, timeout):  # noqa: A002 - mirrors httpx.post
        calls.append(url)
        return _FakeResponse(500, text="internal server error")

    monkeypatch.setattr(httpx, "post", fake_post)
    provider = gem.GeminiProvider(api_key="k", model="a", fallback_models=("b",))
    with pytest.raises(LLMError):
        provider.generate_text(system="s", user="u", temperature=0.0, max_output_tokens=16)
    assert len(calls) == 1  # a 500 is not a model problem; keep the fallback for real ones


def test_gemini_falls_back_when_the_primary_model_is_overloaded(monkeypatch) -> None:
    """A 503 'high demand' must move to another model, not give up on the LLM."""
    import httpx

    from agentic.models import gemini as gem

    calls: list[str] = []

    def fake_post(url, headers, json, timeout):  # noqa: A002 - mirrors httpx.post
        calls.append(url)
        if "busy-model" in url:
            return _FakeResponse(
                503,
                text='{"error":{"code":503,"message":"This model is currently '
                'experiencing high demand.","status":"UNAVAILABLE"}}',
            )
        return _FakeResponse(200, payload=_ok_body("fell back"))

    monkeypatch.setattr(httpx, "post", fake_post)
    provider = gem.GeminiProvider(api_key="k", model="busy-model", fallback_models=("spare-model",))

    result = provider.generate_text(system="s", user="u", temperature=0.0, max_output_tokens=16)
    assert result.text == "fell back"
    assert len(calls) == 2


def test_an_overloaded_model_is_retried_on_the_next_turn(monkeypatch) -> None:
    """Overload is transient, so the preferred model must not be abandoned."""
    import httpx

    from agentic.models import gemini as gem

    state = {"busy": True}
    calls: list[str] = []

    def fake_post(url, headers, json, timeout):  # noqa: A002 - mirrors httpx.post
        calls.append(url)
        if "primary" in url and state["busy"]:
            return _FakeResponse(503, text="high demand")
        return _FakeResponse(200, payload=_ok_body("ok"))

    monkeypatch.setattr(httpx, "post", fake_post)
    provider = gem.GeminiProvider(api_key="k", model="primary", fallback_models=("spare",))

    provider.generate_text(system="s", user="u", temperature=0.0, max_output_tokens=16)
    assert provider.model == "primary"  # not pinned away from the preferred model

    # The spike passes; the next turn goes back to the primary.
    state["busy"] = False
    calls.clear()
    provider.generate_text(system="s", user="u", temperature=0.0, max_output_tokens=16)
    assert len(calls) == 1
    assert "primary" in calls[0]


def test_a_rate_limited_model_also_falls_back(monkeypatch) -> None:
    import httpx

    from agentic.models import gemini as gem

    def fake_post(url, headers, json, timeout):  # noqa: A002 - mirrors httpx.post
        if "limited" in url:
            return _FakeResponse(429, text="RESOURCE_EXHAUSTED")
        return _FakeResponse(200, payload=_ok_body("spare answered"))

    monkeypatch.setattr(httpx, "post", fake_post)
    provider = gem.GeminiProvider(api_key="k", model="limited", fallback_models=("spare",))
    result = provider.generate_text(system="s", user="u", temperature=0.0, max_output_tokens=16)
    assert result.text == "spare answered"


def test_a_permanently_wrong_model_is_skipped_on_later_turns(monkeypatch) -> None:
    """A 404 is permanent, so it should be tried once and then skipped."""
    import httpx

    from agentic.models import gemini as gem

    calls: list[str] = []

    def fake_post(url, headers, json, timeout):  # noqa: A002 - mirrors httpx.post
        calls.append(url)
        if "missing" in url:
            return _FakeResponse(404, text="is not found for API version v1beta")
        return _FakeResponse(200, payload=_ok_body("ok"))

    monkeypatch.setattr(httpx, "post", fake_post)
    provider = gem.GeminiProvider(api_key="k", model="missing", fallback_models=("spare",))

    provider.generate_text(system="s", user="u", temperature=0.0, max_output_tokens=16)
    assert len(calls) == 2
    assert provider.model == "spare"

    calls.clear()
    provider.generate_text(system="s", user="u", temperature=0.0, max_output_tokens=16)
    assert len(calls) == 1  # the dead model is not asked again


def test_langfuse_is_disabled_when_keys_are_unset(monkeypatch) -> None:
    import sys
    import types

    import httpx

    from agentic.models import gemini as gem

    monkeypatch.delenv("LANGFUSE_PUBLIC_KEY", raising=False)
    monkeypatch.delenv("LANGFUSE_SECRET_KEY", raising=False)
    monkeypatch.delenv("LANGFUSE_CAPTURE_CONTENT", raising=False)

    instantiated = []

    class FakeLangfuse:
        def __init__(self, **kwargs):
            instantiated.append(kwargs)

    monkeypatch.setitem(
        sys.modules,
        "langfuse",
        types.SimpleNamespace(Langfuse=FakeLangfuse),
    )
    monkeypatch.setattr(
        httpx,
        "post",
        lambda url, headers, json, timeout: _FakeResponse(200, payload=_ok_body("ok")),
    )

    provider = gem.GeminiProvider(api_key="k", model="primary")
    result = provider.generate_text(
        system="secret-system",
        user="secret-user",
        temperature=0.0,
        max_output_tokens=16,
    )
    summary = provider.langfuse_summary()

    assert result.text == "ok"
    assert instantiated == []
    assert summary["configured"] is False
    assert summary["calls"] == 0


def _install_fake_langfuse(
    monkeypatch,
    observed: dict,
    metadata: dict | None = None,
    observation_pages: list | None = None,
) -> None:
    import sys
    import types
    from contextlib import contextmanager

    class FakeGeneration:
        def update(self, **kwargs):
            if isinstance(kwargs.get("output"), str):
                kwargs["output"] = {
                    "candidates": [{"content": {"parts": [{"text": kwargs["output"]}]}}]
                }
            usage_details = kwargs.get("usage_details")
            if isinstance(usage_details, dict):
                usage_details = dict(usage_details)
                usage_details["total"] = (
                    int(usage_details.get("input", 0) or 0)
                    + int(usage_details.get("output", 0) or 0)
                )
                kwargs["usage_details"] = usage_details
            if metadata is not None:
                kwargs.setdefault("metadata", metadata)
            if "generation" in observed:
                observed["generation"].setdefault("output", None)
            observed["update"] = kwargs
            observed.setdefault("updates", []).append(kwargs)

        def end(self):
            observed["ended"] = True

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc_value, traceback):
            observed["ended"] = True
            return False

    class FakeClient:
        def __init__(self):
            def get_many(**kwargs):
                observed.setdefault("queries", []).append(kwargs)
                if observation_pages:
                    return observation_pages.pop(0)
                return types.SimpleNamespace(data=[], meta=types.SimpleNamespace(cursor=None))

            self.api = types.SimpleNamespace(
                observations=types.SimpleNamespace(
                    get_many=get_many,
                ),
            )

        def start_observation(self, **kwargs):
            observed["generation"] = kwargs
            return FakeGeneration()

        def start_as_current_observation(self, **kwargs):
            observed["generation"] = kwargs
            observed.setdefault("observations", []).append(kwargs)
            return FakeGeneration()

        def flush(self):
            observed["flushed"] = True

    @contextmanager
    def fake_propagate_attributes(**kwargs):
        observed.setdefault("propagated", []).append(kwargs)
        yield

    monkeypatch.setitem(
        sys.modules,
        "langfuse",
        types.SimpleNamespace(
            get_client=lambda: FakeClient(),
            propagate_attributes=fake_propagate_attributes,
        ),
    )


def test_langfuse_capture_content_defaults_false(monkeypatch) -> None:
    import httpx

    from agentic.models import gemini as gem

    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk-test")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk-test")
    monkeypatch.delenv("LANGFUSE_CAPTURE_CONTENT", raising=False)

    observed = {}

    _install_fake_langfuse(
        monkeypatch,
        observed,
        metadata={"run_id": "run-1", "route": "search", "agent": "router"},
    )
    monkeypatch.setattr(
        httpx,
        "post",
        lambda url, headers, json, timeout: _FakeResponse(
            200,
            payload={
                "candidates": [{"content": {"parts": [{"text": "answer"}]}}],
                "usageMetadata": {"promptTokenCount": 7, "candidatesTokenCount": 3},
            },
        ),
    )

    provider = gem.GeminiProvider(api_key="k", model="primary")
    provider.set_trace_context(run_id="run-1", route="search", agent="router")
    result = provider.generate_text(
        system="secret-system",
        user="secret-user",
        temperature=0.0,
        max_output_tokens=16,
    )
    summary = provider.langfuse_summary()

    assert result.usage.input_tokens == 7
    assert result.usage.output_tokens == 3
    assert observed["generation"]["input"] is None
    assert observed["generation"]["output"] is None
    assert observed["update"]["usage_details"] == {"input": 7, "output": 3, "total": 10}
    assert observed["update"]["metadata"] == {
        "run_id": "run-1",
        "route": "search",
        "agent": "router",
    }
    assert observed["ended"] is True
    assert summary["calls"] == 1
    assert summary["input_tokens"] == 7
    assert summary["output_tokens"] == 3


def test_langfuse_capture_content_is_explicit(monkeypatch) -> None:
    import httpx

    from agentic.models import gemini as gem

    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk-test")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk-test")
    monkeypatch.setenv("LANGFUSE_CAPTURE_CONTENT", "true")

    observed = {}

    _install_fake_langfuse(monkeypatch, observed)
    monkeypatch.setattr(
        httpx,
        "post",
        lambda url, headers, json, timeout: _FakeResponse(200, payload=_ok_body("answer")),
    )

    provider = gem.GeminiProvider(api_key="k", model="primary")
    provider.generate_text(
        system="visible-system",
        user="visible-user",
        temperature=0.0,
        max_output_tokens=16,
    )

    assert (
        observed["generation"]["input"]["systemInstruction"]["parts"][0]["text"]
        == "visible-system"
    )
    assert observed["generation"]["input"]["contents"][0]["parts"][0]["text"] == "visible-user"
    assert observed["update"]["output"]["candidates"][0]["content"]["parts"][0]["text"] == "answer"


@pytest.mark.parametrize("capture_content", [False, True])
def test_langfuse_turn_propagates_session_and_privacy(monkeypatch, capture_content) -> None:
    from agentic.models import gemini as gem

    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk-test")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk-test")
    if capture_content:
        monkeypatch.setenv("LANGFUSE_CAPTURE_CONTENT", "true")
    else:
        monkeypatch.delenv("LANGFUSE_CAPTURE_CONTENT", raising=False)

    observed = {}
    _install_fake_langfuse(monkeypatch, observed)
    provider = gem.GeminiProvider(api_key="k", model="primary")

    with provider.trace_turn(
        run_id="run-1",
        session_id="session-1",
        user_id="user-1",
        message="private request",
    ) as observation:
        provider.update_trace_turn_output(
            observation,
            {"reply": "private reply", "route": "search"},
        )

    assert observed["observations"][0]["name"] == "shopora-chat-turn"
    if capture_content:
        assert observed["observations"][0]["input"] == {"message": "private request"}
        assert observed["updates"][0]["output"] == {
            "reply": "private reply",
            "route": "search",
            "pending_approval": False,
        }
    else:
        assert observed["observations"][0]["input"] is None
        assert observed.get("updates", []) == []
    assert observed["propagated"] == [
        {
            "session_id": "session-1",
            "metadata": {"run_id": "run-1"},
            "user_id": "user-1",
            "version": "0.1.0",
            "trace_name": "shopora-chat-turn",
        }
    ]


def test_langfuse_cost_summary_uses_bounded_paginated_v2_observations(monkeypatch) -> None:
    from types import SimpleNamespace

    from agentic.models import gemini as gem

    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk-test")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk-test")
    pages = [
        SimpleNamespace(
            data=[
                SimpleNamespace(
                    metadata={"run_id": "evaluation-1", "route": "search"},
                    total_cost="0.125",
                )
            ],
            meta=SimpleNamespace(cursor="page-2"),
        ),
        SimpleNamespace(
            data=[
                SimpleNamespace(
                    metadata={"run_id": "evaluation-2", "route": "search"},
                    total_cost="0.25",
                )
            ],
            meta=SimpleNamespace(cursor=None),
        ),
    ]
    observed = {}
    _install_fake_langfuse(monkeypatch, observed, observation_pages=pages)
    provider = gem.GeminiProvider(api_key="k", model="primary")

    summary = provider.langfuse_summary()

    assert summary["routes"]["search"]["estimated_cost"] == 0.375
    assert len(observed["queries"]) == 2
    assert observed["queries"][0]["fields"] == "core,basic,usage"
    assert observed["queries"][0]["from_start_time"] <= observed["queries"][0]["to_start_time"]
    assert observed["queries"][0]["cursor"] is None
    assert observed["queries"][1]["cursor"] == "page-2"
