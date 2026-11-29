import { createContext, memo, useContext, useEffect, useMemo, useState } from "react"
import ELK from "elkjs/lib/elk.bundled.js"
import {
  Background,
  BaseEdge,
  Controls,
  Handle,
  MarkerType,
  Position,
  ReactFlow,
  ReactFlowProvider,
  useInternalNode,
  useReactFlow,
  type Edge as FlowEdge,
  type EdgeProps,
  type Node as FlowNode,
  type NodeProps,
} from "@xyflow/react"
import "@xyflow/react/dist/style.css"
import {
  AlertTriangle,
  ArrowRight,
  BadgeCheck,
  CheckCircle2,
  ChevronRight,
  Info,
  Layers,
  RotateCcw,
  ShieldCheck,
  SlidersHorizontal,
  X,
} from "lucide-react"

import { DimensionSelect } from "@/components/DimensionSelect"
import { InfoTip } from "@/components/InfoTip"
import { SubHeading } from "@/components/layout"
import { Segmented } from "@/components/Segmented"
import { StatStrip, type Stat } from "@/components/StatStrip"
import { TimelineBar, type DiffMode } from "@/components/TimelineBar"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card } from "@/components/ui/card"
import { Checkbox } from "@/components/ui/checkbox"
import { Label } from "@/components/ui/label"
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover"
import { Slider } from "@/components/ui/slider"
import { DEFAULT_CONFIG, dimensionLabel, getFindingsForDimension, isGraphFiltered } from "@/lib/config"
import { fmt, instabilityLabel } from "@/lib/format"
import { cn } from "@/lib/utils"
import type { Artifact, Dimension, FixFirstItem, Report, UiConfig } from "@/types"

interface Props {
  report: Report
  config: UiConfig
  onConfigChange: (patch: Partial<UiConfig>) => void
  onSelectModule: (name: string) => void
  onOpenConfig: () => void
  onOpenFinding: (module: string, findingId: string) => void
  focusModule: string | null
  onClearFocus: () => void
  snapshotIndex: number
  onSnapshotChange: (index: number) => void
}

type RawEdge = { a: string; b: string; w: number; back: boolean; sdp: boolean }

interface CompNodeData extends Record<string, unknown> {
  label: string
  fanIn: number
  fanOut: number
  inCycle: boolean
  hasFixFirst: boolean
  dimFindingCount: number
  activeDimension: Dimension
}

interface ArtifactNodeData extends Record<string, unknown> {
  name: string
  runtime: string
  kind: string
  type: "executable" | "library"
  loc: number
  files: number
  componentCount: number
  cycleCount: number
  fixFirstCount: number
  drillable: boolean
}

const FocusContext = createContext<{ active: string | null; linked: Set<string> }>({
  active: null,
  linked: new Set(),
})

const COMP_W = 176
const COMP_H = 52
const ART_W = 300
const ART_H = 112
const LIMITS = [12, 30, Infinity] as const
const elk = new ELK()

const ComponentNode = memo(function ComponentNode({ id, data }: NodeProps<FlowNode<CompNodeData>>) {
  const { active, linked } = useContext(FocusContext)
  const isFocus = active === id
  const faded = active !== null && !isFocus && !linked.has(id)
  const isDimHot = data.dimFindingCount > 0
  const hasWarning =
    data.activeDimension === "coupling"
      ? data.hasFixFirst || data.inCycle
      : isDimHot

  return (
    <div
      className={cn(
        "relative flex h-[52px] w-[176px] cursor-pointer flex-col justify-center rounded-lg border bg-card px-3 py-1.5 shadow-xs transition-opacity duration-150",
        isFocus
          ? "border-primary bg-primary/8 ring-2 ring-primary/25"
          : hasWarning
            ? data.activeDimension === "change_risk"
              ? "border-sky-500/60 bg-sky-500/5 hover:border-sky-500"
              : data.activeDimension === "code_smells"
                ? "border-amber-500/65 bg-amber-500/5 hover:border-amber-500"
                : data.activeDimension === "hidden_coupling"
                  ? "border-violet-500/65 bg-violet-500/5 hover:border-violet-500"
                  : "border-amber-500/45 hover:border-amber-500"
            : "border-emerald-600/35 hover:border-emerald-600",
        faded && "opacity-15",
      )}
    >
      <Handle type="target" position={Position.Top} className="!pointer-events-none !size-1.5 !border-0 !bg-transparent" />
      <div className="flex items-center justify-between gap-1.5">
        <span className="truncate text-xs font-semibold text-foreground" title={data.label}>
          {data.label}
        </span>
        {hasWarning ? (
          <AlertTriangle
            className={cn(
              "size-3.5 shrink-0",
              data.activeDimension === "change_risk"
                ? "text-sky-500"
                : data.hasFixFirst
                  ? "text-rose-500"
                  : "text-amber-500",
            )}
            aria-label="Warning"
          />
        ) : (
          <CheckCircle2 className="size-3.5 shrink-0 text-emerald-600 dark:text-emerald-400" aria-label="All good" />
        )}
      </div>
      <div className="mt-0.5 flex items-center justify-between font-mono text-[10px] text-muted-foreground">
        <span>
          {data.fanIn} in · {data.fanOut} out
        </span>
        {data.activeDimension !== "coupling" && isDimHot ? (
          <span
            className={cn(
              data.activeDimension === "change_risk"
                ? "text-sky-600 dark:text-sky-400"
                : data.activeDimension === "hidden_coupling"
                  ? "text-violet-600 dark:text-violet-400"
                  : "text-amber-600 dark:text-amber-400",
            )}
          >
            {data.dimFindingCount}{" "}
            {data.activeDimension === "change_risk"
              ? "hot"
              : data.activeDimension === "hidden_coupling"
                ? "co-chg"
                : "smell"}
          </span>
        ) : !hasWarning ? (
          <span className="font-sans text-emerald-700 dark:text-emerald-400">Clean</span>
        ) : null}
      </div>
      <Handle type="source" position={Position.Bottom} className="!pointer-events-none !size-1.5 !border-0 !bg-transparent" />
    </div>
  )
})

