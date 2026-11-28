# 0010 · Top-down: system components first, implementation detail only under verified problems; repo-only analysis

**Status:** Accepted · 2026-11-28

## Context

The PoC is bottom-up. It starts from classes, files and imports, and the page shows modules, classes and DSMs side by side. The challenge wants a newcomer to see "the main modules and how they connect within minutes" (understandability) and to click from a finding to the graph and code behind it (traceability). The team discussed how deep the tool should go and what it should analyse.

## Decision

**Top-down.**
- The first semantic level is a high-level overview of the project made of **system components only**. In a web shop these would be `UserService`, `PaymentService`, `InventoryService` … The architecture is shown as these components and the connections between them.
- Implementation specifics come only **beneath verified problems**. For example: which concrete classes, imports, `@GetMapping` endpoints or client HTTP calls make up a problematic connection. The user drills down from an issue to those details.
- Implementation-level links (e.g. client HTTP call → Spring endpoint) are still extracted as facts. They serve as evidence under issues, not as top-level structure.

**Repo-only analysis.**
- The tool analyses exclusively what is contained in the analysed repo. It does not follow dependencies recursively.
- External libraries (e.g. a UI component library, frameworks) are **black boxes**. The tool records that a component depends on the library, but does not analyse the library itself.
- A library whose source is **in the repo** is analysed like any other code. In Artemis, `packages/tum-aet-ui` (published as `@tumaet/ui-angular`) is analysed. Black boxes are only what lies outside the repo.
- **Non-product code is disregarded for now:** tests, supporting scripts, the documentation site, exercise templates.

**Also decided in the same round:**
- The PoC ranking (percentiles, p90 convergence, score; [0002](0002-fusion-and-scoring.md)) is **removed now**, not kept as an interim. See [0009](0009-facts-findings-ranking.md).
- Angular `.html` templates are parsed, so that component members used only from a template are counted (needed for LCOM4 on components).
- The existing web UI is ignored. It will be overhauled entirely later, so the focus is on data and underlying functionality.

## Consequences

- The model needs a **component level** above today's modules, classes and files. How system components are identified is still open: there is no generic definition. Research on existing tools is in [`../research/component-identification.md`](../research/component-identification.md).
- `analysis.json` loses `score`, `rank`, `convergence` and the percentile-based finding list. `explain` and the web page depend on them and must be adapted.
- Dependencies on external packages (npm, Maven/Gradle, Composer, gems) become facts of the form "component X depends on library Y". Their internals are never analysed.
