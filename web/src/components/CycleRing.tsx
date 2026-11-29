import { useMemo, useState } from "react"

import { Segmented } from "@/components/Segmented"
import { fmt } from "@/lib/format"
import { cn } from "@/lib/utils"
import type { Report } from "@/types"

interface Props {
  report: Report
  /** Only cycles whose members belong to this artifact; null = every cycle. */
  artifactId: string | null
  /** Same edge filters as the layered graph: heaviest N edges (Infinity = all), minimum imports per edge. */
  edgeLimit: number
  minEdgeWeight: number
  onSelectModule: (name: string) => void
}

interface RingEdge {
  a: string
  b: string
  w: number
  back: boolean
}

const SIZE = 540
const CENTER = SIZE / 2
const RADIUS = 205

/** Order the members so that strongly connected neighbours sit next to each other on the ring (fewer long
 *  chords): start at the member with the most internal weight, then repeatedly take the unplaced member with
 *  the heaviest tie to the last placed one. Deterministic: ties by name. */
function ringOrder(members: string[], edges: RingEdge[]): string[] {
  const tie = new Map<string, number>()
  const total = new Map<string, number>(members.map((m) => [m, 0]))
  for (const e of edges) {
    const k = e.a < e.b ? `${e.a}|${e.b}` : `${e.b}|${e.a}`
    tie.set(k, (tie.get(k) ?? 0) + e.w)
    total.set(e.a, (total.get(e.a) ?? 0) + e.w)
    total.set(e.b, (total.get(e.b) ?? 0) + e.w)
  }
  const tieOf = (x: string, y: string) => tie.get(x < y ? `${x}|${y}` : `${y}|${x}`) ?? 0
  const left = new Set(members)
  const first = [...members].sort((x, y) => (total.get(y) ?? 0) - (total.get(x) ?? 0) || x.localeCompare(y))[0]
  const order = [first]
  left.delete(first)
  while (left.size > 0) {
    const last = order[order.length - 1]
    const next = [...left].sort(
      (x, y) => tieOf(last, y) - tieOf(last, x) || (total.get(y) ?? 0) - (total.get(x) ?? 0) || x.localeCompare(y),
    )[0]
    order.push(next)
    left.delete(next)
  }
  return order
}

/** A dependency cycle (strongly connected component) drawn as a ring: members on a circle, their imports as
 *  arcs through the inside, back-edges (the cheapest cut of the cycle) in red. Same facts as the layered graph. */