const ArtifactNode = memo(function ArtifactNode({ id, data }: NodeProps<FlowNode<ArtifactNodeData>>) {
  const { active, linked } = useContext(FocusContext)
  const isFocus = active === id
  const faded = active !== null && !isFocus && !linked.has(id)

  return (
    <div
      className={cn(
        "relative flex h-[112px] w-[300px] flex-col justify-between rounded-xl border bg-card px-4 py-3 shadow-xs transition-all duration-150",
        data.drillable ? "cursor-pointer hover:border-primary hover:shadow-sm" : "cursor-default border-dashed",
        isFocus ? "border-primary ring-2 ring-primary/20" : "border-border",
        faded && "opacity-25",
      )}
    >
      <Handle type="target" position={Position.Left} className="!pointer-events-none !size-1.5 !border-0 !bg-transparent" />
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="flex items-center gap-1.5">
            <span className="truncate text-sm font-semibold text-heading">{data.name}</span>
            {data.fixFirstCount > 0 && (
              <span className="size-2 shrink-0 rounded-full bg-rose-500" title={`${data.fixFirstCount} Fix-First issues`} />
            )}
          </div>
          <p className="mt-0.5 whitespace-nowrap font-mono text-[11px] text-muted-foreground">
            {fmt(data.loc)} LOC · {fmt(data.files)} files
          </p>
        </div>
        <div className="flex shrink-0 items-center gap-1">
          <Badge variant="secondary" className="h-5 px-1.5 text-[10px] font-medium">
            {data.runtime}
          </Badge>
          <Badge variant="outline" className="h-5 px-1.5 text-[10px] font-normal text-muted-foreground">
            {data.kind}
          </Badge>
        </div>
      </div>

      <div className="flex items-center justify-between border-t border-border/70 pt-2 text-[11px]">
        {data.drillable ? (
          <>
            <span className="text-muted-foreground">
              <b className="font-mono text-foreground">{data.componentCount}</b> components
              {data.cycleCount > 0 ? ` · ${data.cycleCount} in cycle` : ""}
            </span>
            <span className="inline-flex items-center gap-0.5 font-medium text-link">
              Drill down <ChevronRight className="size-3" />
            </span>
          </>
        ) : (
          <span className="text-muted-foreground">In-repo library</span>
        )}
      </div>
      <Handle type="source" position={Position.Right} className="!pointer-events-none !size-1.5 !border-0 !bg-transparent" />
    </div>
  )
})

const nodeTypes = { component: ComponentNode, artifact: ArtifactNode }

type Pt = { x: number; y: number }
type FloatingEdgeData = { offset?: number } & Record<string, unknown>

/** Point where the ray from a rectangle's centre towards `to` leaves the rectangle (plus a small gap). */
function borderPoint(cx: number, cy: number, w: number, h: number, to: Pt, gap: number): Pt {
  const dx = to.x - cx
  const dy = to.y - cy
  if (dx === 0 && dy === 0) return { x: cx, y: cy }
  const t = Math.min((w / 2 + gap) / Math.abs(dx || 1e-9), (h / 2 + gap) / Math.abs(dy || 1e-9))
  return { x: cx + dx * t, y: cy + dy * t }
}

/** Straight edge from border to border between two nodes; a reverse pair is offset so both stay visible. */
const FloatingEdge = memo(function FloatingEdge(props: EdgeProps<FlowEdge<FloatingEdgeData>>) {
  const { source, target, data, markerEnd, style, label, labelStyle, labelBgStyle, labelBgPadding } = props
  const s = useInternalNode(source)
  const t = useInternalNode(target)
  if (!s || !t) return null
  const sw = s.measured.width ?? COMP_W
  const sh = s.measured.height ?? COMP_H
  const tw = t.measured.width ?? COMP_W
  const th = t.measured.height ?? COMP_H
  const sc = { x: s.internals.positionAbsolute.x + sw / 2, y: s.internals.positionAbsolute.y + sh / 2 }
  const tc = { x: t.internals.positionAbsolute.x + tw / 2, y: t.internals.positionAbsolute.y + th / 2 }
  const len = Math.hypot(tc.x - sc.x, tc.y - sc.y) || 1
  const off = data?.offset ?? 0
  const nx = (-(tc.y - sc.y) / len) * off
  const ny = ((tc.x - sc.x) / len) * off
  // Same-row edges that skip over other nodes bow upwards instead of running through them.
  const sameRow = Math.abs(tc.y - sc.y) < 8 && Math.abs(tc.x - sc.x) - (sw + tw) / 2 > COMP_W
  if (sameRow) {
    const lift = 34 + Math.abs(tc.x - sc.x) * 0.06 + Math.abs(off) * 2
    const dir = tc.x > sc.x ? 1 : -1
    const ctrl = { x: (sc.x + tc.x) / 2, y: Math.min(sc.y, tc.y) - lift * 2 * (dir > 0 ? 1 : 1.25) }
    const a = borderPoint(sc.x, sc.y, sw, sh, ctrl, 2)
    const b = borderPoint(tc.x, tc.y, tw, th, ctrl, 4)
    return (
      <BaseEdge
        path={`M ${a.x} ${a.y} Q ${ctrl.x} ${ctrl.y} ${b.x} ${b.y}`}
        markerEnd={markerEnd}
        style={style}
        label={label}
        labelX={(a.x + 2 * ctrl.x + b.x) / 4}
        labelY={(a.y + 2 * ctrl.y + b.y) / 4}
        labelStyle={labelStyle}
        labelBgStyle={labelBgStyle}
        labelBgPadding={labelBgPadding}
        interactionWidth={0}
      />
    )
  }
  const a = borderPoint(sc.x + nx, sc.y + ny, sw, sh, { x: tc.x + nx, y: tc.y + ny }, 2)
  const b = borderPoint(tc.x + nx, tc.y + ny, tw, th, { x: sc.x + nx, y: sc.y + ny }, 4)
  return (
    <BaseEdge
      path={`M ${a.x} ${a.y} L ${b.x} ${b.y}`}
      markerEnd={markerEnd}
      style={style}
      label={label}
      labelX={(a.x + b.x) / 2}
      labelY={(a.y + b.y) / 2}
      labelStyle={labelStyle}
      labelBgStyle={labelBgStyle}
      labelBgPadding={labelBgPadding}
      interactionWidth={0}
    />
  )
})

const edgeTypes = { floating: FloatingEdge }

export function GraphView(props: Props) {
  return (
    <ReactFlowProvider>
      <GraphViewInner {...props} />
    </ReactFlowProvider>
  )
}

