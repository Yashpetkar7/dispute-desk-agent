"""One small interface for every language model the agent can use.

The agent only ever asks a model two kinds of question: "read this message and fill
in this JSON form" and "write this short text". Anything that can answer a chat
request fits behind `ChatModel`, so swapping the free local model used while
building (Ollama) for a hosted one for the demo is a one-flag change:

    --model ollama:qwen2.5:7b                      # local, free (default)
    --model openai:<model>@https://host/v1          # any OpenAI-compatible API
    --model keyword                                 # no model at all (baseline)

Tests never call a live model: they use `ScriptedModel`.
Only the standard library is used, so there is nothing extra to install.
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Callable, Protocol

DEFAULT_OLLAMA_MODEL = "qwen2.5:7b"
DEFAULT_OLLAMA_URL = os.environ.get("OLLAMA_HOST", "http://localhost:11434")


class ModelError(RuntimeError):
    """The model could not be reached or gave an answer we could not use."""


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
        body = e.read().decode("utf-8", "replace")[:300]
        raise ModelError(f"{url} answered {e.code}: {body}") from None
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise ModelError(f"could not reach {url}: {e}") from None


@dataclass
class OllamaModel:
    """A model served by Ollama on this machine (https://ollama.com). Free and offline."""

    model: str = DEFAULT_OLLAMA_MODEL
    host: str = DEFAULT_OLLAMA_URL
    timeout: float = 180
    num_ctx: int = 8192

    @property
    def name(self) -> str:
        return f"ollama:{self.model}"

    def ping(self) -> str | None:
        """None when Ollama answers and has the model; otherwise a sentence saying what to do."""
        try:
            with urllib.request.urlopen(f"{self.host.rstrip('/')}/api/tags", timeout=5) as r:
                tags = json.loads(r.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, OSError, ValueError):
            return (f"Ollama is not answering at {self.host}. Install it from https://ollama.com, start it, and run "
                    f"`ollama pull {self.model}`; or use --model keyword for the no-model baseline.")
        names = {m.get("name", "") for m in tags.get("models", [])}
        if self.model not in names and f"{self.model}:latest" not in names:
            return f"Ollama is running but does not have {self.model}. Run `ollama pull {self.model}`."
        return None

    def chat(self, messages: list[dict], json_schema: dict | None = None, temperature: float = 0.0) -> str:
        payload = {"model": self.model, "messages": messages, "stream": False,
                   "options": {"temperature": temperature, "num_ctx": self.num_ctx}}
        if json_schema is not None:
            payload["format"] = json_schema  # Ollama structured outputs
        out = _post(f"{self.host.rstrip('/')}/api/chat", payload, timeout=self.timeout)
        try:
            return out["message"]["content"]
        except (KeyError, TypeError):
            raise ModelError(f"unexpected Ollama reply: {str(out)[:200]}") from None


@dataclass
class OpenAICompatibleModel:
    """Any hosted model behind an OpenAI-style /chat/completions endpoint.

    The API key is read from the environment variable named in `api_key_env`
    (default DD_API_KEY) and is never written anywhere.
    """

    model: str
    base_url: str
    api_key_env: str = "DD_API_KEY"
    timeout: float = 120

    @property
    def name(self) -> str:
        return f"openai:{self.model}"

    def chat(self, messages: list[dict], json_schema: dict | None = None, temperature: float = 0.0) -> str:
        key = os.environ.get(self.api_key_env, "")
        if not key:
            raise ModelError(f"set {self.api_key_env} to the API key for {self.base_url}")
        payload: dict = {"model": self.model, "messages": messages, "temperature": temperature}
        if json_schema is not None:
            payload["response_format"] = {"type": "json_object"}
            messages = [*messages[:-1], {**messages[-1], "content": messages[-1]["content"] +
                        "\n\nReply with one JSON object that follows this schema:\n" + json.dumps(json_schema)}]
            payload["messages"] = messages
        out = _post(f"{self.base_url.rstrip('/')}/chat/completions", payload,
                    headers={"Authorization": f"Bearer {key}"}, timeout=self.timeout)
        try:
            return out["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            raise ModelError(f"unexpected reply: {str(out)[:200]}") from None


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


def make_model(spec: str | None) -> ChatModel | None:
    """Build a model from a short spec. Returns None for the no-model keyword baseline."""
    spec = (spec or os.environ.get("DD_MODEL") or f"ollama:{DEFAULT_OLLAMA_MODEL}").strip()
    if spec in ("keyword", "none", "off"):
        return None
    if spec.startswith("ollama:"):
        return OllamaModel(model=spec.split(":", 1)[1] or DEFAULT_OLLAMA_MODEL)
    if spec.startswith("openai:"):
        rest = spec.split(":", 1)[1]
        if "@" not in rest:
            raise ValueError("use openai:<model>@<base_url>, e.g. openai:my-model@https://api.example.com/v1")
        model, url = rest.split("@", 1)
        return OpenAICompatibleModel(model=model, base_url=url)
    raise ValueError(f"unknown model spec {spec!r}; use ollama:<name>, openai:<model>@<url> or keyword")
