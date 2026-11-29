import { useEffect, useRef, useState } from "react"
import { motion } from "motion/react"
import { ChevronLeft, Moon, Sun } from "lucide-react"

import { Check24Logo } from "@/components/Check24Logo"
import { TimelineScrubber } from "@/components/TimelineScrubber"
import { Button } from "@/components/ui/button"
import { DEFAULT_CONFIG } from "@/lib/config"
import { loadTimeline } from "@/lib/timeline"
import { cn } from "@/lib/utils"
import type { Report, RubricJudgment, Snippet, Timeline, UiConfig } from "@/types"
import { ConfigView } from "@/views/ConfigView"
import { GraphView } from "@/views/GraphView"
import { ModuleDetail } from "@/views/ModuleDetail"
import { DriftSection } from "@/components/DriftSection"
import { ReportView } from "@/views/ReportView"
import { StartView } from "@/views/StartView"
import { SystemModules } from "@/views/SystemModules"

const VIEWS = [
  { id: "report", label: "Report" },
  { id: "graph", label: "Graph" },
  { id: "sm", label: "Modules" },
  { id: "config", label: "Runs" },
] as const
export type View = (typeof VIEWS)[number]["id"]

const VIEW_LABELS: Record<View, string> = {
  report: "report",
  graph: "graph",
  sm: "modules",
  config: "runs",
}

export interface PastRun {
  id: string
  repo: string
  sha: string
  committed_at: string
  window?: { from: string; to: string }
  url?: string | null
  report?: Report
  status?: "ok" | "error"
  status_note?: string | null
  findings_count?: number
  fix_first_count?: number
  modules_count?: number
  loc?: number
  files_count?: number
  judged_count?: number
  static_runtime_s?: number | null
}

const VIEW_IDS = VIEWS.map((v) => v.id) as View[]

/** Everything a URL can address: a view, optionally a module (and finding) opened from it, or a module pinned on the graph. */
interface Route {
  view: View
  module?: string
  finding?: string
  focus?: string
}

/** `#/<view>[/m/<module>[/<finding>]][?focus=<module>]`. Empty hash means the run list. */
function routeToHash(r: Route): string {
  let h = `#/${r.view}`
  if (r.module) h += `/m/${encodeURIComponent(r.module)}${r.finding ? `/${encodeURIComponent(r.finding)}` : ""}`
  if (r.focus && !r.module) h += `?focus=${encodeURIComponent(r.focus)}`
  return h
}

