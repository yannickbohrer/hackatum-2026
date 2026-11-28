import { useMemo, useState } from "react"
import { ArrowLeft, Search } from "lucide-react"

import { FindingDetail } from "@/components/FindingDetail"
import { SubHeading } from "@/components/layout"
import { MockRankingBadge } from "@/components/MockRanking"
import { ModuleEgoGraph } from "@/components/ModuleEgoGraph"
import { DimensionPill } from "@/components/Pills"
import { StatStrip } from "@/components/StatStrip"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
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

export function ModuleDetail({ report, moduleName, initialFindingId, config, backLabel, onBack, onSelectModule }: Props) {
  const mod: Module | undefined = report.modules.find((m) => m.name === moduleName)

  const [findingQuery, setFindingQuery] = useState("")
  const [selectedFindingId, setSelectedFindingId] = useState<string | null>(initialFindingId)

  const { incoming, outgoing } = useMemo(() => {
    const inc: Conn[] = []
    const out: Conn[] = []
    for (const [aRaw, bRaw, w, meta] of report.module_edges) {
      if ((meta.kind ?? "imports") !== "imports") continue   // REST calls are not imports
      const a = aRaw.replace(/^m:/, "")
      const b = bRaw.replace(/^m:/, "")
      if (b === moduleName) inc.push({ other: a, weight: w, back: meta.back_edge, breaks: meta.breaks })
      if (a === moduleName) out.push({ other: b, weight: w, back: meta.back_edge, breaks: meta.breaks })
    }
    inc.sort((x, y) => y.weight - x.weight || x.other.localeCompare(y.other))
    out.sort((x, y) => y.weight - x.weight || x.other.localeCompare(y.other))
    return { incoming: inc, outgoing: out }
  }, [report.module_edges, moduleName])

  const moduleFindings = useMemo(
    () =>
      report.findings
        .filter((f) => f.modules.includes(moduleName))
        .filter((f) => config.dimensionFilter === "all" || f.dimension === config.dimensionFilter),
    [report.findings, moduleName, config.dimensionFilter],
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

  const activeFinding: Finding | null =
    moduleFindings.find((f) => f.id === selectedFindingId) ?? filteredFindings[0] ?? null
  const roleBrief = report.module_roles[mod.id]

  return (
    <div className="flex flex-col gap-10">
      <header className="flex flex-col gap-5">
        <Button variant="ghost" size="sm" onClick={onBack} className="-ml-2.5 w-fit text-muted-foreground">
          <ArrowLeft />
          Back to {backLabel}
        </Button>

        <div className="flex flex-col gap-2">
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="text-3xl font-semibold tracking-tight text-heading">{mod.name}</h1>
            <Badge variant="secondary" className="font-mono">
              L{mod.layer}
            </Badge>
            {mod.in_largest_scc && <Badge variant="destructive">In largest cycle</Badge>}
            {mod.has_rule_test && (
              <Badge variant="outline" className="border-emerald-600/30 text-emerald-700 dark:text-emerald-300">
                Has rule test
              </Badge>
            )}
          </div>
          {roleBrief && <p className="max-w-3xl text-sm leading-relaxed text-muted-foreground">{roleBrief}</p>}
        </div>

        <StatStrip
          size="md"
          stats={[
            { label: "LOC", value: fmt(mod.loc) },
            { label: "Classes", value: fmt(mod.classes) },
            { label: "Incoming modules", value: String(mod.fan_in_modules) },
            { label: "Outgoing modules", value: String(mod.fan_out_modules) },
            { label: "Exposure", value: `${Math.round(mod.exposure * 100)}%` },
            {
              label: "Breaks in",
              value: fmt(mod.boundary_breaks_in),
              tone: mod.boundary_breaks_in >= config.highBreaksThreshold ? "warn" : undefined,
            },
          ]}
        />
      </header>

      <div className="grid gap-x-10 gap-y-8 border-t border-border pt-8 lg:grid-cols-[18rem_minmax(0,1fr)]">
        <aside className="flex min-w-0 flex-col gap-3 lg:sticky lg:top-20 lg:max-h-[calc(100vh-6rem)] lg:self-start">
          <SubHeading count={filteredFindings.length === moduleFindings.length ? moduleFindings.length : `${filteredFindings.length}/${moduleFindings.length}`}>
            Findings
            <MockRankingBadge report={report} />
          </SubHeading>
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
                        setSelectedFindingId(f.id)
                        document.getElementById("finding-detail")?.scrollIntoView({ behavior: "smooth", block: "start" })
                      }}
                      className={cn(
                        "flex w-full items-baseline gap-2 rounded-md px-2 py-1.5 text-left text-sm transition-colors",
                        active ? "bg-accent text-accent-foreground" : "text-foreground hover:bg-muted/70",
                      )}
                    >
                      <span className="w-8 shrink-0 font-mono text-xs text-muted-foreground">{f.rank ?? ""}</span>
                      <span className="min-w-0 flex-1 truncate">{f.entity.name}</span>
                      {config.dimensionFilter === "all" && f.dimension !== "coupling" && (
                        <DimensionPill d={f.dimension} className="shrink-0" />
                      )}
                    </button>
                  </li>
                )
              })}
            </ul>
          )}
        </aside>

        <section id="finding-detail" aria-label="Selected finding" className="min-w-0 scroll-mt-24">
          {activeFinding ? (
            <FindingDetail key={activeFinding.id} finding={activeFinding} judgedTop={report.receipt.judged} />
          ) : (
            <p className="text-sm text-muted-foreground">No finding selected.</p>
          )}
        </section>
      </div>

      <section className="flex flex-col gap-4 border-t border-border pt-8">
        <SubHeading>Dependencies</SubHeading>
        <Tabs defaultValue="incoming" className="gap-4">
          <TabsList>
            <TabsTrigger value="incoming" className="text-xs">
              Incoming <span className="font-mono text-muted-foreground">{incoming.length}</span>
            </TabsTrigger>
            <TabsTrigger value="outgoing" className="text-xs">
              Outgoing <span className="font-mono text-muted-foreground">{outgoing.length}</span>
            </TabsTrigger>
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
            <TableCell className="pr-0 text-right text-xs">
              {c.back ? <span className="text-rose-600 dark:text-rose-400">yes</span> : <span className="text-muted-foreground">–</span>}
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  )
}
