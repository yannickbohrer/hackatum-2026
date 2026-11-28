# AGENTS.md

Instructions for coding agents (Claude Code, Codex, Copilot, …) working on Faultline.
`CLAUDE.md` points here; keep this the single source.

## What this is

Faultline judges a codebase in three stages (hackaTUM 2026, CHECK24 challenge "Visualise and judge a codebase"):

1. `faultline analyze`: deterministic facts, fusion, scores, ranks, campaigns, snippets → `analysis.json`
2. `faultline explain`: an LLM judges the top findings and writes module briefs → `report.json`
3. `faultline web`: a static React page that reads only `report.json`

The plan is in `docs/plan/faultline-plan.html`; decisions are in `docs/decisions/`; the PoC results are in `docs/poc-report.md`.

## Commands

```sh
uv sync                                  # Python deps
uv run faultline fetch artemis           # bare clone into ~/.cache/faultline, pins SHAs in repos.lock.json
uv run faultline analyze artemis         # prints the sha256 of analysis.json
uv run faultline explain artemis --top 5 # LLM judgments; FAULTLINE_LLM=stub|gemini|gateway forces a backend
uv run faultline web artemis --serve     # http://127.0.0.1:8724
uv run pytest                            # mutation harness + validator tests (must stay green)
cd web && npm install && npm run build   # rebuild the page; web/dist is committed
```

## Invariants (do not break)

- **Facts, scores and ranks never depend on the LLM.** `explain` adds prose to existing findings; it can't change a rank.
- **`analysis.json` is byte-identical across runs** for the same pinned SHA. No timestamps, run ids or runtime inside it (they go to `run.json`). Sort nodes and edges before any graph algorithm; round scores to 4 decimals; break ties by entity id. Git windows are anchored to the commit timestamp, never `now()`.
- Check determinism after touching `analyze`: run it twice and compare the printed sha256.
- **Never clone analysed repos into this project.** They live in `~/.cache/faultline` (override with `FAULTLINE_CACHE`).
- **Never hardcode API keys.** Keys come from `$LLM_API_KEY` / `~/.config/faultline/llm_key` (CHECK24 gateway) or `$GEMINI_API_KEY` / `~/.config/faultline/gemini_key`. Ask the user with a secret request.
- LLM output is validated (citations inside snippets, identifiers exist, numbers match facts, tactic rules). A failed check drops that judgment; it is never "fixed up".
- LLM responses are cached by `sha256(task, prompt_version, model, input)` in `~/.cache/faultline/llm/`. Bump the prompt version when you change a prompt.

## Scope

Two dimensions only: structural coupling & boundaries, and change risk. Out of scope unless the team says otherwise: PMD, Sonar, DuckDB, incremental caches, more repos, the pre/post-March-2025 bonus. Don't add dimensions, tools or features beyond the plan.

## Layout

| Path | What |
|---|---|
| `repos.yaml`, `weights.yaml`, `repos.lock.json` | repo config, scoring weights, pinned SHAs |
| `src/faultline/` | `repos` (clone/worktrees), `parse_java`/`parse_ts`/`extract` (tree-sitter + lizard), `gitlog` (churn), `graphalgo` (SCC, feedback arc set, layers), `model`, `analyze`, `llm`, `explain`, `web`, `cli` |
| `tests/` | `fixture.py` builds a <30-file Java repo with flaw mutants and noise decoys; `test_harness.py` checks the analyzer catches them |
| `web/` | Vite + React 19 + Tailwind v4 + shadcn, Magic UI and Aceternity components. `public/report.json` is a local symlink (ignored) |
| `out/` | run outputs (ignored) |

## Working style

- Small commits on a branch with clear messages.
- UI: use Magic UI / Aceternity / shadcn components rather than bespoke design systems.
- Verify UI changes in a browser before calling them done.
