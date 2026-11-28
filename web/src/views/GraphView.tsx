import { useMemo, useState } from "react"
import { motion } from "motion/react"
import { AlertTriangle, ArrowRight, SlidersHorizontal } from "lucide-react"

import { TimelineBar } from "@/components/TimelineBar"
import { Pill } from "@/components/Pills"
import { moduleAlerts } from "@/lib/config"
import { fmt } from "@/lib/format"
import { cn } from "@/lib/utils"
import type { EdgeMode, Module, Report, UiConfig } from "@/types"

interface Props {
  report: Report
  config: UiConfig
  onConfigChange: (patch: Partial<UiConfig>) => void
  onSelectModule: (name: string) => void
  onOpenConfig: () => void
  snapshotIndex: number
  onSnapshotChange: (index: number) => void
}

type Edge = { a: string; b: string; w: number; back: boolean; brk: number }

const W = 1180
const PAD_X = 90
const ROW_H = 128
const NODE_W = 124
const NODE_H = 34
const MAX_PER_ROW = 6
const LIMITS = [12, 30, Infinity] as const

function layout(modules: Module[], edges: Edge[]) {
  const byLayer = new Map<number, string[]>()
  modules.forEach((m) => byLayer.set(m.layer, [...(byLayer.get(m.layer) ?? []), m.name]))
  const layersDesc = [...byLayer.keys()].sort((a, b) => b - a)

  const bands: { names: string[]; from: number; to: number }[] = []
  for (const L of layersDesc) {
    const names = [...byLayer.get(L)!].sort()
    const cur = bands[bands.length - 1]
    if (cur && cur.names.length + names.length <= MAX_PER_ROW) {
      cur.names.push(...names)
      cur.to = L
    } else {
      for (let i = 0; i < names.length; i += MAX_PER_ROW) {
        bands.push({ names: names.slice(i, i + MAX_PER_ROW), from: L, to: L })
      }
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
      const ns = (nbrs.get(n) ?? []).filter((x) => !band.includes(x.n) && xOf.has(x.n))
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
  return { pos, bands, H: Math.max(240, bands.length * ROW_H + 24) }
}

type P = { x: number; y: number; row: number }

function ports(visible: Edge[], pos: Record<string, P>) {
  const ends = new Map<string, { key: string; other: number }[]>()
  visible.forEach((e) => {
    if (!pos[e.a] || !pos[e.b]) return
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

export function GraphView({
  report,
  config,
  onConfigChange,
  onSelectModule,
  onOpenConfig,
  snapshotIndex,
  onSnapshotChange,
}: Props) {
  const [hover, setHover] = useState<string | null>(null)

  const activeSnap = report.snapshots?.[snapshotIndex]
  const rawModules = activeSnap?.modules ?? report.modules
  const rawEdges = activeSnap?.module_edges ?? report.module_edges

  const allEdges = useMemo<Edge[]>(
    () => rawEdges.map(([a, b, w, x]) => ({ a: a.replace(/^m:/, ""), b: b.replace(/^m:/, ""), w, back: x.back_edge, brk: x.breaks })),
    [rawEdges],
  )

  const { filteredModules, pool } = useMemo(() => {
    const baseMods = config.cycleOnly ? rawModules.filter((m) => m.in_largest_scc) : rawModules
    const modSet = new Set(baseMods.map((m) => m.name))

    const edgePool = allEdges
      .filter((e) => modSet.has(e.a) && modSet.has(e.b) && e.w >= config.minEdgeWeight)
      .filter((e) => (config.edgeMode === "back" ? e.back : config.edgeMode === "breaks" ? e.brk > 0 : true))
      .sort((x, y) => y.w - x.w || x.a.localeCompare(y.a))

    const connected = new Set(edgePool.flatMap((e) => [e.a, e.b]))
    const finalMods = config.hideIsolated ? baseMods.filter((m) => connected.has(m.name)) : baseMods

    return { filteredModules: finalMods, pool: edgePool }
  }, [rawModules, allEdges, config.cycleOnly, config.hideIsolated, config.minEdgeWeight, config.edgeMode])

  const { pos, bands, H } = useMemo(() => layout(filteredModules, pool), [filteredModules, pool])

  const visible = hover ? pool.filter((e) => e.a === hover || e.b === hover) : pool.slice(0, config.edgeLimit)
  const poolW = pool.reduce((s, e) => s + e.w, 0)
  const shownW = visible.reduce((s, e) => s + e.w, 0)
  const maxW = Math.max(1, ...pool.map((e) => e.w))
  const linked = new Set(visible.flatMap((e) => [e.a, e.b]))
  const showLabels = visible.length <= 40
  const off = ports(visible, pos)

  const hoveredMod = hover ? filteredModules.find((m) => m.name === hover) : null
  const hoveredAlerts = hoveredMod ? moduleAlerts(hoveredMod, config) : []
  const hoveredFindingsCount = hoveredMod ? report.findings.filter((f) => f.modules.includes(hoveredMod.name)).length : 0

  const extraFilterCount = (config.cycleOnly ? 1 : 0) + (config.hideIsolated ? 1 : 0) + (config.minEdgeWeight > 1 ? 1 : 0)

  return (
    <div className="flex flex-col gap-5">
      {/* Top control strip */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-3">
          <Segmented<EdgeMode>
            value={config.edgeMode}
            onChange={(edgeMode) => onConfigChange({ edgeMode })}
            options={[
              ["back", `Upward back-edges (${report.counts.back_edges})`],
              ["breaks", "Boundary breaks"],
              ["all", `All dependencies (${allEdges.length})`],
            ]}
          />
          <Segmented
            value={config.edgeLimit}
            onChange={(edgeLimit) => onConfigChange({ edgeLimit })}
            options={LIMITS.map((l) => [l, l === Infinity ? "all" : `top ${l}`] as const)}
          />
          {extraFilterCount > 0 && (
            <button
              onClick={onOpenConfig}
              className="inline-flex items-center gap-1.5 rounded-full border border-indigo-400/40 bg-indigo-500/10 px-3 py-1 text-xs font-medium text-indigo-300 hover:bg-indigo-500/20"
            >
              <SlidersHorizontal className="size-3" />
              {extraFilterCount} active {extraFilterCount === 1 ? "filter" : "filters"}
            </button>
          )}
        </div>
        <p className="text-sm text-zinc-400">
          {hover ? (
            <>
              <b className="text-zinc-100">{visible.length}</b> edges touching <b className="text-zinc-100">{hover}</b> · click to drill down
            </>
          ) : (
            <>
              Showing <b className="text-zinc-200">{visible.length}</b> of {pool.length} edges ({Math.round((shownW / Math.max(1, poolW)) * 100)}% of imports) ·{" "}
              <span className="text-zinc-300">Click any module to drill down</span>
            </>
          )}
        </p>
      </div>

      {/* Main System Module Graph */}
      <div className="overflow-hidden rounded-2xl border border-white/10 bg-zinc-900/40">
        {filteredModules.length === 0 ? (
          <div className="grid h-64 place-items-center p-8 text-center text-sm text-zinc-400">
            <div>
              <p>No modules match the active Config filters.</p>
              <button onClick={onOpenConfig} className="mt-2 text-indigo-300 underline hover:text-indigo-200">
                Adjust filters in Config
              </button>
            </div>
          </div>
        ) : (
          <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full" role="img" aria-label="System module dependency graph">
            <defs>
              <marker id="arr-back" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="9" markerHeight="9" markerUnits="userSpaceOnUse" orient="auto-start-reverse">
                <path d="M0,0 L8,4 L0,8 z" className="fill-rose-400" />
              </marker>
              <marker id="arr-brk" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="9" markerHeight="9" markerUnits="userSpaceOnUse" orient="auto-start-reverse">
                <path d="M0,0 L8,4 L0,8 z" className="fill-amber-400" />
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
              if (!pos[e.a] || !pos[e.b]) return null
              const k = `${e.a}>${e.b}`
              const { d, mx, my } = edgePath(pos[e.a], pos[e.b], off.get(`${k}:a`), off.get(`${k}:b`))
              const marker = e.back ? "arr-back" : e.brk ? "arr-brk" : "arr-down"
              return (
                <g key={k}>
                  <motion.path
                    d={d}
                    fill="none"
                    initial={{ pathLength: 0, opacity: 0 }}
                    animate={{ pathLength: 1, opacity: 1 }}
                    transition={{ duration: 0.3 }}
                    strokeWidth={1 + 4.5 * Math.sqrt(e.w / maxW)}
                    markerEnd={`url(#${marker})`}
                    className={cn(e.back ? "stroke-rose-400/80" : e.brk ? "stroke-amber-400/65" : "stroke-zinc-400/40")}
                  >
                    <title>{`${e.a} → ${e.b}: ${e.w} imports${e.brk ? `, ${e.brk} break the rule` : ""}${e.back ? " · upward back-edge" : ""}`}</title>
                  </motion.path>
                  {showLabels && (
                    <text
                      x={mx}
                      y={my + 4}
                      textAnchor="middle"
                      className={cn(
                        "pointer-events-none font-mono text-[11px] font-semibold",
                        e.back ? "fill-rose-300" : e.brk ? "fill-amber-300" : "fill-zinc-300",
                      )}
                      paintOrder="stroke"
                      stroke="#18181b"
                      strokeWidth={4}
                    >
                      {e.w}
                    </text>
                  )}
                </g>
              )
            })}

            {filteredModules.map((mod) => {
              const p = pos[mod.name]
              if (!p) return null
              const isFocus = mod.name === hover
              const hasAlert = moduleAlerts(mod, config).length > 0
              const dim = (hover || !Number.isFinite(config.edgeLimit) ? false : true) && !linked.has(mod.name)
              const faded = hover ? !linked.has(mod.name) && !isFocus : dim
              return (
                <g
                  key={mod.name}
                  transform={`translate(${p.x - NODE_W / 2},${p.y - NODE_H / 2})`}
                  className={cn("cursor-pointer transition-opacity", faded && "opacity-30")}
                  onMouseEnter={() => setHover(mod.name)}
                  onMouseLeave={() => setHover(null)}
                  onClick={() => onSelectModule(mod.name)}
                >
                  <rect
                    width={NODE_W}
                    height={NODE_H}
                    rx={9}
                    className={cn(
                      isFocus ? "fill-indigo-500/30 stroke-indigo-300" : "fill-zinc-900 stroke-zinc-700",
                      mod.in_largest_scc && !isFocus && "stroke-rose-500/45",
                    )}
                    strokeWidth={isFocus ? 2.5 : 1.5}
                  />
                  {hasAlert && <circle cx={NODE_W - 10} cy={10} r={3.5} className="fill-amber-400" />}
                  <text x={NODE_W / 2} y={21} textAnchor="middle" className="pointer-events-none fill-zinc-100 text-[13px] font-medium">
                    {mod.name}
                  </text>
                  <title>{report.module_roles[mod.id] ?? mod.name}</title>
                </g>
              )
            })}
          </svg>
        )}
      </div>

      {/* Hover quick-inspect strip (or legend when nothing hovered) */}
      <div className="flex min-h-[56px] flex-wrap items-center justify-between gap-4 rounded-2xl border border-white/10 bg-zinc-900/30 px-5 py-3 text-sm">
        {hoveredMod ? (
          <>
            <div className="flex min-w-0 flex-1 flex-wrap items-center gap-3">
              <span className="font-semibold text-zinc-100">{hoveredMod.name}</span>
              <Pill className="bg-white/10 text-zinc-300">L{hoveredMod.layer}</Pill>
              {hoveredMod.in_largest_scc && <Pill className="bg-rose-500/15 text-rose-300">in cycle</Pill>}
              {hoveredAlerts.length > 0 && (
                <Pill className="bg-amber-500/15 text-amber-300">
                  <AlertTriangle className="mr-1 size-3" />
                  {hoveredAlerts.length} threshold {hoveredAlerts.length === 1 ? "alert" : "alerts"}
                </Pill>
              )}
              <span className="truncate text-zinc-400">
                {report.module_roles[hoveredMod.id] ?? `${fmt(hoveredMod.loc)} LOC · ${fmt(hoveredMod.classes)} classes`}
              </span>
            </div>
            <div className="flex shrink-0 items-center gap-4 font-mono text-xs text-zinc-400">
              <span>in {hoveredMod.fan_in_modules}</span>
              <span>out {hoveredMod.fan_out_modules}</span>
              <span>breaks {fmt(hoveredMod.boundary_breaks_in)}</span>
              <span>{hoveredFindingsCount} findings</span>
              <span className="inline-flex items-center gap-1 font-sans text-indigo-300">
                Click to inspect <ArrowRight className="size-3.5" />
              </span>
            </div>
          </>
        ) : (
          <div className="flex flex-wrap items-center justify-between gap-4 w-full text-xs text-zinc-500">
            <span>
              Bands are ordered by layer: higher layers on top, <b className="text-zinc-300">L0</b> (most depended on) at the bottom. Arrows run{" "}
              <b className="text-zinc-300">importer → imported</b>.
            </span>
            <div className="flex flex-wrap items-center gap-4">
              <LegendDot className="bg-rose-400" label="Upward back-edge" />
              <LegendDot className="bg-amber-400" label="Threshold alert / rule break" />
              <LegendDot className="border border-rose-500/60 bg-zinc-900" label="In largest cycle" />
            </div>
          </div>
        )}
      </div>

      {/* Scrubbable timeline bar (configurable duration) */}
      <TimelineBar
        report={report}
        config={config}
        snapshotIndex={snapshotIndex}
        onSnapshotChange={onSnapshotChange}
        onOpenConfig={onOpenConfig}
      />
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
    <div className="flex flex-wrap rounded-full border border-white/10 bg-white/[0.03] p-1">
      {options.map(([v, label]) => (
        <button
          key={String(v)}
          onClick={() => onChange(v)}
          className={cn(
            "rounded-full px-3 py-1 text-sm transition-colors",
            v === value ? "bg-zinc-100 text-zinc-950 font-medium" : "text-zinc-400 hover:text-zinc-100",
          )}
        >
          {label}
        </button>
      ))}
    </div>
  )
}

function LegendDot({ className, label }: { className: string; label: string }) {
  return (
    <span className="inline-flex items-center gap-1.5">
      <span className={cn("inline-block size-2.5 rounded-full", className)} />
      <span>{label}</span>
    </span>
  )
}
