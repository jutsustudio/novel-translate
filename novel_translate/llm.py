"""Streaming client for any OpenAI-compatible chat completions API.

Streaming matters for long chapters: a non-streamed 30k-token reply often
outlives proxy idle timeouts. Transient failures (429, 5xx, truncated or
empty streams) are retried with backoff; a "usage limit, resets in N min"
body triggers one long sleep instead of hammering the endpoint.
"""

import json
import os
import re
import time

import httpx

DEFAULT_API_BASE = "https://api.openai.com/v1"

_TRANSIENT = {408, 409, 429, 500, 502, 503, 504}
_USAGE_LIMIT_RE = re.compile(r"Resets in (?:(\d+)\s*hr)?\s*(?:(\d+)\s*min)?", re.IGNORECASE)
MAX_QUOTA_SLEEP_S = 300
# Providers that answer an exhausted balance with a non-429 status: worth a
# backoff (the key may be topped up or rotated upstream), not a hard failure.
_DEAD_KEY = re.compile(
    r"insufficient\s+balance|insufficient_quota|no\s+credit|payment\s+required",
    re.IGNORECASE,
)


class LLMError(RuntimeError):
    def __init__(self, message, *, transient=False, rate_limited=False,
                 reset_seconds=None):
        super().__init__(message)
        self.transient = transient
        self.rate_limited = rate_limited
        self.reset_seconds = reset_seconds


def _parse_reset_seconds(body):
    """Seconds until a "usage limit ... Resets in 2 hr 5 min" quota resets."""
    if "usage limit" not in body.lower():
        return None
    m = _USAGE_LIMIT_RE.search(body)
    if not m or not (m.group(1) or m.group(2)):
        return None
    return int(m.group(1) or 0) * 3600 + int(m.group(2) or 0) * 60


def extract_json(text):
    """Parse the JSON object in a model reply, tolerating ``` fences and
    prose around it."""
    s = text.strip()
    if s.startswith("```"):
        s = re.sub(r"^```(?:json)?\s*|\s*```$", "", s)
    start, end = s.find("{"), s.rfind("}")
    if start != -1 and end > start:
        s = s[start:end + 1]
    return json.loads(s)


class LLMClient:
    """Settings come from arguments first, then the environment:
    OPENAI_BASE_URL, OPENAI_MODEL and OPENAI_API_KEY (optional for local
    servers such as Ollama or LM Studio)."""

    def __init__(self, model=None, api_base=None, api_key=None, *,
                 timeout=240, retries=4, reasoning_effort=None,
                 sleep=time.sleep):
        self.model = model or os.environ.get("OPENAI_MODEL")
        if not self.model:
            raise RuntimeError(
                "No model set: pass --model, set OPENAI_MODEL or "
                "llm.model in the config."
            )
        self.api_base = (api_base or os.environ.get("OPENAI_BASE_URL")
                         or DEFAULT_API_BASE).rstrip("/")
        self.api_key = api_key or os.environ.get("OPENAI_API_KEY")
        self.retries = retries
        self.reasoning_effort = reasoning_effort
        self._sleep = sleep
        timeout = float(os.environ.get("LLM_TIMEOUT") or timeout)
        proxy = (os.environ.get("LLM_PROXY") or os.environ.get("HTTPS_PROXY")
                 or os.environ.get("HTTP_PROXY"))
        self._http = httpx.Client(
            timeout=httpx.Timeout(timeout, connect=30),
            limits=httpx.Limits(max_connections=16,
                                max_keepalive_connections=8),
            proxy=proxy or None,
        )

    def _stream_once(self, payload):
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        text, reasoning, finish = [], [], None
        with self._http.stream("POST", f"{self.api_base}/chat/completions",
                               headers=headers, json=payload) as resp:
            if resp.status_code != 200:
                body = resp.read().decode("utf-8", "replace")
                dead = bool(_DEAD_KEY.search(body))
                raise LLMError(
                    f"API {resp.status_code}: {body[:300]}",
                    transient=resp.status_code in _TRANSIENT or dead,
                    rate_limited=resp.status_code == 429 or dead,
                    reset_seconds=_parse_reset_seconds(body),
                )
            for line in resp.iter_lines():
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                try:
                    event = json.loads(data)
                except json.JSONDecodeError:
                    continue
                if event.get("error"):
                    raise LLMError(f"stream error: {event['error']}",
                                   transient=True)
                for choice in event.get("choices") or []:
                    delta = choice.get("delta") or {}
                    if delta.get("content"):
                        text.append(delta["content"])
                    r = delta.get("reasoning_content") or delta.get("reasoning")
                    if r:
                        reasoning.append(r)
                    finish = choice.get("finish_reason") or finish
        out = "".join(text)
        if finish == "length":
            raise LLMError("reply cut off at max_tokens", transient=True)
        if not out.strip():
            why = "reasoning only, no answer" if reasoning else "empty stream response"
            raise LLMError(why, transient=True)
        return out

    def chat(self, system, user, *, temperature=0.3, max_tokens=8000):
        payload = {
            "model": self.model,
            "stream": True,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        if self.reasoning_effort:
            payload["reasoning_effort"] = self.reasoning_effort
        slept_for_quota = False
        last = LLMError("no attempts made")
        for attempt in range(self.retries + 1):
            try:
                return self._stream_once(payload)
            except LLMError as exc:
                if not exc.transient:
                    raise
                last = exc
                if exc.reset_seconds and not slept_for_quota:
                    slept_for_quota = True
                    wait = min(exc.reset_seconds + 30, MAX_QUOTA_SLEEP_S)
                else:
                    base = 30 if exc.rate_limited else 5
                    wait = min(base * 2 ** attempt, MAX_QUOTA_SLEEP_S)
            except httpx.HTTPError as exc:
                last = LLMError(f"{exc.__class__.__name__}: {exc}", transient=True)
                wait = min(5 * 2 ** attempt, MAX_QUOTA_SLEEP_S)
            if attempt < self.retries:
                self._sleep(wait)
        raise last
