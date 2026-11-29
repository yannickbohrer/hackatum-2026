import { useEffect, useMemo, useState } from "react"
import { AlertTriangle, BadgeCheck, Calendar, Check, ChevronDown, Clock, GitBranch, History, Loader2, Play } from "lucide-react"

import type { PastRun } from "@/App"
import { InfoTip } from "@/components/InfoTip"
import { PageHeader, SettingsSection } from "@/components/layout"
import { sameSchedule } from "@/components/ScheduleFields"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible"
import { fmt } from "@/lib/format"
import { describeSchedule, listSchedules, shortUrl } from "@/lib/timeline"
import { cn } from "@/lib/utils"
import type { Report, ScheduleView, Timeline } from "@/types"
import { ComponentsView } from "@/views/Components"

interface Props {
  report: Report
  pastRuns: PastRun[]
  activeRunId: string | null
  timeline: Timeline | null
  analyzingRepo: string | null
  analysisStatus: string | null
  refreshKey?: number
  onSelectRun: (run: PastRun) => void
  onAnalyze?: (repo: string) => Promise<void>
  onSelectModule?: (name: string) => void
}

const day = (iso: string | null | undefined) => (iso ? iso.slice(0, 10) : "—")

function formatRuntime(s: number | null | undefined): string {
  if (s === null || s === undefined || Number.isNaN(s)) return "—"
  if (s < 60) return `${s.toFixed(1)}s`
  const m = Math.floor(s / 60)
  const rem = Math.round(s % 60)
  return `${m}m ${rem}s`
}

function runMetrics(run: PastRun, activeReport: Report | null) {
  const src = run.report ?? activeReport
  const findings = run.findings_count ?? src?.counts?.findings ?? src?.findings.length
  const fixFirst =
    run.fix_first_count ?? (src?.fix_first ? src.fix_first.filter((x) => !x.justified_hub).length : undefined)
  const modules = run.modules_count ?? src?.counts?.modules ?? src?.modules.length
  const loc = run.loc ?? src?.receipt?.loc
  const files = run.files_count ?? src?.receipt?.parse_coverage?.files
  const judged = run.judged_count ?? src?.receipt?.judged
  const runtime = run.static_runtime_s ?? src?.receipt?.static_runtime_s
  return { findings, fixFirst, modules, loc, files, judged, runtime }
}

