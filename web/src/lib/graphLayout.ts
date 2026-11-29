import ELK, { type ElkExtendedEdge, type ElkNode } from "elkjs/lib/elk.bundled.js"

export type Pt = { x: number; y: number }
export type LayoutDirection = "DOWN" | "RIGHT"

export interface RoutedEdgeGeometry {
  points: Pt[]
  labelPos?: Pt
}

export interface ElkLayoutInputNode {
  id: string
  width: number
  height: number
}

export interface ElkLayoutInputEdge {
  id: string
  source: string
  target: string
  label?: string
}

export interface ElkLayoutResult {
  positions: Record<string, Pt>
  edgeRoutes: Record<string, RoutedEdgeGeometry>
}

const elk = new ELK()

/** Remove consecutive near-duplicate points and collinear intermediate points. */
function simplifyPolyline(raw: Pt[]): Pt[] {
  const dedup: Pt[] = []
  for (const p of raw) {
    const prev = dedup[dedup.length - 1]
    if (!prev || Math.hypot(p.x - prev.x, p.y - prev.y) > 0.5) {
      dedup.push(p)
    }
  }
  if (dedup.length <= 2) return dedup
  const out: Pt[] = [dedup[0]]
  for (let i = 1; i < dedup.length - 1; i++) {
    const a = out[out.length - 1]
    const b = dedup[i]
    const c = dedup[i + 1]
    const cross = (b.x - a.x) * (c.y - b.y) - (b.y - a.y) * (c.x - b.x)
    if (Math.abs(cross) > 0.5) {
      out.push(b)
    }
  }
  out.push(dedup[dedup.length - 1])
  return out
}

/**
 * Convert an orthogonal/polyline point list into a smooth SVG path with rounded corners.
 * Optionally trims the final point back by `trimEnd` px so arrowheads sit crisply outside node borders.
 */
export function buildRoundedOrthogonalPath(rawPoints: Pt[], radius = 10, trimEnd = 2): string {
  const pts = simplifyPolyline(rawPoints)
  if (pts.length < 2) return ""

  const adjusted = pts.map((p) => ({ ...p }))
  if (trimEnd > 0) {
    const last = adjusted[adjusted.length - 1]
    const prev = adjusted[adjusted.length - 2]
    const dx = last.x - prev.x
    const dy = last.y - prev.y
    const len = Math.hypot(dx, dy)
    if (len > trimEnd + 2) {
      last.x -= (dx / len) * trimEnd
      last.y -= (dy / len) * trimEnd
    }
  }

  if (adjusted.length === 2) {
    return `M ${adjusted[0].x.toFixed(1)} ${adjusted[0].y.toFixed(1)} L ${adjusted[1].x.toFixed(1)} ${adjusted[1].y.toFixed(1)}`
  }

  let d = `M ${adjusted[0].x.toFixed(1)} ${adjusted[0].y.toFixed(1)}`
  for (let i = 1; i < adjusted.length - 1; i++) {
    const prev = adjusted[i - 1]
    const curr = adjusted[i]
    const next = adjusted[i + 1]
    const dx1 = curr.x - prev.x
    const dy1 = curr.y - prev.y
    const len1 = Math.hypot(dx1, dy1)
    const dx2 = next.x - curr.x
    const dy2 = next.y - curr.y
    const len2 = Math.hypot(dx2, dy2)
    if (len1 < 0.5 || len2 < 0.5) continue
    const r = Math.min(radius, len1 / 2, len2 / 2)
    const p1x = curr.x - (dx1 / len1) * r
    const p1y = curr.y - (dy1 / len1) * r
    const p2x = curr.x + (dx2 / len2) * r
    const p2y = curr.y + (dy2 / len2) * r
    d += ` L ${p1x.toFixed(1)} ${p1y.toFixed(1)} Q ${curr.x.toFixed(1)} ${curr.y.toFixed(1)} ${p2x.toFixed(1)} ${p2y.toFixed(1)}`
  }
  const end = adjusted[adjusted.length - 1]
  d += ` L ${end.x.toFixed(1)} ${end.y.toFixed(1)}`
  return d
}

/** Find a clean fallback label position on the longest segment of a polyline. */
export function polylineLabelPosition(rawPoints: Pt[]): Pt {
  const pts = simplifyPolyline(rawPoints)
  if (pts.length === 0) return { x: 0, y: 0 }
  if (pts.length === 1) return pts[0]
  let bestIdx = 0
  let bestLen = -1
  for (let i = 0; i < pts.length - 1; i++) {
    const len = Math.hypot(pts[i + 1].x - pts[i].x, pts[i + 1].y - pts[i].y)
    if (len > bestLen) {
      bestLen = len
      bestIdx = i
    }
  }
  return {
    x: (pts[bestIdx].x + pts[bestIdx + 1].x) / 2,
    y: (pts[bestIdx].y + pts[bestIdx + 1].y) / 2,
  }
}

/** Point where the ray from a rectangle's centre towards `to` leaves the rectangle (plus a small gap). */
function borderPoint(cx: number, cy: number, w: number, h: number, to: Pt, gap: number): Pt {
  const dx = to.x - cx
  const dy = to.y - cy
  if (dx === 0 && dy === 0) return { x: cx, y: cy }
  const t = Math.min((w / 2 + gap) / Math.abs(dx || 1e-9), (h / 2 + gap) / Math.abs(dy || 1e-9))
  return { x: cx + dx * t, y: cy + dy * t }
}

