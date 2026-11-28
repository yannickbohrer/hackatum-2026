import { useMemo, useState } from "react"
import { ArrowDownLeft, ArrowLeft, ArrowUpRight } from "lucide-react"

import { FindingDetail } from "@/components/FindingDetail"
import { DimensionPill, Pill } from "@/components/Pills"
import { fmt } from "@/lib/format"
import { cn } from "@/lib/utils"
import type { Module, Report, UiConfig } from "@/types"

interface Props {
  report: Report
  moduleName: string
  initialFindingId: string | null
  config: UiConfig
  backLabel: string
  onBack: () => void
  onSelectModule: (name: string) => void
}

interface Conn {
  other: string
  weight: number
  back: boolean
  breaks: number
}

export function ModuleDetail({
  report,
  moduleName,
  initialFindingId,
  config,
  backLabel,
  onBack,
  onSelectModule,
}: Props) {
  const mod: Module | undefined = report.modules.find((m) => m.name === moduleName)

  const { incoming, outgoing } = useMemo(() => {
    const inc: Conn[] = []
    const out: Conn[] = []
    for (const [aRaw, bRaw, w, meta] of report.module_edges) {
      const a = aRaw.replace(/^m:/, "")
      const b = bRaw.replace(/^m:/, "")
      if (b === moduleName) inc.push({ other: a, weight: w, back: meta.back_edge, breaks: meta.breaks })
      if (a === moduleName) out.push({ other: b, weight: w, back: meta.back_edge, breaks: meta.breaks })
    }
    inc.sort((x, y) => y.weight - x.weight || x.other.localeCompare(y.other))
    out.sort((x, y) => y.weight - x.weight || x.other.localeCompare(y.other))
    return { incoming: inc, outgoing: out }
  }, [report.module_edges, moduleName])

  const moduleFindings = useMemo(() => {
    return report.findings
      .filter((f) => f.modules.includes(moduleName))
      .filter((f) => config.dimensionFilter === "all" || f.dimension === config.dimensionFilter)
  }, [report.findings, moduleName, config.dimensionFilter])

  const [selectedFindingId, setSelectedFindingId] = useState<string | null>(initialFindingId)

  if (!mod) {
    return (
      <div className="flex flex-col items-start gap-4">
        <button onClick={onBack} className="inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground">
          <ArrowLeft className="size-4" /> Back to {backLabel}
        </button>
        <p className="text-sm text-muted-foreground">Module &ldquo;{moduleName}&rdquo; not found.</p>
      </div>
    )
  }

  const activeFinding = moduleFindings.find((f) => f.id === selectedFindingId) ?? moduleFindings[0] ?? null
  const roleBrief = report.module_roles[mod.id]

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-3">
        <button onClick={onBack} className="inline-flex w-fit items-center gap-1.5 text-xs text-muted-foreground hover:text-foreground">
          <ArrowLeft className="size-3.5" />
          Back to {backLabel}
        </button>

        <div className="flex flex-wrap items-center gap-2.5">
          <h1 className="text-2xl font-semibold tracking-tight">{mod.name}</h1>
          <Pill className="bg-muted text-muted-foreground">L{mod.layer}</Pill>
          {mod.in_largest_scc && <Pill className="bg-rose-500/10 text-rose-700 dark:bg-rose-500/15 dark:text-rose-300">cycle</Pill>}
          {mod.has_rule_test && <Pill className="bg-emerald-500/10 text-emerald-700 dark:bg-emerald-500/15 dark:text-emerald-300">rule test</Pill>}
        </div>

        {roleBrief && <p className="max-w-3xl text-sm leading-relaxed text-muted-foreground">{roleBrief}</p>}
      </div>

      {/* Key stats */}
      <dl className="grid grid-cols-3 gap-3 sm:grid-cols-6">
        <Stat label="LOC" value={fmt(mod.loc)} />
        <Stat label="Classes" value={fmt(mod.classes)} />
        <Stat label="Incoming" value={String(mod.fan_in_modules)} />
        <Stat label="Outgoing" value={String(mod.fan_out_modules)} />
        <Stat label="Exposure" value={`${Math.round(mod.exposure * 100)}%`} />
        <Stat label="Breaks in" value={fmt(mod.boundary_breaks_in)} warn={mod.boundary_breaks_in >= config.highBreaksThreshold} />
      </dl>

      {/* Incoming & Outgoing Connections */}
      <section className="grid gap-4 lg:grid-cols-2">
        <ConnectionList title={`Incoming (${incoming.length})`} icon={ArrowDownLeft} items={incoming} onSelectModule={onSelectModule} />
        <ConnectionList title={`Outgoing (${outgoing.length})`} icon={ArrowUpRight} items={outgoing} onSelectModule={onSelectModule} />
      </section>

      {/* Findings */}
      <section className="flex flex-col gap-3">
        <h2 className="text-xs font-medium uppercase tracking-wider text-muted-foreground">Findings ({moduleFindings.length})</h2>
        {moduleFindings.length === 0 ? (
          <p className="rounded-xl border border-dashed border-border p-5 text-xs text-muted-foreground">
            No findings touching {mod.name}.
          </p>
        ) : (
          <div className="grid min-w-0 gap-5 lg:grid-cols-[290px_minmax(0,1fr)]">
            <ul className="flex max-h-[640px] min-w-0 flex-col gap-1 overflow-y-auto pr-1">
              {moduleFindings.map((f) => (
                <li key={f.id}>
                  <button
                    onClick={() => setSelectedFindingId(f.id)}
                    className={cn(
                      "w-full rounded-lg px-3 py-2 text-left transition-colors",
                      f.id === activeFinding?.id ? "bg-muted" : "hover:bg-muted/50",
                    )}
                  >
                    <span className="block truncate text-sm font-medium text-foreground">
                      {f.rank !== undefined && <span className="mr-1.5 font-mono text-xs text-muted-foreground">#{f.rank}</span>}
                      {f.entity.name}
                    </span>
                    <span className="mt-1 flex items-center gap-1.5">
                      <DimensionPill d={f.dimension} />
                    </span>
                  </button>
                </li>
              ))}
            </ul>

            {activeFinding && <FindingDetail finding={activeFinding} judgedTop={report.receipt.judged} />}
          </div>
        )}
      </section>
    </div>
  )
}

