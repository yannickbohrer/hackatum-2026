import { useCallback, useEffect, useMemo, useRef, useState } from "react"
import { AlertTriangle, ChevronRight, History, Loader2, Pencil, Play, Search, Trash2, Upload, X } from "lucide-react"

import type { PastRun } from "@/App"
import { ConfirmDialog } from "@/components/ConfirmDialog"
import { Field } from "@/components/form"
import { DEFAULT_SCHEDULE, ScheduleFields, duration, sameSchedule } from "@/components/ScheduleFields"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Sheet, SheetContent, SheetDescription, SheetTitle } from "@/components/ui/sheet"
import { type RepoDraft, deleteRepo, describeSchedule, estimatePoints, saveRepo, saveSchedule, shortUrl, startTimeline, saveHistory } from "@/lib/timeline"
import { cn } from "@/lib/utils"
import type { ScheduleView } from "@/types"

const errorText = (e: unknown) => String(e instanceof Error ? e.message : e)
const day = (iso: string | null | undefined) => (iso ? iso.slice(0, 10) : "")

// ---- status --------------------------------------------------------------------------------------------------
type Status = "running" | "failed" | "ok" | "outdated" | "never"

const STATUS_TEXT: Record<Status, string> = {
  running: "Running",
  failed: "Last run failed",
  ok: "Up to date",
  outdated: "Schedule changed since the timeline was built",
  never: "Not analysed yet",
}

function StatusDot({ status, title }: { status: Status; title?: string }) {
  if (status === "running") return <Loader2 className="size-3.5 shrink-0 animate-spin text-primary" aria-label={STATUS_TEXT.running} />
  return (
    <span
      role="img"
      aria-label={title ?? STATUS_TEXT[status]}
      title={title ?? STATUS_TEXT[status]}
      className={cn(
        "inline-block size-2.5 shrink-0 rounded-full",
        status === "ok" && "bg-emerald-600 dark:bg-emerald-400",
        status === "failed" && "bg-destructive",
        status === "outdated" && "bg-amber-500",
        status === "never" && "border border-muted-foreground/50",
      )}
    />
  )
}

/** One repository: what is configured for it (schedule, timeline job) and what has run (past reports). */
interface Row {
  repo: string
  view: ScheduleView | null
  runs: PastRun[]
}

function rowStatus(row: Row, analyzing: boolean): Status {
  const job = row.view?.job.state
  if (analyzing || job === "running" || job === "resolving") return "running"
  if (job === "error" || row.runs[0]?.status === "error") return "failed"
  if (row.view?.schedule && row.view.points > 0 && !sameSchedule(row.view.schedule, row.view.built_for)) return "outdated"
  return row.runs.length > 0 || (row.view?.points ?? 0) > 0 ? "ok" : "never"
}

