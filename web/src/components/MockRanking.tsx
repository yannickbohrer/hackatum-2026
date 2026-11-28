import type { Report } from "@/types"

/** Honest marker while scores/ranks are placeholders (ADR 0009: the ranking is not designed yet). */
export function MockRankingBadge({ report }: { report: Report }) {
  if (!report.ranking?.mock) return null
  return (
    <span
      title={report.ranking.note}
      className="ml-2 inline-flex items-center rounded-full border border-dashed border-border px-2 py-0.5 align-middle text-[11px] font-normal text-muted-foreground"
    >
      mock ranking
    </span>
  )
}
