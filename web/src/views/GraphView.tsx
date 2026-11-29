import { createContext, memo, useContext, useEffect, useMemo, useState } from "react"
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
  ArrowDown,
  ArrowRight,
  BadgeCheck,
  CheckCircle2,
  ChevronRight,
  CircleDot,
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
import { CycleRing } from "@/components/CycleRing"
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
import {
  buildCurvedFallbackEdge,
  buildRoundedOrthogonalPath,
  layoutGraphWithElk,
  polylineLabelPosition,
  type LayoutDirection,
  type Pt,
  type RoutedEdgeGeometry,
} from "@/lib/graphLayout"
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
const MAX_ELK_ROUTED_EDGES = 150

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

type RoutedEdgeData = {
  route?: RoutedEdgeGeometry
  curveOffset?: number
  dimmed?: boolean
  highlighted?: boolean
} & Record<string, unknown>

/**
 * Routed edge that follows ELK's orthogonal bend points (with rounded corners and a subtle
 * crossing halo so overlapping segments stay traceable), falling back to a curved Bezier
 * path for hover-only edges outside the base ELK layout.
 */
const RoutedEdge = memo(function RoutedEdge(props: EdgeProps<FlowEdge<RoutedEdgeData>>) {
  const {
    id,
    source,
    target,
    data,
    markerEnd,
    style,
    label,
    labelStyle,
    labelBgStyle,
    labelBgPadding,
    labelBgBorderRadius,
    interactionWidth,
  } = props
  const s = useInternalNode(source)
  const t = useInternalNode(target)

  const route = data?.route
  let path = ""
  let labelX = 0
  let labelY = 0

  if (route && route.points.length >= 2) {
    path = buildRoundedOrthogonalPath(route.points, 10, 2)
    const lp = route.labelPos ?? polylineLabelPosition(route.points)
    labelX = lp.x
    labelY = lp.y
  } else {
    if (!s || !t) return null
    const sw = s.measured.width ?? COMP_W
    const sh = s.measured.height ?? COMP_H
    const tw = t.measured.width ?? COMP_W
    const th = t.measured.height ?? COMP_H
    const fallback = buildCurvedFallbackEdge(
      { x: s.internals.positionAbsolute.x, y: s.internals.positionAbsolute.y, w: sw, h: sh },
      { x: t.internals.positionAbsolute.x, y: t.internals.positionAbsolute.y, w: tw, h: th },
      data?.curveOffset ?? 0,
    )
    path = fallback.path
    labelX = fallback.labelX
    labelY = fallback.labelY
  }

  if (!path) return null

  const baseWidth = typeof style?.strokeWidth === "number" ? style.strokeWidth : 1.75
  const showHalo = !data?.dimmed

  return (
    <g>
      {showHalo && (
        <path
          d={path}
          fill="none"
          stroke="var(--card)"
          strokeWidth={baseWidth + 3.5}
          strokeOpacity={data?.highlighted ? 0.95 : 0.8}
          strokeLinecap="round"
          strokeLinejoin="round"
          className="pointer-events-none"
        />
      )}
      <BaseEdge
        id={id}
        path={path}
        markerEnd={markerEnd}
        style={style}
        label={label}
        labelX={labelX}
        labelY={labelY}
        labelStyle={labelStyle}
        labelBgStyle={labelBgStyle}
        labelBgPadding={labelBgPadding}
        labelBgBorderRadius={labelBgBorderRadius ?? 4}
        interactionWidth={interactionWidth ?? 14}
      />
    </g>
  )
})

