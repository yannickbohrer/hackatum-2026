import { useEffect, useState } from "react"
import { motion } from "motion/react"
import { ChevronLeft, Moon, Sun } from "lucide-react"

import { Check24Logo } from "@/components/Check24Logo"
import { Button } from "@/components/ui/button"
import { DEFAULT_CONFIG, formatTimelineSummary, isConfigModified } from "@/lib/config"
import { cn } from "@/lib/utils"
import type { Report, UiConfig } from "@/types"
import { ConfigView } from "@/views/ConfigView"
import { ComponentsView } from "@/views/Components"
import { GlobalKpis } from "@/views/GlobalKpis"
import { GraphView } from "@/views/GraphView"
import { ModuleDetail } from "@/views/ModuleDetail"
import { StartView } from "@/views/StartView"
import { SystemModules } from "@/views/SystemModules"

const VIEWS = [
  { id: "graph", label: "Graph" },
  { id: "sm", label: "Modules" },
  { id: "kpis", label: "Global KPIs" },
  { id: "components", label: "Components" },
  { id: "config", label: "Config" },
] as const
export type View = (typeof VIEWS)[number]["id"]

const VIEW_LABELS: Record<View, string> = {
  graph: "graph",
  sm: "modules",
  kpis: "global KPIs",
  components: "components",
  config: "config",
}

export interface PastRun {
  id: string
  repo: string
  sha: string
  committed_at: string
  window?: { from: string; to: string }
  url?: string
  report?: Report
}

