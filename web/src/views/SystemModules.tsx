import { useMemo, useState } from "react"
import { ArrowRight, Search } from "lucide-react"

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

  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold tracking-tight text-[#022D94] dark:text-white">System Modules ({rows.length})</h1>
          <div className="mt-1.5 h-1 w-10 rounded-full bg-[#FFBB1C]" />
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <label className="flex items-center gap-2 rounded-lg border border-border bg-card px-3 py-1.5 text-sm">
            <Search className="size-3.5 text-muted-foreground" />
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search modules…"
              className="w-44 bg-transparent text-xs outline-none placeholder:text-muted-foreground"
            />
          </label>
          <select
            value={sortBy}
            onChange={(e) => setSortBy(e.target.value as SortKey)}
            aria-label="Sort modules"
            className="rounded-lg border border-border bg-card px-2.5 py-1.5 text-xs text-foreground outline-none"
          >
            <option value="breaks">Sort: Breaks</option>
            <option value="loc">Sort: LOC</option>
            <option value="fan_in">Sort: Fan-in</option>
            <option value="fan_out">Sort: Fan-out</option>
            <option value="exposure">Sort: Exposure</option>
            <option value="layer">Sort: Layer</option>
            <option value="name">Sort: Name</option>
          </select>
        </div>
      </div>

      <div className="overflow-x-auto rounded-xl border border-border bg-card">
        <table className="w-full border-collapse text-left text-sm">
          <thead>
            <tr className="border-b border-border font-mono text-[11px] uppercase tracking-wider text-muted-foreground">
              <th className="px-4 py-3">Module</th>
              <th className="px-3 py-3 text-right">Layer</th>
              <th className="px-3 py-3 text-right">LOC</th>
              <th className="px-3 py-3 text-right">In / Out</th>
              <th className="px-3 py-3 text-right">Exposure</th>
              <th className="px-3 py-3 text-right">Breaks</th>
              <th className="px-3 py-3 text-right">Findings</th>
              <th className="w-8 px-3 py-3" />
            </tr>
          </thead>
          <tbody className="divide-y divide-border">
            {rows.map((m) => {
              const hasAlert = moduleAlerts(m, config).length > 0
              return (
                <tr
                  key={m.id}
                  onClick={() => onSelectModule(m.name)}
                  className="group cursor-pointer transition-colors hover:bg-muted/50"
                >
                  <td className="max-w-md px-4 py-3">
                    <div className="flex items-center gap-2">
                      <span className="font-medium text-foreground group-hover:text-[#005EA8] dark:group-hover:text-[#FFBB1C]">
                        {m.name}
                      </span>
                      {m.in_largest_scc && <span className="font-mono text-[10px] text-rose-600 dark:text-rose-400">cycle</span>}
                      {hasAlert && <span className="size-1.5 rounded-full bg-amber-500 dark:bg-amber-400" title="Above configured threshold" />}
                    </div>
                    {report.module_roles[m.id] && (
                      <p className="mt-0.5 line-clamp-1 text-xs text-muted-foreground">{report.module_roles[m.id]}</p>
                    )}
                  </td>
                  <td className="px-3 py-3 text-right font-mono text-xs text-muted-foreground">L{m.layer}</td>
                  <td className="px-3 py-3 text-right font-mono text-xs text-foreground">{fmt(m.loc)}</td>
                  <td className="px-3 py-3 text-right font-mono text-xs text-foreground">
                    {m.fan_in_modules} / {m.fan_out_modules}
                  </td>
                  <td className="px-3 py-3 text-right font-mono text-xs text-foreground">{Math.round(m.exposure * 100)}%</td>
                  <td
                    className={cn(
                      "px-3 py-3 text-right font-mono text-xs",
                      m.boundary_breaks_in >= config.highBreaksThreshold
                        ? "font-medium text-amber-600 dark:text-amber-300"
                        : "text-foreground",
                    )}
                  >
                    {fmt(m.boundary_breaks_in)}
                  </td>
                  <td className="px-3 py-3 text-right font-mono text-xs text-muted-foreground">{findingCounts.get(m.name) ?? 0}</td>
                  <td className="px-3 py-3 text-right text-muted-foreground group-hover:text-[#005EA8] dark:group-hover:text-[#FFBB1C]">
                    <ArrowRight className="ml-auto size-3.5" />
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </div>
  )
}
