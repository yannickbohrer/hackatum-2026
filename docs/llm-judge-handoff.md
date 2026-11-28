# Engineering Handoff: Grounded LLM-as-a-Judge (Stages 6–7)

**Project:** CHECK24 @ hackaTUM 2026 — *Visualise and Judge a Codebase*

**Scope:** Interface contracts, atomic rubric specification, and verification guardrails for the LLM Judge layer sitting on top of the deterministic analysis pipeline. Reconciled with [ADR 0001](decisions/0001-deterministic-core.md), [ADR 0005](decisions/0005-llm-backend-and-validation.md), [ADR 0008](decisions/0008-challenge-scope.md), [ADR 0009](decisions/0009-facts-findings-ranking.md), [ADR 0015](decisions/0015-architecture-metrics-and-false-positive-filters.md), and [ADR 0017](decisions/0017-llm-judge-rubric-and-verification.md).

---

## 1. System Boundary & Ownership

To satisfy CHECK24's **7-Stage Pipeline** rule (Stages 1–5 deterministic; Stages 6–7 LLM on top) and Faultline's determinism invariant ([ADR 0001](decisions/0001-deterministic-core.md)):

* **Stages 1–5 (`faultline analyze` → `analysis.json`):** Deterministic static analysis. Extracts dependency graphs, maximal Strongly Connected Components (SCCs), layer/SDP violations, churn/complexity metrics, syntactic false-positive filters ([ADR 0015](decisions/0015-architecture-metrics-and-false-positive-filters.md)), and optional pre-/post-March 2025 drift metrics (`D1`–`D3`). Outputs byte-identical `analysis.json` including the Top 5–10 candidate files plus targeted code slices.
* **Stages 6–7 (`faultline explain` → `report.json`):** Reads `analysis.json`, evaluates each candidate against the atomic binary rubric via `llm.complete(prompt, schema)`, flags false-positive hubs (`justified_hub: true`), verifies all line citations mechanically, and outputs `report.json` (never modifying `analysis.json` or its deterministic facts/ranks).
* **UI / Visualization (`faultline web`):** Consumes `report.json` to render the "Fix First" list (hiding `justified_hub: true` entries by default, with a toggle to inspect them) and jump directly to highlighted graph nodes and exact code lines on click.

---

## 2. Input Contract (Stage 5 → Stage 6)

For each of the Top 5–10 candidate files in `analysis.json`, Stage 5 provides a JSON payload containing two elements:

### A. Structural Context Card

Provides the cross-file context that a single-file slice cannot show:

* `file_path`: Relative path from repo root.
* `stage5_rank`: Deterministic rank from Stage 5 (preserved unchanged in `report.json`).
* `metrics`: `fan_in`, `fan_out`, `churn_90d`, `cyclomatic_complexity`, `loc`.
* `scc_context`: Exact cycle path (e.g., `ServiceA -> ServiceB -> ServiceA`) and the specific imported symbols forming the cycle edges.
* `layer_violations`: Flagged boundary crossings (e.g., `Controller -> Repository`, `sdp_violation`).
* `top_callers`: Top 3–5 caller file paths and their architectural layers.

### B. AST-Guided Multi-Chunk Code Slice

Do **not** send raw full files or naive "first 200 lines" slices (300k+ LoC repos like `ls1intum/Artemis` have 1,500+ line files). Assemble a ~250–300 line composite slice per candidate containing:

1. All imports and the class/module header.
2. Exact lines where static analysis detected cycle or layer-violation edges (±10 lines context).
3. Top 1–2 longest or highest-complexity methods in the file.

**Formatting Rule:** Prefix every line with its exact 1-based line number (`120: public void submitAssessment(...)`) and pass the list of included `allowed_ranges: [[start, end], ...]` to Stage 6 for mechanical verification.

---

## 3. Atomic Rubric & Schema Design (Stage 6)

Every candidate is evaluated in **1 structured JSON call** (`temperature=0`, hash-cached in `~/.cache/faultline/llm/` by `sha256(task, rubric_version, model, commit_sha, file_path, slice_text)`).

### Anti-Halo Field Ordering