function GraphViewInner({
  report,
  config,
  onConfigChange,
  onSelectModule,
  onOpenConfig,
  onOpenFinding,
  focusModule,
  onClearFocus,
  snapshotIndex,
  onSnapshotChange,
}: Props) {
  const artifacts: Artifact[] = report.units?.artifacts ?? []
  const hasArtifacts = artifacts.length > 0 && report.modules.some((m) => !!m.deployable_unit)

  // null = top-level Artifacts view; string = drilled into that artifact ID; "__all__" = all components flat
  const [selectedArtifactId, setSelectedArtifactId] = useState<string | null>(() => (hasArtifacts ? null : "__all__"))
  const [diffMode, setDiffMode] = useState<DiffMode>("B")
  const [hover, setHover] = useState<string | null>(null)
  const [railHover, setRailHover] = useState<string | null>(null)
  const [positions, setPositions] = useState<Record<string, { x: number; y: number }>>({})
  const [isDark, setIsDark] = useState(() =>
    typeof document !== "undefined" && document.documentElement.classList.contains("dark"),
  )
  const { fitView } = useReactFlow()

  useEffect(() => {
    const el = document.documentElement
    const obs = new MutationObserver(() => setIsDark(el.classList.contains("dark")))
    obs.observe(el, { attributes: true, attributeFilter: ["class"] })
    return () => obs.disconnect()
  }, [])

  const hasMultiSnapshots = (report.snapshots?.length ?? 0) >= 2
  const snapA = hasMultiSnapshots ? report.snapshots![0] : undefined
  const snapB = hasMultiSnapshots ? report.snapshots![report.snapshots!.length - 1] : undefined
  const activeSnap =
    hasMultiSnapshots && diffMode === "A"
      ? snapA
      : hasMultiSnapshots && (diffMode === "B" || diffMode === "diff")
        ? snapB
        : report.snapshots?.[snapshotIndex]
  const rawModules = activeSnap?.modules ?? report.modules
  const rawEdges = activeSnap?.module_edges ?? report.module_edges

  const snapAEdgeKeys = useMemo(() => {
    const s = new Set<string>()
    for (const [a, b, , x] of snapA?.module_edges ?? []) {
      if ((x.kind ?? "imports") !== "imports") continue
      s.add(`${a.replace(/^m:/, "")}>${b.replace(/^m:/, "")}`)
    }
    return s
  }, [snapA])

  // If "Show in graph" pins a specific module, auto-drill into its owning artifact
  useEffect(() => {
    if (!focusModule) return
    const mod = rawModules.find((m) => m.name === focusModule)
    if (mod?.deployable_unit) {
      setSelectedArtifactId(mod.deployable_unit)
    } else {
      setSelectedArtifactId("__all__")
    }
    document.getElementById("module-graph")?.scrollIntoView({ block: "start" })
  }, [focusModule, rawModules])

  // Clear hover when switching drill-down level
  useEffect(() => {
    setHover(null)
  }, [selectedArtifactId])

  const allEdges = useMemo<RawEdge[]>(
    () =>
      // import edges only: REST edges (call counts, kind "rest") are shown on the Components page (ADR 0018)
      rawEdges
        .filter(([, , , x]) => (x.kind ?? "imports") === "imports")
        .map(([a, b, w, x]) => ({
          a: a.replace(/^m:/, ""),
          b: b.replace(/^m:/, ""),
          w,
          back: x.back_edge,
          sdp: !!x.sdp_violation,
        })),
    [rawEdges],
  )

  const fixFirstModules = useMemo(() => {
    const s = new Set<string>()
    for (const item of report.fix_first ?? []) {
      if (!item.justified_hub && item.severity !== "LOW") s.add(item.module)
    }
    return s
  }, [report.fix_first])

  const dimFindings = useMemo(
    () => getFindingsForDimension(report, config.activeDimension),
    [report, config.activeDimension],
  )

  const dimFindingCounts = useMemo(() => {
    const counts = new Map<string, number>()
    for (const f of dimFindings) {
      for (const m of f.modules) counts.set(m, (counts.get(m) ?? 0) + 1)
    }
    return counts
  }, [dimFindings])

  const isArtifactLevel = hasArtifacts && selectedArtifactId === null

  // ---- Level 1: Artifact graph data ----
  const { artifactNodes, artifactEdges } = useMemo(() => {
    if (!isArtifactLevel) return { artifactNodes: [] as FlowNode<ArtifactNodeData>[], artifactEdges: [] as FlowEdge[] }

    const modsByArt = new Map<string, typeof rawModules>()
    for (const m of rawModules) {
      if (!m.deployable_unit) continue
      const list = modsByArt.get(m.deployable_unit) ?? []
      list.push(m)
      modsByArt.set(m.deployable_unit, list)
    }

    // Hide empty 0-component library noise when at least one artifact has components
    const hasAnyComponents = artifacts.some((a) => (modsByArt.get(a.id)?.length ?? 0) > 0)
    const visibleArtifacts = hasAnyComponents
      ? artifacts.filter((a) => a.type === "executable" || (modsByArt.get(a.id)?.length ?? 0) > 0)
      : artifacts

    // Order left-to-right: browser/client -> server -> libraries (or clean ELK layout)
    const rankOf = (a: Artifact) => (a.runtime === "browser" ? 0 : a.type === "executable" ? 1 : 2)
    const ordered = [...visibleArtifacts].sort((a, b) => rankOf(a) - rankOf(b) || b.loc - a.loc)

    // Simple deterministic spacious horizontal/staggered layout for 2-6 artifacts
    const nodes: FlowNode<ArtifactNodeData>[] = ordered.map((a, idx) => {
      const mods = modsByArt.get(a.id) ?? []
      const fixCount = mods.filter((m) => fixFirstModules.has(m.name)).length
      const col = idx % 3
      const row = Math.floor(idx / 3)
      // Put browser on left, server on right, library bottom-left for crisp readability
      const x = a.type === "library" && ordered.length === 3 ? 0 : col * (ART_W + 110)
      const y = a.type === "library" && ordered.length === 3 ? ART_H + 84 : row * (ART_H + 84)
      return {
        id: a.id,
        type: "artifact",
        position: { x, y },
        data: {
          name: a.name,
          runtime: a.runtime,
          kind: a.kind,
          type: a.type,
          loc: a.loc,
          files: a.files,
          componentCount: mods.length,
          cycleCount: mods.filter((m) => m.in_largest_scc).length,
          fixFirstCount: fixCount,
          drillable: mods.length > 0,
        },
      }
    })

    const edges: FlowEdge[] = []
    const artIds = new Set(ordered.map((a) => a.id))
    const seenPairs = new Set<string>()

    // In-repo `uses` edges (e.g. artemis -> tum-aet-ui)
    for (const a of ordered) {
      for (const tgt of a.uses_in_repo ?? []) {
        if (artIds.has(tgt) && tgt !== a.id) {
          seenPairs.add(`${a.id}>${tgt}`)
          edges.push({
            id: `uses:${a.id}>${tgt}`,
            type: "floating",
            source: a.id,
            target: tgt,
            selectable: false,
            focusable: false,
            interactionWidth: 0,
            label: "uses",
            labelStyle: { fontSize: 11, fontFamily: "monospace", fill: "#64748b", fontWeight: 500 },
            labelBgStyle: { fill: "var(--card)", fillOpacity: 0.95 },
            labelBgPadding: [4, 2],
            style: { stroke: "#94a3b8", strokeWidth: 1.75 },
            markerEnd: { type: MarkerType.ArrowClosed, color: "#94a3b8", width: 15, height: 15 },
          })
        }
      }
    }

    // Aggregated cross-artifact code import edges from report.module_edges
    const artOfMod = new Map<string, string>()
    for (const m of rawModules) {
      if (m.deployable_unit && artIds.has(m.deployable_unit)) artOfMod.set(m.name, m.deployable_unit)
    }
    const crossArt = new Map<string, number>()
    for (const e of allEdges) {
      const sa = artOfMod.get(e.a)
      const ta = artOfMod.get(e.b)
      if (!sa || !ta || sa === ta) continue
      const key = `${sa}>${ta}`
      if (seenPairs.has(key)) continue
      crossArt.set(key, (crossArt.get(key) ?? 0) + e.w)
    }
    for (const [key, w] of crossArt.entries()) {
      const [sa, ta] = key.split(">")
      edges.push({
        id: `imports:${key}`,
        type: "floating",
        source: sa,
        target: ta,
        selectable: false,
        focusable: false,
        interactionWidth: 0,
        label: `${fmt(w)} imports`,
        labelStyle: { fontSize: 11, fontFamily: "monospace", fill: "#64748b", fontWeight: 500 },
        labelBgStyle: { fill: "var(--card)", fillOpacity: 0.95 },
        labelBgPadding: [4, 2],
        style: { stroke: "#94a3b8", strokeWidth: 1.75 },
        markerEnd: { type: MarkerType.ArrowClosed, color: "#94a3b8", width: 15, height: 15 },
      })
    }

    // Aggregated REST edges between browser & server artifacts
    const restPairs = report.components?.client_server_pairs ?? []
    const totalRest = restPairs.reduce((s, [, , n]) => s + n, 0)
    const browserArt = artifacts.find((a) => a.runtime === "browser")
    const serverArt = artifacts.find((a) => a.runtime === "server")
    if (browserArt && serverArt && totalRest > 0) {
      edges.push({
        id: `rest:${browserArt.id}>${serverArt.id}`,
        type: "floating",
        source: browserArt.id,
        target: serverArt.id,
        selectable: false,
        focusable: false,
        interactionWidth: 0,
        label: `${fmt(totalRest)} REST calls`,
        labelStyle: { fontSize: 11, fontFamily: "monospace", fill: "#022d94", fontWeight: 600 },
        labelBgStyle: { fill: "var(--card)", fillOpacity: 0.95 },
        labelBgPadding: [5, 2],
        style: { stroke: "#3b82f6", strokeWidth: 2.25 },
        markerEnd: { type: MarkerType.ArrowClosed, color: "#3b82f6", width: 16, height: 16 },
      })
    }

    return { artifactNodes: nodes, artifactEdges: edges }
  }, [isArtifactLevel, artifacts, rawModules, fixFirstModules, report.components?.client_server_pairs])

  // Fit view smoothly when switching to Artifact level
  useEffect(() => {
    if (isArtifactLevel) {
      requestAnimationFrame(() => fitView({ padding: 0.28, maxZoom: 1.1, duration: 220 }))
    }
  }, [isArtifactLevel, fitView])

  // ---- Level 2: Component graph data (drilled into an artifact or __all__) ----
  const { filteredModules, pool, hiddenHealthyCount } = useMemo(() => {
    if (isArtifactLevel) {
      return { filteredModules: [] as typeof rawModules, pool: [] as RawEdge[], hiddenHealthyCount: 0 }
    }
    let baseMods =
      selectedArtifactId && selectedArtifactId !== "__all__"
        ? rawModules.filter((m) => m.deployable_unit === selectedArtifactId)
        : rawModules
    if (config.cycleOnly) baseMods = baseMods.filter((m) => m.in_largest_scc)
    const baseModSet = new Set(baseMods.map((m) => m.name))

    const baseEdgePool = allEdges
      .filter((e) => baseModSet.has(e.a) && baseModSet.has(e.b) && e.w >= config.minEdgeWeight)
      .sort((x, y) => y.w - x.w || x.a.localeCompare(y.a))

    // Hide all clean/healthy nodes by default; toggleable to show the full graph including clean nodes.
    let focusedMods = baseMods
    let hiddenCount = 0
    const problemSet = new Set<string>()
    for (const m of baseMods) {
      const hasWarning =
        config.activeDimension === "coupling"
          ? fixFirstModules.has(m.name) || m.in_largest_scc
          : (dimFindingCounts.get(m.name) ?? 0) > 0
      if (hasWarning) problemSet.add(m.name)
    }
    if (focusModule && baseModSet.has(focusModule)) problemSet.add(focusModule)

    const cleanCount = baseMods.length - problemSet.size
    if (!config.showHealthyNodes && problemSet.size > 0) {
      focusedMods = baseMods.filter((m) => problemSet.has(m.name))
      hiddenCount = cleanCount
    } else {
      hiddenCount = cleanCount
    }

    const modSet = new Set(focusedMods.map((m) => m.name))
    const edgePool = baseEdgePool.filter((e) => modSet.has(e.a) && modSet.has(e.b))
    const connected = new Set(edgePool.flatMap((e) => [e.a, e.b]))
    const finalMods = config.hideIsolated ? focusedMods.filter((m) => connected.has(m.name)) : focusedMods

    return { filteredModules: finalMods, pool: edgePool, hiddenHealthyCount: hiddenCount }
  }, [
    isArtifactLevel,
    selectedArtifactId,
    rawModules,
    allEdges,
    config.cycleOnly,
    config.hideIsolated,
    config.minEdgeWeight,
    config.showHealthyNodes,
    config.activeDimension,
    fixFirstModules,
    dimFindingCounts,
    focusModule,
  ])

  // Run ELKjs layered layout whenever drilled-down component topology changes
  useEffect(() => {
    let cancelled = false
    if (isArtifactLevel || filteredModules.length === 0) {
      setPositions({})
      return
    }
    // Dense cycles make a layered layout of every edge very tall, so lay out the strongest
    // edges only (each component's heaviest in- and out-edge plus the overall top ones).
    const nonSelf = pool.filter((e) => e.a !== e.b)
    const keep = new Set(nonSelf.slice(0, 30))
    const seenOut = new Set<string>()
    const seenIn = new Set<string>()
    for (const e of nonSelf) {
      if (!seenOut.has(e.a)) {
        seenOut.add(e.a)
        keep.add(e)
      }
      if (!seenIn.has(e.b)) {
        seenIn.add(e.b)
        keep.add(e)
      }
    }
    const graph = {
      id: "root",
      layoutOptions: {
        "elk.algorithm": "layered",
        "elk.direction": "DOWN",
        "elk.spacing.nodeNode": "56",
        "elk.layered.spacing.nodeNodeBetweenLayers": "96",
        "elk.layered.crossingMinimization.strategy": "LAYER_SWEEP",
        "elk.layered.nodePlacement.strategy": "BRANDES_KOEPF",
        "elk.layered.cycleBreaking.strategy": "GREEDY",
      },
      children: filteredModules.map((m) => ({ id: m.name, width: COMP_W, height: COMP_H })),
      edges: [...keep].map((e) => ({ id: `${e.a}>${e.b}`, sources: [e.a], targets: [e.b] })),
    }
    elk.layout(graph).then((res) => {
      if (cancelled) return
      const next: Record<string, { x: number; y: number }> = {}
      for (const child of res.children ?? []) {
        next[child.id] = { x: child.x ?? 0, y: child.y ?? 0 }
      }
      setPositions(next)
      requestAnimationFrame(() => fitView({ padding: 0.08, maxZoom: 1.2, duration: 220 }))
    })
    return () => {
      cancelled = true
    }
  }, [isArtifactLevel, filteredModules, pool, fitView])

  useEffect(() => {
    if (!isArtifactLevel && focusModule && positions[focusModule]) {
      requestAnimationFrame(() => fitView({ nodes: [{ id: focusModule }], padding: 1.4, duration: 280 }))
    }
  }, [isArtifactLevel, focusModule, positions, fitView])

  // Map rail hover (a module name) to either its artifact ID (at Level 1) or the module itself (at Level 2)
  const railTargetId = useMemo(() => {
    if (!railHover) return null
    if (isArtifactLevel) {
      return rawModules.find((m) => m.name === railHover)?.deployable_unit ?? null
    }
    return filteredModules.some((m) => m.name === railHover) ? railHover : null
  }, [railHover, isArtifactLevel, rawModules, filteredModules])

  const active =
    hover ??
    railTargetId ??
    (!isArtifactLevel && focusModule && filteredModules.some((m) => m.name === focusModule) ? focusModule : null)

  const visibleCompEdges = useMemo(
    () => (active ? pool.filter((e) => e.a !== e.b && (e.a === active || e.b === active)) : pool.filter((e) => e.a !== e.b).slice(0, config.edgeLimit)),
    [active, pool, config.edgeLimit],
  )

  const linked = useMemo(() => {
    if (isArtifactLevel) {
      return new Set(artifactEdges.filter((e) => e.source === active || e.target === active).flatMap((e) => [e.source, e.target]))
    }
    return new Set(visibleCompEdges.flatMap((e) => [e.a, e.b]))
  }, [isArtifactLevel, artifactEdges, visibleCompEdges, active])

  const maxW = useMemo(() => Math.max(1, ...pool.map((e) => e.w)), [pool])

  const compNodes = useMemo<FlowNode<CompNodeData>[]>(
    () =>
      filteredModules.map((mod) => ({
        id: mod.name,
        type: "component",
        position: positions[mod.name] ?? { x: 0, y: 0 },
        data: {
          label: mod.name,
          fanIn: mod.fan_in_modules,
          fanOut: mod.fan_out_modules,
          inCycle: mod.in_largest_scc,
          hasFixFirst: fixFirstModules.has(mod.name),
          dimFindingCount: dimFindingCounts.get(mod.name) ?? 0,
          activeDimension: config.activeDimension,
        },
      })),
    [filteredModules, positions, fixFirstModules, dimFindingCounts, config.activeDimension],
  )

  const compEdges = useMemo<FlowEdge[]>(() => {
    const visibleKeys = new Set(visibleCompEdges.map((e) => `${e.a}>${e.b}`))
    return visibleCompEdges.map((e) => {
        const id = `${e.a}>${e.b}`
        const isDiffNew = diffMode === "diff" && hasMultiSnapshots && !snapAEdgeKeys.has(id)
        const stroke = isDiffNew ? "#f43f5e" : "#94a3b8"
        return {
          id,
          type: "floating",
          data: { offset: visibleKeys.has(`${e.b}>${e.a}`) ? 5 : 0 },
          source: e.a,
          target: e.b,
          selectable: false,
          focusable: false,
          interactionWidth: 0,
          label: isDiffNew ? `+${e.w}` : visibleCompEdges.length <= 24 ? String(e.w) : undefined,
          labelStyle: { fontSize: 10, fontFamily: "monospace", fill: isDiffNew ? "#e11d48" : "#64748b", fontWeight: 600 },
          labelBgStyle: { fill: "var(--card)", fillOpacity: 0.9 },
          labelBgPadding: [3, 2],
          style: {
            stroke,
            strokeWidth: (isDiffNew ? 2.0 : 1.25) + 2.25 * Math.sqrt(e.w / maxW),
            opacity: active ? 0.9 : isDiffNew ? 0.9 : 0.65,
          },
          markerEnd: { type: MarkerType.ArrowClosed, color: stroke, width: 14, height: 14 },
        }
      })
  }, [visibleCompEdges, maxW, active, diffMode, hasMultiSnapshots, snapAEdgeKeys])

  const focusCtx = useMemo(() => ({ active, linked }), [active, linked])
  const selectedArtifact = artifacts.find((a) => a.id === selectedArtifactId) ?? null
  const hoveredMod = !isArtifactLevel && active ? filteredModules.find((m) => m.name === active) : null
  const hoveredArt = isArtifactLevel && active ? artifacts.find((a) => a.id === active) : null
  const filtered = isGraphFiltered(config)

  const resetGraphFilters = () =>
    onConfigChange({
      edgeMode: DEFAULT_CONFIG.edgeMode,
      edgeLimit: DEFAULT_CONFIG.edgeLimit,
      minEdgeWeight: DEFAULT_CONFIG.minEdgeWeight,
      cycleOnly: DEFAULT_CONFIG.cycleOnly,
      hideIsolated: DEFAULT_CONFIG.hideIsolated,
      showHealthyNodes: DEFAULT_CONFIG.showHealthyNodes,
    })

  return (
    <div className="flex flex-col gap-5">
      <GraphHeadline report={report} />

      {report.repo_summary && (report.repo_summary.headline || report.repo_summary.bullets.length > 0) && (
        <section
          aria-label="Executive summary"
          className="rounded-lg border border-border bg-card px-4 py-3.5"
        >
          <div className="mb-1.5 flex flex-wrap items-center justify-between gap-2 text-xs">
            <span className="font-semibold uppercase tracking-wide text-heading">At a glance</span>
            {report.repo_summary.verified && (
              <span className="inline-flex items-center gap-1 text-emerald-700 dark:text-emerald-400">
                <BadgeCheck className="size-3.5" />
                Grounded in repo facts
              </span>
            )}
          </div>
          {report.repo_summary.headline && (
            <p className="text-sm font-medium leading-relaxed text-foreground">{report.repo_summary.headline}</p>
          )}
          {report.repo_summary.bullets.length > 0 && (
            <ul className="mt-2 list-disc space-y-1 pl-4 text-xs leading-relaxed text-muted-foreground">
              {report.repo_summary.bullets.map((b, i) => (
                <li key={i}>{b}</li>
              ))}
            </ul>
          )}
        </section>
      )}

      <div className="grid gap-x-8 gap-y-8 xl:grid-cols-[minmax(0,1fr)_22rem]">
        <div className="flex min-w-0 flex-col gap-3">
          {/* Breadcrumb + Toolbar */}
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              {hasArtifacts && (
                <nav aria-label="Graph drill-down" className="flex items-center gap-1 text-xs">
                  <button
                    type="button"
                    onClick={() => {
                      setSelectedArtifactId(null)
                      onClearFocus()
                    }}
                    className={cn(
                      "inline-flex items-center gap-1 rounded px-2 py-1 transition-colors",
                      isArtifactLevel
                        ? "bg-muted font-semibold text-heading"
                        : "text-muted-foreground hover:bg-muted/60 hover:text-foreground",
                    )}
                  >
                    <Layers className="size-3.5" />
                    Artifacts
                  </button>
                  {!isArtifactLevel && (
                    <>
                      <ChevronRight className="size-3.5 text-muted-foreground" />
                      <span className="rounded bg-muted px-2 py-1 font-semibold text-heading">
                        {selectedArtifact ? `${selectedArtifact.name} (${selectedArtifact.runtime})` : "All components"}
                      </span>
                    </>
                  )}
                </nav>
              )}

              {isArtifactLevel ? (
                <Button
                  variant="ghost"
                  size="xs"
                  onClick={() => setSelectedArtifactId("__all__")}
                  className="text-xs text-muted-foreground"
                >
                  View all {rawModules.length} components
                </Button>
              ) : (
                <Popover>
                  <PopoverTrigger asChild>
                    <Button variant="outline" size="sm" className="h-7 gap-1.5 px-2.5 text-xs">
                      <SlidersHorizontal className="size-3" />
                      Filters
                      {(config.minEdgeWeight > 1 || config.cycleOnly || config.hideIsolated || config.edgeLimit !== 12) && (
                        <span className="size-1.5 rounded-full bg-primary" />
                      )}
                    </Button>
                  </PopoverTrigger>
                  <PopoverContent align="start" className="flex w-72 flex-col gap-4">
                    <div className="flex items-center justify-between">
                      <p className="text-xs font-semibold text-heading">Graph filters</p>
                      {filtered && (
                        <Button variant="ghost" size="xs" onClick={resetGraphFilters} className="h-6 px-1.5 text-xs">
                          <RotateCcw className="size-3" /> Reset
                        </Button>
                      )}
                    </div>

                    <div className="flex flex-col gap-1.5">
                      <span className="text-xs text-muted-foreground">Visible edge cap</span>
                      <Segmented
                        label="Edge cap"
                        value={config.edgeLimit}
                        onChange={(edgeLimit) => onConfigChange({ edgeLimit })}
                        options={LIMITS.map((l) => [l, l === Infinity ? "All" : `Top ${l}`] as const)}
                      />
                    </div>

                    <div className="flex flex-col gap-1.5">
                      <div className="flex items-center justify-between text-xs">
                        <span className="inline-flex items-center gap-1 text-muted-foreground">
                          Min edge weight
                          <InfoTip title="Min edge weight">
                            Hides dependency arrows with fewer than this many individual file/class imports.
                          </InfoTip>
                        </span>
                        <span className="font-mono text-foreground">{config.minEdgeWeight}</span>
                      </div>
                      <Slider
                        aria-label="Min edge weight"
                        min={1}
                        max={100}
                        value={[config.minEdgeWeight]}
                        onValueChange={([minEdgeWeight]) => onConfigChange({ minEdgeWeight })}
                      />
                    </div>

                    <div className="flex flex-col gap-2.5 text-xs">
                      <div className="flex items-center justify-between gap-2">
                        <Label className="font-normal">
                          <Checkbox
                            checked={config.cycleOnly}
                            onCheckedChange={(v) => onConfigChange({ cycleOnly: v === true })}
                          />
                          Cycle members only
                        </Label>
                        <InfoTip title="Cycle members only">
                          Shows only components in the largest Strongly Connected Component.
                        </InfoTip>
                      </div>
                      <div className="flex items-center justify-between gap-2">
                        <Label className="font-normal">
                          <Checkbox
                            checked={config.hideIsolated}
                            onCheckedChange={(v) => onConfigChange({ hideIsolated: v === true })}
                          />
                          Hide isolated modules
                        </Label>
                        <InfoTip title="Hide isolated modules">
                          Hides components with no visible edges under the active filter.
                        </InfoTip>
                      </div>
                    </div>
                  </PopoverContent>
                </Popover>
              )}

              {!isArtifactLevel && (
                <Segmented
                  label="Node visibility"
                  value={config.showHealthyNodes ? "all" : "problems"}
                  onChange={(v) => onConfigChange({ showHealthyNodes: v === "all" })}
                  options={[
                    ["problems", "Problems only"],
                    ["all", hiddenHealthyCount > 0 ? `All (+${hiddenHealthyCount} clean)` : "All nodes"],
                  ]}
                />
              )}
            </div>

            <div className="flex shrink-0 items-center gap-2">
              {!isArtifactLevel && (
                <span className="font-mono text-xs text-muted-foreground">
                  {visibleCompEdges.length} of {pool.length} edges
                </span>
              )}
              <Popover>
                <PopoverTrigger asChild>
                  <Button variant="ghost" size="icon-sm" aria-label="Show legend" className="text-muted-foreground">
                    <Info />
                  </Button>
                </PopoverTrigger>
                <PopoverContent align="end" className="w-72">
                  <p className="mb-2.5 text-sm font-semibold text-heading">Reading the graph</p>
                  <ul className="flex flex-col gap-2 text-xs text-muted-foreground">
                    <li>
                      {isArtifactLevel
                        ? "Top-level deployable artifacts. Click an executable artifact to drill down into its internal components."
                        : "Components laid out top-down (ELK layered). Hover for Focus+Context, click a card to inspect findings."}
                    </li>
                    <li className="inline-flex items-center gap-1.5">
                      <span className="h-0.5 w-4 rounded-full bg-rose-500" /> Upward cycle back-edge
                    </li>
                    <li className="inline-flex items-center gap-1.5">
                      <span className="h-0.5 w-4 rounded-full bg-amber-500" /> SDP violation
                    </li>
                    <li className="inline-flex items-center gap-1.5">
                      <span className="size-2 rounded-full bg-rose-500" /> Verified Fix-First issue
                    </li>
                  </ul>
                </PopoverContent>
              </Popover>
            </div>
          </div>

          {/* Fixed-height status strip */}
          <div className="flex h-6 items-center justify-between gap-3 text-xs text-muted-foreground">
            {hoveredArt ? (
              <span className="truncate text-foreground">
                <b>{hoveredArt.name}</b> ({hoveredArt.runtime} · {hoveredArt.kind}) · {fmt(hoveredArt.loc)} LOC ·{" "}
                {fmt(hoveredArt.files)} files
              </span>
            ) : hoveredMod ? (
              <div className="flex min-w-0 items-center gap-2 text-foreground">
                <span className="truncate">
                  <b>{hoveredMod.name}</b> · I={instabilityLabel(hoveredMod.instability).short} (
                  {instabilityLabel(hoveredMod.instability).label}) · {hoveredMod.fan_in_modules} in /{" "}
                  {hoveredMod.fan_out_modules} out
                </span>
                {!hover && !railHover && focusModule && (
                  <Button variant="outline" size="xs" onClick={onClearFocus} className="h-5 shrink-0 px-1.5 text-[11px]">
                    <X className="size-3" /> Clear
                  </Button>
                )}
              </div>
            ) : (
              <span className="truncate">
                {isArtifactLevel
                  ? "Click an executable artifact (e.g. Artemis server or artemis web) to drill down into its components."
                  : "Hover a component for Focus+Context, or click to inspect findings & verified code."}
              </span>
            )}
          </div>

          {/* React Flow Canvas (Level 1: Artifacts -> Level 2: Components) */}
          <div id="module-graph" className="h-[540px] w-full overflow-hidden rounded-xl border border-border bg-card">
            {!isArtifactLevel && filteredModules.length === 0 ? (
              <div className="flex h-full flex-col items-center justify-center gap-2 text-sm text-muted-foreground">
                No components match the active filters.
                <Button variant="outline" size="sm" onClick={resetGraphFilters}>
                  Reset filters
                </Button>
              </div>
            ) : (
              <FocusContext.Provider value={focusCtx}>
                <ReactFlow
                  key={selectedArtifactId ?? "artifacts"}
                  nodes={(isArtifactLevel ? artifactNodes : compNodes) as FlowNode[]}
                  edges={isArtifactLevel ? artifactEdges : compEdges}
                  nodeTypes={nodeTypes}
                  edgeTypes={edgeTypes}
                  className={isDark ? "dark" : "light"}
                  style={{ colorScheme: isDark ? "dark" : "light", backgroundColor: "var(--card)" }}
                  fitView
                  fitViewOptions={{ padding: 0.2, maxZoom: 1.1 }}
                  minZoom={0.25}
                  maxZoom={1.75}
                  nodesDraggable={false}
                  nodesConnectable={false}
                  elementsSelectable={false}
                  proOptions={{ hideAttribution: true }}
                  onNodeMouseEnter={(_, node) => setHover(node.id)}
                  onNodeMouseLeave={() => setHover(null)}
                  onNodeClick={(_, node) => {
                    if (isArtifactLevel) {
                      const d = node.data as ArtifactNodeData
                      if (d.drillable) setSelectedArtifactId(node.id)
                    } else {
                      onSelectModule(node.id)
                    }
                  }}
                >
                  <Background gap={20} size={1} bgColor="var(--card)" color={isDark ? "#334155" : "#cbd5e1"} />
                  <Controls showInteractive={false} />
                </ReactFlow>
              </FocusContext.Provider>
            )}
          </div>

          <TimelineBar
            report={report}
            config={config}
            snapshotIndex={snapshotIndex}
            onSnapshotChange={onSnapshotChange}
            diffMode={diffMode}
            onDiffModeChange={setDiffMode}
            onOpenConfig={onOpenConfig}
          />

          {diffMode === "diff" && report.drift_diff && <DriftPanel report={report} />}
        </div>

        <FixFirstRail
          report={report}
          config={config}
          onConfigChange={onConfigChange}
          onOpenFinding={onOpenFinding}
          onHoverModule={setRailHover}
        />
      </div>
    </div>
  )
}

