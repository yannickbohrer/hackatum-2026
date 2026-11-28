import { useMemo, useRef, useState } from "react"
import { ArrowRight, ChevronLeft, ChevronRight, Search, Upload, X } from "lucide-react"

import type { PastRun } from "@/App"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select"
import { cn } from "@/lib/utils"

const PAGE_SIZE = 8

function StatusLed({ run }: { run: PastRun }) {
  const isError = run.status === "error"
  const findingsCount = run.findings_count ?? run.report?.counts?.findings ?? run.report?.findings?.length ?? 0
  const hasFindings = !isError && findingsCount > 0
  const tooltip =
    run.status_note ||
    (isError ? "Run failed" : hasFindings ? `${findingsCount} findings` : "No findings")
  return (
    <span
      role="status"
      title={tooltip}
      aria-label={isError ? `Error: ${tooltip}` : hasFindings ? `Findings: ${tooltip}` : `Clean: ${tooltip}`}
      className={cn(
        "inline-block size-2.5 shrink-0 rounded-full ring-2",
        isError
          ? "bg-destructive ring-destructive/25"
          : hasFindings
            ? "bg-rose-400/90 ring-rose-400/25 dark:bg-rose-400/80"
            : "bg-emerald-500 ring-emerald-500/25 dark:bg-emerald-400",
      )}
    />
  )
}

interface Props {
  pastRuns: PastRun[]
  loading?: boolean
  /** When set (Config view), rows show Load/Active instead of opening on click. */
  activeRunId?: string | null
  onSelectRun: (run: PastRun) => void
  onLoadReportFile: (file: File) => void
}

function RunMeta({ run }: { run: PastRun }) {
  return (
    <span className="flex min-w-0 flex-wrap items-baseline gap-x-4 gap-y-1 text-xs text-muted-foreground">
      <span>
        commit <span className="font-mono text-foreground/80">{run.sha.slice(0, 10)}</span>
      </span>
      <span>
        committed <span className="font-mono text-foreground/80">{run.committed_at.slice(0, 10)}</span>
      </span>
      {run.window && (
        <span>
          window{" "}
          <span className="font-mono text-foreground/80">
            {run.window.from.slice(0, 10)} → {run.window.to.slice(0, 10)}
          </span>
        </span>
      )}
    </span>
  )
}

