import type { Report } from "@/types"
import { fmt } from "@/lib/format"

/** The efficiency receipt: always visible under the nav. */
export function Receipt({ report }: { report: Report }) {
  const r = report.receipt
  const items: [string, string, string?][] = [
    ["LOC", `${Math.round(r.loc / 1000)}k`],
    ["parsed", `${(r.parse_coverage.files_ok * 100).toFixed(1)}%`],
    ["static", `${r.static_runtime_s ?? "–"} s`],
    ["LLM", `${r.llm_calls} calls · ${r.cache_hits} cached`],
    ["model", r.model],
    ["cost", `€${r.cost_eur.toFixed(2)}`],
    ["citations", `${r.citations_verified} verified`, "text-emerald-400"],
    ["analysis", `sha256 ${report.analysis.sha256.slice(0, 12)}…`],
  ]
  return (
    <div className="border-t border-white/5 bg-white/[0.02]">
      <div className="mx-auto flex max-w-[1500px] flex-wrap gap-x-6 gap-y-1 px-6 py-2 font-mono text-xs text-zinc-500">
        {items.map(([k, v, cls]) => (
          <span key={k}>
            {k} <b className={cls ?? "font-medium text-zinc-200"}>{v}</b>
          </span>
        ))}
        <span>
          {fmt(report.counts.boundary_breaks)} of {fmt(report.counts.cross_module_imports)} cross-module imports break the
          rule
        </span>
      </div>
    </div>
  )
}