function Stat({ label, value, warn }: { label: string; value: string; warn?: boolean }) {
  return (
    <div className="rounded-xl border border-border bg-card px-4 py-3">
      <dt className="text-[11px] text-muted-foreground">{label}</dt>
      <dd className={cn("mt-1 font-mono text-lg font-semibold", warn ? "text-amber-600 dark:text-amber-300" : "text-foreground")}>{value}</dd>
    </div>
  )
}

function ConnectionList({
  title,
  icon: Icon,
  items,
  onSelectModule,
}: {
  title: string
  icon: React.ComponentType<{ className?: string }>
  items: Conn[]
  onSelectModule: (name: string) => void
}) {
  return (
    <div className="rounded-xl border border-border bg-card p-4">
      <h3 className="mb-2.5 flex items-center gap-1.5 text-xs font-medium uppercase tracking-wider text-muted-foreground">
        <Icon className="size-3.5" />
        {title}
      </h3>
      {items.length === 0 ? (
        <p className="py-2 text-xs text-muted-foreground">None</p>
      ) : (
        <ul className="max-h-[260px] divide-y divide-border overflow-y-auto pr-1">
          {items.map((c) => (
            <li key={c.other}>
              <button
                onClick={() => onSelectModule(c.other)}
                className="group flex w-full items-center justify-between gap-2 py-2 text-left text-xs transition-colors"
              >
                <span className="flex min-w-0 items-center gap-2">
                  <span className="truncate font-medium text-foreground group-hover:text-indigo-600 dark:group-hover:text-indigo-300">
                    {c.other}
                  </span>
                  {c.back && <span className="font-mono text-[10px] text-rose-600 dark:text-rose-400">back</span>}
                  {c.breaks > 0 && <span className="font-mono text-[10px] text-amber-600 dark:text-amber-400">{c.breaks} brk</span>}
                </span>
                <span className="shrink-0 font-mono text-muted-foreground">{fmt(c.weight)}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
