"""One small interface for every language model the agent can use.

The agent only ever asks a model two kinds of question: "read this message and fill
in this JSON form" and "write this short text". Anything that can answer a chat
request fits behind `ChatModel`, so plugging in a hosted model later is a one-flag change:

    --model keyword                                 # no model at all (the default)
    --model gemini                                  # Google Gemini Flash (free tier), key in GEMINI_API_KEY
    --model gemini:<model-id>                       # another Gemini model, e.g. gemini:gemini-3.6-flash
    --model openai:<model>@https://host/v1          # any OpenAI-compatible hosted API, key in DD_API_KEY

No local model is run: Yash doesn't run Ollama or other local models on his computer (Dec 19), so there is
no local backend and nothing defaults to one. Gemini Flash is the hosted model he picked (Dec 25).

Gemini is reached through Google's OpenAI-compatible endpoint, so it uses the same `OpenAICompatibleModel`
as any other hosted API. Free-tier limits are handled here: a 429 ("too many requests") or a 5xx is retried
with growing waits (or the wait the server asks for), and `pace` spaces calls out. A daily limit is not
retried, because waiting minutes won't help.

Tests never call a live model: they use `ScriptedModel`, and the HTTP layer is mocked for the hosted backend.
Only the standard library is used, so there is nothing extra to install.
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import time
import urllib.request
from dataclasses import dataclass, field
from typing import Callable, Protocol

DEFAULT_SPEC = "keyword"

# Google's OpenAI-compatible endpoint for the Gemini API (ai.google.dev/gemini-api/docs/openai, checked Dec 25 2026).
GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai"
GEMINI_DEFAULT_MODEL = "gemini-3.8-flash"   # newest Flash model, free of charge on the free tier (Dec 25 2026)
GEMINI_KEY_ENV = "GEMINI_API_KEY"
PACE_ENV = "DD_MODEL_PACE"                  # seconds to leave between model calls (optional)

RETRY_STATUSES = {429, 500, 502, 503, 504}


class ModelError(RuntimeError):
    """The model could not be reached or gave an answer we could not use."""


class ModelHTTPError(ModelError):
    """The model's server answered with an HTTP error."""

    def __init__(self, message: str, status: int, body: str = "", retry_after: float | None = None):
        super().__init__(message)
        self.status = status
        self.body = body
        self.retry_after = retry_after


def _retry_after(value: str | None) -> float | None:
    """Seconds from a Retry-After header (only the plain-seconds form; a date is ignored)."""
    try:
        secs = float(value) if value is not None else None
    except ValueError:
        return None
    return secs if secs is not None and 0 <= secs <= 3600 else None


def _retry_delay_in_body(body: str) -> float | None:
    """Google puts the wait in the error body as "retryDelay": "17s" (or "17.5s")."""
    m = re.search(r'"retryDelay"\s*:\s*"(\d+(?:\.\d+)?)s"', body)
    return float(m.group(1)) if m and float(m.group(1)) <= 3600 else None


def _is_daily_limit(body: str) -> bool:
    """A per-day quota is spent: waiting a minute will not help, so this is not retried."""
    return bool(re.search(r"per ?day|PerDay|requests_per_day|daily", body, re.I))


class ChatModel(Protocol):
    name: str

    def chat(self, messages: list[dict], json_schema: dict | None = None, temperature: float = 0.0) -> str:
        """Return the model's reply text. With `json_schema`, the reply must be one JSON object."""
        ...


def parse_json_reply(text: str) -> dict:
    """Pull one JSON object out of a reply (tolerates ```json fences and chatter around it)."""
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.S)
    if fence:
        text = fence.group(1)
    try:
        obj = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end <= start:
            raise ModelError("reply has no JSON object") from None
        try:
            obj = json.loads(text[start:end + 1])
        except json.JSONDecodeError as e:
            raise ModelError(f"reply is not valid JSON: {e}") from None
    if not isinstance(obj, dict):
        raise ModelError("reply JSON is not an object")
    return obj


