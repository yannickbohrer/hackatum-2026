import type { Module, UiConfig } from "@/types"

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
  dimensionFilter: "all",
  highBreaksThreshold: 50,
  highExposureThreshold: 40,
  highFanInThreshold: 12,
}

export function moduleAlerts(m: Module, cfg: UiConfig): string[] {
  const alerts: string[] = []
  if (m.boundary_breaks_in >= cfg.highBreaksThreshold) {
    alerts.push(`${m.boundary_breaks_in} breaks ≥ ${cfg.highBreaksThreshold}`)
  }
  const expPct = Math.round(m.exposure * 100)
  if (expPct >= cfg.highExposureThreshold) {
    alerts.push(`${expPct}% exposure ≥ ${cfg.highExposureThreshold}%`)
  }
  if (m.fan_in_modules >= cfg.highFanInThreshold) {
    alerts.push(`fan-in ${m.fan_in_modules} ≥ ${cfg.highFanInThreshold}`)
  }
  return alerts
}

export function formatTimelineSummary(cfg: UiConfig): string {
  return cfg.timelineMode === "date_range"
    ? `${cfg.startDate || "start"} → ${cfg.endDate || "end"}`
    : `Last ${cfg.lastCommits} commits`
}

export function isConfigModified(cfg: UiConfig): boolean {
  return (
    cfg.edgeMode !== DEFAULT_CONFIG.edgeMode ||
    cfg.edgeLimit !== DEFAULT_CONFIG.edgeLimit ||
    cfg.minEdgeWeight !== DEFAULT_CONFIG.minEdgeWeight ||
    cfg.cycleOnly !== DEFAULT_CONFIG.cycleOnly ||
    cfg.hideIsolated !== DEFAULT_CONFIG.hideIsolated ||
    cfg.dimensionFilter !== DEFAULT_CONFIG.dimensionFilter ||
    cfg.highBreaksThreshold !== DEFAULT_CONFIG.highBreaksThreshold ||
    cfg.highExposureThreshold !== DEFAULT_CONFIG.highExposureThreshold ||
    cfg.highFanInThreshold !== DEFAULT_CONFIG.highFanInThreshold
  )
}
