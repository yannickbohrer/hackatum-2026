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
          ? "bg-indigo-500/10 text-indigo-700 dark:bg-indigo-500/15 dark:text-indigo-300"
          : "bg-amber-500/10 text-amber-700 dark:bg-amber-500/15 dark:text-amber-300"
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
    <Pill className="bg-violet-500/10 text-violet-700 dark:bg-violet-500/15 dark:text-violet-300">{j.first_cut_refactor.tactic}</Pill>
  )
}
