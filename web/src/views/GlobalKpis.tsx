import { DimensionPill } from "@/components/Pills"
import { MagicCard } from "@/components/ui/magic-card"
import { NumberTicker } from "@/components/ui/number-ticker"
import { fmt } from "@/lib/format"
import { cn } from "@/lib/utils"
import type { Report, UiConfig } from "@/types"

interface Props {
  report: Report
  config: UiConfig
  onSelectModule: (name: string, findingId?: string) => void
}

export function GlobalKpis({ report, config, onSelectModule }: Props) {
  const c = report.counts
  const top = report.findings
    .filter((f) => config.dimensionFilter === "all" || f.dimension === config.dimensionFilter)
    .slice(0, 6)
  const camps = report.campaigns.slice(0, 6)
  const maxCamp = camps[0]?.violations ?? 1
  const breakShare = c.cross_module_imports > 0 ? Math.round((c.boundary_breaks / c.cross_module_imports) * 100) : 0

  const kpis = [
    { label: "System modules", value: c.modules, sub: `${fmt(report.receipt.loc)} LOC` },
    { label: "In largest cycle", value: c.largest_scc, sub: `${Math.round((c.largest_scc / Math.max(1, c.modules)) * 100)}% of modules`, danger: true },
    { label: "Boundary breaks", value: c.boundary_breaks, sub: `${breakShare}% of ${fmt(c.cross_module_imports)} imports`, danger: true },
    { label: "Upward back-edges", value: c.back_edges, sub: "Cycle-breaking candidates" },
  ]

  return (
    <div className="flex flex-col gap-8">
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {kpis.map((k) => (
          <MagicCard
            key={k.label}
            className="rounded-xl"
            gradientSize={220}
            gradientFrom={k.danger ? "#f43f5e" : "#6366f1"}
            gradientTo={k.danger ? "#fb923c" : "#8b5cf6"}
            gradientColor={k.danger ? "rgba(244, 63, 94, 0.06)" : "rgba(99, 102, 241, 0.06)"}
            gradientOpacity={1}
          >
            <div className="p-5">
              <p className="text-xs text-muted-foreground">{k.label}</p>
              <p className={cn("mt-2 font-mono text-3xl font-semibold tracking-tight", k.danger ? "text-rose-600 dark:text-rose-400" : "text-foreground")}>
                <NumberTicker value={k.value} />
              </p>
              <p className="mt-1 text-xs text-muted-foreground">{k.sub}</p>
            </div>
          </MagicCard>
        ))}
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <section className="rounded-xl border border-border bg-card p-5">
          <h2 className="mb-3 text-xs font-medium uppercase tracking-wider text-muted-foreground">Top findings</h2>
          <ul className="divide-y divide-border">
            {top.map((f, i) => (
              <li key={f.id}>
                <button
                  onClick={() => onSelectModule(f.entity.module, f.id)}
                  className="group flex w-full items-center justify-between gap-3 py-3 text-left transition-colors"
                >
                  <span className="min-w-0">
                    <span className="block truncate text-sm font-medium text-foreground group-hover:text-indigo-600 dark:group-hover:text-indigo-300">
                      <span className="mr-2 font-mono text-xs text-muted-foreground">#{f.rank ?? i + 1}</span>
                      {f.entity.name}
                    </span>
                    <span className="mt-1 flex items-center gap-2 text-xs text-muted-foreground">
                      <DimensionPill d={f.dimension} />
                      <span>{f.entity.module}</span>
                    </span>
                  </span>
                  {f.score !== undefined && <span className="shrink-0 font-mono text-xs text-muted-foreground">{f.score.toFixed(3)}</span>}
                </button>
              </li>
            ))}
          </ul>
        </section>

        <section className="rounded-xl border border-border bg-card p-5">
          <h2 className="mb-3 text-xs font-medium uppercase tracking-wider text-muted-foreground">Boundary-break campaigns</h2>
          <div className="flex flex-col gap-3.5">
            {camps.map((k) => (
              <button key={k.id} onClick={() => onSelectModule(k.target_module)} className="group text-left">
                <div className="flex items-baseline justify-between gap-3 text-sm">
                  <span className="text-foreground group-hover:text-indigo-600 dark:group-hover:text-indigo-300">{k.title}</span>
                  <span className="font-mono text-xs text-muted-foreground">{fmt(k.violations)}</span>
                </div>
                <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-muted">
                  <div className="h-full rounded-full bg-indigo-500/80 dark:bg-indigo-400/80" style={{ width: `${(k.violations / maxCamp) * 100}%` }} />
                </div>
              </button>
            ))}
          </div>
        </section>
      </div>
    </div>
  )
}
