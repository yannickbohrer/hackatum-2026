import { useMemo, useState } from "react"
import { ArrowDownLeft, ArrowLeft, ArrowUpRight, Search } from "lucide-react"

import { FindingDetail } from "@/components/FindingDetail"
import { ModuleEgoGraph } from "@/components/ModuleEgoGraph"
import { DimensionPill } from "@/components/Pills"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { ScrollArea } from "@/components/ui/scroll-area"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { fmt } from "@/lib/format"
import { cn } from "@/lib/utils"
import type { Finding, Module, Report, UiConfig } from "@/types"

interface Props {
  report: Report
  moduleName: string
  initialFindingId: string | null
  config: UiConfig
  backLabel: string
  onBack: () => void
  onSelectModule: (name: string) => void
}

interface Conn {
  other: string
  weight: number
  back: boolean
  breaks: number
}

export function ModuleDetail({
  report,
  moduleName,
  initialFindingId,
  config,
  backLabel,
  onBack,
  onSelectModule,
}: Props) {
  const mod: Module | undefined = report.modules.find((m) => m.name === moduleName)

  const [inQuery, setInQuery] = useState("")
  const [outQuery, setOutQuery] = useState("")
  const [findingQuery, setFindingQuery] = useState("")
  const [selectedFindingId, setSelectedFindingId] = useState<string | null>(initialFindingId)

  const { incoming, outgoing } = useMemo(() => {
    const inc: Conn[] = []
    const out: Conn[] = []
    for (const [aRaw, bRaw, w, meta] of report.module_edges) {
      const a = aRaw.replace(/^m:/, "")
      const b = bRaw.replace(/^m:/, "")
      if (b === moduleName) inc.push({ other: a, weight: w, back: meta.back_edge, breaks: meta.breaks })
      if (a === moduleName) out.push({ other: b, weight: w, back: meta.back_edge, breaks: meta.breaks })
    }
    inc.sort((x, y) => y.weight - x.weight || x.other.localeCompare(y.other))
    out.sort((x, y) => y.weight - x.weight || x.other.localeCompare(y.other))
    return { incoming: inc, outgoing: out }
  }, [report.module_edges, moduleName])

  const moduleFindings = useMemo(() => {
    return report.findings
      .filter((f) => f.modules.includes(moduleName))
      .filter((f) => config.dimensionFilter === "all" || f.dimension === config.dimensionFilter)
  }, [report.findings, moduleName, config.dimensionFilter])

  const filteredIncoming = useMemo(() => {
    const q = inQuery.trim().toLowerCase()
    return q ? incoming.filter((c) => c.other.toLowerCase().includes(q)) : incoming
  }, [incoming, inQuery])

  const filteredOutgoing = useMemo(() => {
    const q = outQuery.trim().toLowerCase()
    return q ? outgoing.filter((c) => c.other.toLowerCase().includes(q)) : outgoing
  }, [outgoing, outQuery])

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
          <ArrowLeft className="size-3.5" /> Back to {backLabel}
        </Button>
        <p className="text-sm text-muted-foreground">Module &ldquo;{moduleName}&rdquo; not found.</p>
      </div>
    )
  }

  const activeFinding: Finding | null =
    filteredFindings.find((f) => f.id === selectedFindingId) ??
    moduleFindings.find((f) => f.id === selectedFindingId) ??
    filteredFindings[0] ??
    null
  const roleBrief = report.module_roles[mod.id]

  return (
    <div className="flex flex-col gap-8">
      {/* Tier 1: Module Overview Hero */}
      <section className="rounded-xl border border-border border-l-4 border-l-[#022D94] bg-card p-6 shadow-xs dark:border-l-[#3B82F6]">
        <div className="flex flex-col gap-3">
          <Button variant="ghost" size="sm" onClick={onBack} className="-ml-2.5 -mt-1 w-fit text-muted-foreground">
            <ArrowLeft className="size-3.5" />
            Back to {backLabel}
          </Button>

          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="text-3xl font-bold tracking-tight text-[#022D94] dark:text-white">{mod.name}</h1>
            <Badge variant="secondary" className="font-mono">
              L{mod.layer}
            </Badge>
            {mod.in_largest_scc && (
              <Badge variant="destructive" className="font-mono uppercase">
                cycle
              </Badge>
            )}
            {mod.has_rule_test && (
              <Badge variant="outline" className="border-emerald-500/30 font-mono text-emerald-700 uppercase dark:text-emerald-300">
                rule test
              </Badge>
            )}
          </div>

          {roleBrief && <p className="max-w-3xl text-sm leading-relaxed text-muted-foreground">{roleBrief}</p>}
        </div>

        {/* Key stats integrated into hero */}
        <dl className="mt-5 grid grid-cols-3 gap-3 border-t border-border pt-5 sm:grid-cols-6">
          <Stat label="LOC" value={fmt(mod.loc)} />
          <Stat label="Classes" value={fmt(mod.classes)} />
          <Stat label="Incoming" value={String(mod.fan_in_modules)} />
          <Stat label="Outgoing" value={String(mod.fan_out_modules)} />
          <Stat label="Exposure" value={`${Math.round(mod.exposure * 100)}%`} />
          <Stat label="Breaks in" value={fmt(mod.boundary_breaks_in)} warn={mod.boundary_breaks_in >= config.highBreaksThreshold} />
        </dl>
      </section>

      {/* Tier 2: Selected Finding Detail */}
      {activeFinding && (
        <section id="finding-detail" className="min-w-0 scroll-mt-20 rounded-xl border border-border bg-card p-6 shadow-xs">
          <p className="mb-3 font-mono text-[11px] font-bold uppercase tracking-wider text-muted-foreground">
            Selected finding
          </p>
          <FindingDetail key={activeFinding.id} finding={activeFinding} judgedTop={report.receipt.judged} />
        </section>
      )}

      {/* Tier 3: Module Dependencies & All Findings */}
      <section className="flex flex-col gap-3">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <h2 className="text-base font-bold tracking-tight text-[#022D94] dark:text-white">
              Dependencies &amp; Findings
            </h2>
            <p className="text-xs text-muted-foreground">
              Explore incoming/outgoing modules or select another finding in {mod.name}
            </p>
          </div>
        </div>

        <Tabs defaultValue="lists" className="gap-3">
        <TabsList>
          <TabsTrigger value="lists" className="text-xs">
            Lists
          </TabsTrigger>
          <TabsTrigger value="graph" className="text-xs">
            Flow graph
          </TabsTrigger>
        </TabsList>

        <TabsContent value="lists">
          <section className="grid gap-4 lg:grid-cols-3">
            <ConnectionCard
              title={`Incoming (${filteredIncoming.length}/${incoming.length})`}
              icon={ArrowDownLeft}
              query={inQuery}
              onQueryChange={setInQuery}
              placeholder="Search incoming…"
              items={filteredIncoming}
              onSelectModule={onSelectModule}
            />

            <ConnectionCard
              title={`Outgoing (${filteredOutgoing.length}/${outgoing.length})`}
              icon={ArrowUpRight}
              query={outQuery}
              onQueryChange={setOutQuery}
              placeholder="Search outgoing…"
              items={filteredOutgoing}
              onSelectModule={onSelectModule}
            />

            <Card size="sm" className="min-w-0">
              <CardHeader className="gap-2.5">
                <CardTitle className="font-mono text-xs uppercase tracking-wider text-muted-foreground">
                  Findings ({filteredFindings.length}/{moduleFindings.length})
                </CardTitle>
                <div className="relative">
                  <Search className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground" />
                  <Input
                    value={findingQuery}
                    onChange={(e) => setFindingQuery(e.target.value)}
                    placeholder="Search findings…"
                    className="h-8 pl-8 text-xs"
                  />
                </div>
              </CardHeader>
              <CardContent>
                {filteredFindings.length === 0 ? (
                  <p className="py-4 text-xs text-muted-foreground">No matching findings.</p>
                ) : (
                  <ScrollArea className="h-56 pr-3">
                    <ul className="flex flex-col gap-1">
                      {filteredFindings.map((f) => (
                        <li key={f.id}>
                          <button
                            onClick={() => {
                              setSelectedFindingId(f.id)
                              document.getElementById("finding-detail")?.scrollIntoView({ behavior: "smooth", block: "start" })
                            }}
                            className={cn(
                              "w-full rounded-md px-2.5 py-2 text-left transition-colors",
                              f.id === activeFinding?.id ? "bg-muted" : "hover:bg-muted/50",
                            )}
                          >
                            <span className="block truncate text-xs font-medium text-foreground">
                              {f.rank !== undefined && <span className="mr-1.5 font-mono text-muted-foreground">#{f.rank}</span>}
                              {f.entity.name}
                            </span>
                            <span className="mt-1 flex items-center gap-1.5">
                              <DimensionPill d={f.dimension} />
                            </span>
                          </button>
                        </li>
                      ))}
                    </ul>
                  </ScrollArea>
                )}
              </CardContent>
            </Card>
          </section>
        </TabsContent>

        <TabsContent value="graph">
          <ModuleEgoGraph
            moduleName={mod.name}
            incoming={incoming}
            outgoing={outgoing}
            onSelectModule={onSelectModule}
          />
        </TabsContent>
      </Tabs>
      </section>
    </div>
  )
}

