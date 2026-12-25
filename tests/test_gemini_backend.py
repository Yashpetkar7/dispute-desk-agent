"""Gemini Flash backend, with the HTTP layer mocked: no key and no network are needed.

These check what the request looks like, how free-tier rate limits are handled, that the key never leaks,
and that a Gemini reply still goes through the same guards as any other model reply.
"""

from __future__ import annotations

import io
import json
import urllib.error
from datetime import date
from pathlib import Path

import pytest

from dispute_desk.agent import models
from dispute_desk.agent.extract import LLMExtractor
from dispute_desk.agent.models import (GEMINI_BASE_URL, GEMINI_DEFAULT_MODEL, ModelError, ModelHTTPError,
                                       gemini_model, make_model)
from dispute_desk.config import REPO_ROOT, load_env_file

FAKE_KEY = "test-key-not-real-123"


class FakeServer:
    """Stands in for urllib.request.urlopen. Each item in `answers` is a reply dict or (status, body, headers)."""

    def __init__(self, answers):
        self.answers = list(answers)
        self.requests: list[dict] = []

    def __call__(self, req, timeout=None):
        self.requests.append({"url": req.full_url, "headers": dict(req.header_items()),
                              "payload": json.loads(req.data.decode("utf-8")), "timeout": timeout})
        a = self.answers.pop(0)
        if isinstance(a, tuple):
            status, body, headers = (*a, {})[:3]
            raise urllib.error.HTTPError(req.full_url, status, "error", headers, io.BytesIO(body.encode()))
        return _Resp(json.dumps(a).encode())


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _reply(text):
    return {"choices": [{"message": {"role": "assistant", "content": text}, "finish_reason": "stop"}]}


