import type { UiConfig } from "@/types"

export const REPOS = ["artemis", "nextcloud", "openstreetmap"] as const

export const DEFAULT_CONFIG: UiConfig = {
  repo: "artemis",
  timelineMode: "date_range",
  startDate: "2025-03-01",
  endDate: "2026-03-01",
  lastCommits: 100,
  edgeMode: "back",
  edgeLimit: 12,
  minEdgeWeight: 1,
  cycleOnly: false,
  hideIsolated: false,
  artifactFilter: "all",
  dimensionFilter: "all",
  showDismissedHubs: false,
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
    cfg.artifactFilter !== DEFAULT_CONFIG.artifactFilter
  )
}
