import { useEffect, useState } from "react"
import { motion } from "motion/react"
import { Loader2, Moon, Play, Sun } from "lucide-react"

import { DEFAULT_CONFIG, formatTimelineSummary, isConfigModified } from "@/lib/config"
import { cn } from "@/lib/utils"
import type { Report, UiConfig } from "@/types"
import { ConfigView } from "@/views/ConfigView"
import { GlobalKpis } from "@/views/GlobalKpis"
import { GraphView } from "@/views/GraphView"
import { ModuleDetail } from "@/views/ModuleDetail"
import { SystemModules } from "@/views/SystemModules"

const VIEWS = [
  { id: "graph", label: "Graph" },
  { id: "sm", label: "SM", title: "System Modules" },
  { id: "kpis", label: "Global KPIs" },
  { id: "config", label: "Config" },
] as const
export type View = (typeof VIEWS)[number]["id"]

const VIEW_LABELS: Record<View, string> = {
  graph: "Graph",
  sm: "System Modules",
  kpis: "Global KPIs",
  config: "Config",
}

export interface PastRun {
  id: string
  repo: string
  sha: string
  committed_at: string
  url?: string
  report?: Report
}

export default function App() {
  const [theme, setTheme] = useState<"light" | "dark">(() =>
    typeof window !== "undefined" && localStorage.getItem("faultline-theme") === "dark" ? "dark" : "light",
  )
  const [report, setReport] = useState<Report | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [view, setView] = useState<View>("graph")
  const [selectedModule, setSelectedModule] = useState<string | null>(null)
  const [selectedFindingId, setSelectedFindingId] = useState<string | null>(null)
  const [config, setConfig] = useState<UiConfig>(DEFAULT_CONFIG)
  const [snapshotIndex, setSnapshotIndex] = useState(0)
  const [analyzing, setAnalyzing] = useState(false)
  const [analysisStatus, setAnalysisStatus] = useState<string | null>(null)
  const [pastRuns, setPastRuns] = useState<PastRun[]>([])
  const [activeRunId, setActiveRunId] = useState<string | null>(null)

  useEffect(() => {
    document.documentElement.classList.toggle("dark", theme === "dark")
    localStorage.setItem("faultline-theme", theme)
  }, [theme])

  const applyReport = (r: Report, runId?: string) => {
    const id = runId ?? `${r.repo.name}@${r.repo.sha.slice(0, 10)}`
    setReport(r)
    setActiveRunId(id)
    setConfig((prev) => ({
      ...prev,
      repo: r.repo.name,
      startDate: r.window.from.slice(0, 10),
      endDate: r.window.to.slice(0, 10),
    }))
    setSnapshotIndex(r.snapshots && r.snapshots.length > 0 ? r.snapshots.length - 1 : 0)
    setPastRuns((prev) => {
      if (prev.some((x) => x.id === id)) return prev
      return [{ id, repo: r.repo.name, sha: r.repo.sha, committed_at: r.repo.committed_at, report: r }, ...prev]
    })
    return r
  }

  const loadReport = (url = `report.json?t=${Date.now()}`, runId?: string) =>
    fetch(url)
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))))
      .then((r: Report) => applyReport(r, runId))

  useEffect(() => {
    loadReport()
      .then((r) => {
        const fromHash = location.hash.slice(1)
        if (!fromHash) return
        const byMod = r.modules.find((m) => m.name === fromHash)
        if (byMod) {
          setSelectedModule(byMod.name)
          return
        }
        const byFinding = r.findings.find((f) => f.id === fromHash)
        if (byFinding) {
          setSelectedModule(byFinding.entity.module)
          setSelectedFindingId(byFinding.id)
        }
      })
      .catch((e) => setError(String(e)))

    fetch("/api/runs")
      .then((r) => (r.ok ? r.json() : null))
      .then((list: PastRun[] | null) => {
        if (!Array.isArray(list)) return
        setPastRuns((prev) => {
          const seen = new Set(prev.map((x) => x.id))
          return [...prev, ...list.filter((x) => !seen.has(x.id))]
        })
      })
      .catch(() => {})
  }, [])

  const loadPastRun = async (run: PastRun) => {
    setSelectedModule(null)
    setSelectedFindingId(null)
    if (run.report) {
      applyReport(run.report, run.id)
      setAnalysisStatus(`Loaded run ${run.repo} @ ${run.sha.slice(0, 10)}.`)
      return
    }
    try {
      await loadReport(run.url ?? `/api/runs/${encodeURIComponent(run.id)}`, run.id)
      setAnalysisStatus(`Loaded run ${run.repo} @ ${run.sha.slice(0, 10)}.`)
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
      setSelectedModule(null)
      setSelectedFindingId(null)
      setAnalysisStatus(`Loaded ${file.name} (${parsed.repo.name} @ ${parsed.repo.sha.slice(0, 10)}).`)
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
      await loadReport()
      setAnalysisStatus(`Analysis complete for ${config.repo} (${formatTimelineSummary(config)}).`)
    } catch {
      setAnalysisStatus(
        `No local analysis server at /api/analyze. Queued config: ${config.repo} · ${formatTimelineSummary(config)}`,
      )
      setView("config")
      setSelectedModule(null)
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

  const updateConfig = (patch: Partial<UiConfig>) => setConfig((prev) => ({ ...prev, ...patch }))
  const configModified = isConfigModified(config)

  if (error)
    return (
      <div className="grid min-h-screen place-items-center p-8 text-center text-sm text-muted-foreground">
        <div>
          <p className="text-foreground">Could not load report.json ({error}).</p>
          <p className="mt-1">Run `faultline web artemis --serve` or start the analysis server.</p>
        </div>
      </div>
    )
  if (!report) return <div className="grid min-h-screen place-items-center text-sm text-muted-foreground">Loading…</div>

  return (
    <div className="min-h-screen bg-background text-foreground">
      <header className="sticky top-0 z-40 border-b border-border bg-background/90 backdrop-blur-md">
        <div className="mx-auto flex h-14 max-w-[1440px] items-center justify-between gap-4 px-6">
          <button onClick={() => switchView("graph")} className="flex items-baseline gap-2.5 text-left">
            <span className="text-base font-semibold tracking-tight">The-Quality-Fortress</span>
            <span className="font-mono text-xs text-muted-foreground">{report.repo.name}</span>
          </button>

          <nav className="flex items-center gap-1" aria-label="Primary navigation">
            {VIEWS.map((v) => {
              const active = view === v.id && !selectedModule
              return (
                <button
                  key={v.id}
                  title={"title" in v ? v.title : v.label}
                  onClick={() => switchView(v.id)}
                  className={cn(
                    "relative rounded-md px-3 py-1.5 text-xs font-medium transition-colors",
                    active ? "text-primary-foreground" : "text-muted-foreground hover:text-foreground",
                  )}
                >
                  {active && (
                    <motion.span
                      layoutId="nav-pill"
                      className="absolute inset-0 rounded-md bg-primary"
                      transition={{ type: "spring", bounce: 0.15, duration: 0.35 }}
                    />
                  )}
                  <span className="relative inline-flex items-center gap-1.5">
                    {v.label}
                    {v.id === "config" && configModified && <span className="size-1.5 rounded-full bg-indigo-500 dark:bg-indigo-400" />}
                  </span>
                </button>
              )
            })}
          </nav>

          <div className="flex items-center gap-2">
            <button
              onClick={() => setTheme((t) => (t === "dark" ? "light" : "dark"))}
              aria-label={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
              title={theme === "dark" ? "Light mode" : "Dark mode"}
              className="inline-flex size-8 items-center justify-center rounded-md border border-border bg-card text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
            >
              {theme === "dark" ? <Sun className="size-3.5" /> : <Moon className="size-3.5" />}
            </button>

            <button
              onClick={runAnalysis}
              disabled={analyzing}
              className="inline-flex items-center gap-1.5 rounded-md border border-border bg-card px-3 py-1.5 text-xs font-medium text-foreground transition-colors hover:bg-muted disabled:opacity-50"
            >
              {analyzing ? <Loader2 className="size-3.5 animate-spin" /> : <Play className="size-3" />}
              {analyzing ? "Analyzing…" : "Run analysis"}
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-[1440px] px-6 py-6">
        {selectedModule ? (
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
