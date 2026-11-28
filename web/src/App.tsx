import { useEffect, useState } from "react"
import { motion } from "motion/react"
import { Loader2, Play } from "lucide-react"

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

export default function App() {
  const [report, setReport] = useState<Report | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [view, setView] = useState<View>("graph")
  const [selectedModule, setSelectedModule] = useState<string | null>(null)
  const [selectedFindingId, setSelectedFindingId] = useState<string | null>(null)
  const [config, setConfig] = useState<UiConfig>(DEFAULT_CONFIG)
  const [snapshotIndex, setSnapshotIndex] = useState(0)
  const [analyzing, setAnalyzing] = useState(false)
  const [analysisStatus, setAnalysisStatus] = useState<string | null>(null)

  const loadReport = () =>
    fetch(`report.json?t=${Date.now()}`)
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))))
      .then((r: Report) => {
        setReport(r)
        setConfig((prev) => ({
          ...prev,
          repo: r.repo.name,
          startDate: r.window.from.slice(0, 10),
          endDate: r.window.to.slice(0, 10),
        }))
        if (r.snapshots && r.snapshots.length > 0) {
          setSnapshotIndex(r.snapshots.length - 1)
        }
        return r
      })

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
  }, [])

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
      <div className="grid min-h-screen place-items-center p-8 text-center text-sm text-zinc-400">
        <div>
          <p className="text-zinc-200">Could not load report.json ({error}).</p>
          <p className="mt-1">Run `faultline web artemis --serve` or start the analysis server.</p>
        </div>
      </div>
    )
  if (!report) return <div className="grid min-h-screen place-items-center text-sm text-zinc-500">Loading…</div>

  return (
    <div className="min-h-screen bg-zinc-950 text-zinc-100">
      <header className="sticky top-0 z-40 border-b border-white/[0.08] bg-zinc-950/90 backdrop-blur-md">
        <div className="mx-auto flex h-14 max-w-[1440px] items-center justify-between gap-4 px-6">
          <button onClick={() => switchView("graph")} className="flex items-baseline gap-2.5 text-left">
            <span className="text-base font-semibold tracking-tight">Faultline</span>
            <span className="font-mono text-xs text-zinc-500">{report.repo.name}</span>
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
                    active ? "text-zinc-950" : "text-zinc-400 hover:text-zinc-100",
                  )}
                >
                  {active && (
                    <motion.span
                      layoutId="nav-pill"
                      className="absolute inset-0 rounded-md bg-zinc-100"
                      transition={{ type: "spring", bounce: 0.15, duration: 0.35 }}
                    />
                  )}
                  <span className="relative inline-flex items-center gap-1.5">
                    {v.label}
                    {v.id === "config" && configModified && <span className="size-1.5 rounded-full bg-indigo-400" />}
                  </span>
                </button>
              )
            })}
          </nav>

          <button
            onClick={runAnalysis}
            disabled={analyzing}
            className="inline-flex items-center gap-1.5 rounded-md border border-white/15 bg-white/[0.04] px-3 py-1.5 text-xs font-medium text-zinc-200 transition-colors hover:bg-white/[0.09] disabled:opacity-50"
          >
            {analyzing ? <Loader2 className="size-3.5 animate-spin" /> : <Play className="size-3" />}
            {analyzing ? "Analyzing…" : "Run analysis"}
          </button>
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
              />
            )}
          </>
        )}
      </main>
    </div>
  )
}
