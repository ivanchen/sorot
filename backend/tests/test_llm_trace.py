"""Unit tests for app.llm_trace."""

from dataclasses import replace
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app import llm_trace
from app.models import LlmTrace


class _FakeCompletions:
    def __init__(self, response=None, error=None):
        self._response = response
        self._error = error

    def create(self, **kwargs):
        if self._error is not None:
            raise self._error
        return self._response


class _FakeClient:
    def __init__(self, response=None, error=None):
        self.chat = SimpleNamespace(completions=_FakeCompletions(response, error))


def _fake_response(text='{"ok": true}', prompt_tokens=100, completion_tokens=50, finish_reason="stop"):
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=text), finish_reason=finish_reason)],
        usage=SimpleNamespace(prompt_tokens=prompt_tokens, completion_tokens=completion_tokens),
    )


def test_traced_call_writes_row_with_tokens_and_latency(session_factory, monkeypatch):
    monkeypatch.setattr(llm_trace, "SessionLocal", session_factory)
    monkeypatch.setattr(
        llm_trace,
        "settings",
        replace(llm_trace.settings, tracing_enabled=True, trace_store_content=False, price_table={}),
    )

    client = _FakeClient(response=_fake_response())
    with llm_trace.trace_context(llm_trace.TraceContext(purpose="extraction", prompt_id="extraction")):
        resp = llm_trace.traced_chat_completion(
            client,
            model="deepseek-chat",
            messages=[{"role": "system", "content": "sys"}, {"role": "user", "content": "hi"}],
        )
    assert resp.choices[0].message.content == '{"ok": true}'
    with session_factory() as db:
        rows = list(db.scalars(select(LlmTrace)))
        assert len(rows) == 1
        assert rows[0].purpose == "extraction"
        assert rows[0].input_tokens == 100
        assert rows[0].output_tokens == 50
        assert rows[0].cost_usd is None
        assert rows[0].request_text is None


def test_traced_call_records_error_and_reraises(session_factory, monkeypatch):
    monkeypatch.setattr(llm_trace, "SessionLocal", session_factory)
    monkeypatch.setattr(llm_trace, "settings", replace(llm_trace.settings, tracing_enabled=True))

    client = _FakeClient(error=RuntimeError("boom"))
    with pytest.raises(RuntimeError, match="boom"):
        llm_trace.traced_chat_completion(
            client,
            model="deepseek-chat",
            messages=[{"role": "user", "content": "hi"}],
            purpose="judge",
        )
    with session_factory() as db:
        rows = list(db.scalars(select(LlmTrace)))
        assert len(rows) == 1
        assert rows[0].status == "error"
        assert rows[0].error_type == "RuntimeError"


def test_tracing_failure_does_not_break_call(monkeypatch):
    def _bad_session():
        raise RuntimeError("db down")

    monkeypatch.setattr(llm_trace, "SessionLocal", _bad_session)
    monkeypatch.setattr(llm_trace, "settings", replace(llm_trace.settings, tracing_enabled=True))
    client = _FakeClient(response=_fake_response())
    resp = llm_trace.traced_chat_completion(
        client, model="deepseek-chat", messages=[{"role": "user", "content": "hi"}]
    )
    assert resp.choices[0].message.content == '{"ok": true}'


def test_prompt_fingerprint_default_vs_custom():
    from app.ai_prompts import system_prompt_for

    default_text = system_prompt_for(None, "extraction")
    h1, v1 = llm_trace.prompt_fingerprint(default_text, "extraction")
    h2, v2 = llm_trace.prompt_fingerprint(default_text + "\nextra", "extraction")
    assert v1 == "default"
    assert v2.startswith("custom:")
    assert h1 != h2
