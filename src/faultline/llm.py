"""The only door to an LLM: complete(prompt, schema) -> dict.

Backends (picked in this order unless FAULTLINE_LLM=stub|gateway|gemini forces one):
  gateway  CHECK24 hackaTUM gateway, a pass-through of the Anthropic Messages API
           (https://llm.hackatum.check24.de/api/v1/proxy/anthropic/auto). Key from $LLM_API_KEY
           or ~/.config/faultline/llm_key (never in the repo).
  gemini   Google AI Studio generateContent with responseJsonSchema (interim, until the gateway
           budget is approved). Key from $GEMINI_API_KEY or ~/.config/faultline/gemini_key.
  stub     deterministic, schema-valid placeholder built from the INPUT block of the prompt.
           Used when no key is configured or FAULTLINE_LLM=stub.

Responses are cached by sha256(task, prompt version, model, input) in ~/.cache/faultline/llm.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path

from .repos import CACHE

GATEWAY_URL = os.environ.get("FAULTLINE_GATEWAY", "https://llm.hackatum.check24.de/api/v1/proxy/anthropic/auto")
KEY_FILE = Path.home() / ".config" / "faultline" / "llm_key"
GEMINI_KEY_FILE = Path.home() / ".config" / "faultline" / "gemini_key"
MODEL = os.environ.get("FAULTLINE_MODEL", "claude-haiku-5-5")
GEMINI_MODEL = os.environ.get("FAULTLINE_GEMINI_MODEL", "gemini-3.8-flash")
# USD per 1M tokens from the gateway's model catalogue (2026-11-28); converted at a fixed rate
PRICES_USD = {"claude-opus-5-5": (4.00, 20.00), "claude-sonnet-5-5": (2.00, 10.00), "claude-haiku-5-5": (0.12, 0.59)}
USD_TO_EUR = 0.86
LLM_CACHE = CACHE / "llm"


def _key() -> str | None:
    if os.environ.get("LLM_API_KEY"):
        return os.environ["LLM_API_KEY"].strip()
    if KEY_FILE.exists():
        return KEY_FILE.read_text().strip() or None
    return None


def _gemini_key() -> str | None:
    if os.environ.get("GEMINI_API_KEY"):
        return os.environ["GEMINI_API_KEY"].strip()
    if GEMINI_KEY_FILE.exists():
        return GEMINI_KEY_FILE.read_text().strip() or None
    return None


def backend() -> str:
    forced = os.environ.get("FAULTLINE_LLM")
    if forced in ("stub", "gateway", "gemini"):
        return forced
    return "gateway" if _key() else "gemini" if _gemini_key() else "stub"


def model_id() -> str:
    return {"gateway": MODEL, "gemini": GEMINI_MODEL}.get(backend(), "stub/1")


class Stats:
    def __init__(self):
        self.calls = self.cache_hits = 0
        self.input_tokens = self.output_tokens = 0
        self.cost_usd = 0.0


def cache_key(task: str, prompt_version: str, model: str, payload) -> str:
    blob = json.dumps({"task": task, "prompt_version": prompt_version, "model": model, "input": payload},
                      sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(blob.encode()).hexdigest()


def cached_complete(task: str, prompt_version: str, prompt: str, payload, schema: dict, stats: Stats,
                    stub_fn) -> tuple[dict, str]:
    model = model_id()
    key = cache_key(task, prompt_version, model, payload)
    path = LLM_CACHE / f"{key}.json"
    if path.exists():
        stats.cache_hits += 1
        return json.loads(path.read_text())["output"], key
    if model.startswith("stub"):
        out, usage = stub_fn(payload), {"input_tokens": 0, "output_tokens": 0}
    elif model == GEMINI_MODEL:
        out, usage = complete_gemini(prompt, schema)
    else:
        out, usage = complete(prompt, schema)
    stats.calls += 1
    stats.input_tokens += usage["input_tokens"]
    stats.output_tokens += usage["output_tokens"]
    pin, pout = PRICES_USD.get(model, (0.0, 0.0))
    stats.cost_usd += (usage["input_tokens"] * pin + usage["output_tokens"] * pout) / 1e6
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"task": task, "prompt_version": prompt_version, "model": model,
                                "output": out, "usage": usage}, indent=1, sort_keys=True))
    return out, key


def complete(prompt: str, schema: dict) -> tuple[dict, dict]:
    """One LLM call returning JSON that matches `schema` (structured outputs)."""
    import anthropic

    client = anthropic.Anthropic(auth_token=_key(), base_url=GATEWAY_URL, max_retries=3, timeout=300)
    resp = client.messages.create(
        model=MODEL,
        max_tokens=8192,
        output_config={"format": {"type": "json_schema", "schema": schema}},
        messages=[{"role": "user", "content": prompt}],
    )
    if resp.stop_reason == "refusal":
        raise RuntimeError(f"model refused: {resp.stop_details}")
    text = "".join(b.text for b in resp.content if b.type == "text")
    m = re.search(r"\{.*\}", text, re.S)
    out = json.loads(m.group(0) if m else text)
    return out, {"input_tokens": resp.usage.input_tokens, "output_tokens": resp.usage.output_tokens}


def complete_gemini(prompt: str, schema: dict, attempts: int = 4) -> tuple[dict, dict]:
    """Same contract as complete(), via Google AI Studio's REST API (no extra dependency)."""
    import sys
    import time
    import urllib.error
    import urllib.request

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"
    body = json.dumps({"contents": [{"role": "user", "parts": [{"text": prompt}]}],
                       "generationConfig": {"temperature": 0,
                                            "responseMimeType": "application/json",
                                            "responseJsonSchema": schema}}).encode()
    last = None
    for i in range(attempts):
        req = urllib.request.Request(url, data=body, method="POST", headers={
            "Content-Type": "application/json", "x-goog-api-key": _gemini_key() or ""})
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                d = json.loads(r.read())
            text = "".join(p.get("text", "") for p in d["candidates"][0]["content"]["parts"] if not p.get("thought"))
            u = d.get("usageMetadata", {})
            return json.loads(text), {"input_tokens": u.get("promptTokenCount", 0),
                                      "output_tokens": u.get("candidatesTokenCount", 0) + u.get("thoughtsTokenCount", 0)}
        except urllib.error.HTTPError as e:
            last = f"HTTP {e.code}: {e.read()[:200]!r}"
            if e.code not in (429, 500, 503):
                break
            if i + 1 < attempts:
                wait = 3 * (2 ** i)
                print(f"  [gemini] {GEMINI_MODEL} HTTP {e.code}, retrying in {wait}s ({i + 1}/{attempts})...",
                      file=sys.stderr, flush=True)
                time.sleep(wait)
                continue
        except (urllib.error.URLError, TimeoutError) as e:
            last = repr(e)
            if i + 1 < attempts:
                wait = 3 * (2 ** i)
                print(f"  [gemini] {GEMINI_MODEL} error {last}, retrying in {wait}s ({i + 1}/{attempts})...",
                      file=sys.stderr, flush=True)
                time.sleep(wait)
                continue
        break
    raise RuntimeError(f"gemini {GEMINI_MODEL} failed: {last}")
