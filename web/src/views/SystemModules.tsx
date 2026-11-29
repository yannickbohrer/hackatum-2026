import { Fragment, useMemo, useState } from "react"
import { ArrowDown, ArrowRight, ArrowUp, ArrowUpDown, Search } from "lucide-react"

import { DimensionSelect } from "@/components/DimensionSelect"
import { InfoTip } from "@/components/InfoTip"
import { Card } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { getFindingsForDimension } from "@/lib/config"
import { fmt, instabilityLabel } from "@/lib/format"
import { cn } from "@/lib/utils"
import type { Report, UiConfig } from "@/types"

interface Props {
  report: Report
  config: UiConfig
  onConfigChange: (patch: Partial<UiConfig>) => void
  onSelectModule: (name: string) => void
}

type SortKey = "findings" | "loc" | "fan_in" | "fan_out" | "exposure" | "instability" | "name"
type SortDir = "asc" | "desc"

/** First click on a column: names A→Z, numbers largest first. */
const DEFAULT_DIR: Record<SortKey, SortDir> = {
  findings: "desc", loc: "desc", fan_in: "desc", fan_out: "desc", exposure: "desc", instability: "desc", name: "asc",
}

export function SystemModules({ report, config, onConfigChange, onSelectModule }: Props) {
  const [query, setQuery] = useState("")
  const [sortBy, setSortBy] = useState<SortKey>("findings")
  const [sortDir, setSortDir] = useState<SortDir>("desc")

  const sortOn = (key: SortKey) => {
    if (key === sortBy) setSortDir((d) => (d === "asc" ? "desc" : "asc"))
    else {
      setSortBy(key)
      setSortDir(DEFAULT_DIR[key])
    }
  }

  const dimFindings = useMemo(
    () => getFindingsForDimension(report, config.activeDimension),
    [report, config.activeDimension],
  )

  const findingCounts = useMemo(() => {
    const map = new Map<string, number>()
    for (const f of dimFindings) {
      for (const m of f.modules) map.set(m, (map.get(m) ?? 0) + 1)
    }
    return map
  }, [dimFindings])

  const rows = useMemo(() => {
    const needle = query.trim().toLowerCase()
    return report.modules
      .filter((m) => {
        if (config.cycleOnly && !m.in_largest_scc) return false
        if (!needle) return true
        const role = report.module_roles[m.id] ?? ""
        return `${m.name} ${role}`.toLowerCase().includes(needle)
      })
      .sort((a, b) => {
        // ascending order of the chosen column, flipped for descending; ties always by name A→Z
        const asc = (() => {
          switch (sortBy) {
            case "findings":
              return (findingCounts.get(a.name) ?? 0) - (findingCounts.get(b.name) ?? 0)
            case "loc":
              return a.loc - b.loc
            case "fan_in":
              return a.fan_in_modules - b.fan_in_modules
            case "fan_out":
              return a.fan_out_modules - b.fan_out_modules
            case "exposure":
              return a.exposure - b.exposure
            case "instability":
              return (a.instability ?? 0) - (b.instability ?? 0)
            case "name":
              return a.name.localeCompare(b.name)
          }
        })()
        return (sortDir === "asc" ? asc : -asc) || a.name.localeCompare(b.name)
      })
  }, [report.modules, report.module_roles, query, sortBy, sortDir, config.cycleOnly, findingCounts])

  const ariaSort = (key: SortKey) =>
    sortBy === key ? (sortDir === "asc" ? "ascending" : "descending") : undefined
  const SortButton = ({ k, label, align = "right" }: { k: SortKey; label: string; align?: "left" | "right" }) => {
    const active = sortBy === k
    const Icon = !active ? ArrowUpDown : sortDir === "asc" ? ArrowUp : ArrowDown
    return (
      <button
        type="button"
        onClick={() => sortOn(k)}
        title={`Sort by ${label}`}
        className={cn(
          "inline-flex items-center gap-1 rounded-sm transition-colors hover:text-foreground",
          align === "right" && "flex-row-reverse",
          active && "font-semibold text-foreground",
        )}
      >
        <Icon className={cn("size-3", !active && "opacity-40")} />
        {label}
      </button>
    )
  }

  const num = "px-3 text-right font-mono text-xs"
  const inCycle = report.modules.filter((m) => m.in_largest_scc).length
  /** Tag the minority: when most modules share the cycle, mark the ones outside it. */
  const markInside = inCycle <= report.modules.length / 2

  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-col gap-1">
          <h1 className="text-2xl font-semibold tracking-tight text-heading">
            System modules <span className="font-mono text-base font-normal text-muted-foreground">{rows.length}</span>
          </h1>
          {!markInside && (
            <p className="text-sm text-muted-foreground">
              {inCycle} of {report.modules.length} are in the largest dependency cycle.
            </p>
          )}
        </div>
        <div className="flex w-full flex-wrap items-center gap-2 sm:w-auto">
          <DimensionSelect
            size="default"
            value={config.activeDimension}
            onChange={(activeDimension) => onConfigChange({ activeDimension })}
          />
          <div className="relative min-w-0 flex-1 sm:w-56 sm:flex-none">
            <Search className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground" />
            <Input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search modules…"
              aria-label="Search modules"
              className="pl-8"
            />
          </div>
        </div>
      </div>

      <Card className="py-0">
        <Table>
          <TableHeader>
            <TableRow className="text-xs hover:bg-transparent [&>th]:text-muted-foreground">
              <TableHead className="px-4" aria-sort={ariaSort("name")}>
                <SortButton k="name" label="Module" align="left" />
              </TableHead>
              <TableHead className="px-3 text-right" aria-sort={ariaSort("instability")}>
                <SortButton k="instability" label="Instability" />
              </TableHead>
              <TableHead className="px-3 text-right" aria-sort={ariaSort("loc")}>
                <SortButton k="loc" label="LOC" />
              </TableHead>
              <TableHead className="px-3 text-right" aria-sort={ariaSort("fan_in") ?? ariaSort("fan_out")}>
                <span className="inline-flex items-center justify-end gap-1.5">
                  <SortButton k="fan_in" label="In" />
                  <span aria-hidden>/</span>
                  <SortButton k="fan_out" label="out" />
                </span>
              </TableHead>
              <TableHead className="px-3 text-right" aria-sort={ariaSort("exposure")}>
                <SortButton k="exposure" label="Exposure" />
              </TableHead>
              <TableHead className="px-3 text-right" aria-sort={ariaSort("findings")}>
                <SortButton k="findings" label="Findings" />
              </TableHead>
              <TableHead className="w-8 px-3 text-right">
                <InfoTip title="Table columns" align="end">
                  <dl className="grid grid-cols-[auto_1fr] gap-x-2 gap-y-1">
                    {[
                      ["Instability", "out ÷ (in + out). 0 = stable, 1 = volatile"],
                      ["LOC", "lines of code"],
                      ["In / out", "modules importing it / it imports"],
                      ["Exposure", "% of its classes used by other modules"],
                      ["Findings", "for the selected filter"],
                    ].map(([k, v]) => (
                      <Fragment key={k}>
                        <dt className="font-medium text-foreground">{k}</dt>
                        <dd>{v}</dd>
                      </Fragment>
                    ))}
                  </dl>
                </InfoTip>
              </TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.length === 0 && (
              <TableRow className="hover:bg-transparent">
                <TableCell colSpan={8} className="px-4 py-10 text-center text-sm text-muted-foreground">
                  No modules match &ldquo;{query}&rdquo;.
                </TableCell>
              </TableRow>
            )}
            {rows.map((m) => {
              const role = report.module_roles[m.id]
              const inst = instabilityLabel(m.instability)
              return (
                <TableRow key={m.id} onClick={() => onSelectModule(m.name)} className="group cursor-pointer">
                  <TableCell className="max-w-md px-4 py-3 whitespace-normal">
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation()
                          onSelectModule(m.name)
                        }}
                        className="rounded-sm font-medium text-foreground group-hover:text-link"
                      >
                        {m.name}
                      </button>
                      {markInside && m.in_largest_scc && <span className="text-xs text-rose-700 dark:text-rose-300">in cycle</span>}
                      {!markInside && !m.in_largest_scc && (
                        <span className="text-xs text-emerald-700 dark:text-emerald-400">outside cycle</span>
                      )}
                    </div>
                    {role && <p className="mt-0.5 line-clamp-1 text-xs text-muted-foreground">{role}</p>}
                  </TableCell>
                  <TableCell className={cn(num, "text-muted-foreground")}>
                    <span
                      className={cn(
                        inst.tone === "stable" && "text-sky-700 dark:text-sky-300",
                        inst.tone === "volatile" && "text-amber-700 dark:text-amber-300",
                      )}
                    >
                      {inst.short}
                    </span>{" "}
                    <span className="font-sans text-[11px]">{inst.label}</span>
                  </TableCell>
                  <TableCell className={num}>{fmt(m.loc)}</TableCell>
                  <TableCell className={num}>
                    {m.fan_in_modules} / {m.fan_out_modules}
                  </TableCell>
                  <TableCell className={num}>{Math.round(m.exposure * 100)}%</TableCell>
                  <TableCell
                    className={cn(
                      num,
                      (findingCounts.get(m.name) ?? 0) > 0 ? "font-semibold text-foreground" : "text-muted-foreground",
                    )}
                  >
                    {findingCounts.get(m.name) ?? 0}
                  </TableCell>
                  <TableCell className="px-3 text-muted-foreground group-hover:text-link">
                    <ArrowRight className="ml-auto size-3.5 transition-transform group-hover:translate-x-0.5" />
                  </TableCell>
                </TableRow>
              )
            })}
          </TableBody>
        </Table>
      </Card>
    </div>
  )
}
