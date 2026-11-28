# 0007 · Module map: heaviest back-edges, banded layers, barycenter order

**Status:** Accepted · 2026-11-28

## Context

Drawing all 425 module edges (or all 168 back-edges) across 34 modules was unreadable: "too clustered".

## Decision

- Default view shows only the heaviest **12 back-edges** (42 % of upward imports); toggles for top 30 (67 %) / all, and back-edges / all edges.
- Long layers wrap into bands of at most 6 nodes; node order inside a band comes from 8 rounds of weighted barycenter sweeps.
- Edge endpoints spread across each node's top/bottom (ports); edges are vertical cubic curves, arcs within a band; arrowheads in user-space units; weights labelled.
- Hover focuses one module's edges; click pins it and opens a side panel with its role, facts and findings.

## Consequences

The map tells the one story that matters (where the layering is violated) at a glance, with the full graph one toggle away. Edges can still cross nodes; routing around nodes is a possible follow-up.