export default function App() {
  const [theme, setTheme] = useState<"light" | "dark">(() =>
    typeof window !== "undefined" && localStorage.getItem("faultline-theme") === "dark" ? "dark" : "light",
  )
  const [report, setReport] = useState<Report | null>(null)
  const [view, setView] = useState<View>("graph")
  const [selectedModule, setSelectedModule] = useState<string | null>(null)
  const [selectedFindingId, setSelectedFindingId] = useState<string | null>(null)
  const [config, setConfig] = useState<UiConfig>(DEFAULT_CONFIG)
  const [snapshotIndex, setSnapshotIndex] = useState(0)
  const [analyzing, setAnalyzing] = useState(false)
  const [analysisStatus, setAnalysisStatus] = useState<string | null>(null)
  const [pastRuns, setPastRuns] = useState<PastRun[]>([])
  const [loadingRuns, setLoadingRuns] = useState(true)
  const [activeRunId, setActiveRunId] = useState<string | null>(null)

  useEffect(() => {
    document.documentElement.classList.toggle("dark", theme === "dark")
    localStorage.setItem("faultline-theme", theme)
  }, [theme])

  const upsertRun = (run: PastRun) => {
    setPastRuns((prev) => {
      if (prev.some((x) => x.id === run.id)) return prev
      return [run, ...prev]
    })
  }

  const applyReport = (r: Report, runId?: string) => {
    const id = runId ?? `${r.repo.name}@${r.repo.sha.slice(0, 10)}`
    setReport(r)
    setActiveRunId(id)
    setView("graph")
    setSelectedModule(null)
    setSelectedFindingId(null)
    setConfig((prev) => ({
      ...prev,
      repo: r.repo.name,
      startDate: r.window.from.slice(0, 10),
      endDate: r.window.to.slice(0, 10),
    }))
    setSnapshotIndex(r.snapshots && r.snapshots.length > 0 ? r.snapshots.length - 1 : 0)
    upsertRun({ id, repo: r.repo.name, sha: r.repo.sha, committed_at: r.repo.committed_at, window: r.window, report: r })
    return r
  }

  // Discover available runs without auto-opening one
  useEffect(() => {
    let active = true
    const discover = async () => {
      const discovered: PastRun[] = []

      try {
        const res = await fetch("/api/runs")
        if (res.ok) {
          const list = await res.json()
          if (Array.isArray(list)) discovered.push(...list)
        }
      } catch {
        // No local backend server attached
      }

      try {
        const res = await fetch(`report.json?t=${Date.now()}`)
        if (res.ok) {
          const r = (await res.json()) as Report
          if (r?.repo && Array.isArray(r.modules)) {
            const id = `${r.repo.name}@${r.repo.sha.slice(0, 10)}`
            if (!discovered.some((x) => x.id === id)) {
              discovered.unshift({
                id,
                repo: r.repo.name,
                sha: r.repo.sha,
                committed_at: r.repo.committed_at,
                window: r.window,
                report: r,
              })
            }
          }
        }
      } catch {
        // No default report.json present
      }

      if (active) {
        setPastRuns((prev) => {
          const seen = new Set(prev.map((x) => x.id))
          return [...prev, ...discovered.filter((x) => !seen.has(x.id))]
        })
        setLoadingRuns(false)
      }
    }
    discover()
    return () => {
      active = false
    }
  }, [])

  const loadPastRun = async (run: PastRun) => {
    setAnalysisStatus(null)
    if (run.report) {
      applyReport(run.report, run.id)
      return
    }
    try {
      const res = await fetch(run.url ?? `/api/runs/${encodeURIComponent(run.id)}`)
      if (!res.ok) throw new Error(`HTTP ${res.status}`)
      const r = (await res.json()) as Report
      applyReport(r, run.id)
    } catch (e) {
      setAnalysisStatus(`Could not load run ${run.id}: ${String(e)}`)
    }
  }

  const loadReportFile = async (file: File) => {
    try {
      const parsed = JSON.parse(await file.text()) as Report
      if (!parsed?.repo || !Array.isArray(parsed.modules)) {
        throw new Error("Invalid report.json format")
      }
      const id = `${parsed.repo.name}@${parsed.repo.sha.slice(0, 10)}:${file.name}`
      applyReport(parsed, id)
      setAnalysisStatus(null)
    } catch (e) {
      setAnalysisStatus(`Failed to load ${file.name}: ${String(e)}`)
    }
  }

  const runAnalysis = async () => {
    setAnalyzing(true)
    setAnalysisStatus(null)
    const payload = {
      repo: config.repo,
      timeline:
        config.timelineMode === "date_range"
          ? { mode: "date_range", start: config.startDate, end: config.endDate }
          : { mode: "commits", count: config.lastCommits },
    }
    try {
      const res = await fetch("/api/analyze", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      })
      if (!res.ok) {
        throw new Error(`HTTP ${res.status}`)
      }
      const next = (await fetch(`report.json?t=${Date.now()}`).then((r) => r.json())) as Report
      applyReport(next)
      setAnalysisStatus(`Analysis complete for ${config.repo} (${formatTimelineSummary(config)}).`)
    } catch {
      setAnalysisStatus(
        `No local analysis server at /api/analyze. Queued config: ${config.repo} · ${formatTimelineSummary(config)}`,
      )
      if (report) {
        setView("config")
        setSelectedModule(null)
      }
    } finally {
      setAnalyzing(false)
    }
  }

  const openModule = (name: string, findingId?: string) => {
    setSelectedModule(name)
    setSelectedFindingId(findingId ?? null)
    history.replaceState(null, "", `#${findingId ?? name}`)
  }

  const switchView = (next: View) => {
    setView(next)
    setSelectedModule(null)
    setSelectedFindingId(null)
    history.replaceState(null, "", " ")
  }

  const goHome = () => {
    setReport(null)
    setActiveRunId(null)
    setSelectedModule(null)
    setSelectedFindingId(null)
    setAnalysisStatus(null)
    history.replaceState(null, "", " ")
  }

  const updateConfig = (patch: Partial<UiConfig>) => setConfig((prev) => ({ ...prev, ...patch }))
  const configModified = isConfigModified(config)

  return (
    <div className="min-h-screen bg-background text-foreground">
      <header className="sticky top-0 z-40 border-b border-masthead-border bg-masthead text-white">
        <div className="mx-auto flex max-w-[1440px] flex-wrap items-center gap-x-6 gap-y-2 px-4 py-2.5 sm:px-6 md:h-14 md:flex-nowrap md:py-0">
          <div className="flex min-w-0 items-center gap-3">
            <button
              type="button"
              onClick={goHome}
              aria-label="The-Quality-Fortress home"
              className="flex items-center gap-3 rounded-md text-left transition-opacity hover:opacity-90"
            >
              <Check24Logo className="h-5 w-auto shrink-0 text-white" />
              <span className="h-4 w-px bg-white/25" aria-hidden="true" />
              <span className="hidden text-sm font-semibold tracking-tight sm:inline">The-Quality-Fortress</span>
            </button>
            {report && (
              <Button
                variant="ghost"
                size="xs"
                onClick={goHome}
                title="Switch run"
                className="border-white/20 bg-white/10 font-mono text-white/85 hover:bg-white/20 hover:text-white"
              >
                <ChevronLeft />
                {report.repo.name}
              </Button>
            )}
          </div>

          <div className="ml-auto flex items-center gap-2 md:order-last">
            <Button
              variant="ghost"
              size="icon"
              onClick={() => setTheme((t) => (t === "dark" ? "light" : "dark"))}
              aria-label={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
              className="text-white/85 hover:bg-white/15 hover:text-white dark:hover:bg-white/10"
            >
              {theme === "dark" ? <Sun /> : <Moon />}
            </Button>
          </div>

          {report && (
            <nav
              aria-label="Primary navigation"
              className="-mx-1 flex w-full items-center gap-1 overflow-x-auto px-1 md:mx-auto md:w-auto"
            >
              {VIEWS.map((v) => {
                const active = view === v.id
                const current = active && !selectedModule
                return (
                  <button
                    key={v.id}
                    type="button"
                    aria-current={current ? "page" : undefined}
                    onClick={() => switchView(v.id)}
                    className={cn(
                      "relative shrink-0 rounded-md px-3 py-1.5 text-xs font-semibold transition-colors",
                      active ? "text-masthead" : "text-white/80 hover:bg-white/10 hover:text-white",
                    )}
                  >
                    {active && (
                      <motion.span
                        layoutId="nav-pill"
                        className={cn("absolute inset-0 rounded-md bg-white", !current && "bg-white/85")}
                        transition={{ type: "spring", bounce: 0.15, duration: 0.35 }}
                      />
                    )}
                    <span className="relative inline-flex items-center gap-1.5">
                      {v.label}
                      {v.id === "config" && configModified && (
                        <span
                          aria-label="modified"
                          className={cn("size-1.5 rounded-full", active ? "bg-masthead" : "bg-sky-300")}
                        />
                      )}
                    </span>
                  </button>
                )
              })}
            </nav>
          )}
        </div>
      </header>

      <main className="mx-auto max-w-[1440px] px-4 py-6 sm:px-6">
        {!report ? (
          <StartView
            config={config}
            onConfigChange={updateConfig}
            onRunAnalysis={runAnalysis}
            analyzing={analyzing}
            analysisStatus={analysisStatus}
            pastRuns={pastRuns}
            loadingRuns={loadingRuns}
            onSelectRun={loadPastRun}
            onLoadReportFile={loadReportFile}
          />
        ) : selectedModule ? (
          <ModuleDetail
            key={`${selectedModule}:${selectedFindingId ?? ""}`}
            report={report}
            moduleName={selectedModule}
            initialFindingId={selectedFindingId}
            config={config}
            backLabel={VIEW_LABELS[view]}
            onBack={() => {
              setSelectedModule(null)
              setSelectedFindingId(null)
            }}
            onSelectModule={(name) => openModule(name)}
          />
        ) : (
          <>
            {view === "graph" && (
              <GraphView
                report={report}
                config={config}
                onConfigChange={updateConfig}
                onSelectModule={(name) => openModule(name)}
                onOpenConfig={() => switchView("config")}
                snapshotIndex={snapshotIndex}
                onSnapshotChange={setSnapshotIndex}
              />
            )}
            {view === "sm" && <SystemModules report={report} config={config} onSelectModule={(name) => openModule(name)} />}
            {view === "kpis" && <GlobalKpis report={report} config={config} onSelectModule={openModule} />}
            {view === "components" && <ComponentsView report={report} onSelectModule={(name) => openModule(name)} />}
            {view === "config" && (
              <ConfigView
                report={report}
                config={config}
                onChange={updateConfig}
                onReset={() => setConfig((prev) => ({ ...DEFAULT_CONFIG, repo: prev.repo, startDate: prev.startDate, endDate: prev.endDate }))}
                onRunAnalysis={runAnalysis}
                analyzing={analyzing}
                analysisStatus={analysisStatus}
                pastRuns={pastRuns}
                activeRunId={activeRunId}
                onSelectRun={loadPastRun}
                onLoadReportFile={loadReportFile}
              />
            )}
          </>
        )}
      </main>
    </div>
  )
}
