import type { Dimension, Finding, Report, UiConfig } from "@/types"

/** The ranked lists hold at most 50 files per dimension (3 dimensions, files overlap: ~100 unique on Artemis). */
export const EVAL_ALL_ESTIMATE = 100
export const EVAL_MAX = 150
const LLM_CONCURRENCY = 4 // explain.py judges 4 files in parallel
const LLM_SECONDS_PER_CALL = 8 // rough: one structured call on a ~300-line slice, plus the odd retry

/** Rough LLM wall time for judging `n` uncached files (0 = all). Cached files are instant. */
export function estimateEvalSeconds(n: number): number {
  const files = n === 0 ? EVAL_ALL_ESTIMATE : n
  return Math.ceil(files / LLM_CONCURRENCY) * LLM_SECONDS_PER_CALL + 5
}

export function formatDuration(seconds: number): string {
  if (seconds < 90) return `${Math.round(seconds / 5) * 5} s`
  return `${Math.round(seconds / 60)} min`
}

export const REPOS = ["artemis", "nextcloud", "openstreetmap"] as const

export const DIMENSION_OPTIONS = [
  ["coupling", "Coupling & Cycles"],
  ["change_risk", "Change Hotspots"],
  ["code_smells", "Code Smells"],
  ["hidden_coupling", "Hidden Coupling"],
] as const satisfies readonly (readonly [Dimension, string])[]

export function dimensionLabel(dim: Dimension): string {
  return DIMENSION_OPTIONS.find(([d]) => d === dim)?.[1] ?? dim
}

export const DEFAULT_CONFIG: UiConfig = {
  repo: "artemis",
  customRepoUrl: "",
  timelineMode: "date_range",
  startDate: "2025-03-01",
  endDate: "2026-03-01",
  lastCommits: 100,
  evalTop: 12,
  edgeMode: "back",
  edgeLimit: 12,
  minEdgeWeight: 1,
  cycleOnly: false,
  hideIsolated: false,
  showHealthyNodes: false,
  artifactFilter: "all",
  activeDimension: "coupling",
  dimensionFilter: "all",
  showDismissedHubs: false,
}

export function getFindingsForDimension(report: Report, dim: Dimension): Finding[] {
  const ranked = report.dimension_rankings?.[dim]
  if (Array.isArray(ranked)) return ranked
  if (dim === "code_smells" || dim === "hidden_coupling") return []
  return report.findings.filter((f) => f.dimension === dim)
}

export function formatTimelineSummary(cfg: UiConfig): string {
  return cfg.timelineMode === "date_range"
    ? `${cfg.startDate || "start"} → ${cfg.endDate || "end"}`
    : `Last ${cfg.lastCommits} commits`
}

export function isGraphFiltered(cfg: UiConfig): boolean {
  return (
    cfg.edgeMode !== DEFAULT_CONFIG.edgeMode ||
    cfg.edgeLimit !== DEFAULT_CONFIG.edgeLimit ||
    cfg.minEdgeWeight !== DEFAULT_CONFIG.minEdgeWeight ||
    cfg.cycleOnly !== DEFAULT_CONFIG.cycleOnly ||
    cfg.hideIsolated !== DEFAULT_CONFIG.hideIsolated ||
    cfg.showHealthyNodes !== DEFAULT_CONFIG.showHealthyNodes ||
    cfg.artifactFilter !== DEFAULT_CONFIG.artifactFilter
  )
}