// ---- row -----------------------------------------------------------------------------------------------------
function RepoRow({
  row,
  activeRunId,
  analyzing,
  onSelectRun,
  onOpenTimeline,
  onAnalyze,
  onRunTimeline,
  onEdit,
}: {
  row: Row
  activeRunId?: string | null
  analyzing: boolean
  onSelectRun: (run: PastRun) => void
  onOpenTimeline?: (repo: string) => void
  onAnalyze?: (repo: string) => void
  onRunTimeline: (repo: string) => void
  onEdit: () => void
}) {
  const [open, setOpen] = useState(false)
  const { view, runs } = row
  const latest = runs[0]
  const status = rowStatus(row, analyzing)
  const job = view?.job
  const jobRunning = job?.state === "running" || job?.state === "resolving"
  const pct = job?.total ? Math.round(((job.done ?? 0) / job.total) * 100) : 0
  const failure = job?.state === "error" ? job.error : latest?.status === "error" ? latest.status_note : null

  return (
    <li className="border-b border-border last:border-b-0">
      <div className="grid grid-cols-[auto_minmax(0,1fr)_auto] items-start gap-x-3 gap-y-2 py-3.5 md:grid-cols-[auto_minmax(0,1.3fr)_minmax(0,1fr)_minmax(0,1fr)_auto] md:items-center">
        <button
          type="button"
          onClick={() => setOpen((o) => !o)}
          disabled={runs.length === 0}
          aria-expanded={open}
          aria-label={open ? `Hide runs of ${row.repo}` : `Show runs of ${row.repo}`}
          className="mt-0.5 rounded p-0.5 text-muted-foreground transition-colors hover:text-foreground disabled:opacity-0 md:mt-0"
        >
          <ChevronRight className={cn("size-4 transition-transform duration-200", open && "rotate-90")} />
        </button>

        {/* repository */}
        <div className="flex min-w-0 flex-col gap-0.5">
          <div className="flex min-w-0 items-center gap-2">
            <StatusDot status={status} title={failure ?? undefined} />
            {latest?.url || latest?.report ? (
              <button type="button" onClick={() => onSelectRun(latest)} className="truncate text-left text-sm font-semibold text-heading hover:text-link focus-visible:underline focus-visible:outline-none">
                {row.repo}
              </button>
            ) : (
              <span className="truncate text-sm font-semibold text-heading">{row.repo}</span>
            )}
          </div>
          <span className="truncate pl-4.5 font-mono text-xs text-muted-foreground">{shortUrl(view?.url ?? null) || "no repository URL"}</span>
        </div>

        {/* latest run */}
        <div className="col-start-2 flex min-w-0 flex-col gap-0.5 pl-4.5 text-xs text-muted-foreground md:col-start-auto md:pl-0">
          {latest ? (
            <>
              <span className="font-mono text-foreground tabular-nums">{day(latest.committed_at)}</span>
              <span className="truncate">
                <span className="font-mono tabular-nums">{latest.sha.slice(0, 8)}</span>
                {" · "}
                <span className={cn(latest.status === "error" && "text-destructive")}>{latest.status_note ?? "report"}</span>
              </span>
            </>
          ) : (
            <span>No run yet</span>
          )}
        </div>

        {/* timeline */}
        <div className="col-start-2 flex min-w-0 flex-col gap-0.5 pl-4.5 text-xs text-muted-foreground md:col-start-auto md:pl-0">
          {view?.schedule ? (
            <>
              <span className="truncate">{describeSchedule(view.schedule)}</span>
              {view.points > 1 && onOpenTimeline ? (
                <button type="button" onClick={() => onOpenTimeline(row.repo)} className="inline-flex w-fit items-center gap-1 text-link hover:underline">
                  <History className="size-3" aria-hidden />
                  <span className="font-mono tabular-nums">{view.points}</span> points
                </button>
              ) : (
                <span>{status === "outdated" ? "rebuild to apply" : "not built"}</span>
              )}
            </>
          ) : (
            <span>—</span>
          )}
        </div>

        {/* actions */}
        <div className="col-start-3 row-start-1 flex items-center gap-1 md:col-start-auto md:row-start-auto">
          {onAnalyze && view?.configured && (
            <Button variant="outline" size="sm" onClick={() => onAnalyze(row.repo)} disabled={analyzing} title={row.view?.history_until ? `Analyse the last commit up to ${row.view.history_until}` : "Analyse the newest commit"}>
              {analyzing ? <Loader2 className="animate-spin" /> : <Play />}
              <span className="hidden lg:inline">Analyse</span>
            </Button>
          )}
          {view?.configured && (
            <Button variant="ghost" size="sm" onClick={() => onRunTimeline(row.repo)} disabled={jobRunning} title="Build the timeline for the schedule">
              {jobRunning ? <Loader2 className="animate-spin" /> : <History />}
              <span className="hidden lg:inline">Timeline</span>
            </Button>
          )}
          {view?.configured && (
            <Button variant="ghost" size="icon-sm" onClick={onEdit} aria-label={`Edit ${row.repo}`} className="text-muted-foreground">
              <Pencil />
            </Button>
          )}
        </div>
      </div>

      {jobRunning && (
        <div role="status" aria-live="polite" className="flex flex-col gap-1.5 pb-3 pl-11">
          <div className="h-1 overflow-hidden rounded-full bg-muted" aria-hidden>
            <div className="h-full rounded-full bg-primary transition-[width] duration-300 ease-out" style={{ width: `${job?.state === "resolving" ? 2 : pct}%` }} />
          </div>
          <p className="text-xs text-muted-foreground">
            {job?.state === "resolving" ? (
              view?.cloned ? "Resolving commits…" : "Cloning and resolving commits…"
            ) : (
              <>
                Timeline: analysing point{" "}
                <span className="font-mono text-foreground tabular-nums">
                  {Math.min((job?.done ?? 0) + 1, job?.total ?? 0)}/{job?.total}
                </span>
                {job?.current && <span className="font-mono tabular-nums"> · {job.current}</span>}
              </>
            )}
          </p>
        </div>
      )}
      {job?.state === "error" && job.error && (
        <p role="alert" className="flex items-start gap-1.5 pb-3 pl-11 text-xs text-destructive">
          <AlertTriangle className="mt-0.5 size-3.5 shrink-0" aria-hidden /> Timeline failed: {job.error}
        </p>
      )}

      {open && runs.length > 0 && (
        <ul className="mb-3 ml-11 flex flex-col border-l border-border">
          {runs.map((run) => {
            const active = run.id === activeRunId
            const canOpen = !!(run.url || run.report)
            return (
              <li key={run.id}>
                <button
                  type="button"
                  disabled={!canOpen}
                  onClick={() => onSelectRun(run)}
                  className={cn(
                    "flex w-full items-center gap-3 px-3 py-1.5 text-left text-xs transition-colors hover:bg-muted/60 disabled:cursor-default disabled:hover:bg-transparent",
                    active && "bg-accent",
                  )}
                >
                  <StatusDot status={run.status === "error" ? "failed" : "ok"} title={run.status_note ?? undefined} />
                  <span className="font-mono text-foreground tabular-nums">{day(run.committed_at)}</span>
                  <span className="font-mono text-muted-foreground tabular-nums">{run.sha.slice(0, 10)}</span>
                  <span className={cn("min-w-0 truncate", run.status === "error" ? "text-destructive" : "text-muted-foreground")}>{run.status_note}</span>
                  {active && (
                    <Badge variant="secondary" className="ml-auto">
                      Open
                    </Badge>
                  )}
                </button>
              </li>
            )
          })}
        </ul>
      )}
    </li>
  )
}

