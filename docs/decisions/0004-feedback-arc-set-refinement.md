# 0004 · Feedback arc set: Eades–Lin–Smyth plus sifting

**Status:** Accepted · 2026-11-28

## Context

33 of Artemis' 34 modules form one strongly connected component, so "is in a cycle" says nothing. The plan picks the few upward back-edges whose removal breaks the cycles, using the Eades–Lin–Smyth (ELS) greedy heuristic. In the harness, ELS alone reversed the heavier `billing → orders` edge instead of the planted `core → billing` upward import, so the mutant wasn't caught.

## Decision

After ELS, run a deterministic sifting pass: move each node to the position in the order that minimises the total weight of back-edges, only on strict improvement, earliest best position, nodes in sorted order, repeated until a pass changes nothing (at most 20 passes). Back-edges are the edges pointing against the final order. Layers come from longest path on the remaining DAG.

## Consequences

- The upward-import mutant is caught; the harness passes 3/3.
- Artemis: 168 back-edges out of 425 module edges. The heaviest 12 carry 42 % of the upward imports, the heaviest 30 carry 67 % (used by the module map, 0007).
