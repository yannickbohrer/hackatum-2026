import { useMemo, useState } from "react"

import { Card, CardContent } from "@/components/ui/card"
import { fmt } from "@/lib/format"
import { cn } from "@/lib/utils"

export interface EgoConn {
  other: string
  weight: number
  back: boolean
  breaks: number
}

interface Props {
  moduleName: string
  incoming: EgoConn[]
  outgoing: EgoConn[]
  onSelectModule: (name: string) => void
}

const MAX_PER_SIDE = 12
const W = 920
const NODE_W = 150
const NODE_H = 28
const GAP_Y = 10
const LEFT_X = 24
const CENTER_X = (W - NODE_W) / 2
const RIGHT_X = W - NODE_W - 24

export function ModuleEgoGraph({ moduleName, incoming, outgoing, onSelectModule }: Props) {
  const [hover, setHover] = useState<string | null>(null)

  const { left, right, mutual, maxW, height } = useMemo(() => {
    const incSet = new Set(incoming.map((c) => c.other))
    const outSet = new Set(outgoing.map((c) => c.other))
    const mut = new Set([...incSet].filter((x) => outSet.has(x)))
    const l = incoming.slice(0, MAX_PER_SIDE)
    const r = outgoing.slice(0, MAX_PER_SIDE)
    const mw = Math.max(1, ...l.map((c) => c.weight), ...r.map((c) => c.weight))
    const rows = Math.max(1, l.length, r.length)
    const h = Math.max(220, rows * (NODE_H + GAP_Y) + 44)
    return { left: l, right: r, mutual: mut, maxW: mw, height: h }
  }, [incoming, outgoing])

  const centerY = height / 2
  const yOf = (i: number, total: number) => {
    const span = total * NODE_H + Math.max(0, total - 1) * GAP_Y
    const start = (height - span) / 2
    return start + i * (NODE_H + GAP_Y) + NODE_H / 2
  }

  const hoveredIn = hover ? incoming.find((c) => c.other === hover) : null
  const hoveredOut = hover ? outgoing.find((c) => c.other === hover) : null

  return (
    <Card className="min-w-0">
      <CardContent className="flex flex-col gap-3 overflow-x-auto">
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
          <div className="flex flex-wrap items-center gap-3">
            <span className="inline-flex items-center gap-1.5">
              <span className="size-2 rounded-full bg-rose-500 dark:bg-rose-400" />
              Mutual cycle ({mutual.size})
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="size-2 rounded-full bg-amber-500 dark:bg-amber-400" />
              Boundary breaks
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="size-2 rounded-full bg-zinc-400 dark:bg-zinc-500" />
              Clean dependency
            </span>
          </div>

          <span className="font-mono">
            {hover ? (
              <span className="text-foreground">
                {hover}
                {hoveredIn ? ` · in ${fmt(hoveredIn.weight)}${hoveredIn.breaks ? ` (${hoveredIn.breaks} breaks)` : ""}` : ""}
                {hoveredOut ? ` · out ${fmt(hoveredOut.weight)}${hoveredOut.breaks ? ` (${hoveredOut.breaks} breaks)` : ""}` : ""}
              </span>
            ) : (
              <>
                Showing top {left.length}/{incoming.length} in · {right.length}/{outgoing.length} out
              </>
            )}
          </span>
        </div>

        <svg viewBox={`0 0 ${W} ${height}`} className="h-auto w-full min-w-[720px]" role="img" aria-label={`Dependency flow for ${moduleName}`}>
          <text x={LEFT_X} y={16} className="fill-muted-foreground font-mono text-[10px] uppercase">
            Incoming ({incoming.length})
          </text>
          <text x={RIGHT_X + NODE_W} y={16} textAnchor="end" className="fill-muted-foreground font-mono text-[10px] uppercase">
            Outgoing ({outgoing.length})
          </text>

          {/* Left -> Center edges */}
          {left.map((c, i) => {
            const y = yOf(i, left.length)
            const x1 = LEFT_X + NODE_W
            const x2 = CENTER_X
            const mx = (x1 + x2) / 2
            const isMut = mutual.has(c.other)
            const dimmed = hover !== null && hover !== c.other
            return (
              <path
                key={`in-${c.other}`}
                d={`M${x1},${y} C${mx},${y} ${mx},${centerY} ${x2},${centerY}`}
                fill="none"
                strokeWidth={1 + 4.5 * Math.sqrt(c.weight / maxW)}
                className={cn(
                  "transition-opacity",
                  isMut
                    ? "stroke-rose-500/80 dark:stroke-rose-400/75"
                    : c.breaks > 0
                      ? "stroke-amber-500/75 dark:stroke-amber-400/60"
                      : "stroke-zinc-400/60 dark:stroke-zinc-500/45",
                  dimmed && "opacity-15",
                )}
              >
                <title>{`${c.other} → ${moduleName}: ${c.weight} imports${c.breaks ? `, ${c.breaks} breaks` : ""}`}</title>
              </path>
            )
          })}

          {/* Center -> Right edges */}
          {right.map((c, i) => {
            const y = yOf(i, right.length)
            const x1 = CENTER_X + NODE_W
            const x2 = RIGHT_X
            const mx = (x1 + x2) / 2
            const isMut = mutual.has(c.other)
            const dimmed = hover !== null && hover !== c.other
            return (
              <path
                key={`out-${c.other}`}
                d={`M${x1},${centerY} C${mx},${centerY} ${mx},${y} ${x2},${y}`}
                fill="none"
                strokeWidth={1 + 4.5 * Math.sqrt(c.weight / maxW)}
                className={cn(
                  "transition-opacity",
                  isMut
                    ? "stroke-rose-500/80 dark:stroke-rose-400/75"
                    : c.breaks > 0
                      ? "stroke-amber-500/75 dark:stroke-amber-400/60"
                      : "stroke-zinc-400/60 dark:stroke-zinc-500/45",
                  dimmed && "opacity-15",
                )}
              >
                <title>{`${moduleName} → ${c.other}: ${c.weight} imports${c.breaks ? `, ${c.breaks} breaks` : ""}`}</title>
              </path>
            )
          })}

          {/* Left nodes */}
          {left.map((c, i) => {
            const y = yOf(i, left.length) - NODE_H / 2
            const isMut = mutual.has(c.other)
            const isHover = hover === c.other
            const dimmed = hover !== null && !isHover
            return (
              <g
                key={`ln-${c.other}`}
                transform={`translate(${LEFT_X},${y})`}
                className={cn("cursor-pointer outline-none transition-opacity [&:focus-visible>rect]:stroke-ring [&:focus-visible>rect]:stroke-[3]", dimmed && "opacity-45")}
                role="button"
                tabIndex={0}
                aria-label={`${c.other}: ${c.weight} imports${c.breaks ? `, ${c.breaks} breaks` : ""}. Open module.`}
                onMouseEnter={() => setHover(c.other)}
                onMouseLeave={() => setHover(null)}
                onFocus={() => setHover(c.other)}
                onBlur={() => setHover(null)}
                onClick={() => onSelectModule(c.other)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault()
                    onSelectModule(c.other)
                  }
                }}
              >
                <rect
                  width={NODE_W}
                  height={NODE_H}
                  rx={6}
                  className={cn(
                    isHover
                      ? "fill-primary/15 stroke-primary"
                      : "fill-node stroke-node-stroke",
                    isMut && !isHover && "stroke-rose-500/60 dark:stroke-rose-400/50",
                  )}
                  strokeWidth={isHover ? 1.75 : 1}
                />
                <text x={8} y={18} className="pointer-events-none fill-foreground text-[11px] font-medium">
                  {c.other.length > 15 ? `${c.other.slice(0, 14)}…` : c.other}
                </text>
                <text x={NODE_W - 8} y={18} textAnchor="end" className="pointer-events-none fill-muted-foreground font-mono text-[10px]">
                  {fmt(c.weight)}
                </text>
              </g>
            )
          })}

          {/* Center node */}
          <g transform={`translate(${CENTER_X},${centerY - 18})`}>
            <rect
              width={NODE_W}
              height={36}
              rx={8}
              className="fill-primary stroke-primary"
              strokeWidth={1.5}
            />
            <text x={NODE_W / 2} y={22} textAnchor="middle" className="pointer-events-none fill-primary-foreground text-[12px] font-semibold">
              {moduleName}
            </text>
          </g>

          {/* Right nodes */}
          {right.map((c, i) => {
            const y = yOf(i, right.length) - NODE_H / 2
            const isMut = mutual.has(c.other)
            const isHover = hover === c.other
            const dimmed = hover !== null && !isHover
            return (
              <g
                key={`rn-${c.other}`}
                transform={`translate(${RIGHT_X},${y})`}
                className={cn("cursor-pointer outline-none transition-opacity [&:focus-visible>rect]:stroke-ring [&:focus-visible>rect]:stroke-[3]", dimmed && "opacity-45")}
                role="button"
                tabIndex={0}
                aria-label={`${c.other}: ${c.weight} imports${c.breaks ? `, ${c.breaks} breaks` : ""}. Open module.`}
                onMouseEnter={() => setHover(c.other)}
                onMouseLeave={() => setHover(null)}
                onFocus={() => setHover(c.other)}
                onBlur={() => setHover(null)}
                onClick={() => onSelectModule(c.other)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault()
                    onSelectModule(c.other)
                  }
                }}
              >
                <rect
                  width={NODE_W}
                  height={NODE_H}
                  rx={6}
                  className={cn(
                    isHover
                      ? "fill-primary/15 stroke-primary"
                      : "fill-node stroke-node-stroke",
                    isMut && !isHover && "stroke-rose-500/60 dark:stroke-rose-400/50",
                  )}
                  strokeWidth={isHover ? 1.75 : 1}
                />
                <text x={8} y={18} className="pointer-events-none fill-foreground text-[11px] font-medium">
                  {c.other.length > 15 ? `${c.other.slice(0, 14)}…` : c.other}
                </text>
                <text x={NODE_W - 8} y={18} textAnchor="end" className="pointer-events-none fill-muted-foreground font-mono text-[10px]">
                  {fmt(c.weight)}
                </text>
              </g>
            )
          })}
        </svg>
      </CardContent>
    </Card>
  )
}
