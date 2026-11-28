import { cn } from "@/lib/utils"
import { dimLabel } from "@/lib/format"
import type { Dimension, Judgment } from "@/types"

export function Pill({ className, children }: { className?: string; children: React.ReactNode }) {
  return (
    <span className={cn("inline-flex items-center rounded-md px-2 py-0.5 font-mono text-[11px] font-medium uppercase tracking-wide", className)}>
      {children}
    </span>
  )
}

export function DimensionPill({ d }: { d: Dimension }) {
  return (
    <Pill
      className={
        d === "coupling"
          ? "bg-[#022D94]/10 text-[#022D94] dark:bg-[#4D8DFF]/15 dark:text-[#93C5FD]"
          : "bg-[#FFBB1C]/20 text-[#7A5200] dark:bg-[#FFBB1C]/15 dark:text-[#FFBB1C]"
      }
    >
      {dimLabel(d)}
    </Pill>
  )
}

export function TacticPill({ j }: { j: Judgment }) {
  return j.abstain ? (
    <Pill className="bg-muted text-muted-foreground">abstained</Pill>
  ) : (
    <Pill className="bg-[#FFBB1C]/20 text-[#7A5200] dark:bg-[#FFBB1C]/15 dark:text-[#FFBB1C]">{j.first_cut_refactor.tactic}</Pill>
  )
}
