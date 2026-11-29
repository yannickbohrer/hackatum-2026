# AGENTS.md

Instructions for coding agents (Claude Code, Codex, Copilot, …) working on Faultline.
`CLAUDE.md` points here; keep this the single source.

## What this is

Faultline judges a codebase in three stages (hackaTUM 2026, CHECK24 challenge "Visualise and judge a codebase"):

1. `faultline analyze`: deterministic facts only (entities, module graph, campaigns, deployables, artifacts/role candidates, components, extra facts) → `analysis.json`
2. `faultline report`: builds the frontend's `report.json` from `analysis.json`, no LLM; the ranking in it is a clearly marked **mock** until the ranking is designed (ADR 0009). `faultline explain` (LLM judgments) is retired until then.
3. `faultline web`: a static React page that reads only `report.json`

The challenge brief is `challenge.pdf`; what it asks and what is built are in `docs/challenge.md`. The plan is in `docs/plan/faultline-plan.html`; decisions are in `docs/decisions/` (they win over the plan); the PoC results are in `docs/poc-report.md`.

## Commands

Install dependencies only into the project venv; no global tools (no global `uv`, no `curl | sh` installers).

```sh
python3 -m venv .venv                                 # system python3 (>=3.12)
.venv/bin/pip install -r requirements.txt             # pinned, exported from uv.lock
.venv/bin/pip install --no-deps -e .
.venv/bin/faultline fetch artemis                     # bare clone into ~/.cache/faultline, pins SHAs in repos.lock.json
.venv/bin/faultline analyze artemis                   # prints the sha256 of analysis.json
.venv/bin/faultline units artemis                     # artifacts / runtime-role candidates / variants as text
.venv/bin/faultline report artemis                    # report.json for the frontend (mock ranking, no LLM)
.venv/bin/faultline timeline artemis --every month    # many snapshots → out/artemis/timeline.json (ADR 0020)
.venv/bin/faultline web artemis --serve               # http://127.0.0.1:8724; runs page schedules timelines
.venv/bin/pytest                                      # mutation harness + validator tests (must stay green)
cd web && npm install && npm run build                # rebuild the page; web/dist is committed
```

`uv.lock` stays the source of truth for versions. If it changes, regenerate `requirements.txt` with `uv export --frozen --no-hashes --no-emit-project --all-groups` (uv installed inside a venv).

## Invariants (do not break)

- **Facts never depend on the LLM, and `analysis.json` holds facts only** (no scores, ranks or thresholds; ADR 0009). The ranking in `report.json` is a marked mock until the team designs it. When the LLM layer returns, it adds prose to existing findings and can't change a rank.
- **`analysis.json` is byte-identical across runs** for the same pinned SHA. No timestamps, run ids or runtime inside it (they go to `run.json`). Sort nodes and edges before any graph algorithm; round scores to 4 decimals; break ties by entity id. Git windows are anchored to the commit timestamp, never `now()`.
- Check determinism after touching `analyze`: run it twice and compare the printed sha256.
- **Never clone analysed repos into this project.** They live in `~/.cache/faultline` (override with `FAULTLINE_CACHE`). Don't clone new repos yourself; users can add repos on the runs page (ADR 0020), which clones them on their first run.
- **Never hardcode API keys.** Keys come from `$LLM_API_KEY` / `~/.config/faultline/llm_key` (CHECK24 gateway) or `$GEMINI_API_KEY` / `~/.config/faultline/gemini_key`. Gemini is the backend for now (ADR 0008). Never ask for a key in chat; the user puts it in place.
- LLM output is validated (citations inside snippets, identifiers exist, numbers match facts, tactic rules). A failed check drops that judgment; it is never "fixed up".
- LLM responses are cached by `sha256(task, prompt_version, model, input)` in `~/.cache/faultline/llm/`. Bump the prompt version when you change a prompt.

## Scope

See [ADR 0008](docs/decisions/0008-challenge-scope.md).

- Two dimensions only: structural coupling & boundaries, and change risk.
- Three repos: ls1intum/Artemis, nextcloud/server (PHP + Vue/JS/TS), openstreetmap/openstreetmap-website (Ruby on Rails + JS).
- The quality report per repo is a page in the web app.
- The pre/post-March-2025 bonus is built as a timeline (ADR 0020).
- Functionality first, UI second. The current web UI will be overhauled; don't invest in it.
- Facts first. Findings thresholds and the ranking are designed with the team later (ADR 0009). The PoC ranking is being removed.
- Top-down: system components first, implementation detail only beneath verified problems (ADR 0010). The map is the declared structure: deployable units → runtime roles → cross-tier features → declared modules; all coupling facts are measured on declared modules. The clustering is a lens that adds fused / split / misplaced facts with stability support, never the map (ADR 0018). No LLM.
- Analyse only what is in the repo, across all its languages. External libraries are black boxes; in-repo libraries are analysed. Non-product code (tests, scripts, docs, exercise templates) is out of scope for now.
- Out of scope unless the team says otherwise: PMD, Sonar, DuckDB, incremental caches, further repos. Don't add dimensions, tools or features beyond the plan and the ADRs.

## Layout

| Path | What |
|---|---|
| `challenge.pdf`, `docs/challenge.md` | the CHECK24 brief; its requirements and what is built |
| `repos.yaml`, `weights.yaml`, `repos.lock.json` | repo config (incl. repo-specific `non_product` globs on top of `deploy.DEFAULT_NON_PRODUCT`, evaluation-only reference roles read only by `faultline units`), scoring weights, pinned SHAs |
| `pyproject.toml`, `uv.lock`, `requirements.txt` | Python deps; `requirements.txt` is exported from `uv.lock` for the venv |
| `src/faultline/` | `repos` (clone/worktrees), `parse_java`/`parse_ts`/`extract` (tree-sitter + lizard), `gitlog` (churn), `graphalgo` (SCC, feedback arc set, layers), `model`, `deploy` (build/deployment/profile facts), `units` + `units_view` (artifacts, role candidates A/B/C, variants; `faultline units`), `frameworks/` (verification readers, 13 frameworks), `devtools` + `data/devtools.yaml` (dev-tool list; kinds decided in `units.mark_services`), `components` (deterministic Louvain lens inside artifacts: fused / split / misplaced, client↔server pairs), `facts_extra` (Java LCOM4, misplaced shares, cycle cuts, REST links), `parse_html` + `ts_cohesion` (Angular templates, TS LCOM4), `parse_php`/`parse_ruby` + `model_php`/`model_js`/`model_ruby` (Nextcloud PHP + JS/Vue, Rails resources + Sprockets JS, declared modules from `repos.yaml`), `rest_php` (Nextcloud routes ↔ frontend URL calls), `features` (runtime roles, cross-tier features), `timeline` (schedule → snapshot series → timeline.json, ADR 0020), `analyze`, `report` (report.json, mock ranking), `llm`, `explain` (retired), `web`, `cli` |
| `tests/` | `fixture.py` builds a <30-file Java repo with flaw mutants and noise decoys; `test_harness.py` checks the analyzer catches them |
| `web/` | Vite + React 19 + Tailwind v4 + shadcn, Magic UI and Aceternity components. `public/report.json` is a local symlink (ignored) |
| `out/` | run outputs (ignored) |

## Working style

- Ask the team about any open question on the challenge or its interpretation; don't assume. Record the answer in `docs/decisions/`.
- Work directly on `main` for speed (team decision, 2026-11-28): small commits with clear messages, pushed to `main`. No feature branch or PR needed.
- UI: use Magic UI / Aceternity / shadcn components rather than bespoke design systems.
- Verify UI changes in a browser before calling them done.