export function ConfigView({
  report,
  pastRuns,
  activeRunId,
  timeline,
  analyzingRepo,
  analysisStatus,
  refreshKey = 0,
  onSelectRun,
  onAnalyze,
  onSelectModule,
}: Props) {
  const repoName = report.repo.name
  const rc = report.receipt
  const [scheduleView, setScheduleView] = useState<ScheduleView | null>(null)

  // Fetch schedule/job metadata for the current repo; poll while a timeline job is active.
  useEffect(() => {
    let active = true
    let timer: ReturnType<typeof setTimeout> | null = null

    const load = async () => {
      const list = await listSchedules()
      if (!active) return
      const match = list?.find((s) => s.repo === repoName) ?? null
      setScheduleView(match)
      if (match?.job.state === "running" || match?.job.state === "resolving") {
        timer = setTimeout(load, 2000)
      }
    }
    load()
    return () => {
      active = false
      if (timer) clearTimeout(timer)
    }
  }, [repoName, refreshKey])

  const timelineBySha = useMemo(() => {
    const map = new Map<string, string>()
    if (timeline) {
      for (const pt of timeline.points) map.set(pt.sha, pt.label)
    }
    return map
  }, [timeline])

  const repoRuns = useMemo(() => {
    return pastRuns
      .filter((r) => r.repo === repoName)
      .sort((a, b) => (b.committed_at || "").localeCompare(a.committed_at || "") || b.id.localeCompare(a.id))
  }, [pastRuns, repoName])

  const analyzing = analyzingRepo === repoName
  const job = scheduleView?.job
  const jobRunning = job?.state === "running" || job?.state === "resolving"
  const jobPct = job?.total ? Math.round(((job.done ?? 0) / job.total) * 100) : 0
  const scheduleOutdated =
    Boolean(scheduleView?.schedule && scheduleView.points > 0 && !sameSchedule(scheduleView.schedule, scheduleView.built_for))
  const canAnalyze = Boolean(onAnalyze && (scheduleView === null || scheduleView.configured))

  return (
    <div className="flex flex-col gap-8">
      <PageHeader title="Runs" count={repoRuns.length}>
        {canAnalyze && onAnalyze && (
          <Button size="sm" onClick={() => onAnalyze(repoName)} disabled={analyzing || Boolean(analyzingRepo)}>
            {analyzing ? <Loader2 className="animate-spin" /> : <Play />}
            {analyzing ? "Analysing…" : "Analyse latest"}
          </Button>
        )}
      </PageHeader>

      {analysisStatus && (
        <div
          className={cn(
            "flex items-center gap-2 rounded-lg border px-3.5 py-2.5 text-xs",
            analysisStatus.toLowerCase().includes("fail") || analysisStatus.toLowerCase().includes("could not")
              ? "border-destructive/30 bg-destructive/5 text-destructive"
              : "border-border bg-muted/40 text-muted-foreground",
          )}
        >
          {analysisStatus.toLowerCase().includes("fail") || analysisStatus.toLowerCase().includes("could not") ? (
            <AlertTriangle className="size-3.5 shrink-0" />
          ) : (
            <Check className="size-3.5 shrink-0 text-emerald-600 dark:text-emerald-400" />
          )}
          <span>{analysisStatus}</span>
        </div>
      )}

      {/* Compact timeline & schedule bar */}
      <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-2 rounded-xl border border-border bg-muted/40 px-4 py-3 text-xs">
        <div className="flex min-w-0 flex-wrap items-center gap-x-4 gap-y-1">
          <span className="font-mono font-semibold text-heading">{repoName}</span>
          {scheduleView?.url && (
            <span className="truncate font-mono text-muted-foreground">{shortUrl(scheduleView.url)}</span>
          )}
          {scheduleView?.branch && (
            <span className="inline-flex items-center gap-1 font-mono text-muted-foreground">
              <GitBranch className="size-3" aria-hidden />
              {scheduleView.branch}
            </span>
          )}
          {scheduleView?.schedule && (
            <span className="inline-flex items-center gap-1 text-muted-foreground">
              <Calendar className="size-3" aria-hidden />
              {describeSchedule(scheduleView.schedule)}
            </span>
          )}
        </div>

        <div className="flex items-center gap-2">
          {jobRunning ? (
            <span className="inline-flex items-center gap-1.5 font-mono text-primary">
              <Loader2 className="size-3.5 animate-spin" aria-hidden />
              {job?.state === "resolving"
                ? "Resolving commits…"
                : `Building timeline ${job?.done ?? 0}/${job?.total ?? "?"} (${jobPct}%)`}
            </span>
          ) : job?.state === "error" ? (
            <span className="inline-flex items-center gap-1 text-destructive" title={job.error ?? undefined}>
              <AlertTriangle className="size-3.5" aria-hidden />
              Timeline build failed
            </span>
          ) : (timeline?.points.length ?? scheduleView?.points ?? 0) > 0 ? (
            <div className="flex items-center gap-2">
              <Badge variant="secondary" className="gap-1 font-mono text-[11px] font-normal">
                <History className="size-3" aria-hidden />
                {timeline?.points.length ?? scheduleView?.points} timeline points
              </Badge>
              {scheduleOutdated && (
                <Badge variant="outline" className="border-amber-500/40 text-[11px] font-normal text-amber-600 dark:text-amber-400">
                  schedule changed
                </Badge>
              )}
            </div>
          ) : (
            <span className="text-muted-foreground">No timeline built</span>
          )}
        </div>
      </div>

      {/* Unified chronological runs list for this repo */}
      <section className="flex flex-col gap-3">
        {repoRuns.length === 0 ? (
          <p className="rounded-xl border border-dashed border-border px-4 py-8 text-center text-sm text-muted-foreground">
            No runs recorded for <span className="font-mono">{repoName}</span> yet.
          </p>
        ) : (
          <div className="overflow-x-auto rounded-xl border border-border">
            <table className="w-full border-collapse text-left text-sm">
              <thead>
                <tr className="border-b border-border bg-muted/40 text-xs font-medium text-muted-foreground">
                  <th className="py-2.5 pl-4 pr-3">Commit</th>
                  <th className="px-3 py-2.5">Window</th>
                  <th className="px-3 py-2.5">Findings</th>
                  <th className="px-3 py-2.5">Scope</th>
                  <th className="px-3 py-2.5">LLM &amp; Time</th>
                  <th className="py-2.5 pl-3 pr-4 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {repoRuns.map((run) => {
                  const isActive = run.id === activeRunId || run.sha === report.repo.sha
                  const isError = run.status === "error"
                  const timelineLabel = timelineBySha.get(run.sha)
                  const canOpen = !isError && Boolean(run.url || run.report)
                  const m = runMetrics(run, isActive ? report : null)

                  return (
                    <tr
                      key={run.id}
                      className={cn(
                        "transition-colors",
                        isActive ? "bg-primary/[0.04]" : "hover:bg-muted/30",
                      )}
                    >
                      {/* Commit & status */}
                      <td className="py-3 pl-4 pr-3 align-top">
                        <div className="flex items-center gap-2">
                          <span
                            role="img"
                            aria-label={isError ? "Failed run" : "Successful run"}
                            title={isError ? (run.status_note ?? "Run failed") : "Completed"}
                            className={cn(
                              "inline-block size-2 shrink-0 rounded-full",
                              isError ? "bg-destructive" : "bg-emerald-600 dark:bg-emerald-400",
                            )}
                          />
                          <span className="font-mono text-xs font-semibold text-heading tabular-nums">
                            {run.sha.slice(0, 10)}
                          </span>
                          {isActive && (
                            <Badge variant="default" className="h-4 px-1.5 text-[10px] font-medium">
                              Active
                            </Badge>
                          )}
                          {timelineLabel && (
                            <Badge
                              variant="outline"
                              className="h-4 gap-1 px-1.5 font-mono text-[10px] font-normal text-muted-foreground"
                              title={`Timeline point: ${timelineLabel}`}
                            >
                              <History className="size-2.5" aria-hidden />
                              {timelineLabel}
                            </Badge>
                          )}
                        </div>
                        <div className="mt-1 pl-4 font-mono text-xs text-muted-foreground tabular-nums">
                          {day(run.committed_at)}
                        </div>
                      </td>

                      {/* Analysis window */}
                      <td className="px-3 py-3 align-top font-mono text-xs text-muted-foreground tabular-nums whitespace-nowrap">
                        {run.window ? `${day(run.window.from)} → ${day(run.window.to)}` : "—"}
                      </td>

                      {/* Findings */}
                      <td className="px-3 py-3 align-top text-xs">
                        {isError ? (
                          <span className="text-destructive">{run.status_note ?? "Analysis failed"}</span>
                        ) : (
                          <div className="flex flex-col gap-0.5">
                            <span className="font-mono text-foreground tabular-nums">
                              {m.findings !== undefined ? `${fmt(m.findings)} findings` : "—"}
                            </span>
                            {m.fixFirst !== undefined && m.fixFirst > 0 && (
                              <span className="font-mono text-muted-foreground tabular-nums">
                                {fmt(m.fixFirst)} fix-first
                              </span>
                            )}
                          </div>
                        )}
                      </td>

                      {/* Scope: modules, files, LOC */}
                      <td className="px-3 py-3 align-top text-xs">
                        {isError ? (
                          <span className="text-muted-foreground">—</span>
                        ) : (
                          <div className="flex flex-col gap-0.5 font-mono tabular-nums">
                            <span className="text-foreground">
                              {m.modules !== undefined ? `${fmt(m.modules)} modules` : "—"}
                            </span>
                            <span className="text-muted-foreground">
                              {m.files !== undefined ? `${fmt(m.files)} files` : "—"}
                              {m.loc !== undefined ? ` · ${fmt(m.loc)} LOC` : ""}
                            </span>
                          </div>
                        )}
                      </td>

                      {/* LLM judged & static runtime */}
                      <td className="px-3 py-3 align-top text-xs">
                        {isError ? (
                          <span className="text-muted-foreground">—</span>
                        ) : (
                          <div className="flex flex-col gap-0.5 font-mono tabular-nums">
                            <span className="text-foreground">
                              {m.judged !== undefined ? `${fmt(m.judged)} judged` : "—"}
                            </span>
                            <span className="inline-flex items-center gap-1 text-muted-foreground">
                              <Clock className="size-3" aria-hidden />
                              {formatRuntime(m.runtime)}
                            </span>
                          </div>
                        )}
                      </td>

                      {/* Action */}
                      <td className="py-3 pl-3 pr-4 text-right align-top">
                        {isActive ? (
                          <span className="inline-flex items-center gap-1 text-xs font-medium text-muted-foreground">
                            <Check className="size-3.5 text-emerald-600 dark:text-emerald-400" />
                            Viewing
                          </span>
                        ) : canOpen ? (
                          <Button variant="outline" size="xs" onClick={() => onSelectRun(run)}>
                            Open
                          </Button>
                        ) : (
                          <span className="text-xs text-muted-foreground">—</span>
                        )}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* Active run details: Verification receipt & Debug */}
      <div>
        <SettingsSection title="Verification receipt">
          <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-2 text-sm">
            <dt className="text-muted-foreground">Repository</dt>
            <dd className="font-mono">{report.repo.name}</dd>
            <dt className="text-muted-foreground">Commit</dt>
            <dd className="font-mono">
              {report.repo.sha.slice(0, 10)} · {report.repo.committed_at.slice(0, 10)}
            </dd>
            <dt className="flex items-center gap-1 text-muted-foreground">
              Analysis SHA-256
              <InfoTip title="Deterministic analysis fingerprint">
                Stages 1–5 are 100% deterministic and produce byte-identical analysis.json for the same commit SHA.
              </InfoTip>
            </dt>
            <dd className="font-mono">{report.analysis.sha256.slice(0, 20)}</dd>
            <dt className="text-muted-foreground">Parsed files</dt>
            <dd className="font-mono">
              {fmt(rc.parse_coverage.files)} ({(rc.parse_coverage.files_ok * 100).toFixed(2)}% ok) · {fmt(rc.loc)} LOC
            </dd>
            <dt className="text-muted-foreground">LLM Judge</dt>
            <dd className="font-mono">
              {rc.llm_backend} / {rc.model} · {rc.judged} candidates judged · {rc.llm_calls} calls ({rc.cache_hits} cache hits)
            </dd>
            <dt className="flex items-center gap-1 text-muted-foreground">
              Citation verification
              <InfoTip title="Mechanical interval verification (ADR 0017)">
                Every positive rubric check must cite exact line ranges inside the sent code slice. Invalid citations are stripped; checks with 0 valid citations get at most 1 retry and are otherwise downgraded to abstain.
              </InfoTip>
            </dt>
            <dd className="inline-flex items-center gap-1.5 font-mono text-emerald-700 dark:text-emerald-400">
              <BadgeCheck className="size-3.5" />
              {rc.citations_verified} verified · {rc.retries ?? 0} retries · {rc.downgraded_to_abstain ?? 0} downgraded ·{" "}
              {rc.dismissed_hubs ?? 0} hubs dismissed
            </dd>
          </dl>
        </SettingsSection>

        <SettingsSection title="Debug: Components & Artifacts">
          <Collapsible>
            <CollapsibleTrigger className="group inline-flex items-center gap-1.5 text-sm font-medium text-muted-foreground transition-colors hover:text-foreground">
              <ChevronDown className="size-4 transition-transform group-data-[state=closed]:-rotate-90" />
              Inspect build artifacts, role candidates &amp; clustering details
            </CollapsibleTrigger>
            <CollapsibleContent className="mt-6 border-t border-border pt-6">
              <ComponentsView report={report} onSelectModule={onSelectModule} />
            </CollapsibleContent>
          </Collapsible>
        </SettingsSection>
      </div>
    </div>
  )
}