export function CycleRing({ report, artifactId, edgeLimit, minEdgeWeight, onSelectModule }: Props) {
  const modById = useMemo(() => new Map(report.modules.map((m) => [m.id, m])), [report.modules])

  const cycles = useMemo(
    () =>
      (report.sccs ?? [])
        .map((members, index) => ({ index, members }))
        .filter(({ members }) => members.length > 1)
        .filter(({ members }) => !artifactId || members.every((id) => modById.get(id)?.deployable_unit === artifactId))
        .sort((x, y) => y.members.length - x.members.length || x.index - y.index),
    [report.sccs, artifactId, modById],
  )

  const [chosen, setChosen] = useState<number | null>(null)
  const cycle = cycles.find((c) => c.index === chosen) ?? cycles[0]
  const [hover, setHover] = useState<string | null>(null)
  const [hoverEdge, setHoverEdge] = useState<string | null>(null)

  const view = useMemo(() => {
    if (!cycle) return null
    const inCycle = new Set(cycle.members)
    const edges: RingEdge[] = report.module_edges
      .filter(([a, b, , meta]) => (meta.kind ?? "imports") === "imports" && inCycle.has(a) && inCycle.has(b) && a !== b)
      .map(([a, b, w, meta]) => ({ a, b, w, back: meta.back_edge }))
    const order = ringOrder(cycle.members, edges)
    const pos = new Map(
      order.map((id, i) => {
        const angle = (2 * Math.PI * i) / order.length - Math.PI / 2
        return [id, { x: CENTER + RADIUS * Math.cos(angle), y: CENTER + RADIUS * Math.sin(angle), angle }]
      }),
    )
    const maxW = Math.max(1, ...edges.map((e) => e.w))
    const maxLoc = Math.max(1, ...order.map((id) => modById.get(id)?.loc ?? 0))
    // draw back-edges last so they stay on top
    edges.sort((x, y) => Number(x.back) - Number(y.back) || x.w - y.w)
    return { order, pos, edges, maxW, maxLoc }
  }, [cycle, report.module_edges, modById])

  if (!cycle || !view) {
    return (
      <div className="flex h-full items-center justify-center text-sm text-muted-foreground">
        No dependency cycle in this view.
      </div>
    )
  }

  const { order, pos, edges: allEdges, maxW, maxLoc } = view
  // Like the layered graph: show the heaviest edges only; a hovered module shows all of its edges.
  const capped = new Set(
    [...allEdges]
      .filter((e) => e.w >= minEdgeWeight)
      .sort((x, y) => y.w - x.w || `${x.a}>${x.b}`.localeCompare(`${y.a}>${y.b}`))
      .slice(0, edgeLimit === Infinity ? undefined : edgeLimit),
  )
  const edges = allEdges.filter((e) => capped.has(e) || (hover !== null && (e.a === hover || e.b === hover)))
  const name = (id: string) => id.replace(/^m:/, "")
  const touching = (e: RingEdge) => hover !== null && (e.a === hover || e.b === hover)
  const edgeKey = (e: RingEdge) => `${e.a}>${e.b}`
  const he = hoverEdge ? edges.find((e) => edgeKey(e) === hoverEdge) : null
  const backCount = allEdges.filter((e) => e.back).length

  let status = `${order.length} modules depend on each other · showing ${capped.size} of ${allEdges.length} dependencies (heaviest) · ${backCount} are back-edges`
  if (he) {
    status = `${name(he.a)} → ${name(he.b)} · ${fmt(he.w)} imports${he.back ? " · back-edge" : ""}`
  } else if (hover) {
    const out = allEdges.filter((e) => e.a === hover)
    const inn = allEdges.filter((e) => e.b === hover)
    const backs = allEdges.filter((e) => touching(e) && e.back).length
    status = `${name(hover)} · imports from ${out.length} / imported by ${inn.length} cycle members · ${backs} back-edges`
  }

  return (
    <div className="flex h-full flex-col">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border px-3 py-2 text-xs text-muted-foreground">
        {cycles.length > 1 ? (
          <Segmented<number>
            label="Dependency cycle"
            value={cycle.index}
            onChange={(v) => {
              setChosen(v)
              setHover(null)
              setHoverEdge(null)
            }}
            options={cycles.map((c, i) => [c.index, `Cycle ${i + 1} · ${c.members.length}`] as const)}
          />
        ) : (
          <span className="font-medium text-foreground">Cycle · {cycle.members.length} modules</span>
        )}
        <span className="flex items-center gap-3">
          <span className="inline-flex items-center gap-1.5">
            <span className="h-0.5 w-4 rounded-full bg-rose-500" /> Back-edge
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-0.5 w-4 rounded-full bg-slate-400" /> Dependency
          </span>
          <span>Node size = LOC</span>
        </span>
      </div>
      <p className="truncate px-3 pt-2 text-xs text-foreground" aria-live="polite">
        {status}
      </p>
      <svg
        viewBox={`0 0 ${SIZE} ${SIZE}`}
        className="min-h-0 w-full flex-1"
        role="img"
        aria-label={`Dependency cycle of ${order.length} modules drawn as a ring`}
      >
        <defs>
          {(["muted", "back", "hot"] as const).map((k) => (
            <marker key={k} id={`ring-arrow-${k}`} viewBox="0 0 8 8" refX="7" refY="4" markerWidth="5" markerHeight="5" orient="auto-start-reverse">
              <path
                d="M0,0 L8,4 L0,8 z"
                className={k === "back" ? "fill-rose-500" : k === "hot" ? "fill-primary" : "fill-slate-400 dark:fill-slate-500"}
              />
            </marker>
          ))}
        </defs>
        <circle cx={CENTER} cy={CENTER} r={RADIUS} className="fill-none stroke-border" strokeDasharray="2 4" />
        {edges.map((e) => {
          const p = pos.get(e.a)!
          const q = pos.get(e.b)!
          // arc through the inside: control point pulled towards the centre
          const mx = (p.x + q.x) / 2
          const my = (p.y + q.y) / 2
          const cx = CENTER + (mx - CENTER) * 0.25
          const cy = CENTER + (my - CENTER) * 0.25
          const on = touching(e) || hoverEdge === edgeKey(e)
          const dim = (hover !== null || hoverEdge !== null) && !on
          const kind = e.back ? "back" : on ? "hot" : "muted"
          return (
            <path
              key={edgeKey(e)}
              d={`M${p.x},${p.y} Q${cx},${cy} ${q.x},${q.y}`}
              strokeWidth={0.75 + 3.5 * Math.sqrt(e.w / maxW)}
              markerEnd={`url(#ring-arrow-${kind})`}
              onMouseEnter={() => setHoverEdge(edgeKey(e))}
              onMouseLeave={() => setHoverEdge(null)}
              className={cn(
                "fill-none transition-opacity",
                e.back ? "stroke-rose-500/80" : on ? "stroke-primary/80" : "stroke-slate-400/45 dark:stroke-slate-500/45",
                dim && "opacity-10",
              )}
            />
          )
        })}
        {order.map((id) => {
          const p = pos.get(id)!
          const mod = modById.get(id)
          const r = 5 + 11 * Math.sqrt((mod?.loc ?? 0) / maxLoc)
          const lx = CENTER + (RADIUS + r + 8) * Math.cos(p.angle)
          const ly = CENTER + (RADIUS + r + 8) * Math.sin(p.angle)
          const right = Math.cos(p.angle) >= 0
          const dim = hover !== null && hover !== id && !edges.some((e) => touching(e) && (e.a === id || e.b === id))
          return (
            <g
              key={id}
              role="button"
              tabIndex={0}
              aria-label={`Open module ${name(id)}`}
              onMouseEnter={() => setHover(id)}
              onMouseLeave={() => setHover(null)}
              onFocus={() => setHover(id)}
              onBlur={() => setHover(null)}
              onClick={() => onSelectModule(name(id))}
              onKeyDown={(ev) => {
                if (ev.key === "Enter" || ev.key === " ") onSelectModule(name(id))
              }}
              className={cn("cursor-pointer outline-none transition-opacity", dim && "opacity-25")}
            >
              <title>{`${name(id)} · ${fmt(mod?.loc ?? 0)} LOC`}</title>
              <circle
                cx={p.x}
                cy={p.y}
                r={r}
                className={cn(
                  "stroke-card stroke-2",
                  hover === id ? "fill-primary" : "fill-primary/70 dark:fill-primary/80",
                )}
              />
              <text
                x={lx}
                y={ly}
                dominantBaseline="middle"
                textAnchor={Math.abs(Math.cos(p.angle)) < 0.2 ? "middle" : right ? "start" : "end"}
                className={cn("fill-foreground text-[12px]", hover === id && "font-semibold")}
              >
                {name(id)}
              </text>
            </g>
          )
        })}
      </svg>
    </div>
  )
}
