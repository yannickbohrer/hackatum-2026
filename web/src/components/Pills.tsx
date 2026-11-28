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
    <Pill className={d === "coupling" ? "bg-indigo-500/15 text-indigo-300" : "bg-amber-500/15 text-amber-300"}>
      {dimLabel(d)}
    </Pill>
  )
}

export function TacticPill({ j }: { j: Judgment }) {
  return j.abstain ? (
    <Pill className="bg-zinc-500/15 text-zinc-300">abstained</Pill>
  ) : (
    <Pill className="bg-violet-500/15 text-violet-300">{j.first_cut_refactor.tactic}</Pill>
  )
}
