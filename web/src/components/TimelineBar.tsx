import { Calendar, Clock, SlidersHorizontal } from "lucide-react"

import { TIMELINE_DURATION_LABELS } from "@/lib/config"
import type { Report, UiConfig } from "@/types"

interface Props {
  report: Report
  config: UiConfig
  snapshotIndex: number
  onSnapshotChange: (index: number) => void
  onOpenConfig: () => void
}

/**
 * Scrubbable timeline bar anchored to the configured duration.
 * Works seamlessly with a single snapshot today and unlocks scrubbing as soon as
 * report.snapshots contains multiple historical points.
 */
export function TimelineBar({ report, config, snapshotIndex, onSnapshotChange, onOpenConfig }: Props) {
  const snapshots =
    report.snapshots && report.snapshots.length > 0
      ? report.snapshots
      : [
          {
            id: report.repo.sha,
            label: "Current snapshot",
            sha: report.repo.sha,
            committed_at: report.repo.committed_at,
          },
        ]

  const isMulti = snapshots.length > 1
  const current = snapshots[Math.min(snapshotIndex, snapshots.length - 1)]
  const fromDate = report.window.from.slice(0, 10)
  const toDate = report.window.to.slice(0, 10)

  return (
    <div className="flex flex-wrap items-center gap-4 rounded-2xl border border-white/10 bg-zinc-900/50 px-5 py-3">
      <div className="flex items-center gap-2 text-xs font-medium uppercase tracking-widest text-zinc-400">
        <Clock className="size-3.5 text-indigo-400" />
        <span>Timeline</span>
      </div>

      <div className="flex min-w-[220px] flex-1 items-center gap-3">
        <span className="shrink-0 font-mono text-xs text-zinc-500">{fromDate}</span>
        <div className="relative flex flex-1 items-center">
          <input
            type="range"
            min={0}
            max={Math.max(0, snapshots.length - 1)}
            value={Math.min(snapshotIndex, snapshots.length - 1)}
            disabled={!isMulti}
            onChange={(e) => onSnapshotChange(Number(e.target.value))}
            aria-label="Repository timeline snapshot"
            className="h-1.5 w-full cursor-pointer appearance-none rounded-full bg-white/10 accent-indigo-400 disabled:cursor-default disabled:opacity-60"
          />
        </div>
        <span className="shrink-0 font-mono text-xs text-zinc-200">{current.committed_at.slice(0, 10)}</span>
      </div>

      <div className="flex flex-wrap items-center gap-2 text-xs">
        <span className="inline-flex items-center gap-1.5 rounded-full border border-white/10 bg-white/[0.03] px-2.5 py-1 font-mono text-zinc-300">
          <Calendar className="size-3 text-zinc-500" />
          {TIMELINE_DURATION_LABELS[config.timelineDuration]} · {config.timelineGranularity}
        </span>
        <span className="rounded-full bg-white/[0.04] px-2.5 py-1 font-mono text-zinc-500">
          {isMulti ? `${snapshotIndex + 1}/${snapshots.length} snapshots` : `1 snapshot (${toDate} · ${report.window.days}d window)`}
        </span>
        <button
          onClick={onOpenConfig}
          className="inline-flex items-center gap-1 rounded-full border border-white/10 px-2.5 py-1 text-zinc-400 transition-colors hover:border-indigo-400/50 hover:text-zinc-100"
        >
          <SlidersHorizontal className="size-3" />
          Configure
        </button>
      </div>
    </div>
  )
}