// ---- edit panel ----------------------------------------------------------------------------------------------
function RepoEditor({ view, onClose, onSaved, onRemoved }: { view: ScheduleView; onClose: () => void; onSaved: (v: ScheduleView, run: boolean) => Promise<void>; onRemoved: (repo: string) => void }) {
  const [draft, setDraft] = useState<RepoDraft>({
    url: view.url ?? "",
    name: view.repo,
    branch: view.branch ?? "",
    history_from: view.history_from,
    history_until: view.history_until ?? "",
    window_days: view.window_days,
    schedule: view.schedule ?? DEFAULT_SCHEDULE,
  })
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState<"save" | "run" | "remove" | null>(null)
  const patch = (p: Partial<RepoDraft>) => setDraft((d) => ({ ...d, ...p }))
  // Repos from repos.yaml keep their git settings there; any repo's git settings are fixed once it is cloned.
  const gitLocked = !view.added || view.cloned

  const save = async (run: boolean) => {
    setBusy(run ? "run" : "save")
    setError(null)
    try {
      let saved: ScheduleView
      if (view.added) {
        saved = await saveRepo(draft)
      } else {
        // range first: the frequency is validated against it
        saved = await saveHistory(view.repo, draft.history_from, draft.history_until)
        saved = await saveSchedule(view.repo, draft.schedule)
      }
      await onSaved(saved, run)
    } catch (e) {
      setError(errorText(e))
    } finally {
      setBusy(null)
    }
  }

  const [confirmRemove, setConfirmRemove] = useState(false)
  const remove = async (deleteRuns: boolean) => {
    setConfirmRemove(false)
    setBusy("remove")
    try {
      await deleteRepo(view.repo, deleteRuns)
      onRemoved(view.repo)
    } catch (e) {
      setError(errorText(e))
      setBusy(null)
    }
  }

  return (
    <div className="flex h-full flex-col">
      <Dialog open={confirmRemove} onOpenChange={(o) => !o && setConfirmRemove(false)}>
        <DialogContent>
          <DialogTitle>Remove {view.repo}?</DialogTitle>
          <DialogDescription asChild>
            <div className="flex flex-col gap-2">
              <p>Choose how to remove this repository:</p>
              <ul className="list-disc space-y-1 pl-4 text-xs text-muted-foreground">
                <li>
                  <strong className="font-medium text-foreground">Soft delete:</strong> hides the repository from the list. Its clone and saved run files stay on disk and return if you add it again.
                </li>
                <li>
                  <strong className="font-medium text-foreground">Delete all run files:</strong> removes the repository and permanently deletes all saved runs and timelines from disk.
                </li>
              </ul>
            </div>
          </DialogDescription>
          <div className="flex flex-wrap justify-end gap-2">
            <Button variant="ghost" size="sm" onClick={() => setConfirmRemove(false)}>
              Cancel
            </Button>
            <Button variant="outline" size="sm" onClick={() => void remove(false)}>
              Soft delete
            </Button>
            <Button variant="destructive" size="sm" onClick={() => void remove(true)}>
              Delete all run files
            </Button>
          </div>
        </DialogContent>
      </Dialog>
      <header className="flex flex-col gap-1 border-b border-border px-6 pt-5 pb-4">
        <SheetTitle className="pr-8">{view.repo}</SheetTitle>
        <SheetDescription className="font-mono text-xs">{shortUrl(view.url)}</SheetDescription>
      </header>

      <div className="flex flex-1 flex-col gap-8 overflow-y-auto px-6 py-6">
        <section className="flex flex-col gap-4">
          <h3 className="text-sm font-semibold text-heading">Repository</h3>
          <Field label="Git URL" htmlFor="re-url">
            <Input id="re-url" value={draft.url} onChange={(e) => patch({ url: e.target.value })} disabled={gitLocked} className="font-mono" />
          </Field>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Branch" htmlFor="re-branch">
              <Input id="re-branch" value={draft.branch} onChange={(e) => patch({ branch: e.target.value })} disabled={gitLocked} placeholder="default branch" className="font-mono" />
            </Field>
            <Field label="Churn window (days)" htmlFor="re-window">
              <Input id="re-window" type="number" min={7} max={1095} value={draft.window_days} onChange={(e) => patch({ window_days: Number(e.target.value) || 365 })} disabled={!view.added} className="font-mono tabular-nums" />
            </Field>
          </div>
          {gitLocked && (
            <p className="text-xs text-muted-foreground">
              {view.added ? "URL and branch are fixed once the repository is cloned." : "URL and branch for this repository come from repos.yaml."}
            </p>
          )}
        </section>

        <section className="flex flex-col gap-4 border-t border-border pt-6">
          <h3 className="text-sm font-semibold text-heading">History</h3>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="From" htmlFor="re-since">
              <Input id="re-since" type="date" value={draft.history_from} onChange={(e) => patch({ history_from: e.target.value })} className="font-mono tabular-nums dark:[color-scheme:dark]" />
            </Field>
            <Field label="Until (empty = newest commit)" htmlFor="re-until">
              <Input id="re-until" type="date" value={draft.history_until} min={draft.history_from} onChange={(e) => patch({ history_until: e.target.value })} className="font-mono tabular-nums dark:[color-scheme:dark]" />
            </Field>
          </div>
          <ScheduleFields
            every={draft.schedule.every}
            onChange={(every) => patch({ schedule: { ...draft.schedule, every } })}
            from={draft.history_from}
            until={draft.history_until}
            idBase="re-sched"
          />
          <p className="text-xs text-muted-foreground">
            The timeline covers this range; Analyse looks at its end. An earlier start fetches more history on the next run.
          </p>
        </section>
      </div>

      <footer className="flex flex-wrap items-center gap-2 border-t border-border px-6 py-4">
        {error && (
          <p role="alert" className="flex w-full items-start gap-1.5 text-xs text-destructive">
            <AlertTriangle className="mt-0.5 size-3.5 shrink-0" aria-hidden /> {error}
          </p>
        )}
        <Button variant="ghost" size="sm" onClick={() => setConfirmRemove(true)} disabled={busy !== null} className="text-destructive hover:text-destructive">
          {busy === "remove" ? <Loader2 className="animate-spin" /> : <Trash2 />}
          Remove from list
        </Button>
        <div className="ml-auto flex items-center gap-2">
          <Button variant="ghost" size="sm" onClick={onClose} disabled={busy !== null}>
            Cancel
          </Button>
          <Button variant="outline" size="sm" onClick={() => save(false)} disabled={busy !== null}>
            {busy === "save" && <Loader2 className="animate-spin" />}
            Save
          </Button>
          <Button size="sm" onClick={() => save(true)} disabled={busy !== null}>
            {busy === "run" ? <Loader2 className="animate-spin" /> : <History />}
            Save and build timeline
          </Button>
        </div>
      </footer>
    </div>
  )
}

