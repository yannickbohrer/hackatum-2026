import { useMemo, useState } from "react"
import { ArrowRight, Search } from "lucide-react"

import { Card } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { moduleAlerts } from "@/lib/config"
import { fmt } from "@/lib/format"
import { cn } from "@/lib/utils"
import type { Report, UiConfig } from "@/types"

interface Props {
  report: Report
  config: UiConfig
  onSelectModule: (name: string) => void
}

type SortKey = "breaks" | "loc" | "fan_in" | "fan_out" | "exposure" | "layer" | "name"

export function SystemModules({ report, config, onSelectModule }: Props) {
  const [query, setQuery] = useState("")
  const [sortBy, setSortBy] = useState<SortKey>("breaks")

  const findingCounts = useMemo(() => {
    const map = new Map<string, number>()
    for (const f of report.findings) {
      if (config.dimensionFilter !== "all" && f.dimension !== config.dimensionFilter) continue
      for (const m of f.modules) map.set(m, (map.get(m) ?? 0) + 1)
    }
    return map
  }, [report.findings, config.dimensionFilter])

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
          case "layer":
            return b.layer - a.layer || a.name.localeCompare(b.name)
          case "name":
            return a.name.localeCompare(b.name)
        }
      })
  }, [report.modules, report.module_roles, query, sortBy, config.cycleOnly])

  const num = "px-3 text-right font-mono text-xs"
  const sorts: [SortKey, string][] = [
    ["breaks", "breaks"],
    ["loc", "LOC"],
    ["fan_in", "fan-in"],
    ["fan_out", "fan-out"],
    ["exposure", "exposure"],
    ["layer", "layer"],
    ["name", "name"],
  ]

  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-xl font-semibold tracking-tight text-heading">
          System modules <span className="font-mono text-base font-normal text-muted-foreground">{rows.length}</span>
        </h1>
        <div className="flex w-full flex-wrap items-center gap-2 sm:w-auto">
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
              <TableHead className="px-3 text-right">Layer</TableHead>
              <TableHead className="px-3 text-right">LOC</TableHead>
              <TableHead className="px-3 text-right">In / out</TableHead>
              <TableHead className="px-3 text-right">Exposure</TableHead>
              <TableHead className="px-3 text-right">Breaks</TableHead>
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
              const hasAlert = moduleAlerts(m, config).length > 0
              const role = report.module_roles[m.id]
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
                      {m.in_largest_scc && <span className="text-[11px] text-rose-600 dark:text-rose-400">cycle</span>}
                      {hasAlert && (
                        <span
                          role="img"
                          className="size-1.5 rounded-full bg-amber-500 dark:bg-amber-400"
                          title="Above a configured alert threshold"
                          aria-label="Above a configured alert threshold"
                        />
                      )}
                    </div>
                    {role && <p className="mt-0.5 line-clamp-1 text-xs text-muted-foreground">{role}</p>}
                  </TableCell>
                  <TableCell className={cn(num, "text-muted-foreground")}>L{m.layer}</TableCell>
                  <TableCell className={num}>{fmt(m.loc)}</TableCell>
                  <TableCell className={num}>
                    {m.fan_in_modules} / {m.fan_out_modules}
                  </TableCell>
                  <TableCell className={num}>{Math.round(m.exposure * 100)}%</TableCell>
                  <TableCell
                    className={cn(
                      num,
                      m.boundary_breaks_in >= config.highBreaksThreshold && "font-medium text-amber-700 dark:text-amber-300",
                    )}
                  >
                    {fmt(m.boundary_breaks_in)}
                  </TableCell>
                  <TableCell className={cn(num, "text-muted-foreground")}>{findingCounts.get(m.name) ?? 0}</TableCell>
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
