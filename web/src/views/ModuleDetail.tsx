import { useMemo, useState } from "react"
import { AnimatePresence, motion } from "motion/react"
import { AlertTriangle, ArrowDownLeft, ArrowLeft, ArrowUpRight, Sparkles } from "lucide-react"

import { FindingDetail } from "@/components/FindingDetail"
import { DimensionPill, Pill, TacticPill } from "@/components/Pills"
import { MagicCard } from "@/components/ui/magic-card"
import { moduleAlerts } from "@/lib/config"
import { fmt } from "@/lib/format"
import { cn } from "@/lib/utils"
import type { Module, Report, UiConfig } from "@/types"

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

  const [selectedFindingId, setSelectedFindingId] = useState<string | null>(initialFindingId)

  if (!mod) {
    return (
      <div className="flex flex-col items-start gap-4">
        <button onClick={onBack} className="inline-flex items-center gap-1.5 text-sm text-zinc-400 hover:text-zinc-100">
          <ArrowLeft className="size-4" /> Back to {backLabel}
        </button>
        <p className="text-zinc-400">Module &ldquo;{moduleName}&rdquo; was not found in this report.</p>
      </div>
    )
  }

  const alerts = moduleAlerts(mod, config)
  const activeFinding = moduleFindings.find((f) => f.id === selectedFindingId) ?? moduleFindings[0] ?? null
  const roleBrief = report.module_roles[mod.id]

  return (
    <div className="flex flex-col gap-8">
      {/* Breadcrumb + Module Header */}
      <div className="flex flex-col gap-4">
        <button
          onClick={onBack}
          className="inline-flex w-fit items-center gap-1.5 rounded-full border border-white/10 bg-white/[0.03] px-3 py-1 text-sm text-zinc-300 transition-colors hover:border-white/20 hover:text-zinc-100"
        >
          <ArrowLeft className="size-3.5" />
          Back to {backLabel}
        </button>

        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="text-3xl font-semibold tracking-tight md:text-4xl">{mod.name}</h1>
              <Pill className="bg-white/10 text-zinc-200">Layer L{mod.layer}</Pill>
              {mod.deployable_unit && <Pill className="bg-indigo-500/15 text-indigo-300">{mod.deployable_unit}</Pill>}
              {mod.in_largest_scc && <Pill className="bg-rose-500/15 text-rose-300">in largest cycle</Pill>}
              {mod.has_rule_test ? (
                <Pill className="bg-emerald-500/15 text-emerald-300">rule test</Pill>
              ) : (
                <Pill className="bg-zinc-500/15 text-zinc-400">no rule test</Pill>
              )}
            </div>
            {alerts.length > 0 && (
              <div className="mt-2.5 flex flex-wrap items-center gap-2">
                {alerts.map((a) => (
                  <span
                    key={a}
                    className="inline-flex items-center gap-1 rounded-md bg-amber-500/15 px-2 py-0.5 font-mono text-xs text-amber-300"
                  >
                    <AlertTriangle className="size-3" />
                    {a}
                  </span>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>

      {/* LLM Brief + Module Facts */}
      <div className="grid gap-6 xl:grid-cols-[1.2fr_1fr]">
        <MagicCard className="rounded-2xl" gradientColor="#27272a">
          <div className="flex h-full flex-col gap-3 p-6">
            <div className="flex items-center gap-2">
              <Sparkles className="size-4 text-violet-300" />
              <h2 className="text-xs font-medium uppercase tracking-widest text-violet-300">LLM Module Brief</h2>
            </div>
            <p className="text-base leading-relaxed text-zinc-200">
              {roleBrief ?? (
                <span className="text-zinc-500">
                  No verified LLM brief for this module yet. Run <code className="text-zinc-300">faultline explain</code> to generate it.
                </span>
              )}
            </p>
            {mod.top_classes.length > 0 && (
              <div className="mt-auto pt-3">
                <p className="mb-2 text-[11px] font-medium uppercase tracking-widest text-zinc-500">Key classes</p>
                <div className="flex flex-wrap gap-1.5">
                  {mod.top_classes.slice(0, 8).map((cls) => (
                    <span key={cls} className="rounded-md bg-white/[0.05] px-2 py-0.5 font-mono text-xs text-zinc-300">
                      {cls}
                    </span>
                  ))}
                </div>
              </div>
            )}
          </div>
        </MagicCard>

        <dl className="grid grid-cols-2 gap-3 sm:grid-cols-3">
          <StatCard label="Lines of code" value={fmt(mod.loc)} />
          <StatCard label="Classes" value={fmt(mod.classes)} />
          <StatCard label="Imported by" value={`${mod.fan_in_modules} modules`} />
          <StatCard label="Imports" value={`${mod.fan_out_modules} modules`} />
          <StatCard label="Exposure" value={`${Math.round(mod.exposure * 100)}%`} warn={Math.round(mod.exposure * 100) >= config.highExposureThreshold} />
          <StatCard label="Boundary breaks in" value={fmt(mod.boundary_breaks_in)} warn={mod.boundary_breaks_in >= config.highBreaksThreshold} />
        </dl>
      </div>

      {/* Incoming & Outgoing Connections */}
      <section className="grid gap-6 lg:grid-cols-2">
        <ConnectionList
          title={`Incoming connections (${incoming.length})`}
          subtitle={`Modules that import ${mod.name}`}
          icon={ArrowDownLeft}
          items={incoming}
          direction="in"
          onSelectModule={onSelectModule}
        />
        <ConnectionList
          title={`Outgoing connections (${outgoing.length})`}
          subtitle={`Modules imported by ${mod.name}`}
          icon={ArrowUpRight}
          items={outgoing}
          direction="out"
          onSelectModule={onSelectModule}
        />
      </section>

      {/* Findings touching this module */}
      <section className="flex flex-col gap-4">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 className="text-sm font-medium uppercase tracking-widest text-zinc-400">
            Findings touching {mod.name} ({moduleFindings.length})
          </h2>
          {config.dimensionFilter !== "all" && (
            <span className="text-xs text-zinc-500">Filtered to dimension: {config.dimensionFilter} (change in Config)</span>
          )}
        </div>

        {moduleFindings.length === 0 ? (
          <p className="rounded-2xl border border-dashed border-white/10 p-6 text-sm text-zinc-500">
            No findings recorded for this module under the active filters.
          </p>
        ) : (
          <div className="grid gap-6 lg:grid-cols-[320px_1fr]">
            <ul className="flex max-h-[680px] flex-col gap-1 overflow-y-auto pr-1">
              {moduleFindings.map((f) => (
                <li key={f.id}>
                  <button
                    onClick={() => setSelectedFindingId(f.id)}
                    className={cn(
                      "relative w-full rounded-xl px-3 py-2.5 text-left transition-colors",
                      f.id === activeFinding?.id ? "bg-white/[0.08]" : "hover:bg-white/[0.04]",
                    )}
                  >
                    {f.id === activeFinding?.id && (
                      <motion.span layoutId="module-finding-marker" className="absolute inset-y-2 left-0 w-0.5 rounded-full bg-indigo-400" />
                    )}
                    <span className="flex items-baseline justify-between gap-2">
                      <span className="truncate font-medium text-zinc-100">
                        {f.rank !== undefined && <span className="mr-1.5 font-mono text-zinc-500">#{f.rank}</span>}
                        {f.entity.name}
                      </span>
                      {f.score !== undefined && <span className="font-mono text-xs text-zinc-500">{f.score.toFixed(4)}</span>}
                    </span>
                    <span className="mt-1 flex flex-wrap items-center gap-1.5 text-xs text-zinc-500">
                      <DimensionPill d={f.dimension} />
                      {f.judgment && <TacticPill j={f.judgment} />}
                    </span>
                  </button>
                </li>
              ))}
            </ul>

            <AnimatePresence mode="wait">
              {activeFinding && (
                <motion.div
                  key={activeFinding.id}
                  initial={{ opacity: 0, y: 6 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={{ opacity: 0, y: -6 }}
                  transition={{ duration: 0.16 }}
                >
                  <FindingDetail finding={activeFinding} judgedTop={report.receipt.judged} />
                </motion.div>
              )}
            </AnimatePresence>
          </div>
        )}
      </section>
    </div>
  )
}

function StatCard({ label, value, warn }: { label: string; value: string; warn?: boolean }) {
  return (
    <div className={cn("flex flex-col justify-between rounded-2xl border p-4", warn ? "border-amber-500/30 bg-amber-500/[0.05]" : "border-white/10 bg-zinc-900/40")}>
      <dt className="text-xs text-zinc-500">{label}</dt>
      <dd className={cn("mt-2 font-mono text-2xl font-semibold", warn ? "text-amber-300" : "text-zinc-100")}>{value}</dd>
    </div>
  )
}

function ConnectionList({
  title,
  subtitle,
  icon: Icon,
  items,
  direction,
  onSelectModule,
}: {
  title: string
  subtitle: string
  icon: React.ComponentType<{ className?: string }>
  items: Conn[]
  direction: "in" | "out"
  onSelectModule: (name: string) => void
}) {
  return (
    <div className="flex flex-col gap-3 rounded-2xl border border-white/10 bg-zinc-900/40 p-5">
      <div className="flex items-center justify-between gap-2">
        <div>
          <h3 className="flex items-center gap-2 text-sm font-medium text-zinc-100">
            <Icon className={cn("size-4", direction === "in" ? "text-indigo-400" : "text-emerald-400")} />
            {title}
          </h3>
          <p className="text-xs text-zinc-500">{subtitle}</p>
        </div>
      </div>

      {items.length === 0 ? (
        <p className="py-4 text-sm text-zinc-500">None</p>
      ) : (
        <ul className="flex max-h-[300px] flex-col gap-1 overflow-y-auto pr-1">
          {items.map((c) => (
            <li key={c.other}>
              <button
                onClick={() => onSelectModule(c.other)}
                className="flex w-full items-center justify-between gap-3 rounded-xl px-3 py-2 text-left text-sm transition-colors hover:bg-white/[0.06]"
              >
                <span className="flex min-w-0 items-center gap-2">
                  <span className="truncate font-medium text-zinc-200">{c.other}</span>
                  {c.back && <Pill className="bg-rose-500/15 text-rose-300">back-edge</Pill>}
                  {c.breaks > 0 && <Pill className="bg-amber-500/15 text-amber-300">{c.breaks} breaks</Pill>}
                </span>
                <span className="shrink-0 font-mono text-xs text-zinc-400">{fmt(c.weight)} imports</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
