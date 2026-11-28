import { useMemo, useRef, useState } from "react"
import { ArrowRight, ChevronLeft, ChevronRight, History, Search, Upload, X } from "lucide-react"

import type { PastRun } from "@/App"
import { cn } from "@/lib/utils"

const PAGE_SIZE = 8

interface Props {
  pastRuns: PastRun[]
  loading?: boolean
  activeRunId?: string | null
  onSelectRun: (run: PastRun) => void
  onLoadReportFile: (file: File) => void
}

export function PastRunsSection({ pastRuns, loading = false, activeRunId, onSelectRun, onLoadReportFile }: Props) {
  const fileInputRef = useRef<HTMLInputElement>(null)
  const [query, setQuery] = useState("")
  const [repoFilter, setRepoFilter] = useState<string>("all")
  const [page, setPage] = useState(1)

  const repos = useMemo(() => {
    const set = new Set(pastRuns.map((r) => r.repo))
    return [...set].sort((a, b) => a.localeCompare(b))
  }, [pastRuns])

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
  const isFiltered = query.trim().length > 0 || repoFilter !== "all"

  return (
    <section className="rounded-xl border border-border bg-card p-6 shadow-xs">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <History className="size-4 text-[#022D94] dark:text-[#60A5FA]" />
          <h2 className="text-base font-bold tracking-tight text-[#022D94] dark:text-white">
            Past Runs
            {pastRuns.length > 0 && (
              <span className="ml-2 font-mono text-xs font-normal text-muted-foreground">
                {isFiltered ? `${filtered.length}/${pastRuns.length}` : pastRuns.length}
              </span>
            )}
          </h2>
        </div>

        <div>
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
          <button
            onClick={() => fileInputRef.current?.click()}
            className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-background px-3 py-1.5 text-xs font-medium text-foreground transition-colors hover:bg-muted"
          >
            <Upload className="size-3.5" />
            Load report.json
          </button>
        </div>
      </div>

      {showControls && (
        <div className="mt-4 flex flex-wrap items-center gap-2">
          <div className="relative min-w-[200px] flex-1">
            <Search className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground" />
            <input
              value={query}
              onChange={(e) => {
                setQuery(e.target.value)
                setPage(1)
              }}
              placeholder="Search repo, SHA, or date…"
              aria-label="Search past runs"
              className="w-full rounded-lg border border-border bg-background py-1.5 pr-7 pl-8 text-xs text-foreground outline-none placeholder:text-muted-foreground focus:border-[#005EA8] dark:focus:border-[#60A5FA]"
            />
            {query && (
              <button
                onClick={() => {
                  setQuery("")
                  setPage(1)
                }}
                aria-label="Clear search"
                className="absolute top-1/2 right-2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
              >
                <X className="size-3.5" />
              </button>
            )}
          </div>

          {repos.length > 1 && (
            <select
              value={repoFilter}
              onChange={(e) => {
                setRepoFilter(e.target.value)
                setPage(1)
              }}
              aria-label="Filter by repository"
              className="rounded-lg border border-border bg-background px-2.5 py-1.5 text-xs text-foreground outline-none focus:border-[#005EA8] dark:focus:border-[#60A5FA]"
            >
              <option value="all">All repos ({repos.length})</option>
              {repos.map((r) => (
                <option key={r} value={r}>
                  {r}
                </option>
              ))}
            </select>
          )}
        </div>
      )}

      {loading && pastRuns.length === 0 ? (
        <p className="mt-4 text-xs text-muted-foreground">Checking for available runs…</p>
      ) : pastRuns.length === 0 ? (
        <p className="mt-4 rounded-lg border border-dashed border-border p-4 text-xs text-muted-foreground">
          No past runs found. Start a new analysis below or load a local <code className="font-mono">report.json</code>.
        </p>
      ) : filtered.length === 0 ? (
        <div className="mt-4 flex items-center justify-between rounded-lg border border-dashed border-border p-4 text-xs text-muted-foreground">
          <span>No runs match the current filter.</span>
          <button
            onClick={() => {
              setQuery("")
              setRepoFilter("all")
              setPage(1)
            }}
            className="font-medium text-[#005EA8] hover:underline dark:text-[#60A5FA]"
          >
            Reset
          </button>
        </div>
      ) : (
        <>
          <ul className="mt-4 divide-y divide-border">
            {visibleRuns.map((run) => {
              const active = activeRunId != null && run.id === activeRunId
              return (
                <li key={run.id}>
                  {activeRunId !== undefined ? (
                    <div className="flex items-center justify-between gap-3 py-2.5 text-xs">
                      <div className="flex min-w-0 flex-wrap items-center gap-x-2.5 gap-y-1">
                        <span className="truncate font-semibold text-foreground">{run.repo}</span>
                        <span className="font-mono text-muted-foreground">{run.sha.slice(0, 10)}</span>
                        <span className="font-mono text-muted-foreground">{run.committed_at.slice(0, 10)}</span>
                        {run.window && (
                          <span className="font-mono text-muted-foreground">
                            {run.window.from.slice(0, 10)} → {run.window.to.slice(0, 10)}
                          </span>
                        )}
                      </div>
                      {active ? (
                        <span className="shrink-0 rounded-md bg-muted px-2 py-0.5 font-mono text-[11px] text-muted-foreground">
                          Active
                        </span>
                      ) : (
                        <button
                          onClick={() => onSelectRun(run)}
                          className="shrink-0 rounded-md border border-border px-2.5 py-1 text-xs text-foreground transition-colors hover:bg-muted"
                        >
                          Load
                        </button>
                      )}
                    </div>
                  ) : (
                    <button
                      onClick={() => onSelectRun(run)}
                      className="group flex w-full items-center justify-between gap-3 py-3 text-left transition-colors hover:text-[#005EA8] dark:hover:text-[#60A5FA]"
                    >
                      <div className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1 text-xs">
                        <span className="text-sm font-semibold text-foreground group-hover:text-[#005EA8] dark:group-hover:text-[#60A5FA]">
                          {run.repo}
                        </span>
                        <span className="font-mono text-muted-foreground">{run.sha.slice(0, 10)}</span>
                        <span className="font-mono text-muted-foreground">{run.committed_at.slice(0, 10)}</span>
                        {run.window && (
                          <span className="font-mono text-muted-foreground">
                            {run.window.from.slice(0, 10)} → {run.window.to.slice(0, 10)}
                          </span>
                        )}
                      </div>
                      <ArrowRight className="-mr-0.5 size-4 shrink-0 text-muted-foreground transition-transform group-hover:translate-x-0.5 group-hover:text-[#005EA8] dark:group-hover:text-[#60A5FA]" />
                    </button>
                  )}
                </li>
              )
            })}
          </ul>

          {totalPages > 1 && (
            <div className="mt-4 flex items-center justify-between border-t border-border pt-3 text-xs text-muted-foreground">
              <span className="font-mono">
                {startIdx + 1}–{Math.min(startIdx + PAGE_SIZE, filtered.length)} of {filtered.length}
              </span>
              <div className="flex items-center gap-1.5">
                <button
                  onClick={() => setPage((p) => Math.max(1, p - 1))}
                  disabled={safePage <= 1}
                  aria-label="Previous page"
                  className={cn(
                    "inline-flex items-center gap-1 rounded-md border border-border px-2 py-1 text-xs text-foreground transition-colors hover:bg-muted disabled:pointer-events-none disabled:opacity-40",
                  )}
                >
                  <ChevronLeft className="size-3.5" />
                  Prev
                </button>
                <span className="px-1.5 font-mono text-foreground">
                  {safePage} / {totalPages}
                </span>
                <button
                  onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                  disabled={safePage >= totalPages}
                  aria-label="Next page"
                  className={cn(
                    "inline-flex items-center gap-1 rounded-md border border-border px-2 py-1 text-xs text-foreground transition-colors hover:bg-muted disabled:pointer-events-none disabled:opacity-40",
                  )}
                >
                  Next
                  <ChevronRight className="size-3.5" />
                </button>
              </div>
            </div>
          )}
        </>
      )}
    </section>
  )
}
