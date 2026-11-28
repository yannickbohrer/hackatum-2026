import { useMemo, useState } from "react"
import { motion } from "motion/react"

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

type Edge = { a: string; b: string; w: number; back: boolean; brk: number }
type Mode = "back" | "all"

const W = 1180
const PAD_X = 90
const ROW_H = 132
const NODE_W = 118
const NODE_H = 32
const MAX_PER_ROW = 6
const LIMITS = [12, 30, Infinity] as const

/**
 * Layout: consecutive layers are packed into bands of at most MAX_PER_ROW modules (bands stay
 * ordered by layer, so an upward edge still points up), then modules inside each band are ordered
 * by weighted barycenter sweeps (down, up, repeated) to cut crossings. Deterministic.
 */
function layout(report: Report, edges: Edge[]) {
  const byLayer = new Map<number, string[]>()
  report.modules.forEach((m) => byLayer.set(m.layer, [...(byLayer.get(m.layer) ?? []), m.name]))
  const layersDesc = [...byLayer.keys()].sort((a, b) => b - a)

  const bands: { names: string[]; from: number; to: number }[] = []
  for (const L of layersDesc) {
    const names = [...byLayer.get(L)!].sort()
    const cur = bands[bands.length - 1]
    if (cur && cur.names.length + names.length <= MAX_PER_ROW) {
      cur.names.push(...names)
      cur.to = L
    } else {
      for (let i = 0; i < names.length; i += MAX_PER_ROW) bands.push({ names: names.slice(i, i + MAX_PER_ROW), from: L, to: L })
    }
  }

  const nbrs = new Map<string, { n: string; w: number }[]>()
  edges.forEach((e) => {
    const w = Math.sqrt(e.w)
    nbrs.set(e.a, [...(nbrs.get(e.a) ?? []), { n: e.b, w }])
    nbrs.set(e.b, [...(nbrs.get(e.b) ?? []), { n: e.a, w }])
  })
  const xOf = new Map<string, number>()
  const place = (band: string[]) => {
    const step = (W - PAD_X - 30) / band.length
    band.forEach((n, j) => xOf.set(n, PAD_X + step * (j + 0.5)))
  }
  bands.forEach((b) => place(b.names))
  const order = (idx: number) => {
    const band = bands[idx].names
    const bary = (n: string) => {
      const ns = (nbrs.get(n) ?? []).filter((x) => !band.includes(x.n))
      const tw = ns.reduce((s, x) => s + x.w, 0)
      return tw ? ns.reduce((s, x) => s + x.w * xOf.get(x.n)!, 0) / tw : xOf.get(n)!
    }
    const key = new Map(band.map((n) => [n, bary(n)]))
    band.sort((p, q) => key.get(p)! - key.get(q)! || p.localeCompare(q))
    place(band)
  }
  for (let it = 0; it < 8; it++) {
    for (let i = 0; i < bands.length; i++) order(i)
    for (let i = bands.length - 1; i >= 0; i--) order(i)
  }

  const pos: Record<string, { x: number; y: number; row: number }> = {}
  bands.forEach((b, row) => b.names.forEach((n) => (pos[n] = { x: xOf.get(n)!, y: 40 + row * ROW_H + NODE_H / 2, row })))
  return { pos, bands, H: bands.length * ROW_H + 20 }
}

type P = { x: number; y: number; row: number }

/** Spread each node's edge endpoints across its width (ordered by the other end's x) so parallel edges don't overlap. */
function ports(visible: Edge[], pos: Record<string, P>) {
  const ends = new Map<string, { key: string; other: number }[]>()
  visible.forEach((e) => {
    const k = `${e.a}>${e.b}`
    ends.set(e.a, [...(ends.get(e.a) ?? []), { key: `${k}:a`, other: pos[e.b].x }])
    ends.set(e.b, [...(ends.get(e.b) ?? []), { key: `${k}:b`, other: pos[e.a].x }])
  })
  const off = new Map<string, number>()
  ends.forEach((list) => {
    list.sort((x, y) => x.other - y.other || x.key.localeCompare(y.key))
    const span = Math.min(NODE_W * 0.7, (list.length - 1) * 14)
    list.forEach((it, i) => off.set(it.key, list.length === 1 ? 0 : -span / 2 + (span * i) / (list.length - 1)))
  })
  return off
}

