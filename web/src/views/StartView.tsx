import { Loader2, Play } from "lucide-react"

import type { PastRun } from "@/App"
import { PastRunsSection } from "@/components/PastRunsSection"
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
  return (
    <div className="mx-auto flex max-w-2xl flex-col gap-6 pt-8">
      <PastRunsSection
        pastRuns={pastRuns}
        loading={loadingRuns}
        onSelectRun={onSelectRun}
        onLoadReportFile={onLoadReportFile}
      />

      {/* New Analysis */}
      <section className="rounded-xl border border-border bg-card p-6 shadow-xs">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <h2 className="text-base font-bold tracking-tight text-[#022D94] dark:text-white">New Analysis</h2>
          <button
            onClick={onRunAnalysis}
            disabled={analyzing}
            className="inline-flex items-center gap-2 rounded-lg bg-primary px-4 py-2 text-xs font-semibold text-primary-foreground transition-opacity hover:opacity-90 disabled:opacity-50"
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
              className="rounded-lg border border-border bg-background px-3 py-2 text-sm text-foreground outline-none focus:border-[#005EA8] dark:focus:border-[#60A5FA]"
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
                  className="rounded-lg border border-border bg-background px-3 py-2 font-mono text-sm text-foreground outline-none focus:border-[#005EA8] dark:focus:border-[#60A5FA] dark:[color-scheme:dark]"
                />
              </div>
              <div className="flex flex-col gap-1.5">
                <span className="text-xs text-muted-foreground">End date</span>
                <input
                  type="date"
                  value={config.endDate}
                  onChange={(e) => onConfigChange({ endDate: e.target.value })}
                  className="rounded-lg border border-border bg-background px-3 py-2 font-mono text-sm text-foreground outline-none focus:border-[#005EA8] dark:focus:border-[#60A5FA] dark:[color-scheme:dark]"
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
                className="rounded-lg border border-border bg-background px-3 py-2 font-mono text-sm text-foreground outline-none focus:border-[#005EA8] dark:focus:border-[#60A5FA]"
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
    </div>
  )
}