def _post(url: str, payload: dict, headers: dict | None = None, timeout: float = 120) -> dict:
    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), method="POST",
                                 headers={"Content-Type": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")[:2000]
        wait = _retry_after(e.headers.get("Retry-After") if e.headers else None)
        raise ModelHTTPError(f"{url} answered {e.code}: {body[:300]}", e.code, body, wait) from None
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise ModelError(f"could not reach {url}: {e}") from None


@dataclass
class OpenAICompatibleModel:
    """Any hosted model behind an OpenAI-style /chat/completions endpoint (Gemini included).

    The API key is read from the environment variable named in `api_key_env` (default DD_API_KEY) at call
    time and is never written anywhere: not to a file, a log, a report or an error message.

    Optional request fields (`extra`, and JSON mode) are dropped once if the server says it doesn't know them,
    so a provider that lacks one still works. `stats` counts calls, so an eval can show how many model calls
    failed and fell back to the keyword baseline.
    """

    model: str
    base_url: str
    api_key_env: str = "DD_API_KEY"
    timeout: float = 120
    provider: str = "openai"
    send_temperature: bool = True       # Gemini 3 models: Google advises leaving temperature at its default
    extra: dict = field(default_factory=dict)   # e.g. {"reasoning_effort": "low"}
    max_retries: int = 6                # retries after a 429 or 5xx
    backoff: float = 2.0                # first wait in seconds; doubles each retry
    max_wait: float = 60.0
    pace: float = 0.0                   # least seconds between two calls (free-tier per-minute limits)
    sleep: Callable[[float], None] = time.sleep
    clock: Callable[[], float] = time.monotonic
    stats: dict = field(default_factory=lambda: {"calls": 0, "ok": 0, "failed": 0, "retries": 0, "waited_s": 0.0})
    _dropped: set = field(default_factory=set, repr=False)
    _last_call: float | None = field(default=None, repr=False)

    @property
    def name(self) -> str:
        return f"{self.provider}:{self.model}"

    def ping(self) -> str | None:
        """A problem to show before a run starts, or None. No network call."""
        if not os.environ.get(self.api_key_env, "").strip():
            where = " (free key: https://aistudio.google.com/apikey)" if self.provider == "gemini" else ""
            return (f"set {self.api_key_env} to your API key for {self.provider}{where}, "
                    "or put it in a .env file in the dispute-desk folder")
        return None

    def _payload(self, messages: list[dict], json_schema: dict | None, temperature: float) -> dict:
        payload: dict = {"model": self.model, "messages": messages}
        if self.send_temperature:
            payload["temperature"] = temperature
        payload.update({k: v for k, v in self.extra.items() if k not in self._dropped})
        if json_schema is not None:
            if "response_format" not in self._dropped:
                payload["response_format"] = {"type": "json_object"}
            payload["messages"] = [*messages[:-1], {**messages[-1], "content": messages[-1]["content"] +
                                   "\n\nReply with one JSON object that follows this schema:\n" + json.dumps(json_schema)}]
        return payload

    def _wait_for_pace(self) -> None:
        if self.pace > 0 and self._last_call is not None:
            gap = self.pace - (self.clock() - self._last_call)
            if gap > 0:
                self.sleep(gap)
                self.stats["waited_s"] += gap

    def chat(self, messages: list[dict], json_schema: dict | None = None, temperature: float = 0.0) -> str:
        key = os.environ.get(self.api_key_env, "").strip()
        if not key:
            raise ModelError(f"set {self.api_key_env} to the API key for {self.base_url}")
        self.stats["calls"] += 1
        url = f"{self.base_url.rstrip('/')}/chat/completions"
        retries = 0
        while True:
            self._wait_for_pace()
            self._last_call = self.clock()
            try:
                out = _post(url, self._payload(messages, json_schema, temperature),
                            headers={"Authorization": f"Bearer {key}"}, timeout=self.timeout)
            except ModelHTTPError as e:
                optional = self._unsupported_field(e)
                if optional:
                    self._dropped.add(optional)      # once per field, then the request is sent without it
                    continue
                if e.status in RETRY_STATUSES and not (e.status == 429 and _is_daily_limit(e.body)) \
                        and retries < self.max_retries:
                    wait = e.retry_after or _retry_delay_in_body(e.body) or self.backoff * (2 ** retries)
                    wait = min(wait, self.max_wait)
                    retries += 1
                    self.stats["retries"] += 1
                    self.stats["waited_s"] += wait
                    self.sleep(wait)
                    continue
                self.stats["failed"] += 1
                if e.status == 429 and _is_daily_limit(e.body):
                    raise ModelHTTPError(f"{self.name}: daily free limit reached; try again tomorrow or run fewer "
                                         "messages with --limit", e.status, e.body) from None
                raise
            except ModelError:
                self.stats["failed"] += 1
                raise
            try:
                content = out["choices"][0]["message"]["content"]
            except (KeyError, IndexError, TypeError):
                self.stats["failed"] += 1
                raise ModelError(f"unexpected reply: {str(out)[:200]}") from None
            if not isinstance(content, str) or not content.strip():
                self.stats["failed"] += 1
                reason = (out["choices"][0].get("finish_reason") if isinstance(out["choices"][0], dict) else None)
                raise ModelError(f"empty reply from {self.name} (finish_reason={reason})")
            self.stats["ok"] += 1
            return content

    def _unsupported_field(self, e: ModelHTTPError) -> str | None:
        """An optional field the server rejected with a 400, not yet dropped."""
        if e.status != 400:
            return None
        for f in [*self.extra, "response_format"]:
            if f not in self._dropped and f in e.body:
                return f
        return None


def gemini_model(model: str = GEMINI_DEFAULT_MODEL, pace: float = 0.0) -> OpenAICompatibleModel:
    """Gemini through Google's OpenAI-compatible endpoint, key from GEMINI_API_KEY.

    Temperature is left at Google's default (1.0), which Google strongly advises for Gemini 3 models; deadlines,
    amounts and every reply the customer sees are still checked in code. Thinking is set low to keep calls fast
    and inside the free tier's token limits.
    """
    return OpenAICompatibleModel(model=model, base_url=GEMINI_BASE_URL, api_key_env=GEMINI_KEY_ENV,
                                 provider="gemini", send_temperature=False,
                                 extra={"reasoning_effort": "low"}, pace=pace)


def _pace_from_env() -> float:
    try:
        return max(0.0, float(os.environ.get(PACE_ENV, "0") or 0))
    except ValueError:
        raise ValueError(f"{PACE_ENV} must be a number of seconds") from None


@dataclass
class ScriptedModel:
    """A fake model for tests: answers from a list (or a function) and records every prompt."""

    replies: list[str] | Callable[[list[dict]], str] = field(default_factory=list)
    name: str = "scripted"
    prompts: list[list[dict]] = field(default_factory=list)

    def chat(self, messages: list[dict], json_schema: dict | None = None, temperature: float = 0.0) -> str:
        self.prompts.append(messages)
        if callable(self.replies):
            return self.replies(messages)
        if not self.replies:
            raise ModelError("scripted model has no replies left")
        return self.replies.pop(0)


def make_model(spec: str | None, pace: float | None = None) -> ChatModel | None:
    """Build a model from a short spec. Returns None for the no-model keyword baseline.

    `pace` (seconds between calls) defaults to $DD_MODEL_PACE, else 0.
    """
    spec = (spec or os.environ.get("DD_MODEL") or DEFAULT_SPEC).strip()
    pace = _pace_from_env() if pace is None else max(0.0, pace)
    if spec in ("keyword", "none", "off"):
        return None
    if spec.lower().startswith(("ollama", "local")):
        raise ValueError("local models (Ollama) are not used in this project; use keyword, or a hosted model as "
                         "openai:<model>@<base_url>")
    if spec == "gemini" or spec.startswith("gemini:"):
        model = spec.split(":", 1)[1].strip() if ":" in spec else GEMINI_DEFAULT_MODEL
        if not model:
            raise ValueError("use gemini or gemini:<model-id>, e.g. gemini:gemini-3.8-flash")
        return gemini_model(model, pace=pace)
    if spec.startswith("openai:"):
        rest = spec.split(":", 1)[1]
        if "@" not in rest:
            raise ValueError("use openai:<model>@<base_url>, e.g. openai:my-model@https://api.example.com/v1")
        model, url = rest.split("@", 1)
        return OpenAICompatibleModel(model=model, base_url=url, pace=pace)
    raise ValueError(f"unknown model spec {spec!r}; use keyword, gemini, gemini:<model-id> or openai:<model>@<url>")