/**
 * Clean curved fallback path for hover-only edges that were not part of the base ELK layout.
 * Gently bows perpendicular to the direct line so parallel/mutual edges never overlap.
 */
export function buildCurvedFallbackEdge(
  s: { x: number; y: number; w: number; h: number },
  t: { x: number; y: number; w: number; h: number },
  curveOffset = 0,
): { path: string; labelX: number; labelY: number } {
  const sc = { x: s.x + s.w / 2, y: s.y + s.h / 2 }
  const tc = { x: t.x + t.w / 2, y: t.y + t.h / 2 }
  const dx = tc.x - sc.x
  const dy = tc.y - sc.y
  const len = Math.hypot(dx, dy) || 1
  const nx = -dy / len
  const ny = dx / len
  const bow = curveOffset !== 0 ? curveOffset : Math.min(48, Math.max(18, len * 0.1))
  const ctrl = {
    x: (sc.x + tc.x) / 2 + nx * bow,
    y: (sc.y + tc.y) / 2 + ny * bow,
  }
  const a = borderPoint(sc.x, sc.y, s.w, s.h, ctrl, 2)
  const b = borderPoint(tc.x, tc.y, t.w, t.h, ctrl, 4)
  return {
    path: `M ${a.x.toFixed(1)} ${a.y.toFixed(1)} Q ${ctrl.x.toFixed(1)} ${ctrl.y.toFixed(1)} ${b.x.toFixed(1)} ${b.y.toFixed(1)}`,
    labelX: (a.x + 2 * ctrl.x + b.x) / 4,
    labelY: (a.y + 2 * ctrl.y + b.y) / 4,
  }
}

/**
 * Compute a deterministic ELK layered layout with orthogonal edge routing,
 * port separation, and collision-free edge label placement.
 */
export async function layoutGraphWithElk({
  nodes,
  edges,
  direction = "DOWN",
  nodeSpacing = 52,
  layerSpacing = 84,
}: {
  nodes: ElkLayoutInputNode[]
  edges: ElkLayoutInputEdge[]
  direction?: LayoutDirection
  nodeSpacing?: number
  layerSpacing?: number
}): Promise<ElkLayoutResult> {
  if (nodes.length === 0) {
    return { positions: {}, edgeRoutes: {} }
  }

  const dense = edges.length > 45
  const edgeSpacing = dense ? 10 : 16
  const edgeNodeSpacing = dense ? 18 : 26

  const elkEdges: ElkExtendedEdge[] = edges.map((e) => ({
    id: e.id,
    sources: [e.source],
    targets: [e.target],
    ...(e.label
      ? {
          labels: [
            {
              text: e.label,
              width: Math.max(26, e.label.length * 7 + 12),
              height: 18,
            },
          ],
        }
      : {}),
  }))

  const graph: ElkNode = {
    id: "root",
    layoutOptions: {
      "elk.algorithm": "layered",
      "elk.direction": direction,
      "elk.edgeRouting": "ORTHOGONAL",
      "elk.spacing.nodeNode": String(nodeSpacing),
      "elk.spacing.edgeNode": String(edgeNodeSpacing),
      "elk.spacing.edgeEdge": String(edgeSpacing),
      "elk.spacing.portPort": "14",
      "elk.spacing.labelNode": "8",
      "elk.spacing.labelLabel": "6",
      "elk.layered.spacing.nodeNodeBetweenLayers": String(layerSpacing),
      "elk.layered.spacing.edgeNodeBetweenLayers": String(edgeNodeSpacing),
      "elk.layered.spacing.edgeEdgeBetweenLayers": String(edgeSpacing),
      "elk.layered.crossingMinimization.strategy": "LAYER_SWEEP",
      "elk.layered.nodePlacement.strategy": "BRANDES_KOEPF",
      "elk.layered.cycleBreaking.strategy": "GREEDY",
      "elk.layered.considerModelOrder.strategy": "NODES_AND_EDGES",
      "elk.layered.thoroughness": dense ? "5" : "10",
      "elk.edgeLabels.placement": "CENTER",
    },
    children: nodes.map((n) => ({
      id: n.id,
      width: n.width,
      height: n.height,
    })),
    edges: elkEdges,
  }

  const res = await elk.layout(graph)
  const positions: Record<string, Pt> = {}
  for (const child of res.children ?? []) {
    positions[child.id] = { x: child.x ?? 0, y: child.y ?? 0 }
  }

  const edgeRoutes: Record<string, RoutedEdgeGeometry> = {}
  for (const edge of res.edges ?? []) {
    const sec = edge.sections?.[0]
    if (!sec) continue
    const points: Pt[] = [sec.startPoint, ...(sec.bendPoints ?? []), sec.endPoint]
    const lbl = edge.labels?.[0]
    const labelPos =
      lbl && typeof lbl.x === "number" && typeof lbl.y === "number"
        ? { x: lbl.x + (lbl.width ?? 0) / 2, y: lbl.y + (lbl.height ?? 0) / 2 }
        : undefined
    edgeRoutes[edge.id] = { points, labelPos }
  }

  return { positions, edgeRoutes }
}
