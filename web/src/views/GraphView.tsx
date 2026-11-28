import { useMemo, useState } from "react"
import { motion } from "motion/react"

import { TimelineBar } from "@/components/TimelineBar"
import { BorderBeam } from "@/components/ui/border-beam"
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs"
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
const PAD_X = 80
const ROW_H = 120
const NODE_W = 122
const NODE_H = 32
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
  bands.forEach((b, row) => b.names.forEach((n) => (pos[n] = { x: xOf.get(n)!, y: 36 + row * ROW_H + NODE_H / 2, row })))
  return { pos, bands, H: Math.max(240, bands.length * ROW_H + 20) }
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
    const lift = Math.min(68, 22 + Math.abs(q.x - p.x) / 6)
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
  const [mode, setMode] = useState<"graph" | "matrix">("graph")
  const [hover, setHover] = useState<string | null>(null)
  const [hoverCell, setHoverCell] = useState<Edge | null>(null)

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
  const maxW = Math.max(1, ...pool.map((e) => e.w))
  const linked = new Set(visible.flatMap((e) => [e.a, e.b]))
  const showLabels = visible.length <= 40
  const off = ports(visible, pos)

  const hoveredMod = hover ? filteredModules.find((m) => m.name === hover) : null

  const orderedForMatrix = useMemo(
    () => [...filteredModules].sort((a, b) => b.layer - a.layer || a.name.localeCompare(b.name)),
    [filteredModules],
  )
  const edgeByPair = useMemo(() => {
    const map = new Map<string, Edge>()
    for (const e of pool) map.set(`${e.a}>${e.b}`, e)
    return map
  }, [pool])

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <Tabs value={mode} onValueChange={(v) => setMode(v as "graph" | "matrix")}>
            <TabsList>
              <TabsTrigger value="graph" className="text-xs">
                Graph
              </TabsTrigger>
              <TabsTrigger value="matrix" className="text-xs">
                Matrix
              </TabsTrigger>
            </TabsList>
          </Tabs>

          <Segmented<EdgeMode>
            value={config.edgeMode}
            onChange={(edgeMode) => onConfigChange({ edgeMode })}
            options={[
              ["back", "Back-edges"],
              ["breaks", "Breaks"],
              ["all", "All"],
            ]}
          />

          {mode === "graph" && (
            <Segmented
              value={config.edgeLimit}
              onChange={(edgeLimit) => onConfigChange({ edgeLimit })}
              options={LIMITS.map((l) => [l, l === Infinity ? "All" : `Top ${l}`] as const)}
            />
          )}
        </div>

        <p className="text-xs text-muted-foreground">
          {mode === "matrix" ? (
            hoverCell ? (
              <span className="font-mono text-foreground">
                {hoverCell.a} → {hoverCell.b} · {fmt(hoverCell.w)} imports
                {hoverCell.brk > 0 ? ` · ${fmt(hoverCell.brk)} breaks` : ""}
                {hoverCell.back ? " · back-edge" : ""}
              </span>
            ) : (
              <span>Row depends on column · upper triangle = upward back-edges</span>
            )
          ) : hoveredMod ? (
            <span className="text-foreground">
              <b>{hoveredMod.name}</b> · L{hoveredMod.layer} · {hoveredMod.fan_in_modules} in / {hoveredMod.fan_out_modules} out ·{" "}
              {fmt(hoveredMod.boundary_breaks_in)} breaks — click to drill down
            </span>
          ) : (
            <span>
              {visible.length} of {pool.length} edges · click a module to drill down
            </span>
          )}
        </p>
      </div>

      <div className="relative overflow-hidden rounded-xl border border-border bg-card/90 backdrop-blur-[2px]">
        <BorderBeam size={200} duration={18} colorFrom="#6366f1" colorTo="#8b5cf6" borderWidth={1} />
        {filteredModules.length === 0 ? (
          <div className="grid h-60 place-items-center text-sm text-muted-foreground">
            <span>
              No modules match the active filters.{" "}
              <button onClick={onOpenConfig} className="text-foreground underline">
                Open Config
              </button>
            </span>
          </div>
        ) : mode === "matrix" ? (
          <div className="overflow-x-auto p-4">
            <table className="mx-auto border-collapse font-mono text-[11px]">
              <thead>
                <tr>
                  <th className="p-1" />
                  {orderedForMatrix.map((m) => (
                    <th key={m.name} className="h-28 w-7 p-0 align-bottom font-normal">
                      <button
                        onClick={() => onSelectModule(m.name)}
                        className="block w-7 origin-bottom-left translate-x-3.5 -rotate-45 whitespace-nowrap text-left text-muted-foreground hover:text-foreground"
                      >
                        {m.name}
                      </button>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {orderedForMatrix.map((rowMod, ri) => (
                  <tr key={rowMod.name}>
                    <th className="pr-2.5 text-right font-normal whitespace-nowrap">
                      <button
                        onClick={() => onSelectModule(rowMod.name)}
                        className="text-muted-foreground hover:text-foreground"
                      >
                        {rowMod.name}
                      </button>
                    </th>
                    {orderedForMatrix.map((colMod, ci) => {
                      if (ri === ci) {
                        return <td key={colMod.name} className="size-7 border border-border/50 bg-muted/60" />
                      }
                      const e = edgeByPair.get(`${rowMod.name}>${colMod.name}`)
                      if (!e) {
                        return <td key={colMod.name} className="size-7 border border-border/30" />
                      }
                      const alpha = 0.2 + 0.75 * (Math.log1p(e.w) / Math.log1p(maxW))
                      const bg = e.back
                        ? `rgba(244, 63, 94, ${alpha.toFixed(2)})`
                        : e.brk > 0
                          ? `rgba(245, 158, 11, ${alpha.toFixed(2)})`
                          : `rgba(99, 102, 241, ${alpha.toFixed(2)})`
                      return (
                        <td key={colMod.name} className="size-7 border border-border/30 p-0">
                          <button
                            onMouseEnter={() => setHoverCell(e)}
                            onMouseLeave={() => setHoverCell(null)}
                            onClick={() => onSelectModule(rowMod.name)}
                            style={{ backgroundColor: bg }}
                            title={`${e.a} → ${e.b}: ${e.w} imports${e.brk ? `, ${e.brk} breaks` : ""}`}
                            className="grid size-7 place-items-center text-[9px] font-medium text-white transition-transform hover:scale-110"
                          >
                            {e.w >= 100 ? "99+" : e.w}
                          </button>
                        </td>
                      )
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full" role="img" aria-label="System module dependency graph">
            <defs>
              <marker id="arr-back" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="8" markerHeight="8" markerUnits="userSpaceOnUse" orient="auto-start-reverse">
                <path d="M0,0 L8,4 L0,8 z" className="fill-rose-500 dark:fill-rose-400" />
              </marker>
              <marker id="arr-brk" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="8" markerHeight="8" markerUnits="userSpaceOnUse" orient="auto-start-reverse">
                <path d="M0,0 L8,4 L0,8 z" className="fill-amber-500 dark:fill-amber-400" />
              </marker>
              <marker id="arr-down" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="8" markerHeight="8" markerUnits="userSpaceOnUse" orient="auto-start-reverse">
                <path d="M0,0 L8,4 L0,8 z" className="fill-zinc-400 dark:fill-zinc-500" />
              </marker>
            </defs>

            {bands.map((b, row) => (
              <g key={row}>
                {row > 0 && <line x1={0} x2={W} y1={row * ROW_H + 6} y2={row * ROW_H + 6} className="stroke-border" />}
                <text x={14} y={40 + row * ROW_H + NODE_H / 2} className="fill-muted-foreground font-mono text-[11px]">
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
                    transition={{ duration: 0.25 }}
                    strokeWidth={1 + 4 * Math.sqrt(e.w / maxW)}
                    markerEnd={`url(#${marker})`}
                    className={cn(
                      e.back
                        ? "stroke-rose-500/80 dark:stroke-rose-400/75"
                        : e.brk
                          ? "stroke-amber-500/75 dark:stroke-amber-400/60"
                          : "stroke-zinc-400/60 dark:stroke-zinc-500/40",
                    )}
                  >
                    <title>{`${e.a} → ${e.b}: ${e.w} imports${e.brk ? `, ${e.brk} breaks` : ""}`}</title>
                  </motion.path>
                  {showLabels && (
                    <text
                      x={mx}
                      y={my + 4}
                      textAnchor="middle"
                      className={cn(
                        "pointer-events-none font-mono text-[10px] font-medium",
                        e.back
                          ? "fill-rose-600 dark:fill-rose-300"
                          : e.brk
                            ? "fill-amber-600 dark:fill-amber-300"
                            : "fill-zinc-600 dark:fill-zinc-400",
                      )}
                      paintOrder="stroke"
                      stroke="var(--graph-halo)"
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
                  className={cn("cursor-pointer transition-opacity", faded && "opacity-25")}
                  onMouseEnter={() => setHover(mod.name)}
                  onMouseLeave={() => setHover(null)}
                  onClick={() => onSelectModule(mod.name)}
                >
                  <rect
                    width={NODE_W}
                    height={NODE_H}
                    rx={8}
                    className={cn(
                      isFocus
                        ? "fill-indigo-500/15 stroke-indigo-500 dark:fill-indigo-500/25 dark:stroke-indigo-400"
                        : "fill-background stroke-border dark:fill-zinc-900 dark:stroke-zinc-700/80",
                      mod.in_largest_scc && !isFocus && "stroke-rose-500/60 dark:stroke-rose-500/40",
                    )}
                    strokeWidth={isFocus ? 2 : 1.25}
                  />
                  {hasAlert && <circle cx={NODE_W - 9} cy={9} r={3} className="fill-amber-500 dark:fill-amber-400" />}
                  <text x={NODE_W / 2} y={20} textAnchor="middle" className="pointer-events-none fill-foreground text-[12px] font-medium">
                    {mod.name}
                  </text>
                  <title>{report.module_roles[mod.id] ?? mod.name}</title>
                </g>
              )
            })}
          </svg>
        )}
      </div>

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
    <div className="inline-flex rounded-lg border border-border bg-muted/50 p-0.5">
      {options.map(([v, label]) => (
        <button
          key={String(v)}
          onClick={() => onChange(v)}
          className={cn(
            "rounded-md px-2.5 py-1 text-xs transition-colors",
            v === value ? "bg-primary font-medium text-primary-foreground" : "text-muted-foreground hover:text-foreground",
          )}
        >
          {label}
        </button>
      ))}
    </div>
  )
}
