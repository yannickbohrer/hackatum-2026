import { useEffect, useMemo, useState } from "react"
import { ArrowLeft, ChevronDown, Network, Search } from "lucide-react"

import { DimensionSelect } from "@/components/DimensionSelect"
import { FindingDetail } from "@/components/FindingDetail"
import { InfoTip } from "@/components/InfoTip"
import { SubHeading } from "@/components/layout"
import { MockRankingBadge } from "@/components/MockRanking"
import { ModuleEgoGraph } from "@/components/ModuleEgoGraph"
import { DimensionPill } from "@/components/Pills"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible"
import { Input } from "@/components/ui/input"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { getFindingsForDimension } from "@/lib/config"
import { codeSpans, fmt, instabilityLabel } from "@/lib/format"
import { cn } from "@/lib/utils"
import type { Finding, Module, Report, RubricJudgment, Snippet, UiConfig } from "@/types"

interface Props {
  report: Report
  moduleName: string
  selectedFindingId: string | null
  config: UiConfig
  onConfigChange: (patch: Partial<UiConfig>) => void
  backLabel: string
  onBack: () => void
  onSelectModule: (name: string) => void
  onSelectFinding: (id: string) => void
  onShowInGraph: (module: string) => void
  onRubricLoaded?: (findingId: string, filePath: string | null, rubric: RubricJudgment, snippets: Snippet[]) => void
}

interface Conn {
  other: string
  weight: number
  back: boolean
  breaks: number
  sdp: boolean
}

