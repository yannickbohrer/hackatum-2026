# 0003 · Import resolution rules for Java

**Status:** Accepted · 2026-11-28

## Context

The first build counted 20,559 class edges, ~6 % above the spike. The excess came from static member imports (`import static ….Constants.FOO`), which point at a member, not a type dependency the architecture rule cares about, and from nested types that didn't resolve.

## Decision

- Skip static non-wildcard imports.
- Skip package wildcards (`import a.b.*`): they name no class.
- Static wildcards (`import static a.b.C.*`) resolve by exact FQN lookup of `C`.
- All other imports resolve by longest known prefix, so `a.b.Outer.Inner` maps to the class that declares it.
- TS: resolve relative paths and `tsconfig` path aliases, trying `.ts` and `/index.ts`.

## Consequences

Counts match the spike within 2 %: 19,480 class edges, 10,362 cross-module imports, 5,407 boundary breaks. Java imports resolve at 99.65 %; TS at 86.6 % (npm packages and some barrels stay unresolved).