const edgeTypes = { routed: RoutedEdge }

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
  const [layoutDirection, setLayoutDirection] = useState<LayoutDirection>("DOWN")
  const [ringView, setRingView] = useState(false)
  const [diffMode, setDiffMode] = useState<DiffMode>("B")
  const [hover, setHover] = useState<string | null>(null)
  const [hoverEdgeId, setHoverEdgeId] = useState<string | null>(null)
  const [railHover, setRailHover] = useState<string | null>(null)
  const [positions, setPositions] = useState<Record<string, Pt>>({})
  const [edgeRoutes, setEdgeRoutes] = useState<Record<string, RoutedEdgeGeometry>>({})
  const [artPositions, setArtPositions] = useState<Record<string, Pt>>({})
  const [artEdgeRoutes, setArtEdgeRoutes] = useState<Record<string, RoutedEdgeGeometry>>({})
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

  // Clear hover when switching drill-down level or layout direction
  useEffect(() => {
    setHover(null)
    setHoverEdgeId(null)
  }, [selectedArtifactId, layoutDirection])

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

  // ---- Level 1: Artifact graph topology ----
  const artifactTopology = useMemo(() => {
    if (!isArtifactLevel) {
      return {
        ordered: [] as Artifact[],
        modsByArt: new Map<string, typeof rawModules>(),
        rawArtEdges: [] as { id: string; source: string; target: string; label: string; kind: "uses" | "imports" | "rest" }[],
      }
    }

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

    // Order left-to-right: browser/client -> server -> libraries
    const rankOf = (a: Artifact) => (a.runtime === "browser" ? 0 : a.type === "executable" ? 1 : 2)
    const ordered = [...visibleArtifacts].sort((a, b) => rankOf(a) - rankOf(b) || b.loc - a.loc)

    const rawArtEdges: { id: string; source: string; target: string; label: string; kind: "uses" | "imports" | "rest" }[] = []
    const artIds = new Set(ordered.map((a) => a.id))
    const seenPairs = new Set<string>()

    // In-repo `uses` edges (e.g. artemis -> tum-aet-ui)
    for (const a of ordered) {
      for (const tgt of a.uses_in_repo ?? []) {
        if (artIds.has(tgt) && tgt !== a.id) {
          seenPairs.add(`${a.id}>${tgt}`)
          rawArtEdges.push({ id: `uses:${a.id}>${tgt}`, source: a.id, target: tgt, label: "uses", kind: "uses" })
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
      rawArtEdges.push({ id: `imports:${key}`, source: sa, target: ta, label: `${fmt(w)} imports`, kind: "imports" })
    }

    // Aggregated REST edges between browser & server artifacts
    const restPairs = report.components?.client_server_pairs ?? []
    const totalRest = restPairs.reduce((s, [, , n]) => s + n, 0)
    const browserArt = artifacts.find((a) => a.runtime === "browser")
    const serverArt = artifacts.find((a) => a.runtime === "server")
    if (browserArt && serverArt && totalRest > 0) {
      rawArtEdges.push({
        id: `rest:${browserArt.id}>${serverArt.id}`,
        source: browserArt.id,
        target: serverArt.id,
        label: `${fmt(totalRest)} REST calls`,
        kind: "rest",
      })
    }

    return { ordered, modsByArt, rawArtEdges }
  }, [isArtifactLevel, artifacts, rawModules, allEdges, report.components?.client_server_pairs])

  // Run ELK orthogonal layout for Level 1 artifacts
  useEffect(() => {
    let cancelled = false
    if (!isArtifactLevel || artifactTopology.ordered.length === 0) {
      setArtPositions({})
      setArtEdgeRoutes({})
      return
    }
    layoutGraphWithElk({
      nodes: artifactTopology.ordered.map((a) => ({ id: a.id, width: ART_W, height: ART_H })),
      edges: artifactTopology.rawArtEdges.map((e) => ({
        id: e.id,
        source: e.source,
        target: e.target,
        label: e.label,
      })),
      direction: "RIGHT",
      nodeSpacing: 56,
      layerSpacing: 120,
    }).then((res) => {
      if (cancelled) return
      setArtPositions(res.positions)
      setArtEdgeRoutes(res.edgeRoutes)
      requestAnimationFrame(() => fitView({ padding: 0.24, maxZoom: 1.1, duration: 220 }))
    })
    return () => {
      cancelled = true
    }
  }, [isArtifactLevel, artifactTopology, fitView])

  const artifactNodes = useMemo<FlowNode<ArtifactNodeData>[]>(() => {
    if (!isArtifactLevel) return []
    return artifactTopology.ordered.map((a, idx) => {
      const mods = artifactTopology.modsByArt.get(a.id) ?? []
      const fixCount = mods.filter((m) => fixFirstModules.has(m.name)).length
      const fallback = { x: (idx % 3) * (ART_W + 110), y: Math.floor(idx / 3) * (ART_H + 84) }
      return {
        id: a.id,
        type: "artifact",
        position: artPositions[a.id] ?? fallback,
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
  }, [isArtifactLevel, artifactTopology, artPositions, fixFirstModules])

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

  const baseVisibleCompEdges = useMemo(
    () => pool.filter((e) => e.a !== e.b).slice(0, config.edgeLimit),
    [pool, config.edgeLimit],
  )

  // Run ELKjs layered layout with orthogonal edge routing whenever component topology or direction changes
  useEffect(() => {
    let cancelled = false
    if (isArtifactLevel || filteredModules.length === 0) {
      setPositions({})
      setEdgeRoutes({})
      return
    }
    const edgesForElk = baseVisibleCompEdges.slice(0, MAX_ELK_ROUTED_EDGES)
    const showLabels = edgesForElk.length <= 24
    layoutGraphWithElk({
      nodes: filteredModules.map((m) => ({ id: m.name, width: COMP_W, height: COMP_H })),
      edges: edgesForElk.map((e) => {
        const id = `${e.a}>${e.b}`
        const isDiffNew = diffMode === "diff" && hasMultiSnapshots && !snapAEdgeKeys.has(id)
        return {
          id,
          source: e.a,
          target: e.b,
          label: isDiffNew ? `+${e.w}` : showLabels ? String(e.w) : undefined,
        }
      }),
      direction: layoutDirection,
      nodeSpacing: 52,
      layerSpacing: 84,
    }).then((res) => {
      if (cancelled) return
      setPositions(res.positions)
      setEdgeRoutes(res.edgeRoutes)
      requestAnimationFrame(() => fitView({ padding: 0.1, maxZoom: 1.15, duration: 220 }))
    })
    return () => {
      cancelled = true
    }
  }, [isArtifactLevel, filteredModules, baseVisibleCompEdges, layoutDirection, diffMode, hasMultiSnapshots, snapAEdgeKeys, fitView])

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

  const activeNode =
    hover ??
    railTargetId ??
    (!isArtifactLevel && focusModule && filteredModules.some((m) => m.name === focusModule) ? focusModule : null)

  const visibleCompEdges = useMemo(
    () => (activeNode ? pool.filter((e) => e.a !== e.b && (e.a === activeNode || e.b === activeNode)) : baseVisibleCompEdges),
    [activeNode, pool, baseVisibleCompEdges],
  )

  const hoveredArtEdge = useMemo(
    () => (isArtifactLevel && hoverEdgeId ? artifactTopology.rawArtEdges.find((e) => e.id === hoverEdgeId) ?? null : null),
    [isArtifactLevel, hoverEdgeId, artifactTopology.rawArtEdges],
  )

  const hoveredCompEdge = useMemo(
    () => (!isArtifactLevel && hoverEdgeId ? visibleCompEdges.find((e) => `${e.a}>${e.b}` === hoverEdgeId) ?? null : null),
    [isArtifactLevel, hoverEdgeId, visibleCompEdges],
  )

  const linked = useMemo(() => {
    if (hoveredArtEdge) return new Set([hoveredArtEdge.source, hoveredArtEdge.target])
    if (hoveredCompEdge) return new Set([hoveredCompEdge.a, hoveredCompEdge.b])
    if (isArtifactLevel) {
      return new Set(
        artifactTopology.rawArtEdges
          .filter((e) => e.source === activeNode || e.target === activeNode)
          .flatMap((e) => [e.source, e.target]),
      )
    }
    return new Set(visibleCompEdges.flatMap((e) => [e.a, e.b]))
  }, [hoveredArtEdge, hoveredCompEdge, isArtifactLevel, artifactTopology.rawArtEdges, visibleCompEdges, activeNode])

  const artifactEdges = useMemo<FlowEdge[]>(() => {
    if (!isArtifactLevel) return []
    return artifactTopology.rawArtEdges.map((e) => {
      const isHovered = hoverEdgeId === e.id
      const isNodeLinked = activeNode !== null && (e.source === activeNode || e.target === activeNode)
      const dimmed = (hoverEdgeId !== null && !isHovered) || (activeNode !== null && !isNodeLinked)
      const isRest = e.kind === "rest"
      const stroke = isRest ? "#3b82f6" : isDark ? "#94a3b8" : "#64748b"
      const labelFill = isRest ? (isDark ? "#60a5fa" : "#022d94") : isDark ? "#cbd5e1" : "#475569"
      const baseStrokeW = isRest ? 2.25 : 1.75
      return {
        id: e.id,
        type: "routed",
        data: {
          route: artEdgeRoutes[e.id],
          dimmed,
          highlighted: isHovered || isNodeLinked,
        },
        source: e.source,
        target: e.target,
        selectable: false,
        focusable: false,
        interactionWidth: 14,
        zIndex: isHovered ? 1000 : isNodeLinked ? 500 : isRest ? 10 : 0,
        label: dimmed ? undefined : e.label,
        labelStyle: { fontSize: 11, fontFamily: "monospace", fill: labelFill, fontWeight: isRest || isHovered ? 600 : 500 },
        labelBgStyle: { fill: "var(--card)", fillOpacity: 0.95 },
        labelBgPadding: [5, 2],
        labelBgBorderRadius: 4,
        style: {
          stroke,
          strokeWidth: isHovered ? baseStrokeW + 1 : baseStrokeW,
          opacity: dimmed ? 0.14 : 1,
        },
        markerEnd: { type: MarkerType.ArrowClosed, color: stroke, width: isRest ? 16 : 15, height: isRest ? 16 : 15 },
      }
    })
  }, [isArtifactLevel, artifactTopology.rawArtEdges, artEdgeRoutes, hoverEdgeId, activeNode, isDark])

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
    const showDefaultLabels = visibleCompEdges.length <= 24
    return visibleCompEdges.map((e, idx) => {
      const id = `${e.a}>${e.b}`
      const isDiffNew = diffMode === "diff" && hasMultiSnapshots && !snapAEdgeKeys.has(id)
      const isHovered = hoverEdgeId === id
      const dimmed = hoverEdgeId !== null && !isHovered
      const isMutual = visibleKeys.has(`${e.b}>${e.a}`)

      const stroke = isDiffNew
        ? "#f43f5e"
        : e.back
          ? isDark
            ? "#fb7185"
            : "#e11d48"
          : e.sdp
            ? isDark
              ? "#fbbf24"
              : "#d97706"
            : isDark
              ? "#94a3b8"
              : "#64748b"

      const labelFill = isDiffNew || e.back
        ? isDark
          ? "#fda4af"
          : "#be123c"
        : e.sdp
          ? isDark
            ? "#fcd34d"
            : "#b45309"
          : isDark
            ? "#cbd5e1"
            : "#475569"

      const baseStrokeW = (isDiffNew ? 2.0 : 1.3) + 1.8 * Math.sqrt(e.w / maxW)
      const route = edgeRoutes[id]
      // Spread hover-only fallback edges that weren't in the base ELK layout so they never pile up
      const curveOffset = route ? 0 : isMutual ? 28 : ((idx % 2 === 0 ? 1 : -1) * (20 + (idx % 3) * 14))
      const showLabel = !dimmed && (isHovered || isDiffNew || showDefaultLabels)

      return {
        id,
        type: "routed",
        data: {
          route,
          curveOffset,
          dimmed,
          highlighted: isHovered || activeNode !== null,
        },
        source: e.a,
        target: e.b,
        selectable: false,
        focusable: false,
        interactionWidth: 14,
        zIndex: isHovered ? 1000 : activeNode ? 500 : isDiffNew || e.back ? 20 : e.sdp ? 10 : 0,
        label: showLabel ? (isDiffNew ? `+${e.w}` : String(e.w)) : undefined,
        labelStyle: { fontSize: 10, fontFamily: "monospace", fill: labelFill, fontWeight: 600 },
        labelBgStyle: { fill: "var(--card)", fillOpacity: 0.94 },
        labelBgPadding: [4, 2],
        labelBgBorderRadius: 4,
        style: {
          stroke,
          strokeWidth: isHovered ? baseStrokeW + 1.1 : baseStrokeW,
          opacity: dimmed ? 0.1 : isHovered ? 1 : activeNode ? 0.92 : isDiffNew || e.back ? 0.85 : 0.72,
        },
        markerEnd: { type: MarkerType.ArrowClosed, color: stroke, width: 14, height: 14 },
      }
    })
  }, [visibleCompEdges, edgeRoutes, maxW, activeNode, hoverEdgeId, diffMode, hasMultiSnapshots, snapAEdgeKeys, isDark])

  const focusCtx = useMemo(
    () => ({ active: hoveredArtEdge || hoveredCompEdge ? "__edge__" : activeNode, linked }),
    [hoveredArtEdge, hoveredCompEdge, activeNode, linked],
  )
  const selectedArtifact = artifacts.find((a) => a.id === selectedArtifactId) ?? null
  const hoveredMod = !isArtifactLevel && activeNode ? filteredModules.find((m) => m.name === activeNode) : null
  const hoveredArt = isArtifactLevel && activeNode ? artifacts.find((a) => a.id === activeNode) : null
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

              {!isArtifactLevel && (
                <div className="inline-flex h-7 items-center rounded-md border border-border bg-muted/40 p-0.5 text-xs">
                  <button
                    type="button"
                    onClick={() => {
                      setRingView(false)
                      setLayoutDirection("DOWN")
                    }}
                    title="Top-down layered layout"
                    aria-pressed={!ringView && layoutDirection === "DOWN"}
                    className={cn(
                      "inline-flex h-6 items-center gap-1 rounded-sm px-2 transition-colors",
                      !ringView && layoutDirection === "DOWN"
                        ? "bg-background font-medium text-foreground shadow-2xs"
                        : "text-muted-foreground hover:text-foreground",
                    )}
                  >
                    <ArrowDown className="size-3" />
                    <span className="hidden sm:inline">Top-down</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setRingView(false)
                      setLayoutDirection("RIGHT")
                    }}
                    title="Left-to-right layered layout"
                    aria-pressed={!ringView && layoutDirection === "RIGHT"}
                    className={cn(
                      "inline-flex h-6 items-center gap-1 rounded-sm px-2 transition-colors",
                      !ringView && layoutDirection === "RIGHT"
                        ? "bg-background font-medium text-foreground shadow-2xs"
                        : "text-muted-foreground hover:text-foreground",
                    )}
                  >
                    <ArrowRight className="size-3" />
                    <span className="hidden sm:inline">Left-right</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => setRingView(true)}
                    title="Dependency cycle as a ring"
                    aria-pressed={ringView}
                    className={cn(
                      "inline-flex h-6 items-center gap-1 rounded-sm px-2 transition-colors",
                      ringView
                        ? "bg-background font-medium text-foreground shadow-2xs"
                        : "text-muted-foreground hover:text-foreground",
                    )}
                  >
                    <CircleDot className="size-3" />
                    <span className="hidden sm:inline">Cycle ring</span>
                  </button>
                </div>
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
                        ? "Top-level deployable artifacts routed orthogonally. Hover an edge to trace it, or click an executable artifact to drill down."
                        : "Components routed orthogonally (ELK layered). Hover a node or edge to isolate & trace it, or click a card to inspect findings."}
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
            {hoveredArtEdge ? (
              <span className="truncate text-foreground">
                <b>{artifacts.find((a) => a.id === hoveredArtEdge.source)?.name ?? hoveredArtEdge.source}</b> →{" "}
                <b>{artifacts.find((a) => a.id === hoveredArtEdge.target)?.name ?? hoveredArtEdge.target}</b> ·{" "}
                <span className="font-mono">{hoveredArtEdge.label}</span>
              </span>
            ) : hoveredCompEdge ? (
              <span className="truncate text-foreground">
                <b>{hoveredCompEdge.a}</b> → <b>{hoveredCompEdge.b}</b> ·{" "}
                <span className="font-mono">{fmt(hoveredCompEdge.w)} imports</span>
                {hoveredCompEdge.back ? (
                  <span className="ml-1.5 font-medium text-rose-600 dark:text-rose-400">· cycle back-edge</span>
                ) : hoveredCompEdge.sdp ? (
                  <span className="ml-1.5 font-medium text-amber-600 dark:text-amber-400">· SDP violation</span>
                ) : null}
              </span>
            ) : hoveredArt ? (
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
                  : "Hover a component or edge to trace dependencies, or click a card to inspect findings & verified code."}
              </span>
            )}
          </div>

          {/* React Flow Canvas (Level 1: Artifacts -> Level 2: Components) */}
          <div id="module-graph" className="h-[540px] w-full overflow-hidden rounded-xl border border-border bg-card">
            {!isArtifactLevel && ringView ? (
              <CycleRing
                report={report}
                artifactId={selectedArtifactId === "__all__" ? null : selectedArtifactId}
                edgeLimit={config.edgeLimit}
                minEdgeWeight={config.minEdgeWeight}
                onSelectModule={onSelectModule}
              />
            ) : !isArtifactLevel && filteredModules.length === 0 ? (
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
                  fitViewOptions={{ padding: 0.14, maxZoom: 1.15 }}
                  minZoom={0.25}
                  maxZoom={1.75}
                  nodesDraggable={false}
                  nodesConnectable={false}
                  elementsSelectable={false}
                  proOptions={{ hideAttribution: true }}
                  onNodeMouseEnter={(_, node) => {
                    setHoverEdgeId(null)
                    setHover(node.id)
                  }}
                  onNodeMouseLeave={() => setHover(null)}
                  onEdgeMouseEnter={(_, edge) => setHoverEdgeId(edge.id)}
                  onEdgeMouseLeave={() => setHoverEdgeId(null)}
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