function GraphHeadline({ report }: { report: Report }) {
  const c = report.counts
  return (
    <section>
      <h1 className="text-3xl font-semibold tracking-tight text-balance text-heading sm:text-4xl">
        {c.largest_scc} of {c.modules} components sit in one dependency cycle.
      </h1>
    </section>
  )
}

function DriftPanel({ report }: { report: Report }) {
  const diff = report.drift_diff
  if (!diff) return null

  const fmtDelta = (v: number, pct = false) => {
    const sign = v > 0 ? "+" : v < 0 ? "−" : ""
    const abs = Math.abs(v)
    if (pct) return `${sign}${(abs * 100).toFixed(1)}%`
    return Number.isInteger(v) ? `${sign}${fmt(abs)}` : `${sign}${abs.toFixed(2)}`
  }

  const specs: { key: string; label: string; hint: string; pct?: boolean; higherIsBetter?: boolean }[] = [
    {
      key: "propagation_cost",
      label: "Propagation cost",
      hint: "Share of modules reachable transitively from a change (lower is better).",
      pct: true,
    },
    {
      key: "modularity_q",
      label: "Modularity Q",
      hint: "Newman modularity comparing declared boundaries against actual dependency density (higher is better).",
      higherIsBetter: true,
    },
    {
      key: "largest_scc",
      label: "Largest cycle",
      hint: "Components in the largest Strongly Connected Component.",
    },
    {
      key: "back_edges",
      label: "Back-edges",
      hint: "Upward module dependencies creating cycles.",
    },
    {
      key: "sdp_violations",
      label: "SDP violations",
      hint: "Edges where a stable module depends on a more volatile one.",
    },
  ]

  const stats: Stat[] = specs.flatMap((s): Stat[] => {
    const d = diff.kpis[s.key]
    if (!d) return []
    const bad = s.higherIsBetter ? d.delta < 0 : d.delta > 0
    const good = s.higherIsBetter ? d.delta > 0 : d.delta < 0
    const fmtVal = (v: number) => (s.pct ? `${(v * 100).toFixed(1)}%` : Number.isInteger(v) ? fmt(v) : v.toFixed(2))
    return [
      {
        label: s.label,
        value: fmtDelta(d.delta, s.pct),
        sub: `${fmtVal(d.s0)} → ${fmtVal(d.s1)}`,
        tone: bad ? "danger" : good ? "good" : undefined,
        hint: s.hint,
      },
    ]
  })

  return (
    <Card className="flex flex-col gap-4 p-5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <SubHeading>Architectural drift</SubHeading>
        <span className="font-mono text-xs text-muted-foreground">
          {diff.s0.committed_at.slice(0, 10)} → {diff.s1.committed_at.slice(0, 10)}
        </span>
      </div>
      <StatStrip stats={stats} size="md" />
      {report.drift_report?.summary && (
        <p className="border-t border-border pt-3 text-sm leading-relaxed text-muted-foreground">
          {report.drift_report.summary}
        </p>
      )}
    </Card>
  )
}

