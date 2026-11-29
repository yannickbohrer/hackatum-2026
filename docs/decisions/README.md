# Decision records

Short ADRs: context, decision, consequences. Add a new numbered file instead of rewriting an accepted one; mark the old one superseded.

| # | Decision | Status |
|---|---|---|
| [0001](0001-deterministic-core.md) | Deterministic core, LLM on top | Accepted |
| [0002](0002-fusion-and-scoring.md) | Two dimensions, facts fused per entity, fixed score formula | Accepted; finding/score part to be superseded by 0009 |
| [0003](0003-import-resolution.md) | Import resolution rules for Java | Accepted |
| [0004](0004-feedback-arc-set-refinement.md) | Feedback arc set: Eades–Lin–Smyth plus sifting | Accepted |
| [0005](0005-llm-backend-and-validation.md) | LLM behind `complete(prompt, schema)`, cached and validated | Accepted; citation validation refined by 0017 |
| [0006](0006-web-stack.md) | Web: Vite + React with Magic UI and Aceternity, dist committed | Accepted |
| [0007](0007-module-map-layout.md) | Module map: heaviest back-edges, banded layers, barycenter order | Superseded by 0014 |
| [0008](0008-challenge-scope.md) | Challenge scope: Nextcloud + OSM, report as app page, bonus if time, Gemini, functionality first | Accepted |
| [0009](0009-facts-findings-ranking.md) | Separate facts, findings and ranking; facts first, ranking designed later | Accepted |
| [0010](0010-top-down-components.md) | Top-down: system components first, details under verified problems; repo-only, external libs as black boxes; PoC ranking removed | Accepted |
| [0011](0011-component-identification.md) | System components: deployable units + deterministic signal fusion, measured against a reference, no LLM | Accepted (direction) |
| [0012](0012-ui-overview-and-navigation.md) | UI navigation: Graph landing, System Modules, Global KPIs, Config, and module drill-down | Accepted |
| [0013](0013-runtime-role-evidence.md) | Runtime roles from generic signals (deployment files, entry points, message-only boundaries); framework readers only verify; dev tools marked | Accepted |
| [0014](0014-graph-visualization-and-schema-scope.md) | Graph visualization (React Flow + ELKjs, breadcrumb drill-down, Focus+Context), `IMPORTS`-only edges, no DSM/co-change/worker | Accepted |
| [0015](0015-architecture-metrics-and-false-positive-filters.md) | Architecture-level metrics (Propagation Cost, Modularity Q, Instability I + SDP), false-positive filters, excluded code-level metrics | Proposed |
| [0016](0016-clustering-as-data-foundation.md) | The clustering is the data foundation of every view (Graph, Modules, KPIs, Components) | Superseded by 0018 |
| [0017](0017-llm-judge-rubric-and-verification.md) | Grounded LLM-as-a-Judge rubric, verification, and Stage 5→6 contract | Accepted |
| [0018](0018-declared-map-clustering-lens.md) | Declared structure is the map (roles → cross-tier features → modules); clustering is a lens (fused / split / misplaced with support); 3 repos | Accepted |
| [0019](0019-no-boundary-breaks.md) | No boundary breaks, architecture rules or campaigns | Accepted |
| [0020](0020-timeline.md) | Timeline: scheduled snapshot series per repo (from / until / how often), `timeline.json`, scrubber in the page | Accepted |
| [0021](0021-quality-report-judgment-robustness-drift.md) | Quality report page, judgment sentence with line check, visible robustness, drift reading | Proposed |
