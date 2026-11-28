import { Segmented } from "@/components/Segmented"
import type { Report, UiConfig } from "@/types"

export type DiffMode = "A" | "B" | "diff"

interface Props {
  report: Report
  config: UiConfig
  snapshotIndex: number
  onSnapshotChange: (index: number) => void
  diffMode?: DiffMode
  onDiffModeChange?: (mode: DiffMode) => void
  onOpenConfig: () => void
}

export function TimelineBar({
  report,
  onSnapshotChange,
  diffMode = "B",
  onDiffModeChange,
}: Props) {
  const snapshots = report.snapshots ?? []
  if (snapshots.length < 2 || !onDiffModeChange) return null

  return (
    <div className="flex items-center justify-center border-t border-border pt-3">
      <Segmented<DiffMode>
        label="Snapshot comparison"
        value={diffMode}
        onChange={(m) => {
          onDiffModeChange(m)
          if (m === "A") onSnapshotChange(0)
          else if (m === "B") onSnapshotChange(snapshots.length - 1)
        }}
        options={[
          ["A", `A · ${snapshots[0].committed_at.slice(0, 7)}`],
          ["B", `B · ${snapshots[snapshots.length - 1].committed_at.slice(0, 7)}`],
          ["diff", "Diff"],
        ]}
      />
    </div>
  )
}
