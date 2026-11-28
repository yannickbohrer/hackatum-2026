# 0005 · LLM behind `complete(prompt, schema)`, cached and validated

**Status:** Accepted · 2026-11-28

## Context

The CHECK24 gateway (Anthropic Messages pass-through, `claude-opus-5-5` by default) wasn't funded yet when `explain` was built. The team had a Gemini AI Studio key in the meantime. LLM text must never be trusted blindly.

## Decision

- One interface, `complete(prompt, schema)`, with three backends: `gateway` (Anthropic SDK, structured output via JSON schema), `gemini` (REST, `responseJsonSchema`, retries on 429/500/503) and `stub` (deterministic text from the facts). `FAULTLINE_LLM` forces one; otherwise the first with a key wins.
- Keys only from env or `~/.config/faultline/{llm_key,gemini_key}`; never in the repo.
- Tasks: `judge_finding` for the top 5 (facts + ≤150-line snippets only) and `module_brief` per module. Closed tactic list: `move_class`, `extract_api_facade`, `invert_dependency`, `replace_call_with_event`, `split_class`, `accept_as_intentional`.
- Cache: `~/.cache/faultline/llm/<sha256(task, prompt_version, model, input)>.json`. Errors are not cached.
- Validators drop a judgment when a citation falls outside its snippet, a backticked identifier doesn't exist in the snippets/modules/entity/snippet ids, a number isn't in the facts, labels or line ranges, or a tactic rule fails.
- A receipt in `report.json` shows calls, cache hits, tokens, cost, verified citations, abstentions and drops.

## Consequences

- A second `explain` run makes 0 calls.
- Gemini run: 4/5 judged (1 dropped by the validator), 19/19 citations verified; many brief calls hit 503s and are retried next run.
- Switching to the gateway is a key file, not a code change.
