# Faultline PoC report

Date: 2026-11-28 · Branch: `t3/build-faultline-poc` · Plan: [`plan/faultline-plan.html`](plan/faultline-plan.html)

## Scope

ls1intum/Artemis on `develop`.

| Snapshot | SHA | Committed |
|---|---|---|
| S1 (HEAD) | `d8fc4519563de28366e80edd77d2020a2c7a5157` | 2026-11-27T14:07:06+01:00 |
| S0 (last before 2025-03-01) | `93eba08f0530257383bf23c00d3a258b9a2b4e52` | pinned only, not analysed (bonus is out of scope) |

## Done criteria

| Criterion | Result |
|---|---|
| Byte-identical analysis | `a27471c64606ee82ec8097d54a4f35e3199244b003b7424d4bf9ae1ef35325d9`, identical across two runs (~12 s each) |
| Counts within ~2 % of the spike | class edges 19,480 · cross-module imports 10,362 · boundary breaks 5,407 (spike: 5,405) · largest SCC 33 of 34 modules |
| Mutation harness | 3/3 mutants killed (upward import, new cycle, boundary break), 2/2 decoys ignored (whitespace commit, DTO hub); 12 tests pass |
| Second `explain` makes 0 calls | stub: 39 calls, then 0 calls and 39 cache hits |
| Page works | Vite + React app, verified in a browser |

## Counts (S1)

| | |
|---|---|
| Java main files / LOC | 4,303 / 437,158 |
| TS files / LOC | 2,666 / 285,311 |
| Modules / module edges / back-edges | 34 / 425 / 168 |
| Findings / watch list | 893 / 1,113 |
| Parse coverage | files ok 99.94 % · Java imports resolved 99.65 % · TS imports resolved 86.63 % |

Largest campaigns: core behind its api (3,309), exercise (456), account (317), programming (284), assessment (230).

## Top 5 findings

| # | Entity | Module | Score | Converging facts (selection) | Tactic |
|---|---|---|---|---|---|
| 1 | ExamService | exam | 1.2494 | CCN 299, imports from 14 modules, 31 boundary breaks out, 31 commits (8 fixes) | invert_dependency |
| 2 | UserRepository | account | 1.2491 | 255 boundary breaks in, imported from 25 modules, 39 commits | judgment dropped by validator |
| 3 | ParticipationService | exercise | 1.2487 | 30 back-edge imports, imports from 13 modules, 30 commits | invert_dependency |
| 4 | AuthorizationCheckService | core | 1.2486 | imported from 26 modules, 162 boundary breaks in, CCN 227 | extract_api_facade |
| 5 | ExerciseService | exercise | 1.2478 | 36 back-edge imports, imports from 14 modules, 22 breaks in | extract_api_facade |

LLM run (Gemini, interim): 4/5 judged, 19/19 citations verified, 0 abstained, 11/34 module briefs (the rest failed with 503s and are retried on the next run because errors are not cached).

## Deviations from the plan

- **LLM backend.** The CHECK24 gateway budget wasn't approved yet, so `explain` ran on Gemini AI Studio (`gemini-3.8-flash`) behind the same `complete(prompt, schema)` interface. The gateway backend is implemented; drop a key into `~/.config/faultline/llm_key` to switch.
- **Static member imports are not edges.** Counting them inflated class edges by ~6 % over the spike. See [ADR 0003](decisions/0003-import-resolution.md).
- **Feedback arc set gets a sifting pass** after Eades–Lin–Smyth. See [ADR 0004](decisions/0004-feedback-arc-set-refinement.md).
- **Not built in the PoC** (in the plan, outside the 8-hour cut): what-if simulation, stability badge, 14-day rework, cross-module co-change, untested fact, `system_overview`, quality-report.html, guided tour, the before/after bonus, repos 2 and 3.
- **Web stack.** The plan asked for a static page; it is a Vite + React app with Magic UI and Aceternity components, built output committed. See [ADR 0006](decisions/0006-web-stack.md).

## Known gaps

- TS import resolution is 86.6 % (unresolved: npm packages, some barrel re-exports).
- Gemini 503s leave most module briefs empty until a rerun.
