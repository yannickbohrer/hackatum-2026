import { useEffect, useState } from "react"
import { motion, useMotionTemplate, useMotionValue, useSpring } from "motion/react"
import { ChevronLeft, Loader2, Moon, Play, Sun } from "lucide-react"

import { DotPattern } from "@/components/ui/dot-pattern"
import { Spotlight } from "@/components/ui/spotlight-new"
import { DEFAULT_CONFIG, formatTimelineSummary, isConfigModified } from "@/lib/config"
import { cn } from "@/lib/utils"
import type { Report, UiConfig } from "@/types"
import { ConfigView } from "@/views/ConfigView"
import { GlobalKpis } from "@/views/GlobalKpis"
import { GraphView } from "@/views/GraphView"
import { ModuleDetail } from "@/views/ModuleDetail"
import { StartView } from "@/views/StartView"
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

  const cursorX = useMotionValue(-600)
  const cursorY = useMotionValue(-600)
  const smoothX = useSpring(cursorX, { stiffness: 180, damping: 28, mass: 0.6 })
  const smoothY = useSpring(cursorY, { stiffness: 180, damping: 28, mass: 0.6 })
  const cursorGlow = useMotionTemplate`radial-gradient(520px circle at ${smoothX}px ${smoothY}px, rgba(99, 102, 241, 0.08), transparent 75%)`

  useEffect(() => {
    const onMove = (e: PointerEvent) => {
      cursorX.set(e.clientX)
      cursorY.set(e.clientY)
    }
    window.addEventListener("pointermove", onMove, { passive: true })
    return () => window.removeEventListener("pointermove", onMove)
  }, [cursorX, cursorY])

  return (
    <div className="relative min-h-screen overflow-x-clip bg-background text-foreground">
      {/* Subtle Magic UI ambient background + cursor light */}
      <div aria-hidden="true" className="pointer-events-none fixed inset-0 z-0 overflow-hidden">
        <Spotlight
          duration={10}
          xOffset={80}
          gradientFirst="radial-gradient(68.54% 68.72% at 55.02% 31.46%, hsla(239, 84%, 67%, .09) 0, hsla(239, 84%, 60%, .025) 50%, transparent 80%)"
          gradientSecond="radial-gradient(50% 50% at 50% 50%, hsla(262, 83%, 68%, .06) 0, hsla(262, 83%, 58%, .015) 80%, transparent 100%)"
          gradientThird="radial-gradient(50% 50% at 50% 50%, hsla(210, 100%, 70%, .04) 0, transparent 80%)"
        />
        <DotPattern
          width={24}
          height={24}
          cr={1}
          className="opacity-25 [mask-image:radial-gradient(65%_55%_at_50%_0%,black,transparent)] dark:opacity-20"
        />
        <motion.div className="absolute inset-0" style={{ background: cursorGlow }} />
      </div>

      <header className="sticky top-0 z-40 border-b border-border bg-background/85 backdrop-blur-md">
        <div className="mx-auto flex h-14 max-w-[1440px] items-center justify-between gap-4 px-6">
          <div className="flex items-center gap-3">
            <button onClick={goHome} className="text-left text-base font-semibold tracking-tight hover:opacity-80">
              The-Quality-Fortress
            </button>
            {report && (
              <button
                onClick={goHome}
                title="Switch run"
                className="inline-flex items-center gap-1 rounded-md border border-border bg-muted/40 px-2 py-0.5 font-mono text-xs text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
              >
                <ChevronLeft className="size-3" />
                {report.repo.name}
              </button>
            )}
          </div>

          {report && (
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
          )}

          <div className="flex items-center gap-2">
            <button
              onClick={() => setTheme((t) => (t === "dark" ? "light" : "dark"))}
              aria-label={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
              title={theme === "dark" ? "Light mode" : "Dark mode"}
              className="inline-flex size-8 items-center justify-center rounded-md border border-border bg-card text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
            >
              {theme === "dark" ? <Sun className="size-3.5" /> : <Moon className="size-3.5" />}
            </button>

            {report && (
              <button
                onClick={runAnalysis}
                disabled={analyzing}
                className="inline-flex items-center gap-1.5 rounded-md border border-border bg-card px-3 py-1.5 text-xs font-medium text-foreground transition-colors hover:bg-muted disabled:opacity-50"
              >
                {analyzing ? <Loader2 className="size-3.5 animate-spin" /> : <Play className="size-3" />}
                {analyzing ? "Analyzing…" : "Run analysis"}
              </button>
            )}
          </div>
        </div>
      </header>

      <main className="relative z-10 mx-auto max-w-[1440px] px-6 py-6">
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
