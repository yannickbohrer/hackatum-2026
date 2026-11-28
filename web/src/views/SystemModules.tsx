import { useMemo, useState } from "react"
import { ArrowRight, Search } from "lucide-react"

import { DimensionSelect } from "@/components/DimensionSelect"
import { InfoTip } from "@/components/InfoTip"
import { Card } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select"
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

type SortKey = "findings" | "breaks" | "loc" | "fan_in" | "fan_out" | "exposure" | "instability" | "name"

export function SystemModules({ report, config, onConfigChange, onSelectModule }: Props) {
  const [query, setQuery] = useState("")
  const [sortBy, setSortBy] = useState<SortKey>("breaks")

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
        switch (sortBy) {
          case "findings":
            return (findingCounts.get(b.name) ?? 0) - (findingCounts.get(a.name) ?? 0) || b.loc - a.loc
          case "breaks":
            return b.boundary_breaks_in - a.boundary_breaks_in || b.loc - a.loc
          case "loc":
            return b.loc - a.loc
          case "fan_in":
            return b.fan_in_modules - a.fan_in_modules || b.loc - a.loc
          case "fan_out":
            return b.fan_out_modules - a.fan_out_modules || b.loc - a.loc
          case "exposure":
            return b.exposure - a.exposure || b.loc - a.loc
          case "instability":
            return (b.instability ?? 0) - (a.instability ?? 0) || a.name.localeCompare(b.name)
          case "name":
            return a.name.localeCompare(b.name)
        }
      })
  }, [report.modules, report.module_roles, query, sortBy, config.cycleOnly, findingCounts])

  const num = "px-3 text-right font-mono text-xs"
  const inCycle = report.modules.filter((m) => m.in_largest_scc).length
  /** Tag the minority: when most modules share the cycle, mark the ones outside it. */
  const markInside = inCycle <= report.modules.length / 2
  const sorts: [SortKey, string][] = [
    ["findings", "dimension findings"],
    ["breaks", "breaks"],
    ["loc", "LOC"],
    ["fan_in", "fan-in"],
    ["fan_out", "fan-out"],
    ["exposure", "exposure"],
    ["instability", "instability (I)"],
    ["name", "name"],
  ]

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
          <NativeSelect value={sortBy} onChange={(e) => setSortBy(e.target.value as SortKey)} aria-label="Sort modules">
            {sorts.map(([k, label]) => (
              <NativeSelectOption key={k} value={k}>
                Sort by {label}
              </NativeSelectOption>
            ))}
          </NativeSelect>
        </div>
      </div>

      <Card className="py-0">
        <Table>
          <TableHeader>
            <TableRow className="text-xs hover:bg-transparent [&>th]:text-muted-foreground">
              <TableHead className="px-4">Module</TableHead>
              <TableHead className="px-3 text-right">
                <span className="inline-flex items-center justify-end gap-1">
                  Instability
                  <InfoTip title="Instability (I)">
                    Robert C. Martin&apos;s I = outgoing / (incoming + outgoing), from 0.00 (Stable foundation depended on by many) to 1.00 (Volatile leaf). Stable modules depending on volatile ones violate the Stable Dependencies Principle (SDP).
                  </InfoTip>
                </span>
              </TableHead>
              <TableHead className="px-3 text-right">LOC</TableHead>
              <TableHead className="px-3 text-right">In / out</TableHead>
              <TableHead className="px-3 text-right">
                <span className="inline-flex items-center justify-end gap-1">
                  Exposure
                  <InfoTip title="Exposure">
                    Share of this module&apos;s classes or files that other modules import directly.
                  </InfoTip>
                </span>
              </TableHead>
              <TableHead className="px-3 text-right">
                <span className="inline-flex items-center justify-end gap-1">
                  Breaks in
                  <InfoTip title="Boundary breaks">
                    Imports from other modules that bypass this module&apos;s public api, domain, or dto packages.
                  </InfoTip>
                </span>
              </TableHead>
              <TableHead className="px-3 text-right">Findings</TableHead>
              <TableHead className="w-8 px-3">
                <span className="sr-only">Open</span>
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
                      m.boundary_breaks_in > 0 && "font-medium text-amber-700 dark:text-amber-300",
                    )}
                  >
                    {fmt(m.boundary_breaks_in)}
                  </TableCell>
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
