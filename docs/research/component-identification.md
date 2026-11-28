# Identifying system components: existing tools

Date: 2026-11-28 · Context: [ADR 0010](../decisions/0010-top-down-components.md). The tool is top-down and starts from system components, but there is no generic definition of a component. Question: is there a tool that identifies system components in a repo that we can use?

## Requirements a tool has to meet

From AGENTS.md and ADRs 0008–0010:

| # | Requirement | Source |
|---|---|---|
| R1 | Deterministic: same SHA gives the same components. Facts never depend on an LLM | Invariants |
| R2 | Java, TypeScript (+ Angular HTML), PHP, Ruby, and links across languages | 0008, holistic requirement |
| R3 | Scales to Artemis (~720k LOC analysed) and Nextcloud | Challenge |
| R4 | Repo-only; external libraries are black boxes | 0010 |
| R5 | Top-down: components first, drill-down to code under problems | 0010 |

## Candidates

All details come from web search summaries (papers, PyPI and READMEs as indexed). None of the tools has been installed or run yet.

| Tool | How it finds components | R1 | R2 | Notes |
|---|---|---|---|---|
| [CodeBoarding](https://pypi.org/project/codeboarding/) | Static analysis (control flow), then an **LLM agent groups** code into components. Mermaid diagrams, drill-down via `--depth-level` | ❌ LLM decides the grouping | Python, TS, JS, Java, Go, PHP (sources disagree); **no Ruby** | Closest to our top-down idea, but the grouping comes from an LLM, which breaks R1 |
| [ARCADE](https://jgarcia.ics.uci.edu/wp-content/uploads/arcade_fse20demo.pdf) (incl. ACDC, Bunch, WCA, LIMBO, ARC) | Academic workbench bundling ~8–10 clustering techniques | ✅ mostly | C/C++, Java; some for C#, Python | Code on Bitbucket; maintenance unclear. In the largest comparison ([Lutellier et al., TSE'17](https://www.cs.purdue.edu/homes/lintan/publications/archrec-tse17.pdf)), overall accuracy is low and only ACDC reliably beat k-means |
| [SARIF](https://arxiv.org/abs/2311.04643) (FSE'23) | **Fuses dependencies, code text and folder structure** | ✅ | C, C++, Java | Reports +36% over the best baselines on 9 systems with known architectures. Research artifact (anonymous GitHub repo) |
| [Emerge](https://pypi.org/project/emerge-viz/) | Dependency graph plus Louvain modularity clusters, with post-processing for stable colours | ⚠️ Louvain needs a fixed seed and order | Several languages (not verified per language) | MIT. A visualisation tool, not component naming |
| [ArchAgent](https://arxiv.org/abs/2601.13007) (2026) | Static analysis + code segmentation + **LLM synthesis** | ❌ | Not checked | Research prototype |
| Softwarenaut (Moose) | Interactive, human-guided exploration | n/a | Via Moose importers | Manual, not automatic |

## Findings

1. **No turnkey tool meets all requirements.** The tools close to our top-down idea (CodeBoarding, ArchAgent) let an LLM decide the components, which breaks R1. The deterministic ones (ARCADE, SARIF) are research tools for C/C++/Java with no PHP or Ruby support.
2. **Fully automatic recovery is inaccurate** according to the biggest independent evaluation ([Lutellier et al.](https://www.cs.purdue.edu/homes/lintan/publications/archrec-icse15.pdf)). Any component proposal should be explainable and correctable.
3. **Combining signals works best.** SARIF combines dependencies, code text and folder structure, and a later LLM refinement ([SemRef](https://arxiv.org/pdf/2607.23774)) improves on it further. Folder and package structure is a strong signal in itself.

## Possible approach

Proposal only, not decided. A deterministic component identification of our own that combines signals, as SARIF does:

1. **Deployables** from build manifests (`build.gradle`, `package.json`, `composer.json`, `Gemfile`, Dockerfiles). These give the top level, e.g. server, web client, build agent, UI library. In C4 terms these are containers.
2. **Candidate components** from folder and package structure, e.g. Artemis server modules and client feature folders.
3. **Validation from dependencies:** clustering (Leiden or Louvain with a fixed seed and sorted input, or ACDC-like patterns) shows where folders don't match the real dependencies (merge, split, misplaced code).
4. **Links across languages:** client HTTP calls matched to server endpoints, used to tie client folders to server modules.
5. **LLM only for names and descriptions** of the components found. That is allowed: the LLM adds prose and decides nothing.

Open questions for the team: should we evaluate SARIF or ARCADE on the Artemis Java part as a reference before building our own, and is CodeBoarding worth trying only as a qualitative comparison?
