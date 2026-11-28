import { useRef } from "react"
import { ArrowRight, History, Loader2, Play, Upload } from "lucide-react"

import type { PastRun } from "@/App"
import { BorderBeam } from "@/components/ui/border-beam"
import { MagicCard } from "@/components/ui/magic-card"
import { REPOS } from "@/lib/config"
import { cn } from "@/lib/utils"
import type { TimelineMode, UiConfig } from "@/types"

interface Props {
  config: UiConfig
  onConfigChange: (patch: Partial<UiConfig>) => void
  onRunAnalysis: () => void
  analyzing: boolean
  analysisStatus: string | null
  pastRuns: PastRun[]
  loadingRuns: boolean
  onSelectRun: (run: PastRun) => void
  onLoadReportFile: (file: File) => void
}

export function StartView({
  config,
  onConfigChange,
  onRunAnalysis,
  analyzing,
  analysisStatus,
  pastRuns,
  loadingRuns,
  onSelectRun,
  onLoadReportFile,
}: Props) {
  const fileInputRef = useRef<HTMLInputElement>(null)

  return (
    <div className="mx-auto flex max-w-2xl flex-col gap-6 pt-8">
      {/* Past Runs */}
      <MagicCard
        className="rounded-xl shadow-xs"
        gradientSize={260}
        gradientFrom="#6366f1"
        gradientTo="#8b5cf6"
        gradientColor="rgba(99, 102, 241, 0.06)"
        gradientOpacity={1}
      >
        <section className="relative rounded-xl p-6">
          <BorderBeam size={140} duration={14} colorFrom="#6366f1" colorTo="#8b5cf6" borderWidth={1} />
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <History className="size-4 text-muted-foreground" />
            <h2 className="text-sm font-medium text-foreground">Past Runs</h2>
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

        {loadingRuns && pastRuns.length === 0 ? (
          <p className="mt-4 text-xs text-muted-foreground">Checking for available runs…</p>
        ) : pastRuns.length === 0 ? (
          <p className="mt-4 rounded-lg border border-dashed border-border p-4 text-xs text-muted-foreground">
            No past runs found. Start a new analysis below or load a local <code className="font-mono">report.json</code>.
          </p>
        ) : (
          <ul className="mt-4 divide-y divide-border">
            {pastRuns.map((run) => (
              <li key={run.id}>
                <button
                  onClick={() => onSelectRun(run)}
                  className="group flex w-full items-center justify-between gap-3 py-3 text-left transition-colors hover:text-indigo-600 dark:hover:text-indigo-300"
                >
                  <div className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1 text-xs">
                    <span className="text-sm font-medium text-foreground group-hover:text-indigo-600 dark:group-hover:text-indigo-300">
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
                  <ArrowRight className="size-4 shrink-0 text-muted-foreground transition-transform group-hover:translate-x-0.5 group-hover:text-indigo-600 dark:group-hover:text-indigo-300" />
                </button>
              </li>
            ))}
          </ul>
        )}
        </section>
      </MagicCard>

      {/* New Analysis */}
      <MagicCard
        className="rounded-xl shadow-xs"
        gradientSize={260}
        gradientFrom="#6366f1"
        gradientTo="#8b5cf6"
        gradientColor="rgba(99, 102, 241, 0.06)"
        gradientOpacity={1}
      >
        <section className="rounded-xl p-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <h2 className="text-sm font-medium text-foreground">New Analysis</h2>
          <button
            onClick={onRunAnalysis}
            disabled={analyzing}
            className="inline-flex items-center gap-2 rounded-lg bg-primary px-4 py-2 text-xs font-medium text-primary-foreground transition-opacity hover:opacity-90 disabled:opacity-50"
          >
            {analyzing ? <Loader2 className="size-3.5 animate-spin" /> : <Play className="size-3.5" />}
            {analyzing ? "Running…" : "Run analysis"}
          </button>
        </div>

        <div className="mt-5 grid gap-5 sm:grid-cols-2">
          <div className="flex flex-col gap-1.5">
            <span className="text-xs text-muted-foreground">Repository</span>
            <select
              value={config.repo}
              onChange={(e) => onConfigChange({ repo: e.target.value })}
              className="rounded-lg border border-border bg-background px-3 py-2 text-sm text-foreground outline-none focus:border-indigo-500"
            >
              {REPOS.map((r) => (
                <option key={r} value={r}>
                  {r}
                </option>
              ))}
            </select>
          </div>

          <div className="flex flex-col gap-1.5">
            <span className="text-xs text-muted-foreground">Timeline mode</span>
            <div className="inline-flex w-fit rounded-lg border border-border bg-muted/50 p-0.5">
              {(
                [
                  ["date_range", "Date range"],
                  ["commits", "Last X commits"],
                ] as readonly (readonly [TimelineMode, string])[]
              ).map(([v, label]) => (
                <button
                  key={v}
                  onClick={() => onConfigChange({ timelineMode: v })}
                  className={cn(
                    "rounded-md px-3 py-1.5 text-xs transition-colors",
                    config.timelineMode === v
                      ? "bg-primary font-medium text-primary-foreground"
                      : "text-muted-foreground hover:text-foreground",
                  )}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>
        </div>

        <div className="mt-4">
          {config.timelineMode === "date_range" ? (
            <div className="grid gap-4 sm:grid-cols-2">
              <div className="flex flex-col gap-1.5">
                <span className="text-xs text-muted-foreground">Start date</span>
                <input
                  type="date"
                  value={config.startDate}
                  onChange={(e) => onConfigChange({ startDate: e.target.value })}
                  className="rounded-lg border border-border bg-background px-3 py-2 font-mono text-sm text-foreground outline-none focus:border-indigo-500 dark:[color-scheme:dark]"
                />
              </div>
              <div className="flex flex-col gap-1.5">
                <span className="text-xs text-muted-foreground">End date</span>
                <input
                  type="date"
                  value={config.endDate}
                  onChange={(e) => onConfigChange({ endDate: e.target.value })}
                  className="rounded-lg border border-border bg-background px-3 py-2 font-mono text-sm text-foreground outline-none focus:border-indigo-500 dark:[color-scheme:dark]"
                />
              </div>
            </div>
          ) : (
            <div className="flex max-w-xs flex-col gap-1.5">
              <span className="text-xs text-muted-foreground">Last commits</span>
              <input
                type="number"
                min={1}
                max={50000}
                value={config.lastCommits}
                onChange={(e) => onConfigChange({ lastCommits: Math.max(1, Number(e.target.value) || 1) })}
                className="rounded-lg border border-border bg-background px-3 py-2 font-mono text-sm text-foreground outline-none focus:border-indigo-500"
              />
            </div>
          )}
        </div>

        {analysisStatus && (
          <p className="mt-4 rounded-lg border border-border bg-muted/50 px-3.5 py-2.5 font-mono text-xs text-foreground">
            {analysisStatus}
          </p>
        )}
        </section>
      </MagicCard>
    </div>
  )
}