function edgePath(p0: P, q0: P, dp = 0, dq = 0) {
  const p = { ...p0, x: p0.x + dp }
  const q = { ...q0, x: q0.x + dq }
  if (p.row === q.row) {
    // same band: arc over the top
    const y = p.y - NODE_H / 2
    const lift = Math.min(70, 24 + Math.abs(q.x - p.x) / 6)
    return { d: `M${p.x},${y} C${p.x},${y - lift} ${q.x},${y - lift} ${q.x},${y}`, mx: (p.x + q.x) / 2, my: y - lift * 0.75 }
  }
  const down = q.y > p.y
  const y1 = p.y + (down ? NODE_H / 2 : -NODE_H / 2)
  const y2 = q.y + (down ? -NODE_H / 2 : NODE_H / 2)
  const my = (y1 + y2) / 2
  return { d: `M${p.x},${y1} C${p.x},${my} ${q.x},${my} ${q.x},${y2}`, mx: (p.x + q.x) / 2, my }
}

export function ModuleMap({ report, module, onModule, findingId, onFinding }: Props) {
  const [mode, setMode] = useState<Mode>("back")
  const [limit, setLimit] = useState<(typeof LIMITS)[number]>(12)
  const [hover, setHover] = useState<string | null>(null)
  const finding = report.findings.find((f) => f.id === findingId)

  const edges = useMemo<Edge[]>(
    () => report.module_edges.map(([a, b, w, x]) => ({ a: a.slice(2), b: b.slice(2), w, back: x.back_edge, brk: x.breaks })),
    [report],
  )
  const { pos, bands, H } = useMemo(() => layout(report, edges), [report, edges])

  const focus = hover ?? module
  const pool = edges.filter((e) => (mode === "back" ? e.back : true)).sort((x, y) => y.w - x.w || x.a.localeCompare(y.a))
  const visible = focus ? pool.filter((e) => e.a === focus || e.b === focus) : pool.slice(0, limit)
  const poolW = pool.reduce((s, e) => s + e.w, 0)
  const shownW = visible.reduce((s, e) => s + e.w, 0)
  const maxW = Math.max(1, ...pool.map((e) => e.w))
  const linked = new Set(visible.flatMap((e) => [e.a, e.b]))
  const hl = new Set<string>(finding && !focus ? finding.modules : [])
  const showLabels = visible.length <= 40
  const off = ports(visible, pos)

  const m = report.modules.find((x) => x.name === module)
  const related = module ? report.findings.filter((f) => f.modules.includes(module)).slice(0, 8) : []

  return (
    <div className="grid gap-6 xl:grid-cols-[1fr_380px]">
      <section className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center gap-3">
          <Segmented
            value={mode}
            onChange={setMode}
            options={[
              ["back", `Upward back-edges (${report.counts.back_edges})`],
              ["all", `All dependencies (${edges.length})`],
            ]}
          />
          <Segmented
            value={limit}
            onChange={setLimit}
            options={LIMITS.map((l) => [l, l === Infinity ? "all" : `top ${l}`] as const)}
          />
          <p className="text-sm text-zinc-400">
            {focus ? (
              <>
                {visible.length} edges of <b className="text-zinc-100">{focus}</b>
              </>
            ) : (
              <>
                {visible.length} heaviest of {pool.length} edges · {Math.round((shownW / Math.max(1, poolW)) * 100)}% of the imports
              </>
            )}
          </p>
        </div>
        <div className="overflow-hidden rounded-2xl border border-white/10 bg-zinc-900/40">
          <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full" role="img" aria-label="Layered module map">
            <defs>
              <marker id="arr-back" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="9" markerHeight="9" markerUnits="userSpaceOnUse" orient="auto-start-reverse">
                <path d="M0,0 L8,4 L0,8 z" className="fill-rose-400" />
              </marker>
              <marker id="arr-down" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="9" markerHeight="9" markerUnits="userSpaceOnUse" orient="auto-start-reverse">
                <path d="M0,0 L8,4 L0,8 z" className="fill-zinc-400" />
              </marker>
            </defs>
            {bands.map((b, row) => (
              <g key={row}>
                {row > 0 && <line x1={0} x2={W} y1={row * ROW_H + 8} y2={row * ROW_H + 8} className="stroke-white/5" />}
                <text x={14} y={44 + row * ROW_H + NODE_H / 2} className="fill-zinc-600 font-mono text-[11px]">
                  {b.from === b.to ? `L${b.from}` : `L${b.from}–${b.to}`}
                </text>
              </g>
            ))}
            {visible.map((e) => {
              const k = `${e.a}>${e.b}`
              const { d, mx, my } = edgePath(pos[e.a], pos[e.b], off.get(`${k}:a`), off.get(`${k}:b`))
              return (
                <g key={`${e.a}>${e.b}`}>
                  <motion.path
                    d={d}
                    fill="none"
                    initial={{ pathLength: 0, opacity: 0 }}
                    animate={{ pathLength: 1, opacity: 1 }}
                    transition={{ duration: 0.35 }}
                    strokeWidth={1 + 4.5 * Math.sqrt(e.w / maxW)}
                    markerEnd={`url(#${e.back ? "arr-back" : "arr-down"})`}
                    className={cn(e.back ? "stroke-rose-400/80" : e.brk ? "stroke-amber-400/60" : "stroke-zinc-400/40")}
                  >
                    <title>{`${e.a} → ${e.b}: ${e.w} imports${e.brk ? `, ${e.brk} break the rule` : ""}${e.back ? " · upward back-edge" : ""}`}</title>
                  </motion.path>
                  {showLabels && (
                    <text x={mx} y={my + 4} textAnchor="middle" className={cn("pointer-events-none font-mono text-[11px] font-semibold", e.back ? "fill-rose-300" : "fill-zinc-300")} paintOrder="stroke" stroke="#18181b" strokeWidth={4}>
                      {e.w}
                    </text>
                  )}
                </g>
              )
            })}
            {report.modules.map((mod) => {
              const p = pos[mod.name]
              const isFocus = mod.name === focus
              const dim = (focus || !Number.isFinite(limit) ? false : true) && !linked.has(mod.name) && !hl.has(mod.name)
              const faded = focus ? !linked.has(mod.name) && !isFocus : dim
              return (
                <g
                  key={mod.name}
                  transform={`translate(${p.x - NODE_W / 2},${p.y - NODE_H / 2})`}
                  className={cn("cursor-pointer transition-opacity", faded && "opacity-35")}
                  onMouseEnter={() => setHover(mod.name)}
                  onMouseLeave={() => setHover(null)}
                  onClick={() => onModule(mod.name === module ? null : mod.name)}
                >
                  <rect
                    width={NODE_W}
                    height={NODE_H}
                    rx={9}
                    className={cn(
                      isFocus || hl.has(mod.name) ? "fill-indigo-500/30 stroke-indigo-300" : "fill-zinc-900 stroke-zinc-700",
                      mod.in_largest_scc && !isFocus && !hl.has(mod.name) && "stroke-rose-500/40",
                    )}
                    strokeWidth={isFocus ? 2.5 : 1.5}
                  />
                  <text x={NODE_W / 2} y={21} textAnchor="middle" className="pointer-events-none fill-zinc-100 text-[13px] font-medium">
                    {mod.name}
                  </text>
                  <title>{report.module_roles[mod.id] ?? mod.name}</title>
                </g>
              )
            })}
          </svg>
        </div>
        <p className="text-xs text-zinc-500">
          Bands are ordered by layer: higher layers on top, L0 (depended on most) at the bottom. Arrows run importer → imported; red
          arrows point upward and are the cycle-breaking candidates. Hover a module to see only its edges, click to pin it.
        </p>
      </section>

      <aside className="flex flex-col gap-4">
        {finding && !module && (
          <p className="rounded-2xl border border-white/10 bg-zinc-900/40 p-4 text-sm text-zinc-400">
            Highlighting modules of finding #{finding.rank} <b className="text-zinc-200">{finding.entity.name}</b>.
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
            {report.counts.largest_scc} of {report.counts.modules} modules sit in one dependency cycle (red outline). The{" "}
            {report.counts.back_edges} upward back-edges are the cheapest cuts that would break it; the heaviest few carry most of the
            imports.
          </p>
        )}
      </aside>
    </div>
  )
}

function Segmented<T extends string | number>({
  value,
  onChange,
  options,
}: {
  value: T
  onChange: (v: T) => void
  options: readonly (readonly [T, string])[]
}) {
  return (
    <div className="flex rounded-full border border-white/10 bg-white/[0.03] p-1">
      {options.map(([v, label]) => (
        <button
          key={String(v)}
          onClick={() => onChange(v)}
          className={cn(
            "rounded-full px-3 py-1 text-sm transition-colors",
            v === value ? "bg-zinc-100 text-zinc-950" : "text-zinc-400 hover:text-zinc-100",
          )}
        >
          {label}
        </button>
      ))}
    </div>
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
