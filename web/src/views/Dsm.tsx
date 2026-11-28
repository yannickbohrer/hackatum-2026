import { cn } from "@/lib/utils"
import type { Report } from "@/types"

/** Plain DSM table: row depends on column, modules in layer order (low → high). */
export function Dsm({ report }: { report: Report }) {
  const order = report.dsm.order.map((x) => x.slice(2))
  const w = new Map<string, number>()
  const back = new Set<string>()
  report.module_edges.forEach(([a, b, n, x]) => {
    const k = `${a.slice(2)}>${b.slice(2)}`
    w.set(k, n)
    if (x.back_edge) back.add(k)
  })
  return (
    <div className="flex flex-col gap-3">
      <p className="text-zinc-400">
        Class-level imports between modules, row depends on column. <span className="text-rose-300">Red cells</span> point upward
        (back-edges); <span className="text-indigo-300">blue cells</span> point down the layers, as expected.
      </p>
      <div className="overflow-auto rounded-2xl border border-white/10 bg-zinc-900/40 p-4">
        <table className="border-collapse font-mono text-[11px]">
          <thead>
            <tr>
              <th />
              {order.map((m) => (
                <th key={m} className="h-28 px-0.5 align-bottom font-normal text-zinc-500">
                  <span className="inline-block [writing-mode:vertical-rl] rotate-180">{m}</span>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {order.map((r, i) => (
              <tr key={r}>
                <th className="whitespace-nowrap pr-3 text-right font-normal text-zinc-400">{r}</th>
                {order.map((c, j) => {
                  const k = `${r}>${c}`
                  const n = w.get(k)
                  const up = back.has(k) || j > i
                  return (
                    <td
                      key={c}
                      title={n ? `${r} → ${c}: ${n}` : undefined}
                      className={cn(
                        "size-8 min-w-8 border border-white/5 text-center",
                        i === j && "bg-white/10",
                        n && (up ? "bg-rose-500/20 font-semibold text-rose-300" : "bg-indigo-500/15 text-indigo-300"),
                      )}
                    >
                      {n ?? ""}
                    </td>
                  )
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}