// ---- table ---------------------------------------------------------------------------------------------------
interface Props {
  pastRuns: PastRun[]
  loading?: boolean
  activeRunId?: string | null
  onSelectRun: (run: PastRun) => void
  onLoadReportFile: (file: File) => void
  onOpenTimeline?: (repo: string) => void
  /** analyse a repo's newest commit (POST /api/analyze) */
  onAnalyze?: (repo: string) => void
  analyzingRepo?: string | null
  /** bump to reload the repo list (e.g. after the add form saved one) */
  refreshKey?: number
  onRepoRemoved?: (repo: string) => void
}

/** Repositories and their runs in one table: status, newest run, timeline, actions; each row expands to its runs. */
export function RepoTable({ pastRuns, loading, activeRunId, onSelectRun, onLoadReportFile, onOpenTimeline, onAnalyze, analyzingRepo, refreshKey = 0, onRepoRemoved }: Props) {
  const [views, setViews] = useState<ScheduleView[] | null>(null)
  const [editing, setEditing] = useState<ScheduleView | null>(null)
  const [query, setQuery] = useState("")
  const [error, setError] = useState<string | null>(null)
  const fileInputRef = useRef<HTMLInputElement>(null)
  const timer = useRef<number | null>(null)

  const refresh = useCallback(async () => {
    try {
      const res = await fetch("/api/schedules")
      setViews(res.ok ? ((await res.json()) as ScheduleView[]) : [])
    } catch {
      setViews([]) // static mode: the table still lists past runs
    }
  }, [])

  useEffect(() => {
    refresh()
  }, [refresh, refreshKey, pastRuns.length])

  const anyRunning = views?.some((v) => v.job.state === "running" || v.job.state === "resolving") ?? false
  useEffect(() => {
    if (!anyRunning) return
    timer.current = window.setInterval(refresh, 1500)
    return () => {
      if (timer.current) window.clearInterval(timer.current)
    }
  }, [anyRunning, refresh])

  const rows = useMemo<Row[]>(() => {
    const byRepo = new Map<string, Row>()
    for (const v of views ?? []) byRepo.set(v.repo, { repo: v.repo, view: v, runs: [] })
    for (const run of pastRuns) {
      const row = byRepo.get(run.repo) ?? { repo: run.repo, view: null, runs: [] }
      row.runs.push(run)
      byRepo.set(run.repo, row)
    }
    for (const row of byRepo.values()) row.runs.sort((a, b) => b.committed_at.localeCompare(a.committed_at))
    const needle = query.trim().toLowerCase()
    return [...byRepo.values()]
      .filter((r) => !needle || `${r.repo} ${r.view?.url ?? ""} ${r.runs.map((x) => x.sha).join(" ")}`.toLowerCase().includes(needle))
      .sort((a, b) => (b.runs[0]?.committed_at ?? "").localeCompare(a.runs[0]?.committed_at ?? "") || a.repo.localeCompare(b.repo))
  }, [views, pastRuns, query])

  const upsert = (v: ScheduleView) => setViews((prev) => (prev ? (prev.some((x) => x.repo === v.repo) ? prev.map((x) => (x.repo === v.repo ? v : x)) : [...prev, v]) : [v]))

  // Both actions take minutes and clone on first use, so each asks first.
  const [confirm, setConfirm] = useState<{ kind: "analyse" | "timeline"; repo: string } | null>(null)
  const confirmView = confirm ? (views ?? []).find((v) => v.repo === confirm.repo) : undefined
  const confirmPoints = confirmView?.schedule ? estimatePoints(confirmView.schedule) : 0
  const [confirmNum, confirmUnit] = duration(confirmPoints)

  const runTimeline = async (repo: string) => {
    setError(null)
    try {
      upsert(await startTimeline(repo))
    } catch (e) {
      setError(`${repo}: ${errorText(e)}`)
    }
  }

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <div className="relative min-w-[200px] flex-1">
          <Search className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground" />
          <Input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search repository, URL or SHA…" aria-label="Search repositories" className="pr-8 pl-8" />
          {query && (
            <Button variant="ghost" size="icon-xs" onClick={() => setQuery("")} aria-label="Clear search" className="absolute top-1/2 right-1 -translate-y-1/2 text-muted-foreground">
              <X />
            </Button>
          )}
        </div>
        <input
          ref={fileInputRef}
          type="file"
          accept=".json,application/json"
          className="hidden"
          onChange={(e) => {
            const file = e.target.files?.[0]
            if (file) onLoadReportFile(file)
            e.target.value = ""
          }}
        />
        <Button variant="outline" onClick={() => fileInputRef.current?.click()}>
          <Upload />
          Load report.json
        </Button>
      </div>

      {error && (
        <p role="alert" className="flex items-start gap-1.5 text-xs text-destructive">
          <AlertTriangle className="mt-0.5 size-3.5 shrink-0" aria-hidden /> {error}
        </p>
      )}

      <div className="hidden grid-cols-[auto_minmax(0,1.3fr)_minmax(0,1fr)_minmax(0,1fr)_auto] gap-x-3 border-b border-border pb-2 text-xs text-muted-foreground md:grid">
        <span className="w-5" />
        <span>Repository</span>
        <span>Latest run</span>
        <span>Timeline</span>
        <span className="w-48" />
      </div>

      {views === null || loading ? (
        <p className="flex items-center gap-1.5 py-4 text-sm text-muted-foreground">
          <Loader2 className="size-3.5 animate-spin" aria-hidden /> Loading repositories…
        </p>
      ) : rows.length === 0 ? (
        <p className="py-6 text-sm text-muted-foreground">{query ? "No repository matches the search." : "No repositories yet. Add one with its Git URL."}</p>
      ) : (
        <ul className="flex flex-col">
          {rows.map((row) => (
            <RepoRow
              key={row.repo}
              row={row}
              activeRunId={activeRunId}
              analyzing={analyzingRepo === row.repo}
              onSelectRun={onSelectRun}
              onOpenTimeline={onOpenTimeline}
              onAnalyze={onAnalyze ? (repo) => setConfirm({ kind: "analyse", repo }) : undefined}
              onRunTimeline={(repo) => setConfirm({ kind: "timeline", repo })}
              onEdit={() => row.view && setEditing(row.view)}
            />
          ))}
        </ul>
      )}

      <ConfirmDialog
        open={confirm !== null}
        title={confirm?.kind === "analyse" ? `Analyse ${confirm.repo}?` : `Build the timeline for ${confirm?.repo ?? ""}?`}
        description={
          confirm?.kind === "analyse" ? (
            <p>
              Analyses the newest commit, including the LLM review of the top files.
              {confirmView && !confirmView.cloned && " The repository is cloned first."} This usually takes one to a few minutes.
            </p>
          ) : (
            <p>
              {confirmView?.schedule && describeSchedule(confirmView.schedule)}: ≈ <span className="font-mono text-foreground tabular-nums">{confirmPoints}</span> points, up to{" "}
              <span className="font-mono text-foreground tabular-nums">{confirmNum}</span> {confirmUnit}. Points already analysed are reused.
              {confirmView && !confirmView.cloned && " The repository is cloned first."}
            </p>
          )
        }
        confirmLabel={confirm?.kind === "analyse" ? "Analyse" : "Build timeline"}
        onConfirm={() => {
          const c = confirm
          setConfirm(null)
          if (!c) return
          if (c.kind === "analyse") onAnalyze?.(c.repo)
          else runTimeline(c.repo)
        }}
        onCancel={() => setConfirm(null)}
      />

      <Sheet open={editing !== null} onOpenChange={(o) => !o && setEditing(null)}>
        <SheetContent>
          {editing && (
            <RepoEditor
              key={editing.repo}
              view={editing}
              onClose={() => setEditing(null)}
              onSaved={async (v, andRun) => {
                upsert(v)
                setEditing(null)
                if (andRun) setConfirm({ kind: "timeline", repo: v.repo })
              }}
              onRemoved={(repo) => {
                setViews((prev) => prev?.filter((x) => x.repo !== repo) ?? prev)
                setEditing(null)
                onRepoRemoved?.(repo)
                refresh()
              }}
            />
          )}
        </SheetContent>
      </Sheet>
    </div>
  )
}
