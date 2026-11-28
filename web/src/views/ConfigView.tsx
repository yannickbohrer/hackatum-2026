import { RotateCcw } from "lucide-react"

import { DEFAULT_CONFIG, isConfigModified, TIMELINE_DURATION_LABELS } from "@/lib/config"
import { fmt } from "@/lib/format"
import { cn } from "@/lib/utils"
import type { Dimension, EdgeMode, Report, TimelineDuration, TimelineGranularity, UiConfig } from "@/types"

interface Props {
  report: Report
  config: UiConfig
  onChange: (patch: Partial<UiConfig>) => void
  onReset: () => void
}

export function ConfigView({ report, config, onChange, onReset }: Props) {
  const modified = isConfigModified(config)

  return (
    <div className="flex flex-col gap-8">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Configuration</h1>
          <p className="mt-1 text-sm text-zinc-400">
            Configure graph filters, visual alert thresholds, and timeline window settings. Underlying facts remain deterministic.
          </p>
        </div>
        <button
          onClick={onReset}
          disabled={!modified}
          className="inline-flex items-center gap-1.5 rounded-full border border-white/10 bg-white/[0.03] px-4 py-2 text-sm text-zinc-200 transition-colors hover:border-white/20 hover:bg-white/[0.06] disabled:cursor-not-allowed disabled:opacity-40"
        >
          <RotateCcw className="size-3.5" />
          Reset defaults
        </button>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        {/* 1 · Graph & Finding Filters */}
        <section className="flex flex-col gap-5 rounded-2xl border border-white/10 bg-zinc-900/40 p-6">
          <div>
            <h2 className="text-sm font-medium uppercase tracking-widest text-indigo-300">Filters</h2>
            <p className="mt-1 text-xs text-zinc-500">Control which edges, modules, and finding dimensions are displayed.</p>
          </div>

          <Field label="Graph edge mode">
            <OptionRow<EdgeMode>
              value={config.edgeMode}
              onChange={(edgeMode) => onChange({ edgeMode })}
              options={[
                ["back", "Upward back-edges"],
                ["breaks", "Boundary breaks"],
                ["all", "All dependencies"],
              ]}
            />
          </Field>

          <Field label="Visible edge cap">
            <OptionRow<number>
              value={config.edgeLimit}
              onChange={(edgeLimit) => onChange({ edgeLimit })}
              options={[
                [12, "Top 12"],
                [30, "Top 30"],
                [Infinity, "All edges"],
              ]}
            />
          </Field>

          <Field label={`Minimum edge weight: ${config.minEdgeWeight} imports`}>
            <input
              type="range"
              min={1}
              max={100}
              value={config.minEdgeWeight}
              onChange={(e) => onChange({ minEdgeWeight: Number(e.target.value) })}
              className="w-full accent-indigo-400"
            />
          </Field>

          <Field label="Findings dimension">
            <OptionRow<"all" | Dimension>
              value={config.dimensionFilter}
              onChange={(dimensionFilter) => onChange({ dimensionFilter })}
              options={[
                ["all", "All dimensions"],
                ["coupling", "Coupling"],
                ["change_risk", "Change risk"],
              ]}
            />
          </Field>

          <div className="flex flex-col gap-3 pt-1">
            <Toggle
              checked={config.cycleOnly}
              onChange={(cycleOnly) => onChange({ cycleOnly })}
              label="Only show modules in the largest dependency cycle"
            />
            <Toggle
              checked={config.hideIsolated}
              onChange={(hideIsolated) => onChange({ hideIsolated })}
              label="Hide modules with no visible edges"
            />
          </div>
        </section>

        {/* 2 · Visual Thresholds */}
        <section className="flex flex-col gap-5 rounded-2xl border border-white/10 bg-zinc-900/40 p-6">
          <div>
            <h2 className="text-sm font-medium uppercase tracking-widest text-amber-300">Thresholds</h2>
            <p className="mt-1 text-xs text-zinc-500">
              Highlight modules in Graph and System Modules when a fact crosses your team&apos;s threshold.
            </p>
          </div>

          <Field label={`High boundary breaks in: ≥ ${config.highBreaksThreshold} imports`}>
            <input
              type="range"
              min={5}
              max={500}
              step={5}
              value={config.highBreaksThreshold}
              onChange={(e) => onChange({ highBreaksThreshold: Number(e.target.value) })}
              className="w-full accent-amber-400"
            />
            <div className="flex justify-between font-mono text-[11px] text-zinc-500">
              <span>5</span>
              <span>default {DEFAULT_CONFIG.highBreaksThreshold}</span>
              <span>500</span>
            </div>
          </Field>

          <Field label={`High module exposure: ≥ ${config.highExposureThreshold}%`}>
            <input
              type="range"
              min={10}
              max={100}
              step={5}
              value={config.highExposureThreshold}
              onChange={(e) => onChange({ highExposureThreshold: Number(e.target.value) })}
              className="w-full accent-amber-400"
            />
            <div className="flex justify-between font-mono text-[11px] text-zinc-500">
              <span>10%</span>
              <span>default {DEFAULT_CONFIG.highExposureThreshold}%</span>
              <span>100%</span>
            </div>
          </Field>

          <Field label={`High incoming fan-in: ≥ ${config.highFanInThreshold} modules`}>
            <input
              type="range"
              min={2}
              max={30}
              step={1}
              value={config.highFanInThreshold}
              onChange={(e) => onChange({ highFanInThreshold: Number(e.target.value) })}
              className="w-full accent-amber-400"
            />
            <div className="flex justify-between font-mono text-[11px] text-zinc-500">
              <span>2</span>
              <span>default {DEFAULT_CONFIG.highFanInThreshold}</span>
              <span>30</span>
            </div>
          </Field>
        </section>

        {/* 3 · Timeline Configuration */}
        <section className="flex flex-col gap-5 rounded-2xl border border-white/10 bg-zinc-900/40 p-6">
          <div>
            <h2 className="text-sm font-medium uppercase tracking-widest text-emerald-300">Timeline</h2>
            <p className="mt-1 text-xs text-zinc-500">
              Configure the repository history window and snapshot granularity for the scrubbable timeline.
            </p>
          </div>

          <Field label="History duration">
            <OptionRow<TimelineDuration>
              value={config.timelineDuration}
              onChange={(timelineDuration) => onChange({ timelineDuration })}
              options={(Object.keys(TIMELINE_DURATION_LABELS) as TimelineDuration[]).map((k) => [k, TIMELINE_DURATION_LABELS[k]])}
            />
          </Field>

          <Field label="Snapshot granularity">
            <OptionRow<TimelineGranularity>
              value={config.timelineGranularity}
              onChange={(timelineGranularity) => onChange({ timelineGranularity })}
              options={[
                ["monthly", "Monthly"],
                ["quarterly", "Quarterly"],
                ["release", "Per release"],
              ]}
            />
          </Field>

          <div className="rounded-xl border border-white/10 bg-white/[0.02] p-4 text-xs text-zinc-400">
            <p>
              Loaded report git window:{" "}
              <span className="font-mono text-zinc-200">
                {report.window.from.slice(0, 10)} → {report.window.to.slice(0, 10)}
              </span>{" "}
              ({report.window.days} days).
            </p>
            <p className="mt-1 text-zinc-500">
              {report.snapshots && report.snapshots.length > 1
                ? `${report.snapshots.length} historical snapshots loaded and ready to scrub in Graph.`
                : "Single snapshot loaded. Multi-snapshot scrubbing will activate automatically once historical snapshots are included in report.json."}
            </p>
          </div>
        </section>

        {/* 4 · Read-only Repo & Analysis Metadata */}
        <section className="flex flex-col gap-4 rounded-2xl border border-white/10 bg-zinc-900/40 p-6">
          <div>
            <h2 className="text-sm font-medium uppercase tracking-widest text-zinc-400">Report metadata</h2>
            <p className="mt-1 text-xs text-zinc-500">Pinned facts from the loaded report.json artifact.</p>
          </div>
          <dl className="grid grid-cols-2 gap-3 text-sm">
            <Meta k="Repository" v={report.repo.name} />
            <Meta k="Commit SHA" v={report.repo.sha.slice(0, 12)} />
            <Meta k="Committed at" v={report.repo.committed_at.slice(0, 10)} />
            <Meta k="Schema" v={report.schema} />
            <Meta k="Analysis sha256" v={`${report.analysis.sha256.slice(0, 14)}…`} />
            <Meta k="Lines of code" v={fmt(report.receipt.loc)} />
            <Meta k="LLM backend" v={`${report.receipt.llm_backend} · ${report.receipt.model}`} />
            <Meta k="Parse coverage" v={`${(report.receipt.parse_coverage.files_ok * 100).toFixed(1)}%`} />
          </dl>
        </section>
      </div>
    </div>
  )
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-2">
      <span className="text-sm text-zinc-300">{label}</span>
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
    <div className="flex flex-wrap gap-2">
      {options.map(([v, label]) => (
        <button
          key={String(v)}
          onClick={() => onChange(v)}
          className={cn(
            "rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors",
            v === value
              ? "border-zinc-100 bg-zinc-100 text-zinc-950"
              : "border-white/10 bg-white/[0.03] text-zinc-400 hover:text-zinc-100",
          )}
        >
          {label}
        </button>
      ))}
    </div>
  )
}

function Toggle({ checked, onChange, label }: { checked: boolean; onChange: (v: boolean) => void; label: string }) {
  return (
    <label className="flex cursor-pointer items-center gap-3 text-sm text-zinc-300">
      <input
        type="checkbox"
        checked={checked}
        onChange={(e) => onChange(e.target.checked)}
        className="size-4 rounded border-white/20 bg-zinc-900 accent-indigo-400"
      />
      <span>{label}</span>
    </label>
  )
}

function Meta({ k, v }: { k: string; v: string }) {
  return (
    <div className="rounded-xl bg-white/[0.03] px-3 py-2.5">
      <dt className="text-[11px] uppercase tracking-wider text-zinc-500">{k}</dt>
      <dd className="mt-0.5 truncate font-mono text-xs text-zinc-200">{v}</dd>
    </div>
  )
}
