import { useMemo, useState } from "react"
import { AlertTriangle, ArrowRight, Search } from "lucide-react"

import { Pill } from "@/components/Pills"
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
type QuickFilter = "all" | "cycle" | "alerts" | "no_rule"

export function SystemModules({ report, config, onSelectModule }: Props) {
  const [query, setQuery] = useState("")
  const [sortBy, setSortBy] = useState<SortKey>("breaks")
  const [filter, setFilter] = useState<QuickFilter>("all")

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
        if (filter === "cycle" && !m.in_largest_scc) return false
        if (filter === "alerts" && moduleAlerts(m, config).length === 0) return false
        if (filter === "no_rule" && m.has_rule_test) return false
        if (!needle) return true
        const role = report.module_roles[m.id] ?? ""
        return `${m.name} ${role} ${m.deployable_unit ?? ""}`.toLowerCase().includes(needle)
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
  }, [report.modules, report.module_roles, query, sortBy, filter, config])

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">System Modules ({report.modules.length})</h1>
          <p className="mt-1 text-sm text-zinc-400">
            Module-level facts, coupling metrics, and LLM role briefs. Click any module to drill down.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <label className="flex items-center gap-2 rounded-xl border border-white/10 bg-zinc-900/60 px-3 py-2 text-sm">
            <Search className="size-4 text-zinc-500" />
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search modules or roles…"
              className="w-52 bg-transparent outline-none placeholder:text-zinc-600"
            />
          </label>
          <select
            value={sortBy}
            onChange={(e) => setSortBy(e.target.value as SortKey)}
            aria-label="Sort modules"
            className="rounded-xl border border-white/10 bg-zinc-900/80 px-3 py-2 text-sm text-zinc-200 outline-none"
          >
            <option value="breaks">Sort: Boundary breaks</option>
            <option value="loc">Sort: LOC</option>
            <option value="fan_in">Sort: Imported by (fan-in)</option>
            <option value="fan_out">Sort: Imports (fan-out)</option>
            <option value="exposure">Sort: Exposure</option>
            <option value="layer">Sort: Layer</option>
            <option value="name">Sort: Name</option>
          </select>
        </div>
      </div>

      {/* Quick filter pills */}
      <div className="flex flex-wrap items-center gap-2">
        {(
          [
            ["all", `All (${report.modules.length})`],
            ["cycle", `In cycle (${report.modules.filter((m) => m.in_largest_scc).length})`],
            ["alerts", `Threshold alerts (${report.modules.filter((m) => moduleAlerts(m, config).length > 0).length})`],
            ["no_rule", `No rule test (${report.modules.filter((m) => !m.has_rule_test).length})`],
          ] as const
        ).map(([id, label]) => (
          <button
            key={id}
            onClick={() => setFilter(id)}
            className={cn(
              "rounded-full border px-3 py-1 text-xs font-medium transition-colors",
              filter === id
                ? "border-zinc-100 bg-zinc-100 text-zinc-950"
                : "border-white/10 bg-white/[0.03] text-zinc-400 hover:text-zinc-100",
            )}
          >
            {label}
          </button>
        ))}
      </div>

      {/* Modules table */}
      <div className="overflow-x-auto rounded-2xl border border-white/10 bg-zinc-900/30">
        <table className="w-full border-collapse text-left text-sm">
          <thead>
            <tr className="border-b border-white/10 font-mono text-[11px] uppercase tracking-wider text-zinc-500">
              <th className="px-5 py-3.5">Module</th>
              <th className="px-3 py-3.5 text-right">Layer</th>
              <th className="px-3 py-3.5 text-right">LOC</th>
              <th className="px-3 py-3.5 text-right">In / Out</th>
              <th className="px-3 py-3.5 text-right">Exposure</th>
              <th className="px-3 py-3.5 text-right">Breaks in</th>
              <th className="px-3 py-3.5 text-right">Findings</th>
              <th className="px-5 py-3.5 text-right" />
            </tr>
          </thead>
          <tbody className="divide-y divide-white/5">
            {rows.map((m) => {
              const alerts = moduleAlerts(m, config)
              const fCount = findingCounts.get(m.name) ?? 0
              return (
                <tr
                  key={m.id}
                  onClick={() => onSelectModule(m.name)}
                  className="group cursor-pointer transition-colors hover:bg-white/[0.04]"
                >
                  <td className="max-w-md px-5 py-4">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-medium text-zinc-100 group-hover:text-indigo-300">{m.name}</span>
                      {m.in_largest_scc && <Pill className="bg-rose-500/15 text-rose-300">cycle</Pill>}
                      {m.has_rule_test && <Pill className="bg-emerald-500/15 text-emerald-300">rule test</Pill>}
                      {alerts.length > 0 && (
                        <Pill className="bg-amber-500/15 text-amber-300">
                          <AlertTriangle className="mr-1 size-3" />
                          {alerts.length}
                        </Pill>
                      )}
                    </div>
                    {report.module_roles[m.id] && (
                      <p className="mt-1 line-clamp-1 text-xs text-zinc-500">{report.module_roles[m.id]}</p>
                    )}
                  </td>
                  <td className="px-3 py-4 text-right font-mono text-zinc-400">L{m.layer}</td>
                  <td className="px-3 py-4 text-right font-mono text-zinc-300">{fmt(m.loc)}</td>
                  <td className="px-3 py-4 text-right font-mono text-zinc-300">
                    {m.fan_in_modules} / {m.fan_out_modules}
                  </td>
                  <td className="px-3 py-4 text-right font-mono text-zinc-300">{Math.round(m.exposure * 100)}%</td>
                  <td className={cn("px-3 py-4 text-right font-mono", m.boundary_breaks_in >= config.highBreaksThreshold ? "text-amber-300 font-semibold" : "text-zinc-300")}>
                    {fmt(m.boundary_breaks_in)}
                  </td>
                  <td className="px-3 py-4 text-right font-mono text-zinc-400">{fCount}</td>
                  <td className="px-5 py-4 text-right text-zinc-500 group-hover:text-indigo-300">
                    <ArrowRight className="ml-auto size-4" />
                  </td>
                </tr>
              )
            })}
            {rows.length === 0 && (
              <tr>
                <td colSpan={8} className="px-5 py-10 text-center text-zinc-500">
                  No system modules match your search or filter.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  )
}
