import { useRef } from "react"
import { History, Loader2, Play, RotateCcw, Upload } from "lucide-react"

import type { PastRun } from "@/App"
import { isConfigModified, REPOS } from "@/lib/config"
import { cn } from "@/lib/utils"
import type { Dimension, EdgeMode, Report, TimelineMode, UiConfig } from "@/types"

interface Props {
  report: Report
  config: UiConfig
  onChange: (patch: Partial<UiConfig>) => void
  onReset: () => void
  onRunAnalysis: () => void
  analyzing: boolean
  analysisStatus: string | null
  pastRuns: PastRun[]
  activeRunId: string | null
  onSelectRun: (run: PastRun) => void
  onLoadReportFile: (file: File) => void
}

export function ConfigView({
  report,
  config,
  onChange,
  onReset,
  onRunAnalysis,
  analyzing,
  analysisStatus,
  pastRuns,
  activeRunId,
  onSelectRun,
  onLoadReportFile,
}: Props) {
  const modified = isConfigModified(config)
  const fileInputRef = useRef<HTMLInputElement>(null)

  return (
    <div className="flex flex-col gap-6">
      {/* 1 · Run Analysis & Timeline */}
      <section className="rounded-xl border border-border bg-card p-6 shadow-xs">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h2 className="text-base font-bold tracking-tight text-[#022D94] dark:text-white">Analysis &amp; Timeline</h2>
            <div className="mt-1.5 h-0.5 w-8 rounded-full bg-[#FFBB1C]" />
          </div>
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
          <Field label="Repository">
            <select
              value={config.repo}
              onChange={(e) => onChange({ repo: e.target.value })}
              className="rounded-lg border border-border bg-background px-3 py-2 text-sm text-foreground outline-none focus:border-[#005EA8] dark:focus:border-[#FFBB1C]"
            >
              {REPOS.map((r) => (
                <option key={r} value={r}>
                  {r}
                </option>
              ))}
            </select>
          </Field>

          <Field label="Timeline mode">
            <OptionRow<TimelineMode>
              value={config.timelineMode}
              onChange={(timelineMode) => onChange({ timelineMode })}
              options={[
                ["date_range", "Date range"],
                ["commits", "Last X commits"],
              ]}
            />
          </Field>
        </div>

        <div className="mt-4">
          {config.timelineMode === "date_range" ? (
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Start date">
                <input
                  type="date"
                  value={config.startDate}
                  onChange={(e) => onChange({ startDate: e.target.value })}
                  className="rounded-lg border border-border bg-background px-3 py-2 font-mono text-sm text-foreground outline-none focus:border-[#005EA8] dark:focus:border-[#FFBB1C] dark:[color-scheme:dark]"
                />
              </Field>
              <Field label="End date">
                <input
                  type="date"
                  value={config.endDate}
                  onChange={(e) => onChange({ endDate: e.target.value })}
                  className="rounded-lg border border-border bg-background px-3 py-2 font-mono text-sm text-foreground outline-none focus:border-[#005EA8] dark:focus:border-[#FFBB1C] dark:[color-scheme:dark]"
                />
              </Field>
            </div>
          ) : (
            <div className="max-w-xs">
              <Field label="Last commits">
                <input
                  type="number"
                  min={1}
                  max={50000}
                  value={config.lastCommits}
                  onChange={(e) => onChange({ lastCommits: Math.max(1, Number(e.target.value) || 1) })}
                  className="rounded-lg border border-border bg-background px-3 py-2 font-mono text-sm text-foreground outline-none focus:border-[#005EA8] dark:focus:border-[#FFBB1C]"
                />
              </Field>
            </div>
          )}
        </div>

        {analysisStatus && (
          <p className="mt-4 rounded-lg border border-border bg-muted/50 px-3.5 py-2.5 font-mono text-xs text-foreground">
            {analysisStatus}
          </p>
        )}
      </section>

      {/* 2 · Past Runs */}
      <section className="rounded-xl border border-border bg-card p-6 shadow-xs">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="flex items-center gap-2">
              <History className="size-4 text-[#022D94] dark:text-[#FFBB1C]" />
              <h2 className="text-base font-bold tracking-tight text-[#022D94] dark:text-white">Past Runs</h2>
            </div>
            <div className="mt-1.5 h-0.5 w-8 rounded-full bg-[#FFBB1C]" />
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

        <ul className="mt-4 divide-y divide-border">
          {pastRuns.map((run) => {
            const active = run.id === activeRunId
            return (
              <li key={run.id} className="flex items-center justify-between gap-3 py-2.5 text-xs">
                <div className="flex min-w-0 items-center gap-2.5">
                  <span className="truncate font-medium text-foreground">{run.repo}</span>
                  <span className="font-mono text-muted-foreground">{run.sha.slice(0, 10)}</span>
                  <span className="font-mono text-muted-foreground">{run.committed_at.slice(0, 10)}</span>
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
              </li>
            )
          })}
        </ul>
      </section>

      {/* 3 · Filters & Thresholds */}
      <div className="grid gap-6 md:grid-cols-2">
        <section className="flex flex-col gap-4 rounded-xl border border-border bg-card p-6">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-medium text-foreground">Filters</h2>
            {modified && (
              <button onClick={onReset} className="inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground">
                <RotateCcw className="size-3" /> Reset
              </button>
            )}
          </div>

          <Field label="Graph edges">
            <OptionRow<EdgeMode>
              value={config.edgeMode}
              onChange={(edgeMode) => onChange({ edgeMode })}
              options={[
                ["back", "Back-edges"],
                ["breaks", "Breaks"],
                ["all", "All"],
              ]}
            />
          </Field>

          <Field label="Edge cap">
            <OptionRow<number>
              value={config.edgeLimit}
              onChange={(edgeLimit) => onChange({ edgeLimit })}
              options={[
                [12, "Top 12"],
                [30, "Top 30"],
                [Infinity, "All"],
              ]}
            />
          </Field>

          <Field label={`Min edge weight: ${config.minEdgeWeight}`}>
            <input
              type="range"
              min={1}
              max={100}
              value={config.minEdgeWeight}
              onChange={(e) => onChange({ minEdgeWeight: Number(e.target.value) })}
              className="w-full accent-[#022D94] dark:accent-[#FFBB1C]"
            />
          </Field>

          <Field label="Findings dimension">
            <OptionRow<"all" | Dimension>
              value={config.dimensionFilter}
              onChange={(dimensionFilter) => onChange({ dimensionFilter })}
              options={[
                ["all", "All"],
                ["coupling", "Coupling"],
                ["change_risk", "Change risk"],
              ]}
            />
          </Field>

          <div className="flex flex-col gap-2.5 pt-1 text-xs text-foreground">
            <label className="flex cursor-pointer items-center gap-2.5">
              <input
                type="checkbox"
                checked={config.cycleOnly}
                onChange={(e) => onChange({ cycleOnly: e.target.checked })}
                className="accent-[#022D94] dark:accent-[#FFBB1C]"
              />
              <span>Cycle members only</span>
            </label>
            <label className="flex cursor-pointer items-center gap-2.5">
              <input
                type="checkbox"
                checked={config.hideIsolated}
                onChange={(e) => onChange({ hideIsolated: e.target.checked })}
                className="accent-[#022D94] dark:accent-[#FFBB1C]"
              />
              <span>Hide isolated modules</span>
            </label>
          </div>
        </section>

        <section className="flex flex-col gap-4 rounded-xl border border-border bg-card p-6">
          <h2 className="text-sm font-medium text-foreground">Alert Thresholds</h2>

          <Field label={`Boundary breaks ≥ ${config.highBreaksThreshold}`}>
            <input
              type="range"
              min={5}
              max={500}
              step={5}
              value={config.highBreaksThreshold}
              onChange={(e) => onChange({ highBreaksThreshold: Number(e.target.value) })}
              className="w-full accent-[#022D94] dark:accent-[#FFBB1C]"
            />
          </Field>

          <Field label={`Exposure ≥ ${config.highExposureThreshold}%`}>
            <input
              type="range"
              min={10}
              max={100}
              step={5}
              value={config.highExposureThreshold}
              onChange={(e) => onChange({ highExposureThreshold: Number(e.target.value) })}
              className="w-full accent-[#022D94] dark:accent-[#FFBB1C]"
            />
          </Field>

          <Field label={`Incoming fan-in ≥ ${config.highFanInThreshold} modules`}>
            <input
              type="range"
              min={2}
              max={30}
              step={1}
              value={config.highFanInThreshold}
              onChange={(e) => onChange({ highFanInThreshold: Number(e.target.value) })}
              className="w-full accent-[#022D94] dark:accent-[#FFBB1C]"
            />
          </Field>

          <div className="mt-auto border-t border-border pt-4 font-mono text-[11px] text-muted-foreground">
            Loaded: {report.repo.name} @ {report.repo.sha.slice(0, 10)} · {report.repo.committed_at.slice(0, 10)} · sha256{" "}
            {report.analysis.sha256.slice(0, 10)}
          </div>
        </section>
      </div>
    </div>
  )
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-1.5">
      <span className="text-xs text-muted-foreground">{label}</span>
      {children}
    </div>
  )
}

function OptionRow<T extends string | number>({
  value,
  onChange,
  options,
}: {
  value: T
  onChange: (v: T) => void
  options: readonly (readonly [T, string])[]
}) {
  return (
    <div className="inline-flex w-fit flex-wrap rounded-lg border border-border bg-muted/50 p-0.5">
      {options.map(([v, label]) => (
        <button
          key={String(v)}
          onClick={() => onChange(v)}
          className={cn(
            "rounded-md px-3 py-1.5 text-xs transition-colors",
            v === value ? "bg-primary font-medium text-primary-foreground" : "text-muted-foreground hover:text-foreground",
          )}
        >
          {label}
        </button>
      ))}
    </div>
  )
}