function Stat({ label, value, warn }: { label: string; value: string; warn?: boolean }) {
  return (
    <div className="rounded-lg border border-border/70 bg-muted/40 px-3 py-2.5">
      <dt className="font-mono text-[10px] uppercase tracking-wider text-muted-foreground">{label}</dt>
      <dd className={cn("mt-1 font-mono text-xl font-bold tracking-tight", warn ? "text-amber-600 dark:text-amber-300" : "text-foreground")}>
        {value}
      </dd>
    </div>
  )
}

function ConnectionCard({
  title,
  icon: Icon,
  query,
  onQueryChange,
  placeholder,
  items,
  onSelectModule,
}: {
  title: string
  icon: React.ComponentType<{ className?: string }>
  query: string
  onQueryChange: (v: string) => void
  placeholder: string
  items: Conn[]
  onSelectModule: (name: string) => void
}) {
  return (
    <Card size="sm" className="min-w-0">
      <CardHeader className="gap-2.5">
        <CardTitle className="flex items-center gap-1.5 font-mono text-xs uppercase tracking-wider text-muted-foreground">
          <Icon className="size-3.5" />
          {title}
        </CardTitle>
        <div className="relative">
          <Search className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground" />
          <Input
            value={query}
            onChange={(e) => onQueryChange(e.target.value)}
            placeholder={placeholder}
            className="h-8 pl-8 text-xs"
          />
        </div>
      </CardHeader>
      <CardContent>
        {items.length === 0 ? (
          <p className="py-4 text-xs text-muted-foreground">None</p>
        ) : (
          <ScrollArea className="h-56 pr-3">
            <ul className="divide-y divide-border">
              {items.map((c) => (
                <li key={c.other}>
                  <button
                    onClick={() => onSelectModule(c.other)}
                    className="group flex w-full items-center justify-between gap-2 py-2 text-left text-xs transition-colors"
                  >
                    <span className="flex min-w-0 items-center gap-2">
                      <span className="truncate font-medium text-foreground group-hover:text-[#005EA8] dark:group-hover:text-[#60A5FA]">
                        {c.other}
                      </span>
                      {c.back && <span className="font-mono text-[10px] text-rose-600 dark:text-rose-400">back</span>}
                      {c.breaks > 0 && <span className="font-mono text-[10px] text-amber-600 dark:text-amber-400">{c.breaks} brk</span>}
                    </span>
                    <span className="shrink-0 font-mono text-muted-foreground">{fmt(c.weight)}</span>
                  </button>
                </li>
              ))}
            </ul>
          </ScrollArea>
        )}
      </CardContent>
    </Card>
  )
}