function parseHash(hash: string): Route | null {
  const m = hash.match(/^#\/([a-z]+)(?:\/m\/([^/?]+)(?:\/([^?]+))?)?(?:\?focus=(.+))?$/)
  if (!m || !VIEW_IDS.includes(m[1] as View)) return null
  const dec = (x?: string) => (x ? decodeURIComponent(x) : undefined)
  return { view: m[1] as View, module: dec(m[2]), finding: dec(m[3]), focus: dec(m[4]) }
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
  const [analyzingRepo, setAnalyzingRepo] = useState<string | null>(null)
  const [repoRefresh, setRepoRefresh] = useState(0)
  const [analysisStatus, setAnalysisStatus] = useState<string | null>(null)
  const [pastRuns, setPastRuns] = useState<PastRun[]>([])
  const [loadingRuns, setLoadingRuns] = useState(true)
  const [activeRunId, setActiveRunId] = useState<string | null>(null)
  const [focusModule, setFocusModule] = useState<string | null>(null)
  const [timeline, setTimeline] = useState<Timeline | null>(null)
  const [scrubLoading, setScrubLoading] = useState(false)
  const lastReport = useRef<{ report: Report; id: string } | null>(null)

  useEffect(() => {
    document.documentElement.classList.toggle("dark", theme === "dark")
    localStorage.setItem("faultline-theme", theme)
  }, [theme])

  const upsertRun = (run: PastRun) => {
    setPastRuns((prev) => {
      if (prev.some((x) => x.id === run.id)) return prev.map((x) => (x.id === run.id ? { ...x, ...run } : x))
      return [run, ...prev]
    })
  }

  const applyReport = (r: Report, runId?: string) => {
    const id = runId ?? `${r.repo.name}@${r.repo.sha.slice(0, 10)}`
    setReport(r)
    setActiveRunId(id)
    setView("report")
    setSelectedModule(null)
    setSelectedFindingId(null)
    setConfig((prev) => ({
      ...prev,
      repo: r.repo.name,
      startDate: r.window.from.slice(0, 10),
      endDate: r.window.to.slice(0, 10),
    }))
    setSnapshotIndex(r.snapshots && r.snapshots.length > 0 ? r.snapshots.length - 1 : 0)
    const fc = r.counts?.findings ?? r.findings.length
    const ff = r.fix_first ? r.fix_first.filter((x) => !x.justified_hub).length : 0
    upsertRun({
      id,
      repo: r.repo.name,
      sha: r.repo.sha,
      committed_at: r.repo.committed_at,
      window: r.window,
      report: r,
      status: "ok",
      findings_count: fc,
      fix_first_count: ff,
      modules_count: r.counts?.modules ?? r.modules.length,
      loc: r.receipt?.loc,
      files_count: r.receipt?.parse_coverage?.files,
      judged_count: r.receipt?.judged,
      static_runtime_s: r.receipt?.static_runtime_s,
      status_note: fc === 0 ? "No findings" : ff > 0 ? `${fc} findings · ${ff} fix-first` : `${fc} findings`,
    })
    lastReport.current = { report: r, id }
    setFocusModule(null)
    return r
  }

  /** Put a route on screen without touching history. */
  const showRoute = (r: Route) => {
    setView(r.view)
    setSelectedModule(r.module ?? null)
    setSelectedFindingId(r.module ? (r.finding ?? null) : null)
    setFocusModule(r.module ? null : (r.focus ?? null))
    window.scrollTo({ top: 0 })
  }

  /** Navigate within a loaded run and record it in history, so Back and shared links work. */
  const navigate = (r: Route, replace = false) => {
    showRoute(r)
    const hash = routeToHash(r)
    if (replace) history.replaceState(null, "", hash)
    else if (location.hash !== hash) history.pushState(null, "", hash)
  }

  // Browser Back/Forward: restore the route, reopening the last run if we had left it for the run list.
  useEffect(() => {
    const onPop = () => {
      const r = parseHash(location.hash)
      if (!r) {
        setReport(null)
        setActiveRunId(null)
        setSelectedModule(null)
        setSelectedFindingId(null)
        return
      }
      if (lastReport.current) {
        setReport(lastReport.current.report)
        setActiveRunId(lastReport.current.id)
      }
      showRoute(r)
    }
    window.addEventListener("popstate", onPop)
    return () => window.removeEventListener("popstate", onPop)
  }, [])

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
            const existing = discovered.find((x) => x.id === id)
            if (existing) {
              existing.report = r
            } else {
              const fc = r.counts?.findings ?? r.findings.length
              const ff = r.fix_first ? r.fix_first.filter((x) => !x.justified_hub).length : 0
              discovered.unshift({
                id,
                repo: r.repo.name,
                sha: r.repo.sha,
                committed_at: r.repo.committed_at,
                window: r.window,
                report: r,
                status: "ok",
                findings_count: fc,
                fix_first_count: ff,
                modules_count: r.counts?.modules ?? r.modules.length,
                loc: r.receipt?.loc,
                files_count: r.receipt?.parse_coverage?.files,
                judged_count: r.receipt?.judged,
                static_runtime_s: r.receipt?.static_runtime_s,
                status_note: fc === 0 ? "No findings" : ff > 0 ? `${fc} findings · ${ff} fix-first` : `${fc} findings`,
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
        // A shared link (#/sm/m/exam/<finding>) opens the bundled run straight at that place.
        const linked = parseHash(location.hash)
        const bundled = discovered.find((x) => x.report)
        if (linked && bundled?.report) {
          applyReport(bundled.report, bundled.id)
          showRoute(linked)
        }
      }
    }
    discover()
    return () => {
      active = false
    }
  }, [])

  // A repo with a built timeline gets a scrubber over its points (served by `faultline web --serve`).
  const repoName = report?.repo.name ?? null
  useEffect(() => {
    let active = true
    setTimeline(null)
    if (repoName) {
      loadTimeline(repoName).then((t) => {
        if (active && t && t.points.length > 1) setTimeline(t)
      })
    }
    return () => {
      active = false
    }
  }, [repoName])

  /** Swap the report to another point of the timeline; the view, module and graph focus stay where they are. */
  const selectPoint = async (sha: string) => {
    if (!repoName) return
    setScrubLoading(true)
    try {
      const res = await fetch(`/api/runs/${encodeURIComponent(repoName)}/${encodeURIComponent(sha)}`)
      if (!res.ok) throw new Error(`HTTP ${res.status}`)
      const r = (await res.json()) as Report
      const id = `${repoName}@${sha.slice(0, 10)}`
      setReport(r)
      setActiveRunId(id)
      lastReport.current = { report: r, id }
    } catch (e) {
      setAnalysisStatus(`Could not load point ${sha.slice(0, 10)}: ${String(e)}`)
    } finally {
      setScrubLoading(false)
    }
  }

  /** Open a repo's newest timeline point (from the schedules on the runs page). */
  const openTimeline = async (repo: string) => {
    const t = await loadTimeline(repo)
    if (!t || t.points.length === 0) return
    const last = t.points[t.points.length - 1]
    try {
      const res = await fetch(`/api/runs/${encodeURIComponent(repo)}/${encodeURIComponent(last.sha)}`)
      if (!res.ok) throw new Error(`HTTP ${res.status}`)
      applyReport((await res.json()) as Report)
      history.pushState(null, "", routeToHash({ view: "report" }))
    } catch (e) {
      setAnalysisStatus(`Could not open ${repo}: ${String(e)}`)
    }
  }

  const loadPastRun = async (run: PastRun) => {
    setAnalysisStatus(null)
    if (run.report) {
      applyReport(run.report, run.id)
      history.pushState(null, "", routeToHash({ view: "report" }))
      return
    }
    try {
      const res = await fetch(run.url ?? `/api/runs/${encodeURIComponent(run.id)}`)
      if (!res.ok) throw new Error(`HTTP ${res.status}`)
      const r = (await res.json()) as Report
      applyReport(r, run.id)
      history.pushState(null, "", routeToHash({ view: "report" }))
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
      history.pushState(null, "", routeToHash({ view: "report" }))
      setAnalysisStatus(null)
    } catch (e) {
      setAnalysisStatus(`Failed to load ${file.name}: ${String(e)}`)
    }
  }

  /** Analyse a configured repo's newest commit (any repo on the list; added repos are cloned on first use). */
  const analyzeRepo = async (repo: string) => {
    setAnalyzingRepo(repo)
    setAnalysisStatus(null)
    try {
      const res = await fetch("/api/analyze", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ repo, top: config.evalTop }),
      })
      const data = await res.json().catch(() => null)
      if (!res.ok) {
        setAnalysisStatus(`Analysis of ${repo} failed: ${data?.error ?? `HTTP ${res.status}`}`)
        return
      }
      const next = data?.report as Report
      applyReport(next, data?.id)
      history.pushState(null, "", routeToHash({ view: "report" }))
      setAnalysisStatus(data?.note ? `${data.note}` : `Analysis complete for ${repo}.`)
    } catch (err) {
      setAnalysisStatus(
        err instanceof TypeError
          ? `No local Faultline server is attached (static mode). Start it with \`faultline web ${repo} --serve\`.`
          : `Analysis of ${repo} failed: ${err instanceof Error ? err.message : String(err)}`,
      )
    } finally {
      setAnalyzingRepo(null)
      setRepoRefresh((n) => n + 1)
    }
  }

  const openModule = (name: string, findingId?: string) => navigate({ view, module: name, finding: findingId })
  const switchView = (next: View) => navigate({ view: next })
  const showInGraph = (module: string) => navigate({ view: "graph", focus: module })

  const goHome = () => {
    setReport(null)
    setActiveRunId(null)
    setSelectedModule(null)
    setSelectedFindingId(null)
    setFocusModule(null)
    setAnalysisStatus(null)
    history.pushState(null, "", location.pathname + location.search)
  }

  const updateConfig = (patch: Partial<UiConfig>) => setConfig((prev) => ({ ...prev, ...patch }))

  const attachLazyRubric = (
    findingId: string,
    filePath: string | null,
    rubric: RubricJudgment,
    snippets: Snippet[],
    receipt?: Report["receipt"],
  ) => {
    setReport((prev) => {
      if (!prev) return prev
      const patchList = (list?: Report["findings"]) =>
        list?.map((f) =>
          f.id === findingId || (filePath && f.entity.file === filePath)
            ? { ...f, rubric, ...(snippets.length > 0 ? { snippets } : {}) }
            : f,
        )
      const nextDims = prev.dimension_rankings
        ? Object.fromEntries(Object.entries(prev.dimension_rankings).map(([k, v]) => [k, patchList(v)]))
        : prev.dimension_rankings
      const next = {
        ...prev,
        findings: patchList(prev.findings) ?? prev.findings,
        dimension_rankings: nextDims,
        ...(receipt ? { receipt: { ...prev.receipt, ...receipt } } : {}),
      }
      if (lastReport.current) lastReport.current = { ...lastReport.current, report: next }
      return next
    })
  }

  return (
    <div className="min-h-screen bg-background text-foreground">
      <header className="sticky top-0 z-40 border-b border-masthead-border bg-masthead text-white print:hidden">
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
                    <span className="relative inline-flex items-center gap-1.5">{v.label}</span>
                  </button>
                )
              })}
            </nav>
          )}
        </div>
      </header>

      <main className="mx-auto max-w-[1440px] px-4 py-6 sm:px-6 print:max-w-none print:p-0">
        {report && timeline && (
          <div className="print:hidden">
            <TimelineScrubber timeline={timeline} activeSha={report.repo.sha} onSelect={selectPoint} loading={scrubLoading} />
          </div>
        )}
        {!report ? (
          <StartView
            config={config}
            onConfigChange={updateConfig}
            onAnalyze={analyzeRepo}
            analyzingRepo={analyzingRepo}
            analysisStatus={analysisStatus}
            pastRuns={pastRuns}
            loadingRuns={loadingRuns}
            onSelectRun={loadPastRun}
            onLoadReportFile={loadReportFile}
            onOpenTimeline={openTimeline}
            refreshKey={repoRefresh}
            onReposChanged={() => {
              setRepoRefresh((n) => n + 1)
              fetch("/api/runs")
                .then((res) => (res.ok ? res.json() : null))
                .then((list) => {
                  if (Array.isArray(list)) setPastRuns(list)
                })
                .catch(() => {})
            }}
            onRepoRemoved={(repo) => {
              setPastRuns((prev) => prev.filter((r) => r.repo !== repo))
              setRepoRefresh((n) => n + 1)
            }}
          />
        ) : selectedModule ? (
          <ModuleDetail
            key={selectedModule}
            report={report}
            moduleName={selectedModule}
            selectedFindingId={selectedFindingId}
            config={config}
            backLabel={VIEW_LABELS[view]}
            onBack={() => navigate({ view })}
            onSelectModule={(name) => openModule(name)}
            onSelectFinding={(id) => {
              setSelectedFindingId(id)
              history.replaceState(null, "", routeToHash({ view, module: selectedModule, finding: id }))
            }}
            onShowInGraph={showInGraph}
            onRubricLoaded={attachLazyRubric}
          />
        ) : (
          <>
            {view === "report" && (
              <ReportView
                report={report}
                onOpenFinding={(module, findingId) => openModule(module, findingId)}
                onShowInGraph={showInGraph}
                drift={<DriftSection repo={report.repo.name} />}
              />
            )}
            {view === "graph" && (
              <GraphView
                report={report}
                config={config}
                onConfigChange={updateConfig}
                onSelectModule={(name) => openModule(name)}
                onOpenConfig={() => switchView("config")}
                onOpenFinding={(module, findingId) => openModule(module, findingId)}
                focusModule={focusModule}
                onClearFocus={() => navigate({ view: "graph" }, true)}
                snapshotIndex={snapshotIndex}
                onSnapshotChange={setSnapshotIndex}
              />
            )}
            {view === "sm" && (
              <SystemModules
                report={report}
                config={config}
                onConfigChange={updateConfig}
                onSelectModule={(name) => openModule(name)}
              />
            )}
            {view === "config" && (
              <ConfigView
                report={report}
                pastRuns={pastRuns}
                activeRunId={activeRunId}
                timeline={timeline}
                analyzingRepo={analyzingRepo}
                analysisStatus={analysisStatus}
                refreshKey={repoRefresh}
                onSelectRun={loadPastRun}
                onAnalyze={analyzeRepo}
                onSelectModule={(name) => openModule(name)}
              />
            )}
          </>
        )}
      </main>
    </div>
  )
}