export function ModuleDetail({
  report,
  moduleName,
  selectedFindingId,
  config,
  onConfigChange,
  backLabel,
  onBack,
  onSelectModule,
  onSelectFinding,
  onShowInGraph,
  onRubricLoaded,
}: Props) {
  const mod: Module | undefined = report.modules.find((m) => m.name === moduleName)

  const [findingQuery, setFindingQuery] = useState("")
  const [depTab, setDepTab] = useState("incoming")

  // Opened from a link or a "Top finding" button: bring the finding into view.
  useEffect(() => {
    if (selectedFindingId) document.getElementById("finding-detail")?.scrollIntoView({ block: "start" })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const { incoming, outgoing } = useMemo(() => {
    const inc: Conn[] = []
    const out: Conn[] = []
    for (const [aRaw, bRaw, w, meta] of report.module_edges) {
      if ((meta.kind ?? "imports") !== "imports") continue   // REST calls are not imports
      const a = aRaw.replace(/^m:/, "")
      const b = bRaw.replace(/^m:/, "")
      if (b === moduleName) inc.push({ other: a, weight: w, back: meta.back_edge, breaks: meta.breaks, sdp: !!meta.sdp_violation })
      if (a === moduleName) out.push({ other: b, weight: w, back: meta.back_edge, breaks: meta.breaks, sdp: !!meta.sdp_violation })
    }
    inc.sort((x, y) => y.weight - x.weight || x.other.localeCompare(y.other))
    out.sort((x, y) => y.weight - x.weight || x.other.localeCompare(y.other))
    return { incoming: inc, outgoing: out }
  }, [report.module_edges, moduleName])

  // Direct two-way dependencies: the shortest loops that tie this module into the cycle.
  const mutual = useMemo(() => {
    const outW = new Map(outgoing.map((c) => [c.other, c.weight]))
    return incoming
      .filter((c) => c.other !== moduleName && outW.has(c.other))
      .map((c) => ({ other: c.other, out: outW.get(c.other)!, in: c.weight }))
      .sort((x, y) => Math.min(y.out, y.in) - Math.min(x.out, x.in) || x.other.localeCompare(y.other))
  }, [incoming, outgoing, moduleName])
  const cycleSize = useMemo(() => report.modules.filter((m) => m.in_largest_scc).length, [report.modules])

  const moduleFindings = useMemo(
    () => getFindingsForDimension(report, config.activeDimension).filter((f) => f.modules.includes(moduleName)),
    [report, moduleName, config.activeDimension],
  )

  const filteredFindings = useMemo(() => {
    const q = findingQuery.trim().toLowerCase()
    return q
      ? moduleFindings.filter((f) => `${f.entity.name} ${f.entity.file ?? ""} ${f.dimension}`.toLowerCase().includes(q))
      : moduleFindings
  }, [moduleFindings, findingQuery])

  if (!mod) {
    return (
      <div className="flex flex-col items-start gap-4">
        <Button variant="ghost" size="sm" onClick={onBack}>
          <ArrowLeft /> Back to {backLabel}
        </Button>
        <p className="text-sm text-muted-foreground">Module &ldquo;{moduleName}&rdquo; not found.</p>
      </div>
    )
  }

  const allReportFindings = useMemo(() => {
    const seen = new Set<string>()
    const out: Finding[] = []
    for (const list of Object.values(report.dimension_rankings ?? {})) {
      for (const f of list ?? []) {
        if (!seen.has(f.id)) {
          seen.add(f.id)
          out.push(f)
        }
      }
    }
    for (const f of report.findings) {
      if (!seen.has(f.id)) {
        seen.add(f.id)
        out.push(f)
      }
    }
    return out
  }, [report])

  const activeFinding: Finding | null =
    (selectedFindingId
      ? moduleFindings.find((f) => f.id === selectedFindingId) ??
        allReportFindings.find((f) => f.id === selectedFindingId)
      : undefined) ??
    filteredFindings[0] ??
    null
  const roleBrief = report.module_roles[mod.id]
  const modSummary = report.module_summaries?.[mod.name]
  const inst = instabilityLabel(mod.instability)

  return (
    <div className="flex flex-col gap-10">
      <header className="flex flex-col gap-3">
        <Button variant="ghost" size="sm" onClick={onBack} className="-ml-2.5 w-fit text-muted-foreground">
          <ArrowLeft />
          Back to {backLabel}
        </Button>

        <Collapsible className="flex flex-col gap-3">
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="text-2xl font-semibold tracking-tight text-heading">{mod.name}</h1>
            <Badge variant="secondary" className="font-mono">
              I = {inst.short} · {inst.label}
            </Badge>
            <InfoTip title="Instability (I)">
              I = outgoing / (incoming + outgoing). Closer to 0 means many modules depend on this one (harder to change safely); closer to 1 means it mostly depends on others.
            </InfoTip>
            {mod.in_largest_scc && (
              <a
                href="#cycle"
                onClick={(e) => {
                  e.preventDefault()
                  setDepTab("cycle")
                  document.getElementById("dependencies")?.scrollIntoView({ behavior: "smooth", block: "start" })
                }}
                title="See which modules this one depends on in both directions"
                className="inline-flex items-center gap-1 rounded-md border border-rose-500/30 bg-rose-500/10 px-2 py-0.5 text-xs font-medium text-rose-700 transition-colors hover:bg-rose-500/20 dark:text-rose-300"
              >
                <Network className="size-3" />
                In a dependency cycle
              </a>
            )}
            {mod.has_rule_test && (
              <Badge variant="outline" className="border-emerald-600/30 text-emerald-700 dark:text-emerald-300">
                Has rule test
              </Badge>
            )}
            <CollapsibleTrigger asChild>
              <Button variant="ghost" size="sm" className="group text-muted-foreground">
                Details
                <ChevronDown className="transition-transform group-data-[state=open]:rotate-180" />
              </Button>
            </CollapsibleTrigger>
          </div>
          {modSummary && (
            <p className="max-w-3xl text-sm leading-relaxed text-muted-foreground">
              {codeSpans(modSummary).map((part, i) =>
                part.code ? (
                  <code key={i} className="rounded bg-muted px-1 py-0.5 font-mono text-xs text-foreground">
                    {part.text}
                  </code>
                ) : (
                  <span key={i}>{part.text}</span>
                ),
              )}
            </p>
          )}
          <CollapsibleContent className="flex flex-col gap-3">
            {roleBrief && (
              <p className="max-w-3xl text-sm leading-relaxed text-muted-foreground">
                {codeSpans(roleBrief).map((part, i) =>
                  part.code ? (
                    <code key={i} className="rounded bg-muted px-1 py-0.5 font-mono text-xs text-foreground">
                      {part.text}
                    </code>
                  ) : (
                    <span key={i}>{part.text}</span>
                  ),
                )}
              </p>
            )}
            <dl className="flex flex-wrap gap-x-5 gap-y-1 text-sm text-muted-foreground">
              {[
                { label: "LOC", value: fmt(mod.loc) },
                { label: "classes", value: fmt(mod.classes) },
                { label: "incoming modules", value: String(mod.fan_in_modules), hint: "Modules that import from this one" },
                { label: "outgoing modules", value: String(mod.fan_out_modules), hint: "Modules this one imports from" },
                { label: "exposure", value: `${Math.round(mod.exposure * 100)}%`, hint: "Share of this module's classes that other modules use" },
                {
                  label: "breaks in",
                  value: fmt(mod.boundary_breaks_in),
                  hint: "Imports from other modules that bypass this module's api, domain or dto packages",
                  warn: mod.boundary_breaks_in > 0,
                },
              ].map((x) => (
                <div key={x.label} className="flex items-baseline gap-1.5" title={x.hint}>
                  <dd className={cn("font-semibold tabular-nums", x.warn ? "text-amber-700 dark:text-amber-300" : "text-foreground")}>
                    {x.value}
                  </dd>
                  <dt>{x.label}</dt>
                </div>
              ))}
            </dl>
          </CollapsibleContent>
        </Collapsible>
      </header>

      <div className="grid gap-x-10 gap-y-8 border-t border-border pt-8 lg:grid-cols-[minmax(0,1fr)_17rem]">
        <section id="finding-detail" aria-label="Selected finding" className="min-w-0 scroll-mt-24">
          {activeFinding ? (
            <FindingDetail
              key={activeFinding.id}
              finding={activeFinding}
              repoName={report.repo.name}
              repoSha={report.repo.sha}
              judgedTop={report.receipt.judged}
              onSelectModule={onSelectModule}
              onShowInGraph={() => onShowInGraph(activeFinding.entity.module || mod.name)}
              onRubricLoaded={onRubricLoaded}
            />
          ) : (
            <p className="text-sm text-muted-foreground">No finding selected.</p>
          )}
        </section>

        <aside className="flex min-w-0 flex-col gap-3 lg:sticky lg:top-20 lg:max-h-[calc(100vh-6rem)] lg:self-start lg:border-l lg:border-border lg:pl-6">
          <SubHeading count={filteredFindings.length === moduleFindings.length ? moduleFindings.length : `${filteredFindings.length}/${moduleFindings.length}`}>
            Findings in {mod.name}
            <MockRankingBadge report={report} />
          </SubHeading>
          <DimensionSelect
            size="sm"
            value={config.activeDimension}
            onChange={(activeDimension) => onConfigChange({ activeDimension })}
            className="w-full"
          />
          {moduleFindings.length > 8 && (
            <div className="relative">
              <Search className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground" />
              <Input
                value={findingQuery}
                onChange={(e) => setFindingQuery(e.target.value)}
                placeholder="Search findings…"
                aria-label="Search findings"
                className="pl-8"
              />
            </div>
          )}
          {filteredFindings.length === 0 ? (
            <p className="py-2 text-sm text-muted-foreground">{findingQuery ? "No matching findings." : "No findings."}</p>
          ) : (
            <ul className="-mx-2 flex max-h-80 flex-col overflow-y-auto lg:max-h-none lg:min-h-0 lg:flex-1">
              {filteredFindings.map((f) => {
                const active = f.id === activeFinding?.id
                return (
                  <li key={f.id}>
                    <button
                      type="button"
                      aria-current={active ? "true" : undefined}
                      onClick={() => {
                        onSelectFinding(f.id)
                        document.getElementById("finding-detail")?.scrollIntoView({ behavior: "smooth", block: "start" })
                      }}
                      className={cn(
                        "flex w-full items-baseline gap-2 rounded-md px-2 py-1.5 text-left text-sm transition-colors",
                        active ? "bg-muted font-semibold text-heading" : "text-muted-foreground hover:bg-muted/60 hover:text-foreground",
                      )}
                    >
                      <span className="w-8 shrink-0 font-mono text-xs text-muted-foreground" title="Stage 5 rank across the whole repo">
                        {f.rank !== undefined ? `#${f.rank}` : ""}
                      </span>
                      <span className="min-w-0 flex-1 truncate">{f.entity.name}</span>
                      {f.rubric && (
                        <span
                          className={cn(
                            "shrink-0 font-mono text-[10px]",
                            f.rubric.justified_hub
                              ? "text-emerald-600 dark:text-emerald-400"
                              : f.rubric.severity === "HIGH"
                                ? "text-rose-600 dark:text-rose-400"
                                : "text-amber-600 dark:text-amber-400",
                          )}
                        >
                          {f.rubric.justified_hub ? "HUB" : f.rubric.severity}
                        </span>
                      )}
                      {!f.rubric && config.dimensionFilter === "all" && f.dimension !== "coupling" && (
                        <DimensionPill d={f.dimension} className="shrink-0" />
                      )}
                    </button>
                  </li>
                )
              })}
            </ul>
          )}
        </aside>
      </div>

      <section id="dependencies" className="flex scroll-mt-24 flex-col gap-4 border-t border-border pt-8">
        <SubHeading>Dependencies</SubHeading>
        <Tabs value={depTab} onValueChange={setDepTab} className="gap-4">
          <TabsList>
            <TabsTrigger value="incoming" className="text-xs">
              Incoming <span className="font-mono text-muted-foreground">{incoming.length}</span>
            </TabsTrigger>
            <TabsTrigger value="outgoing" className="text-xs">
              Outgoing <span className="font-mono text-muted-foreground">{outgoing.length}</span>
            </TabsTrigger>
            {mod.in_largest_scc && (
              <TabsTrigger value="cycle" className="text-xs">
                Cycle <span className="font-mono text-muted-foreground">{mutual.length}</span>
              </TabsTrigger>
            )}
            <TabsTrigger value="graph" className="text-xs">
              Flow graph
            </TabsTrigger>
          </TabsList>
          <TabsContent value="incoming">
            <ConnectionTable items={incoming} direction="from" onSelectModule={onSelectModule} />
          </TabsContent>
          <TabsContent value="outgoing">
            <ConnectionTable items={outgoing} direction="to" onSelectModule={onSelectModule} />
          </TabsContent>
          {mod.in_largest_scc && (
            <TabsContent value="cycle" className="flex flex-col gap-3">
              <p className="max-w-3xl text-sm text-muted-foreground">
                <span className="font-medium text-foreground">{mod.name}</span> is one of {cycleSize} modules that all
                depend on each other, directly or through others, so none of them can be changed or released in
                isolation.{" "}
                {mutual.length > 0
                  ? `It imports from and is imported by these ${mutual.length} module${mutual.length === 1 ? "" : "s"} directly:`
                  : "It has no direct two-way dependency; the loop closes through other modules."}
              </p>
              {mutual.length > 0 && <MutualTable items={mutual} moduleName={mod.name} onSelectModule={onSelectModule} />}
            </TabsContent>
          )}
          <TabsContent value="graph">
            <ModuleEgoGraph moduleName={mod.name} incoming={incoming} outgoing={outgoing} onSelectModule={onSelectModule} />
          </TabsContent>
        </Tabs>
      </section>
    </div>
  )
}

function ConnectionTable({
  items,
  direction,
  onSelectModule,
}: {
  items: Conn[]
  direction: "from" | "to"
  onSelectModule: (name: string) => void
}) {
  if (items.length === 0) return <p className="py-2 text-sm text-muted-foreground">None.</p>
  return (
    <Table>
      <TableHeader>
        <TableRow className="text-xs hover:bg-transparent [&>th]:font-normal [&>th]:text-muted-foreground">
          <TableHead className="pl-0">{direction === "from" ? "From module" : "To module"}</TableHead>
          <TableHead className="text-right">Imports</TableHead>
          <TableHead className="text-right">Boundary breaks</TableHead>
          <TableHead className="text-right">SDP violation</TableHead>
          <TableHead className="pr-0 text-right">Back-edge</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {items.map((c) => (
          <TableRow key={c.other} onClick={() => onSelectModule(c.other)} className="group cursor-pointer">
            <TableCell className="pl-0">
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation()
                  onSelectModule(c.other)
                }}
                className="rounded-sm font-medium text-foreground group-hover:text-link"
              >
                {c.other}
              </button>
            </TableCell>
            <TableCell className="text-right font-mono text-xs">{fmt(c.weight)}</TableCell>
            <TableCell
              className={cn("text-right font-mono text-xs", c.breaks > 0 ? "text-amber-700 dark:text-amber-400" : "text-muted-foreground")}
            >
              {c.breaks > 0 ? fmt(c.breaks) : "–"}
            </TableCell>
            <TableCell className="text-right text-xs">
              {c.sdp ? <span className="font-medium text-amber-700 dark:text-amber-300">yes</span> : <span className="text-muted-foreground">–</span>}
            </TableCell>
            <TableCell className="pr-0 text-right text-xs">
              {c.back ? <span className="font-medium text-rose-700 dark:text-rose-300">yes</span> : <span className="text-muted-foreground">–</span>}
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  )
}

function MutualTable({
  items,
  moduleName,
  onSelectModule,
}: {
  items: { other: string; out: number; in: number }[]
  moduleName: string
  onSelectModule: (name: string) => void
}) {
  return (
    <Table>
      <TableHeader>
        <TableRow className="text-xs hover:bg-transparent [&>th]:font-normal [&>th]:text-muted-foreground">
          <TableHead className="pl-0">Module</TableHead>
          <TableHead className="text-right">Imports ({moduleName} → module)</TableHead>
          <TableHead className="pr-0 text-right">Imports (module → {moduleName})</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {items.map((c) => (
          <TableRow key={c.other} onClick={() => onSelectModule(c.other)} className="group cursor-pointer">
            <TableCell className="pl-0">
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation()
                  onSelectModule(c.other)
                }}
                className="cursor-pointer rounded-sm font-medium text-foreground group-hover:text-link"
              >
                {c.other}
              </button>
            </TableCell>
            <TableCell className="text-right font-mono text-xs">
              {fmt(c.out)} <span className="font-sans text-muted-foreground">imports</span>
            </TableCell>
            <TableCell className="pr-0 text-right font-mono text-xs">
              {fmt(c.in)} <span className="font-sans text-muted-foreground">imports</span>
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  )
}
