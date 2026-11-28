import { SlidersHorizontal } from "lucide-react"

import { formatTimelineSummary } from "@/lib/config"
import type { Report, UiConfig } from "@/types"

interface Props {
  report: Report
  config: UiConfig
  snapshotIndex: number
  onSnapshotChange: (index: number) => void
  onOpenConfig: () => void
}

export function TimelineBar({ report, config, snapshotIndex, onSnapshotChange, onOpenConfig }: Props) {
  const snapshots =
    report.snapshots && report.snapshots.length > 0
      ? report.snapshots
      : [
          {
            id: report.repo.sha,
            label: "Current",
            sha: report.repo.sha,
            committed_at: report.repo.committed_at,
          },
        ]

  const isMulti = snapshots.length > 1
  const current = snapshots[Math.min(snapshotIndex, snapshots.length - 1)]

  return (
    <div className="flex flex-wrap items-center gap-4 border-t border-white/[0.06] pt-3 text-xs text-zinc-400">
      <span className="font-mono text-zinc-500">{formatTimelineSummary(config)}</span>

      <input
        type="range"
        min={0}
        max={Math.max(0, snapshots.length - 1)}
        value={Math.min(snapshotIndex, snapshots.length - 1)}
        disabled={!isMulti}
        onChange={(e) => onSnapshotChange(Number(e.target.value))}
        aria-label="Timeline snapshot"
        className="h-1 min-w-[160px] flex-1 cursor-pointer appearance-none rounded-full bg-white/10 accent-indigo-400 disabled:cursor-default disabled:opacity-45"
      />

      <span className="font-mono text-zinc-300">
        {current.committed_at.slice(0, 10)}
        {isMulti ? ` (${snapshotIndex + 1}/${snapshots.length})` : ""}
      </span>

      <button
        onClick={onOpenConfig}
        className="inline-flex items-center gap-1 text-zinc-500 transition-colors hover:text-zinc-200"
      >
        <SlidersHorizontal className="size-3" />
        Range
      </button>
    </div>
  )
}
