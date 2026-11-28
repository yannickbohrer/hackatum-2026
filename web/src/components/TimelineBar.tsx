import { SlidersHorizontal } from "lucide-react"

import { Button } from "@/components/ui/button"
import { Slider } from "@/components/ui/slider"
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
    <div className="flex flex-wrap items-center gap-4 border-t border-border pt-3 text-xs text-muted-foreground">
      <span className="font-mono">{formatTimelineSummary(config)}</span>

      {isMulti ? (
        <Slider
          min={0}
          max={snapshots.length - 1}
          value={[Math.min(snapshotIndex, snapshots.length - 1)]}
          onValueChange={([v]) => onSnapshotChange(v)}
          aria-label="Timeline snapshot"
          className="min-w-[160px] flex-1"
        />
      ) : (
        <span className="flex-1" />
      )}

      <span>
        {isMulti ? "" : "snapshot "}
        <span className="font-mono text-foreground">
          {current.committed_at.slice(0, 10)}
          {isMulti ? ` (${snapshotIndex + 1}/${snapshots.length})` : ""}
        </span>
      </span>

      <Button variant="ghost" size="xs" onClick={onOpenConfig} className="text-muted-foreground">
        <SlidersHorizontal />
        Change range
      </Button>
    </div>
  )
}
