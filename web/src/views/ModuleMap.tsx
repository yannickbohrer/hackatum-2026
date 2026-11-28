import { useMemo, useState } from "react"
import { motion } from "motion/react"

import { HoverBorderGradient } from "@/components/ui/hover-border-gradient"
import { MagicCard } from "@/components/ui/magic-card"
import { DimensionPill, Pill } from "@/components/Pills"
import { cn } from "@/lib/utils"
import { fmt } from "@/lib/format"
import type { Report } from "@/types"

interface Props {
  report: Report
  module: string | null
  onModule: (m: string | null) => void
  findingId: string | null
  onFinding: (id: string) => void
}

const W = 1180
const ROW = 70
const NODE_W = 112
const NODE_H = 30
const PAD = 60

export function ModuleMap({ report, module, onModule, findingId, onFinding }: Props) {
  const [violationsOnly, setViolationsOnly] = useState(true)
  const finding = report.findings.find((f) => f.id === findingId)

  const { pos, layers, edges, H } = useMemo(() => {
    const edges = report.module_edges.map(([a, b, w, x]) => ({ a: a.slice(2), b: b.slice(2), w, back: x.back_edge, brk: x.breaks }))
    const byLayer = new Map<number, typeof report.modules>()
    report.modules.forEach((m) => byLayer.set(m.layer, [...(byLayer.get(m.layer) ?? []), m]))
    const layers = [...byLayer.keys()].sort((a, b) => b - a)
    const pos: Record<string, { x: number; y: number }> = {}
    layers.forEach((L, i) => {
      const row = [...byLayer.get(L)!]
      // order by barycenter of already placed importers (top-down sweep), ties by name
      const bary = (name: string) => {
        const xs = edges.filter((e) => e.b === name && pos[e.a]).map((e) => pos[e.a].x)
        return xs.length ? xs.reduce((s, x) => s + x, 0) / xs.length : W / 2
      }
      row.sort((p, q) => bary(p.name) - bary(q.name) || p.name.localeCompare(q.name))
      const step = (W - PAD - 20) / row.length
      const stagger = row.length === 1 ? [-0.28, 0, 0.28][i % 3] * (W - PAD) : 0
      row.forEach((m, j) => (pos[m.name] = { x: PAD + step * (j + 0.5) + stagger, y: 24 + i * ROW + NODE_H / 2 }))
    })
    return { pos, layers, edges, H: layers.length * ROW + 30 }
  }, [report])

  const hl = new Set<string>([...(finding?.modules ?? []), ...(module ? [module] : [])])
  const maxW = Math.max(...edges.map((e) => e.w))
  const visible = edges.filter((e) => !violationsOnly || e.back)
  const m = report.modules.find((x) => x.name === module)
  const related = module ? report.findings.filter((f) => f.modules.includes(module)).slice(0, 8) : []

  return (
    <div className="grid gap-6 xl:grid-cols-[1fr_380px]">
      <section className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center gap-3">
          <HoverBorderGradient
            as="button"
            onClick={() => setViolationsOnly((v) => !v)}
            containerClassName="rounded-full"
            className={cn("bg-zinc-950 px-4 py-1.5 text-sm", violationsOnly ? "text-rose-300" : "text-zinc-300")}
          >
            {violationsOnly ? "Showing upward back-edges only" : "Showing all dependencies"}
          </HoverBorderGradient>
          <span className="flex flex-wrap gap-4 text-xs text-zinc-500">
            <Legend color="bg-rose-400" label={`upward back-edge (${report.counts.back_edges})`} />
            <Legend color="bg-amber-400/70" label="edge with boundary breaks" />
            <Legend color="bg-zinc-500" label="other dependency" />
            <span>L0 at the bottom is depended on most; edges run importer → imported.</span>
          </span>
        </div>
        <div className="overflow-hidden rounded-2xl border border-white/10 bg-zinc-900/40">
          <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full" role="img" aria-label="Layered module map">
            {layers.map((L, i) => (
              <text key={L} x={8} y={28 + i * ROW + NODE_H / 2} className="fill-zinc-600 font-mono text-[10px]">
                L{L}
              </text>
            ))}
            {visible.map((e) => {
              const p = pos[e.a], q = pos[e.b]
              const on = hl.size > 0 && (hl.has(e.a) || hl.has(e.b))
              const w = e.back ? e.w : e.brk || e.w
              return (
                <path
                  key={`${e.a}>${e.b}`}
                  d={`M${p.x},${p.y} Q${(p.x + q.x) / 2 + (e.back ? 40 : 0)},${(p.y + q.y) / 2} ${q.x},${q.y}`}
                  fill="none"
                  strokeWidth={0.7 + 5 * Math.sqrt(w / maxW)}
                  className={cn(
                    e.back ? "stroke-rose-400" : e.brk ? "stroke-amber-400" : "stroke-zinc-500",
                    on ? "opacity-100" : hl.size ? "opacity-15" : e.back ? "opacity-60" : "opacity-20",
                  )}
                >
                  <title>{`${e.a} → ${e.b}: ${e.w} imports${e.brk ? `, ${e.brk} break the rule` : ""}${e.back ? " · upward back-edge" : ""}`}</title>
                </path>
              )
            })}
            {report.modules.map((mod) => {
              const p = pos[mod.name]
              const on = hl.has(mod.name)
              return (
                <g key={mod.name} transform={`translate(${p.x - NODE_W / 2},${p.y - NODE_H / 2})`} className="cursor-pointer" onClick={() => onModule(mod.name === module ? null : mod.name)}>
                  <motion.rect
                    width={NODE_W}
                    height={NODE_H}
                    rx={8}
                    animate={{ scale: on ? 1.06 : 1 }}
                    className={cn(on ? "fill-indigo-500/30 stroke-indigo-300" : "fill-zinc-900 stroke-zinc-700", mod.in_largest_scc && !on && "stroke-rose-500/50")}
                    strokeWidth={on ? 2 : 1.5}
                  />
                  <text x={NODE_W / 2} y={20} textAnchor="middle" className="pointer-events-none fill-zinc-100 text-[12px] font-medium">
                    {mod.name}
                  </text>
                  <title>{report.module_roles[mod.id] ?? mod.name}</title>
                </g>
              )
            })}
          </svg>
        </div>
      </section>

      <aside className="flex flex-col gap-4">
        {finding && !module && (
          <p className="rounded-2xl border border-white/10 bg-zinc-900/40 p-4 text-sm text-zinc-400">
            Highlighting modules of finding #{finding.rank} <b className="text-zinc-200">{finding.entity.name}</b>. Click a module for its role and findings.
          </p>
        )}
        {m ? (
          <MagicCard className="rounded-2xl" gradientColor="#27272a">
            <div className="flex flex-col gap-4 p-6">
              <div className="flex items-start justify-between gap-2">
                <h2 className="text-2xl font-semibold">{m.name}</h2>
                {m.has_rule_test ? (
                  <Pill className="bg-emerald-500/15 text-emerald-300">rule test</Pill>
                ) : (
                  <Pill className="bg-rose-500/15 text-rose-300">no rule test</Pill>
                )}
              </div>
              <p className="text-zinc-300">
                {report.module_roles[m.id] ?? <span className="text-zinc-500">No verified role sentence for this module yet.</span>}
              </p>
              <dl className="grid grid-cols-2 gap-3 text-sm">
                <Stat k="layer" v={`L${m.layer}`} />
                <Stat k="classes" v={fmt(m.classes)} />
                <Stat k="imported by" v={`${m.fan_in_modules} modules`} />
                <Stat k="imports" v={`${m.fan_out_modules} modules`} />
                <Stat k="exposure" v={`${Math.round(m.exposure * 100)}%`} />
                <Stat k="breaks into it" v={fmt(m.boundary_breaks_in)} />
              </dl>
              {related.length > 0 && (
                <div>
                  <h3 className="mb-2 text-xs uppercase tracking-widest text-zinc-500">Findings touching {m.name}</h3>
                  <ul className="flex flex-col gap-1">
                    {related.map((f) => (
                      <li key={f.id}>
                        <button onClick={() => onFinding(f.id)} className="flex w-full items-center justify-between gap-2 rounded-lg px-2 py-1.5 text-left text-sm hover:bg-white/5">
                          <span className="truncate">
                            <span className="mr-1 font-mono text-zinc-500">#{f.rank}</span>
                            {f.entity.name}
                          </span>
                          <DimensionPill d={f.dimension} />
                        </button>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          </MagicCard>
        ) : (
          <p className="rounded-2xl border border-dashed border-white/10 p-6 text-sm text-zinc-500">
            {report.counts.largest_scc} of {report.counts.modules} modules sit in one dependency cycle (red outline). Click a module to see its role, its numbers and the findings that touch it.
          </p>
        )}
      </aside>
    </div>
  )
}

function Legend({ color, label }: { color: string; label: string }) {
  return (
    <span className="flex items-center gap-1.5">
      <i className={cn("inline-block h-0.5 w-5 rounded", color)} />
      {label}
    </span>
  )
}

function Stat({ k, v }: { k: string; v: string }) {
  return (
    <div className="rounded-lg bg-white/[0.03] px-3 py-2">
      <dt className="text-xs text-zinc-500">{k}</dt>
      <dd className="font-mono text-zinc-100">{v}</dd>
    </div>
  )
}
