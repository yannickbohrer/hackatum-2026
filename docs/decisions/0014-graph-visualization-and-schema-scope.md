# 0014 · Graph visualization, pragmatic simplifications, and schema scope

**Status:** Accepted · 2026-11-28 · Supersedes [0007](0007-module-map-layout.md) (layout approach) and refines [0012](0012-ui-overview-and-navigation.md)

## Context

With limited hackathon time remaining, the graph visualization and its backing data schema need to maximize clarity and demo impact while avoiding known layout, parsing, and scope time sinks across the three heterogeneous target repositories.

## Decision

### 1. Adopt immediately (high impact, low effort)

- **React Flow + ELKjs (`algorithm: "layered"`, `direction: "DOWN"`):** Dependencies flow top-down so cycles automatically stand out as red/magenta upward back-edges. Nodes are custom React components with metric badges.
- **Flags and source locations directly on edges:** Attach `flags: ["cycle_edge", "layer_violation"]` and `locations: [{ file, line }]` directly to `DEPENDS_ON` edges rather than emitting separate parallel edge types. This keeps both the JSON schema and frontend rendering clean while preserving exact code traceability.
- **Focus+Context on finding click:** Dim unrelated nodes and edges to `opacity: 0.12`, zoom to the affected nodes with `fitView()`, and open the code panel at the exact cited lines.
- **Aggregation invariant:** Every module-level edge is the exact sum of the underlying file-level edges. The browser renders ~15–60 nodes instead of 300k LoC, and the LLM receives compact, exact fact packets.
- **Unified diff overlay with a hard toggle (if time allows for the pre/post bonus):** No animated morphing; use a fixed `A / B / Diff` toggle on stable node positions.

### 2. Pragmatic simplifications

- **Breadcrumb drill-down instead of compound nesting (`INCLUDE_CHILDREN`):** Combining React Flow parent nodes with `elk.hierarchyHandling: "INCLUDE_CHILDREN"` frequently causes overlapping containers, broken edge anchors, and padding bugs. Instead, render the top-level 15–25 modules flat with ELK layered layout; clicking a module or finding transitions to a detail view of that module (its files plus direct neighbors) with a breadcrumb bar at the top (e.g. `All Modules > assessment`).
- **Two graph levels (`module` → `file`) instead of four:** Drop the 4-level hierarchy (`System → Container → Package → File`), which is hard to normalize across three different stacks. Keep `module` and `file` levels, plus an optional `Backend / Frontend` filter.
- **`IMPORTS` only (no `EXTENDS` / `IMPLEMENTS` / `CALLS`):** Cross-file `CALLS` resolution requires type resolution. Pure `IMPORTS` extraction with Tree-sitter captures ~90% of coupling, cycles, and layer violations at a fraction of the cost.
- **Minimal lenses:** Show structure plus cycles/violations by default, with at most one optional toggle for **Hotspots** (node color = churn × complexity).

### 3. Explicitly out of scope (cut)

- **DSM matrix tab:** Too much custom D3/Canvas effort for a secondary tab unlikely to be shown in a short demo.
- **`CO_CHANGES` edges:** Computing noise-free pairwise commit correlations (filtering out bulk formatting commits) is costly and bloats the graph. Per-file churn from `git log --numstat` is sufficient.
- **Web Worker for ELKjs:** With 20–150 aggregated nodes, ELKjs completes in under 100 ms on the main thread; no worker setup is needed.

### 4. JSON schema implications

- Remove `CO_CHANGES` edges.
- Restrict `level` to `"module" | "file"`.
- Store `flags` and `locations` directly on `DEPENDS_ON` edges.
- Keep the `findings` array in the same JSON payload.

## Consequences

- Graph layout moves from hand-rolled banded SVG layout ([0007](0007-module-map-layout.md)) to React Flow + ELKjs running on the main thread.
- The frontend avoids compound-node layout bugs by using flat layered views with breadcrumb drill-down ([0012](0012-ui-overview-and-navigation.md)).
- The analyzer only needs Tree-sitter `IMPORTS` edges and `git log --numstat` file churn, keeping extraction fast and consistent across Java, PHP, Ruby, and JS/TS.
- Any existing DSM view or co-change edge generation is dropped from the MVP scope.

