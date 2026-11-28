import { DimensionPill } from "@/components/Pills"
import { MockRankingBadge } from "@/components/MockRanking"
import { StatStrip } from "@/components/StatStrip"
import { PageHeader, SubHeading } from "@/components/layout"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { fmt } from "@/lib/format"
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
    { label: "System modules", value: fmt(c.modules), sub: `${fmt(report.receipt.loc)} LOC` },
    {
      label: "Largest cycle per artifact",
      value: fmt(c.largest_scc),
      // cycles are per artifact (ADR 0018): show each tier's largest cycle, not one mixed number
      sub: report.largest_scc_by_artifact && Object.keys(report.largest_scc_by_artifact).length > 0
        ? Object.entries(report.largest_scc_by_artifact)
            .map(([art, n]) => `${art.replace(/^art:[^:]+:/, "")} ${n}`)
            .join(" · ")
        : `${Math.round((c.largest_scc / Math.max(1, c.modules)) * 100)}% of modules`,
      tone: "danger" as const,
    },
    {
      label: "Boundary breaks",
      value: fmt(c.boundary_breaks),
      sub: `${breakShare}% of ${fmt(c.cross_module_imports)} imports`,
      tone: "danger" as const,
    },
    { label: "Upward back-edges", value: fmt(c.back_edges), sub: "Cycle-breaking candidates" },
  ]

  return (
    <div className="flex flex-col gap-10">
      <div className="flex flex-col gap-6">
        <PageHeader title={`${report.repo.name} overview`} />
        <StatStrip stats={kpis} />
      </div>

      <div className="grid gap-x-12 gap-y-10 border-t border-border pt-8 xl:grid-cols-[3fr_2fr]">
        <section className="flex min-w-0 flex-col gap-3">
          <SubHeading>
            Top findings
            <MockRankingBadge report={report} />
          </SubHeading>
          <Table>
            <TableHeader>
              <TableRow className="text-xs hover:bg-transparent [&>th]:font-normal [&>th]:text-muted-foreground">
                <TableHead className="w-10 pl-0">#</TableHead>
                <TableHead>Entity</TableHead>
                <TableHead>Module</TableHead>
                <TableHead>Dimension</TableHead>
                <TableHead className="pr-0 text-right">Score</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {top.map((f, i) => (
                <TableRow key={f.id} onClick={() => onSelectModule(f.entity.module, f.id)} className="group cursor-pointer">
                  <TableCell className="pl-0 font-mono text-xs text-muted-foreground">{f.rank ?? i + 1}</TableCell>
                  <TableCell>
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation()
                        onSelectModule(f.entity.module, f.id)
                      }}
                      className="rounded-sm font-medium text-foreground group-hover:text-link"
                    >
                      {f.entity.name}
                    </button>
                  </TableCell>
                  <TableCell className="text-muted-foreground">{f.entity.module}</TableCell>
                  <TableCell>
                    <DimensionPill d={f.dimension} />
                  </TableCell>
                  <TableCell className="pr-0 text-right font-mono text-xs text-muted-foreground">
                    {f.score !== undefined ? f.score.toFixed(3) : "–"}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </section>

        <section className="flex min-w-0 flex-col gap-3">
          <SubHeading>Boundary-break campaigns</SubHeading>
          <ul className="flex flex-col divide-y divide-border border-t border-border">
            {camps.map((k) => (
              <li key={k.id}>
                <button
                  type="button"
                  onClick={() => onSelectModule(k.target_module)}
                  className="group flex w-full flex-col gap-2 rounded-sm py-3 text-left"
                >
                  <span className="flex items-baseline justify-between gap-3 text-sm">
                    <span className="text-foreground group-hover:text-link">{k.title}</span>
                    <span className="font-mono text-xs text-muted-foreground">{fmt(k.violations)}</span>
                  </span>
                  <span className="block h-1 overflow-hidden rounded-full bg-muted">
                    <span className="block h-full rounded-full bg-primary" style={{ width: `${(k.violations / maxCamp) * 100}%` }} />
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </section>
      </div>
    </div>
  )
}