To prevent left-to-right token bias (halo effect) within a single call, enforce this exact schema order:

1. Evaluate `H3_JUSTIFIED_HUB` **first** (so the model checks for legitimate hubs before being primed by failure modes).
2. Inside every check object, require `citations` and `reasoning` **before** `verdict` (`true` | `false` | `abstain`).

### The 6 Orthogonal Atomic Checks

| Check ID | Dimension | Binary Question (`true` / `false` / `abstain`) | Role |
| --- | --- | --- | --- |
| **`H3_JUSTIFIED_HUB`** | False-Positive Gate | Is this file's high coupling architecturally justified (e.g., pure façade, central router, DI registry, or stateless utility)? | Flags harmless hubs (`justified_hub: true`) if `true` and all others `false`/`abstain` |
| **`C1_MIXED_RESPONSIBILITY`** | Coupling & Layers | Does this file combine two or more distinct architectural concerns (e.g., request orchestration AND direct DB queries/external I/O)? | Catches God-services |
| **`C2_AVOIDABLE_CYCLE_LINK`** | Coupling & Layers | Using the Structural Context Card and slice, does this file directly invoke a peer service where an interface, event, or shared helper would break the SCC? | Pinpoints actionable cycle root cause |
| **`C3_LAYER_LEAKAGE`** | Coupling & Layers | Does this file bypass an architectural boundary (e.g., Controller calling Repository directly, or DTO importing Service)? | Confirms static layer-violation flags |
| **`H1_MONOLITHIC_METHOD`** | Churn × Complexity | Does the slice contain a single method with deeply nested branching or multiple sequential sub-workflows that must change together? | Justifies "Fix First" priority |
| **`H2_HIGH_BLAST_RADIUS_STATE`** | Churn × Complexity | Given its high `fan_in` and callers, does this file expose mutable shared state or wide, tightly coupled signatures that force caller edits? | Explains why churn + `fan_in` is risky |

---

## 4. Bonus Challenge: Pre- vs. Post-March 2025 Drift (Optional per [ADR 0008](decisions/0008-challenge-scope.md))

Implemented only if time remains after the core 3-repo deliverables:

* **Deterministic (Stage 5):** Compute `D1_NEW_CYCLES_INTRODUCED`, `D2_CROSS_MODULE_EROSION` (cross-module edge density vs. LoC growth), and `D3_CONCENTRATED_HOTSPOT_GROWTH` strictly in Python. **Do not ask the LLM to compute these.**
* **LLM Interpretation (Stage 6 — 1 call per repo):** Pass the deterministic `D1`–`D3` deltas plus the git diffs of the top 3 newly-drifted hotspots. Ask the LLM to classify each hotspot as **`BENIGN_EXPANSION`** (clean feature growth) vs. **`ARCHITECTURAL_DECAY`** (rushed/AI-induced coupling) with verified diff-line citations.

---

## 5. Stage 7 — Explain ("How do you rank & explain?") & Mechanical Verification

Before writing `report.json`, Stage 7 produces grounded explanations and runs deterministic Python verifiers:

1. **Ranking Rationale (`rank_rationale`):** 1–2 sentences linking the candidate's deterministic metric facts (churn, CCN, fan-in, boundary breaks, SCC membership) with the verified Stage 6 checks. Every number and backticked identifier is checked against the sent facts/slice.
2. **Validated First Refactoring Step (`first_cut_refactor`):** Structured object (`tactic`, `action`, `citations`, `target_module`) from the closed tactic list (`extract_api_facade`, `invert_dependency`, `replace_call_with_event`, `split_class`, `move_class`, `accept_as_intentional`). Verified against:
   * Interval citation check (`file == file_path`, `start_line <= end_line`, within `allowed_ranges`).
   * Deterministic tactic preconditions against facts + verified checks.
   * Number & backticked-identifier grounding in `action`.