@pytest.fixture()
def key(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", FAKE_KEY)


def _model(server, monkeypatch, **kw):
    monkeypatch.setattr(models.urllib.request, "urlopen", server)
    m = gemini_model(**kw)
    m.sleeps = []
    m.sleep = m.sleeps.append
    return m


def test_gemini_spec_builds_flash_on_googles_openai_endpoint(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    m = make_model("gemini")
    assert m.name == f"gemini:{GEMINI_DEFAULT_MODEL}" and m.base_url == GEMINI_BASE_URL
    assert m.api_key_env == "GEMINI_API_KEY"
    assert "GEMINI_API_KEY" in m.ping() and "aistudio.google.com" in m.ping()   # clear message before a run
    assert make_model("gemini:gemini-3.6-flash").model == "gemini-3.6-flash"
    with pytest.raises(ValueError):
        make_model("gemini:")


def test_ping_is_quiet_once_the_key_is_set(key):
    assert make_model("gemini").ping() is None


def test_request_shape(key, monkeypatch):
    server = FakeServer([_reply('{"intent": "other"}')])
    m = _model(server, monkeypatch)
    out = m.chat([{"role": "user", "content": "hi"}], json_schema={"type": "object"}, temperature=0.0)
    assert out == '{"intent": "other"}'
    (r,) = server.requests
    assert r["url"] == f"{GEMINI_BASE_URL}/chat/completions"
    assert r["headers"]["Authorization"] == f"Bearer {FAKE_KEY}"
    p = r["payload"]
    assert p["model"] == GEMINI_DEFAULT_MODEL and p["response_format"] == {"type": "json_object"}
    assert "temperature" not in p            # Google: leave Gemini 3 at its default temperature
    assert p["reasoning_effort"] == "low"
    assert "schema" in p["messages"][-1]["content"]
    assert m.stats["ok"] == 1 and m.stats["failed"] == 0


def test_rate_limit_is_retried_with_the_wait_google_asks_for(key, monkeypatch):
    busy = (429, '{"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "details": [{"retryDelay": "7s"}]}}')
    server = FakeServer([busy, (503, "overloaded", {"Retry-After": "3"}), (500, "oops"), _reply("ok")])
    m = _model(server, monkeypatch)
    assert m.chat([{"role": "user", "content": "hi"}]) == "ok"
    assert m.sleeps == [7.0, 3.0, 8.0]       # body's retryDelay, then Retry-After, then backoff 2 * 2**2
    assert m.stats["retries"] == 3 and m.stats["ok"] == 1 and len(server.requests) == 4


def test_daily_limit_is_not_retried(key, monkeypatch):
    daily = (429, '{"error": {"message": "Quota exceeded for metric generate_content_free_tier_requests, '
                  'limit: GenerateRequestsPerDayPerProjectPerModel-FreeTier"}}')
    server = FakeServer([daily])
    m = _model(server, monkeypatch)
    with pytest.raises(ModelError, match="daily free limit"):
        m.chat([{"role": "user", "content": "hi"}])
    assert m.sleeps == [] and m.stats["failed"] == 1


def test_gives_up_after_max_retries(key, monkeypatch):
    server = FakeServer([(429, "slow down")] * 3)
    m = _model(server, monkeypatch)
    m.max_retries = 2
    with pytest.raises(ModelHTTPError) as e:
        m.chat([{"role": "user", "content": "hi"}])
    assert e.value.status == 429 and len(server.requests) == 3 and m.stats["failed"] == 1


def test_waits_are_capped(key, monkeypatch):
    server = FakeServer([(429, '{"retryDelay": "900s"}'), _reply("ok")])
    m = _model(server, monkeypatch)
    m.chat([{"role": "user", "content": "hi"}])
    assert m.sleeps == [60.0]


def test_an_unknown_optional_field_is_dropped_once(key, monkeypatch):
    server = FakeServer([(400, '{"error": {"message": "Invalid JSON payload: Unknown name \\"reasoning_effort\\""}}'),
                         _reply("ok"), _reply("again")])
    m = _model(server, monkeypatch)
    assert m.chat([{"role": "user", "content": "a"}]) == "ok"
    assert m.chat([{"role": "user", "content": "b"}]) == "again"
    assert "reasoning_effort" in server.requests[0]["payload"]
    assert all("reasoning_effort" not in r["payload"] for r in server.requests[1:])


def test_other_bad_requests_are_not_retried(key, monkeypatch):
    server = FakeServer([(400, "API key not valid. Please pass a valid API key.")])
    m = _model(server, monkeypatch)
    with pytest.raises(ModelHTTPError):
        m.chat([{"role": "user", "content": "hi"}])
    assert len(server.requests) == 1


def test_an_empty_reply_is_an_error(key, monkeypatch):
    server = FakeServer([{"choices": [{"message": {"content": None}, "finish_reason": "content_filter"}]}])
    m = _model(server, monkeypatch)
    with pytest.raises(ModelError, match="content_filter"):
        m.chat([{"role": "user", "content": "hi"}])


def test_pace_spaces_calls_out(key, monkeypatch):
    now = [100.0]
    server = FakeServer([_reply("1"), _reply("2")])
    m = _model(server, monkeypatch, pace=4.0)
    m.clock = lambda: now[0]
    m.chat([{"role": "user", "content": "a"}])
    now[0] += 1.5
    m.chat([{"role": "user", "content": "b"}])
    assert m.sleeps == [2.5]


def test_pace_comes_from_the_environment(monkeypatch):
    monkeypatch.setenv("DD_MODEL_PACE", "6")
    assert make_model("gemini").pace == 6.0
    assert make_model("gemini", pace=1.0).pace == 1.0
    monkeypatch.setenv("DD_MODEL_PACE", "soon")
    with pytest.raises(ValueError):
        make_model("gemini")


def test_the_key_never_appears_in_errors_or_the_model(key, monkeypatch):
    server = FakeServer([(401, "unauthorised")])
    m = _model(server, monkeypatch)
    with pytest.raises(ModelError) as e:
        m.chat([{"role": "user", "content": "hi"}])
    assert FAKE_KEY not in str(e.value) and FAKE_KEY not in repr(m) and FAKE_KEY not in json.dumps(m.stats)


def test_missing_key_fails_without_calling_the_network(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    server = FakeServer([])
    m = _model(server, monkeypatch)
    with pytest.raises(ModelError, match="GEMINI_API_KEY"):
        m.chat([{"role": "user", "content": "hi"}])
    assert server.requests == []


def test_a_gemini_reply_still_goes_through_the_number_guard(key, monkeypatch):
    reply = json.dumps({"intent": "unauthorised", "merchant_text": "Nimbus", "amount": "9999", "currency": "AED",
                        "claimed_amount": None, "txn_date": None, "card_last4": None, "mentions_refund": False,
                        "says_authorised_payment": False, "mentions_shared_code": False,
                        "contact_change_requested": None, "distress_cues": [], "question": None, "summary": "x"})
    server = FakeServer([_reply("```json\n" + reply + "\n```")])
    m = _model(server, monkeypatch)
    ex = LLMExtractor(m).extract("Unknown payment of AED 120 at Nimbus", date(2026, 11, 3))
    assert float(ex.amount) == 120 and any("9999" in w for w in ex.warnings)


def test_a_failed_gemini_call_falls_back_to_the_keyword_baseline(key, monkeypatch):
    server = FakeServer([(400, "bad"), (400, "bad")])
    m = _model(server, monkeypatch)
    ex = LLMExtractor(m).extract("Unknown payment of AED 120 at Nimbus", date(2026, 11, 3))
    assert ex.source == "keyword" and ex.intent == "unauthorised" and m.stats["failed"] == 2


def test_env_file_is_read_without_overriding(tmp_path, monkeypatch):
    f = tmp_path / ".env"
    f.write_text('# my keys\nGEMINI_API_KEY="from-file"\nexport DD_MODEL=gemini\nDD_MODEL_PACE=\'4\'\n\nnot a line\n')
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("DD_MODEL", "keyword")
    monkeypatch.delenv("DD_MODEL_PACE", raising=False)
    names = load_env_file(f)
    import os
    assert os.environ["GEMINI_API_KEY"] == "from-file" and os.environ["DD_MODEL_PACE"] == "4"
    assert os.environ["DD_MODEL"] == "keyword"               # a real environment variable wins
    assert names == ["GEMINI_API_KEY", "DD_MODEL_PACE"]      # names only, never values


def test_env_files_are_git_ignored():
    lines = (REPO_ROOT / ".gitignore").read_text().split()
    assert ".env" in lines and ".env.*" in lines
    assert not (REPO_ROOT / ".env").exists() or ".env" in lines
    assert Path(REPO_ROOT / ".env.example").exists()
    assert "AIza" not in (REPO_ROOT / ".env.example").read_text()   # no real-looking Google key in the example
