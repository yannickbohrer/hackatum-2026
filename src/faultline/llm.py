"""The only door to an LLM: complete(prompt, schema) -> dict.

Backends:
  gateway  CHECK24 hackaTUM gateway, a pass-through of the Anthropic Messages API
           (https://llm.hackatum.check24.de/api/v1/proxy/anthropic/auto). Key from $LLM_API_KEY
           or ~/.config/faultline/llm_key (never in the repo).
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
MODEL = os.environ.get("FAULTLINE_MODEL", "claude-opus-5-5")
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


def backend() -> str:
    forced = os.environ.get("FAULTLINE_LLM")
    if forced in ("stub", "gateway"):
        return forced
    return "gateway" if _key() else "stub"


def model_id() -> str:
    return MODEL if backend() == "gateway" else "stub/1"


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
        max_tokens=16000,
        output_config={"effort": "medium", "format": {"type": "json_schema", "schema": schema}},
        messages=[{"role": "user", "content": prompt}],
    )
    if resp.stop_reason == "refusal":
        raise RuntimeError(f"model refused: {resp.stop_details}")
    text = "".join(b.text for b in resp.content if b.type == "text")
    m = re.search(r"\{.*\}", text, re.S)
    out = json.loads(m.group(0) if m else text)
    return out, {"input_tokens": resp.usage.input_tokens, "output_tokens": resp.usage.output_tokens}