3. **Executive Summaries (`repo_summary` & `module_summaries`):** 1 cached LLM call per repo producing a repo-level "At a glance" summary (headline + 3–4 grounded bullets) and 1–2 sentence summaries for modules with judged findings, each verified against repo KPIs, declared module names, and judged finding facts.
4. **Failure Policy:** Strip invalid citations; trigger **at most 1 retry** per candidate with the exact validation error. After retry, downgrade failing checks to `abstain`, abstain ungrounded `rank_rationale`, drop invalid `first_cut_refactor`, and drop ungrounded summary items — logging all counts in `report.json.receipt`.
5. **Deterministic Filtering Flags & Severity Annotation:**
   * Keep `stage5_rank` and all deterministic facts unchanged.
   * If `H3_JUSTIFIED_HUB == true` and all 5 structural checks (`C1`–`H2`) are `false`/`abstain` → set `justified_hub: true`.
   * Compute `severity` (`HIGH` / `MEDIUM` / `LOW`) and `failed_check_count` deterministically from the verified check verdicts as an annotation alongside `stage5_rank`.

---

## 6. Output Contract (`report.json` → UI)

```json
{
  "repo": "ls1intum/Artemis",
  "repo_summary": {
    "headline": "A 33-module dependency cycle and high boundary breakage concentrate change risk in core services.",
    "bullets": [
      "33 of 34 Java modules sit inside a single dependency cycle with 10,362 cross-module imports.",
      "`ExamService` (#1) combines mixed orchestration/DB access, layer leakage, and a monolithic method."
    ],
    "verified": true
  },
  "module_summaries": {
    "exam": "In a dependency cycle (I = 0.49); `ExamService` bypasses assessment module APIs and mixes orchestration with repository queries."
  },
  "fix_first": [
    {
      "stage5_rank": 1,
      "file": "src/main/java/de/tum/cit/aet/artemis/exam/service/ExamService.java",
      "node_id": "exam.ExamService",
      "severity": "HIGH",
      "justified_hub": false,
      "rank_rationale": "Ranked #1 because high churn and CCN 25 converge with 3 verified checks (`C1_MIXED_RESPONSIBILITY`, `C3_LAYER_LEAKAGE`, `H1_MONOLITHIC_METHOD`).",
      "first_cut_refactor": {
        "tactic": "extract_api_facade",
        "action": "Extract the per-exercise count aggregation in `getStatsForChecklist` (lines 1418-1453) and route assessment repository dependencies (lines 56-59) through the assessment service API.",
        "citations": [
          { "file": "src/.../ExamService.java", "start_line": 56, "end_line": 59 },
          { "file": "src/.../ExamService.java", "start_line": 1418, "end_line": 1453 }
        ],
        "target_module": ""
      },
      "failed_checks": [
        {
          "check_id": "C1_MIXED_RESPONSIBILITY",
          "citations": [
            { "file": "src/.../ExamService.java", "start_line": 1418, "end_line": 1453 }
          ],
          "reasoning": "Mixes per-exercise orchestration with direct repository count queries.",
          "verdict": "true"
        }
      ],
      "recommended_action": "Extract the per-exercise count aggregation in `getStatsForChecklist` (lines 1418-1453) and route assessment repository dependencies (lines 56-59) through the assessment service API."
    }
  ],
  "drift_report": null,
  "receipt": {
    "calls": 9,
    "cache_hits": 0,
    "verified_citations": 14,
    "retries": 1,
    "downgraded_to_abstain": 0,
    "verified_refactors": 8,
    "dropped_refactors": 0,
    "verified_rationales": 8,
    "abstained_rationales": 0,
    "summary_verified": true,
    "dropped_summary_items": 0
  }
}
```

*(When the optional bonus is enabled, `drift_report` contains `d1_new_cycles_delta`, `d2_cross_module_density_delta`, `d3_hotspot_churn_share`, `verdict`, and `summary`.)*

---

## 7. Budget & Performance Targets

* **API Calls:** 6–10 candidate calls (+ 1 optional drift call) = **~6–11 calls per repo** (~20–35 calls total across all 3 repos).
* **Estimated Cost:** < €1.00 per full run (well within the €150/day API budget).
* **Caching:** Hash `(task, rubric_version, model, commit_sha, file_path, slice_text)` in `~/.cache/faultline/llm/` so reruns during demo prep cost €0 and guarantee 100% repeatability.
