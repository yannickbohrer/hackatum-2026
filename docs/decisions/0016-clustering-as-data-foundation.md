# 0016 · The clustering is the data foundation of every view

**Status:** Superseded by [0018](0018-declared-map-clustering-lens.md) · 2026-11-28 · Builds on [0010](0010-top-down-components.md), [0011](0011-component-identification.md); affects [0012](0012-ui-overview-and-navigation.md), [0014](0014-graph-visualization-and-schema-scope.md)

## Context

The clustering (`components.py`) produced system components, but only the Components view showed them. Graph, Modules, module detail and Global KPIs still used the declared packages (Artemis's 34 top-level Java packages). The app showed two different pictures of the same system.

## Decision

- **The whole app uses one data foundation: the system components from the clustering.** `analysis.json › components.graph` holds the component-level graph facts:
  - nodes: size, fan-in/out, exposure, boundary breaks, cycle membership, layer, top classes;
  - edges: aggregated imports with data-only / utility / behaviour counts, plus client → server REST edges (`kind: "rest"`);
  - SCCs and the feedback arc set on import edges, and layers on imports + REST;
  - boundary-break campaigns per component;
  - the entity → component map.
- `faultline report` builds `modules`, `module_edges`, `dsm`, `campaigns`, `counts` and the (mock) findings from that graph. `report.foundation = "components"` says so. The declared packages stay available as `report.declared_modules` for comparison.
- Components of the web client carry the suffix ` (web)`, because server and client often share folder names (e.g. `exercise` and `exercise (web)`).
- A repo without clustered artifacts falls back to declared packages (`foundation = "declared_modules"`).

## Consequences

- Graph, Modules, module detail, Global KPIs and Components show the same components. On Artemis: 34 components (20 server + 14 web), largest cycle 17, 174 back-edges, 4,339 boundary breaks.
- ADR 0014's "module" level is now the component level. The schema keeps the `modules` / `module_edges` names so the frontend works unchanged.
- Clustering parameters (Louvain resolution 1.0) are provisional, and so are the component names, which come from the dominant folder; a clustering split shows up as e.g. `notification#2`.