export function PastRunsSection({ pastRuns, loading = false, activeRunId, onSelectRun, onLoadReportFile }: Props) {
  const fileInputRef = useRef<HTMLInputElement>(null)
  const [query, setQuery] = useState("")
  const [repoFilter, setRepoFilter] = useState<string>("all")
  const [page, setPage] = useState(1)

  const repos = useMemo(() => [...new Set(pastRuns.map((r) => r.repo))].sort((a, b) => a.localeCompare(b)), [pastRuns])

  const filtered = useMemo(() => {
    const needle = query.trim().toLowerCase()
    return pastRuns.filter((run) => {
      if (repoFilter !== "all" && run.repo !== repoFilter) return false
      if (!needle) return true
      const hay = `${run.repo} ${run.sha} ${run.committed_at} ${run.window ? `${run.window.from} ${run.window.to}` : ""}`.toLowerCase()
      return hay.includes(needle)
    })
  }, [pastRuns, query, repoFilter])

  const totalPages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE))
  const safePage = Math.min(page, totalPages)
  const startIdx = (safePage - 1) * PAGE_SIZE
  const visibleRuns = filtered.slice(startIdx, startIdx + PAGE_SIZE)

  const showControls = pastRuns.length > 1 || query.length > 0 || repoFilter !== "all"
  const resetFilters = () => {
    setQuery("")
    setRepoFilter("all")
    setPage(1)
  }

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2">
        {showControls && (
          <>
            <div className="relative min-w-[200px] flex-1">
              <Search className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground" />
              <Input
                value={query}
                onChange={(e) => {
                  setQuery(e.target.value)
                  setPage(1)
                }}
                placeholder="Search repo, SHA, or date…"
                aria-label="Search past runs"
                className="pr-8 pl-8"
              />
              {query && (
                <Button
                  variant="ghost"
                  size="icon-xs"
                  onClick={() => {
                    setQuery("")
                    setPage(1)
                  }}
                  aria-label="Clear search"
                  className="absolute top-1/2 right-1 -translate-y-1/2 text-muted-foreground"
                >
                  <X />
                </Button>
              )}
            </div>
            {repos.length > 1 && (
              <NativeSelect
                value={repoFilter}
                onChange={(e) => {
                  setRepoFilter(e.target.value)
                  setPage(1)
                }}
                aria-label="Filter by repository"
              >
                <NativeSelectOption value="all">All repos ({repos.length})</NativeSelectOption>
                {repos.map((r) => (
                  <NativeSelectOption key={r} value={r}>
                    {r}
                  </NativeSelectOption>
                ))}
              </NativeSelect>
            )}
          </>
        )}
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
        <Button variant="outline" size="sm" onClick={() => fileInputRef.current?.click()} className="ml-auto">
          <Upload />
          Load report.json
        </Button>
      </div>

        {loading && pastRuns.length === 0 ? (
          <p className="py-2 text-sm text-muted-foreground">Looking for available runs…</p>
        ) : pastRuns.length === 0 ? (
          <p className="rounded-lg border border-dashed border-border p-4 text-sm text-muted-foreground">
            No past runs yet. Start a new analysis or load a local <code className="font-mono text-xs">report.json</code>.
          </p>
        ) : filtered.length === 0 ? (
          <div className="flex items-center justify-between gap-3 rounded-lg border border-dashed border-border p-4 text-sm text-muted-foreground">
            <span>No runs match these filters.</span>
            <Button variant="link" size="sm" onClick={resetFilters} className="text-link">
              Clear filters
            </Button>
          </div>
        ) : (
          <ul className="divide-y divide-border border-y border-border">
            {visibleRuns.map((run) => {
              const active = activeRunId != null && run.id === activeRunId
              const isError = run.status === "error"
              const canOpen = Boolean(run.report || run.url)
              return (
                <li key={run.id}>
                  {activeRunId !== undefined ? (
                    <div className="flex items-center justify-between gap-3 px-2 py-3">
                      <div className="flex min-w-0 flex-col gap-1">
                        <span className="inline-flex items-center gap-2 text-sm font-semibold text-foreground">
                          <StatusLed run={run} />
                          <span className="truncate">{run.repo}</span>
                        </span>
                        <RunMeta run={run} />
                      </div>
                      {active ? (
                        <Badge variant="secondary">Active</Badge>
                      ) : isError && !canOpen ? (
                        <Badge variant="outline" className="border-rose-500/30 text-rose-700 dark:text-rose-300" title={run.status_note ?? undefined}>
                          Error
                        </Badge>
                      ) : (
                        <Button variant="outline" size="sm" onClick={() => onSelectRun(run)}>
                          Load
                        </Button>
                      )}
                    </div>
                  ) : (
                    <button
                      type="button"
                      disabled={isError && !canOpen}
                      onClick={() => canOpen && onSelectRun(run)}
                      className={cn(
                        "group flex w-full items-center justify-between gap-3 rounded-md px-2 py-3 text-left transition-colors",
                        isError && !canOpen ? "cursor-not-allowed opacity-70" : "hover:bg-muted/60",
                      )}
                    >
                      <span className="flex min-w-0 flex-col gap-1">
                        <span className="inline-flex items-center gap-2 text-sm font-semibold text-foreground group-hover:text-link">
                          <StatusLed run={run} />
                          <span className="truncate">{run.repo}</span>
                        </span>
                        <RunMeta run={run} />
                      </span>
                      {isError && !canOpen ? (
                        <Badge variant="outline" className="shrink-0 border-rose-500/30 text-rose-700 dark:text-rose-300">
                          Error
                        </Badge>
                      ) : (
                        <ArrowRight className="size-4 shrink-0 text-muted-foreground transition-transform group-hover:translate-x-0.5 group-hover:text-link" />
                      )}
                    </button>
                  )}
                </li>
              )
            })}
          </ul>
        )}

        {totalPages > 1 && (
          <div className="flex items-center justify-between border-t border-border pt-3 text-xs text-muted-foreground">
            <span className="font-mono">
              {startIdx + 1}–{Math.min(startIdx + PAGE_SIZE, filtered.length)} of {filtered.length}
            </span>
            <div className="flex items-center gap-1.5">
              <Button variant="outline" size="xs" onClick={() => setPage((p) => Math.max(1, p - 1))} disabled={safePage <= 1}>
                <ChevronLeft />
                Prev
              </Button>
              <span className="px-1.5 font-mono text-foreground">
                {safePage} / {totalPages}
              </span>
              <Button
                variant="outline"
                size="xs"
                onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                disabled={safePage >= totalPages}
              >
                Next
                <ChevronRight />
              </Button>
            </div>
          </div>
        )}
    </div>
  )
}