function FixFirstRail({
  report,
  config,
  onConfigChange,
  onOpenFinding,
  onHoverModule,
}: {
  report: Report
  config: UiConfig
  onConfigChange: (patch: Partial<UiConfig>) => void
  onOpenFinding: (module: string, findingId: string) => void
  onHoverModule: (module: string | null) => void
}) {
  const fixFirst = report.fix_first
  const useRubric = config.activeDimension === "coupling" && Array.isArray(fixFirst) && fixFirst.length > 0

  if (!useRubric) {
    const dimList = getFindingsForDimension(report, config.activeDimension)
    const top = dimList.slice(0, 8)
    const heading = dimensionLabel(config.activeDimension)
    return (
      <aside className="flex min-w-0 flex-col gap-3 xl:sticky xl:top-20 xl:self-start" aria-labelledby="top-findings-heading">
        <div className="flex min-h-7 items-center justify-between gap-2">
          <div className="flex min-w-0 items-center gap-1.5">
            <h2 id="top-findings-heading" className="truncate text-sm font-semibold text-heading">
              {heading}
            </h2>
            <span className="font-mono text-xs text-muted-foreground">{dimList.length}</span>
          </div>
          <DimensionSelect
            size="sm"
            value={config.activeDimension}
            onChange={(activeDimension) => onConfigChange({ activeDimension })}
            className="shrink-0"
          />
        </div>
        {top.length === 0 ? (
          <p className="rounded-lg border border-dashed border-border p-4 text-xs text-muted-foreground">
            No ranked findings for this dimension.
          </p>
        ) : (
          <ol className="flex flex-col divide-y divide-border border-y border-border">
            {top.map((f, i) => (
              <li key={f.id}>
                <button
                  type="button"
                  onClick={() => onOpenFinding(f.entity.module, f.id)}
                  onMouseEnter={() => onHoverModule(f.entity.module)}
                  onMouseLeave={() => onHoverModule(null)}
                  className="group grid w-full grid-cols-[1.75rem_minmax(0,1fr)] gap-x-2 py-3 text-left transition-colors hover:bg-muted/50"
                >
                  <span className="pt-0.5 font-mono text-xs font-semibold text-heading tabular-nums">#{f.rank ?? i + 1}</span>
                  <span className="flex min-w-0 flex-col gap-0.5">
                    <span className="flex items-baseline justify-between gap-2">
                      <span className="truncate font-semibold text-foreground group-hover:text-link">{f.entity.name}</span>
                      <ArrowRight className="size-3.5 shrink-0 self-center text-muted-foreground transition-transform group-hover:translate-x-0.5 group-hover:text-link" />
                    </span>
                    <span className="flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
                      <span>in {f.entity.module}</span>
                      {f.score !== undefined && <span className="font-mono text-[11px]">{f.score.toFixed(2)}</span>}
                      {f.rubric && (
                        <Badge
                          variant="outline"
                          className={cn(
                            "h-4 px-1.5 font-mono text-[10px]",
                            f.rubric.justified_hub
                              ? "border-emerald-600/30 text-emerald-700 dark:text-emerald-300"
                              : f.rubric.severity === "HIGH"
                                ? "border-rose-500/30 bg-rose-500/10 text-rose-700 dark:text-rose-300"
                                : "border-amber-500/30 bg-amber-500/10 text-amber-700 dark:text-amber-300",
                          )}
                        >
                          {f.rubric.justified_hub ? "HUB" : f.rubric.severity}
                        </Badge>
                      )}
                    </span>
                    {f.facts[0] && (
                      <span className="line-clamp-1 text-[11px] text-muted-foreground">{f.facts[0].label}</span>
                    )}
                  </span>
                </button>
              </li>
            ))}
          </ol>
        )}
      </aside>
    )
  }

  const dismissedCount = fixFirst.filter((item) => item.justified_hub).length
  const shown: FixFirstItem[] = config.showDismissedHubs ? fixFirst : fixFirst.filter((item) => !item.justified_hub)

  return (
    <aside className="flex min-w-0 flex-col gap-3 xl:sticky xl:top-20 xl:self-start" aria-labelledby="fix-first-heading">
      <div className="flex min-h-7 items-center justify-between gap-2">
        <div className="flex items-center gap-1.5">
          <h2 id="fix-first-heading" className="text-sm font-semibold text-heading">
            {dimensionLabel(config.activeDimension)}
          </h2>
          <InfoTip title="Fix First (ADR 0017)">
            Top deterministic Stage 5 candidates evaluated against the 6-check atomic rubric. Justified hubs (H3) with 0
            structural failures are hidden by default.
          </InfoTip>
        </div>
        <DimensionSelect
          size="sm"
          value={config.activeDimension}
          onChange={(activeDimension) => onConfigChange({ activeDimension })}
          className="shrink-0"
        />
      </div>

      <ol className="flex flex-col divide-y divide-border border-y border-border">
        {shown.map((item) => {
          const cites = item.failed_checks.reduce((s, c) => s + c.citations.length, 0)
          return (
            <li key={item.finding_id}>
              <button
                type="button"
                onClick={() => {
                  onConfigChange({ activeDimension: item.dimension })
                  onOpenFinding(item.module, item.finding_id)
                }}
                onMouseEnter={() => onHoverModule(item.module)}
                onMouseLeave={() => onHoverModule(null)}
                onFocus={() => onHoverModule(item.module)}
                onBlur={() => onHoverModule(null)}
                className={cn(
                  "group grid w-full grid-cols-[1.75rem_minmax(0,1fr)] gap-x-2 py-3 text-left transition-colors hover:bg-muted/50",
                  item.justified_hub && "opacity-70",
                )}
              >
                <span className="pt-0.5 font-mono text-xs font-semibold text-muted-foreground tabular-nums">
                  #{item.stage5_rank}
                </span>
                <span className="flex min-w-0 flex-col gap-1">
                  <span className="flex items-center justify-between gap-2">
                    <span className="truncate font-semibold text-foreground group-hover:text-link">{item.name}</span>
                    <ArrowRight className="size-3.5 shrink-0 text-muted-foreground transition-transform group-hover:translate-x-0.5 group-hover:text-link" />
                  </span>
                  <span className="flex flex-wrap items-center gap-1.5 text-[11px]">
                    {item.justified_hub ? (
                      <Badge variant="outline" className="h-4 border-emerald-600/30 px-1.5 font-mono text-[10px] text-emerald-700 dark:text-emerald-300">
                        <ShieldCheck className="mr-0.5 size-2.5" /> HUB
                      </Badge>
                    ) : (
                      <Badge
                        variant="outline"
                        className={cn(
                          "h-4 px-1.5 font-mono text-[10px]",
                          item.severity === "HIGH"
                            ? "border-rose-500/30 bg-rose-500/10 text-rose-700 dark:text-rose-300"
                            : item.severity === "MEDIUM"
                              ? "border-amber-500/30 bg-amber-500/10 text-amber-700 dark:text-amber-300"
                              : "border-border text-muted-foreground",
                        )}
                      >
                        {item.severity} · {item.failed_check_count}/5
                      </Badge>
                    )}
                    <span className="text-muted-foreground">in {item.module}</span>
                    {cites > 0 && (
                      <span className="inline-flex items-center gap-0.5 text-emerald-700 dark:text-emerald-400">
                        <BadgeCheck className="size-3" />
                        {cites}
                      </span>
                    )}
                  </span>
                  {item.recommended_action && (
                    <span className="line-clamp-2 text-xs leading-snug text-muted-foreground">
                      {item.recommended_action}
                    </span>
                  )}
                </span>
              </button>
            </li>
          )
        })}
      </ol>

      {dismissedCount > 0 && (
        <Button
          variant="ghost"
          size="xs"
          onClick={() => onConfigChange({ showDismissedHubs: !config.showDismissedHubs })}
          className="w-fit text-xs text-muted-foreground"
        >
          <ShieldCheck className="size-3.5 text-emerald-600 dark:text-emerald-400" />
          {config.showDismissedHubs
            ? `Hide ${dismissedCount} dismissed hub${dismissedCount === 1 ? "" : "s"}`
            : `Show ${dismissedCount} dismissed hub${dismissedCount === 1 ? "" : "s"}`}
        </Button>
      )}
    </aside>
  )
}
