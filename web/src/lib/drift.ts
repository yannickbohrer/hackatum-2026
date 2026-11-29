import type { Timeline, TimelinePoint } from "@/types"

/** The bonus question: better or worse since AI coding took off? */
export const AI_CUTOFF = "2025-03-01"

export type Direction = "better" | "worse" | "same"

export interface MetricDrift {
  key: string
  label: string
  before: number
  after: number
  /** what is compared: shares, so that a growing codebase alone does not count as worse */
  unit: "share" | "count" | "q"
  dir: Direction
  note: string
}

export interface Hotspot {
  module: string
  before: number
  after: number
}

export interface DriftSummary {
  before: TimelinePoint
  after: TimelinePoint
  metrics: MetricDrift[]
  verdict: "better" | "worse" | "mixed" | "same"
  growth: { modules: [number, number]; loc: [number, number] }
  cyclesAdded: string[][]
  cyclesRemoved: string[][]
  modulesAdded: string[]
  modulesRemoved: string[]
  hotspots: Hotspot[]
  commitRate: { before: number; after: number } | null
}

const num = (p: TimelinePoint, k: string) => Number(p.metrics[k] ?? 0)
const ratio = (a: number, b: number) => (b > 0 ? a / b : 0)
/** relative change below this is noise, not drift */
const SAME = 0.05

function direction(before: number, after: number, lowerIsBetter: boolean): Direction {
  const base = Math.max(Math.abs(before), 1e-9)
  const rel = (after - before) / base
  if (Math.abs(rel) < SAME) return "same"
  return (after < before) === lowerIsBetter ? "better" : "worse"
}

/** Compare the last timeline point before March 2025 with the newest point. Null when the timeline has no point
 *  on one side of the cut-off. Deterministic and computed from timeline.json facts only. */
export function driftSince(tl: Timeline, cutoff = AI_CUTOFF): DriftSummary | null {
  const pts = [...tl.points].sort((a, b) => a.committed_at.localeCompare(b.committed_at))
  const bi = pts.map((p) => p.committed_at < cutoff).lastIndexOf(true)
  const after = pts[pts.length - 1]
  if (bi < 0 || !after || after.committed_at < cutoff) return null
  const before = pts[bi]

  const pct = (x: number) => `${(x * 100).toFixed(1)}%`
  const shares: [string, string, number, number][] = [
    [
      "largest_scc",
      "Modules in the largest cycle",
      ratio(num(before, "largest_scc"), num(before, "modules")),
      ratio(num(after, "largest_scc"), num(after, "modules")),
    ],
    [
      "back_edges",
      "Module edges that point upward (back-edges)",
      ratio(num(before, "back_edges"), num(before, "module_edges")),
      ratio(num(after, "back_edges"), num(after, "module_edges")),
    ],
    [
      "sdp_violations",
      "Module edges from stable to volatile (SDP violations)",
      ratio(num(before, "sdp_violations"), num(before, "module_edges")),
      ratio(num(after, "sdp_violations"), num(after, "module_edges")),
    ],
    ["propagation_cost", "Share of the system a change reaches (propagation cost)", num(before, "propagation_cost"), num(after, "propagation_cost")],
  ]
  const metrics: MetricDrift[] = shares.map(([key, label, b, a]) => ({
    key,
    label,
    before: b,
    after: a,
    unit: "share",
    dir: direction(b, a, true),
    note: `${pct(b)} → ${pct(a)}`,
  }))
  const qb = num(before, "modularity_q")
  const qa = num(after, "modularity_q")
  metrics.push({
    key: "modularity_q",
    label: "How cleanly modules separate the code (modularity Q)",
    before: qb,
    after: qa,
    unit: "q",
    dir: direction(qb, qa, false),
    note: `${qb.toFixed(2)} → ${qa.toFixed(2)}`,
  })

  const better = metrics.filter((m) => m.dir === "better").length
  const worse = metrics.filter((m) => m.dir === "worse").length
  const verdict = worse === 0 && better === 0 ? "same" : worse === 0 ? "better" : better === 0 ? "worse" : "mixed"

  // structural changes between the two points (union over the consecutive steps in between)
  const shaIdx = new Map(pts.map((p, i) => [p.sha, i]))
  const steps = tl.changes.filter((c) => {
    const i = shaIdx.get(c.from) ?? -1
    return i >= bi && i < pts.length - 1
  })
  const uniq = (xs: string[]) => [...new Set(xs.map((x) => x.replace(/^m:/, "")))].sort()
  const added = new Set(steps.flatMap((c) => c.modules_added).map((x) => x.replace(/^m:/, "")))
  const removed = new Set(steps.flatMap((c) => c.modules_removed).map((x) => x.replace(/^m:/, "")))

  // emerging hotspots: modules that existed before the cut-off and whose churn grew most since
  // (a module that did not exist yet is new, not an emerging hotspot)
  const ai = tl.points.indexOf(after)
  const bIdx = tl.points.indexOf(before)
  const hotspots: Hotspot[] = Object.values(tl.modules ?? {})
    .filter((m) => m.churn?.[bIdx] != null && m.churn?.[ai] != null)
    .map((m) => ({ module: m.name, before: Number(m.churn![bIdx]), after: Number(m.churn![ai]) }))
    .filter((h) => h.after > h.before)
    .sort((x, y) => y.after - y.before - (x.after - x.before) || x.module.localeCompare(y.module))
    .slice(0, 5)

  const rate = (p: TimelinePoint) => (p.window?.days ? num(p, "churn_commits") / p.window.days : null)
  const rb = rate(before)
  const ra = rate(after)

  return {
    before,
    after,
    metrics,
    verdict,
    growth: { modules: [num(before, "modules"), num(after, "modules")], loc: [num(before, "loc"), num(after, "loc")] },
    cyclesAdded: steps.flatMap((c) => c.cycles_added).slice(0, 5),
    cyclesRemoved: steps.flatMap((c) => c.cycles_removed).slice(0, 5),
    modulesAdded: uniq([...added].filter((m) => !removed.has(m))),
    modulesRemoved: uniq([...removed].filter((m) => !added.has(m))),
    hotspots,
    commitRate: rb != null && ra != null ? { before: rb * 30, after: ra * 30 } : null,
  }
}
