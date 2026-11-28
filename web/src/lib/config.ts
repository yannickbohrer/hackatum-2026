import type { Dimension, Finding, Report, UiConfig } from "@/types"

export const REPOS = ["artemis", "nextcloud", "openstreetmap"] as const

export const DIMENSION_OPTIONS = [
  ["coupling", "Coupling & Cycles"],
  ["change_risk", "Change Hotspots"],
  ["code_smells", "Code Smells"],
  ["hidden_coupling", "Hidden Coupling"],
] as const satisfies readonly (readonly [Dimension, string])[]

export const DEFAULT_CONFIG: UiConfig = {
  repo: "artemis",
  customRepoUrl: "",
  timelineMode: "date_range",
  startDate: "2025-03-01",
  endDate: "2026-03-01",
  lastCommits: 100,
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
