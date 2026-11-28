import { ArrowRight, GitBranch, Layers, Repeat, ShieldAlert, Sparkles } from "lucide-react"

import { DimensionPill, TacticPill } from "@/components/Pills"
import { BentoGrid } from "@/components/ui/bento-grid"
import { BlurFade } from "@/components/ui/blur-fade"
import { DotPattern } from "@/components/ui/dot-pattern"
import { GlowingEffect } from "@/components/ui/glowing-effect"
import { MagicCard } from "@/components/ui/magic-card"
import { NumberTicker } from "@/components/ui/number-ticker"
import { Spotlight } from "@/components/ui/spotlight-new"
import { fmt } from "@/lib/format"
import { cn } from "@/lib/utils"
import type { Report, UiConfig } from "@/types"

interface Props {
  report: Report
  config: UiConfig
  onSelectModule: (name: string, findingId?: string) => void
  onOpenGraph: () => void
}

export function GlobalKpis({ report, config, onSelectModule, onOpenGraph }: Props) {
  const c = report.counts
  const top = report.findings
    .filter((f) => config.dimensionFilter === "all" || f.dimension === config.dimensionFilter)
    .slice(0, 6)
  const camps = report.campaigns.slice(0, 6)
  const maxCamp = camps[0]?.violations ?? 1
  const breakShare = c.cross_module_imports > 0 ? c.boundary_breaks / c.cross_module_imports : 0

  const kpis = [
    {
      label: "System modules",
      value: c.modules,
      icon: Layers,
      note: `${fmt(c.java_main_files)} Java files · ${fmt(c.ts_files)} TS files`,
    },
    {
      label: "Modules in largest cycle",
      value: c.largest_scc,
      icon: Repeat,
      note: `${Math.round((c.largest_scc / Math.max(1, c.modules)) * 100)}% of system modules`,
      danger: true,
    },
    {
      label: "Boundary-breaking imports",
      value: c.boundary_breaks,
      icon: ShieldAlert,
      note: `${(breakShare * 100).toFixed(0)}% of ${fmt(c.cross_module_imports)} cross-module imports`,
      danger: true,
    },
    {
      label: "Upward back-edges",
      value: c.back_edges,
      icon: GitBranch,
      note: "Feedback arc set · cheapest cycle cuts",
    },
  ]

  return (
    <div className="flex flex-col gap-10">
      <section className="relative overflow-hidden rounded-3xl border border-white/10 bg-zinc-900/40 px-8 py-10">
        <Spotlight />
        <DotPattern className="[mask-image:radial-gradient(600px_circle_at_center,white,transparent)] opacity-40" />
        <BlurFade delay={0.04} inView>
          <p className="font-mono text-sm text-indigo-300">
            {report.repo.name} · {report.repo.sha.slice(0, 10)} · {report.repo.committed_at.slice(0, 10)}
          </p>
          <h1 className="mt-3 max-w-4xl text-3xl font-semibold leading-tight tracking-tight md:text-5xl">
            Global repository health &amp; architectural KPIs
          </h1>
          <p className="mt-3 max-w-3xl text-base text-zinc-400">
            Deterministic measurements across {fmt(report.receipt.loc)} LOC and {c.modules} system modules. Global KPI
            definitions will expand here as the new fact pipeline lands; click any item below to drill into its module.
          </p>
        </BlurFade>
      </section>

      <BentoGrid className="auto-rows-auto grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-4">
        {kpis.map((s, i) => (
          <BlurFade key={s.label} delay={0.08 + i * 0.04} inView>
            <MagicCard className="h-full rounded-2xl" gradientColor="#27272a">
              <div className="flex h-full flex-col gap-3 p-6">
                <s.icon className={cn("size-6", s.danger ? "text-rose-400" : "text-indigo-300")} />
                <NumberTicker
                  value={s.value}
                  className={cn("text-5xl font-semibold tracking-tight", s.danger ? "text-rose-400 dark:text-rose-400" : "text-zinc-50 dark:text-zinc-50")}
                />
                <p className="text-base text-zinc-200">{s.label}</p>
                <p className="mt-auto text-sm text-zinc-500">{s.note}</p>
              </div>
            </MagicCard>
          </BlurFade>
        ))}
      </BentoGrid>

      <div className="grid gap-6 xl:grid-cols-[1.4fr_1fr]">
        <section>
          <div className="mb-3 flex items-baseline justify-between">
            <h2 className="text-sm font-medium uppercase tracking-widest text-zinc-500">Top findings</h2>
            <button onClick={onOpenGraph} className="flex items-center gap-1 text-sm text-zinc-400 hover:text-zinc-100">
              View in Graph <ArrowRight className="size-3.5" />
            </button>
          </div>
          <ul className="flex flex-col gap-3">
            {top.map((f, i) => (
              <BlurFade key={f.id} delay={0.12 + i * 0.04} inView>
                <li className="relative rounded-2xl border border-white/10 p-px">
                  <GlowingEffect spread={40} glow disabled={false} proximity={64} inactiveZone={0.01} borderWidth={2} />
                  <button
                    onClick={() => onSelectModule(f.entity.module, f.id)}
                    className="relative grid w-full grid-cols-[2.75rem_1fr_auto] items-center gap-4 rounded-2xl bg-zinc-950 px-5 py-4 text-left"
                  >
                    <span className="grid size-9 place-items-center rounded-full bg-zinc-100 text-base font-semibold text-zinc-950">
                      {f.rank ?? i + 1}
                    </span>
                    <span className="min-w-0">
                      <span className="block truncate text-base font-medium text-zinc-100">{f.entity.name}</span>
                      <span className="mt-1 flex flex-wrap items-center gap-2 text-xs text-zinc-400">
                        <DimensionPill d={f.dimension} />
                        <span>module {f.entity.module}</span>
                        {f.judgment && <TacticPill j={f.judgment} />}
                      </span>
                    </span>
                    {f.score !== undefined && <span className="font-mono text-sm text-zinc-400">{f.score.toFixed(4)}</span>}
                  </button>
                </li>
              </BlurFade>
            ))}
          </ul>
        </section>

        <section>
          <div className="mb-3 flex items-baseline justify-between">
            <h2 className="text-sm font-medium uppercase tracking-widest text-zinc-500">Boundary-break campaigns</h2>
          </div>
          <div className="flex flex-col gap-3 rounded-2xl border border-white/10 bg-zinc-900/40 p-5">
            <p className="text-sm text-zinc-400">
              {fmt(c.boundary_breaks)} rule breaks, rolled up by the target module they reach into.
            </p>
            {camps.map((k) => (
              <button key={k.id} onClick={() => onSelectModule(k.target_module)} className="group text-left">
                <div className="flex items-baseline justify-between gap-3">
                  <span className="text-sm font-medium text-zinc-200 group-hover:text-indigo-300">{k.title}</span>
                  <span className="font-mono text-sm text-zinc-300">{fmt(k.violations)}</span>
                </div>
                <div className="mt-1.5 h-2 overflow-hidden rounded-full bg-white/5">
                  <div
                    className="h-full rounded-full bg-gradient-to-r from-indigo-500 to-rose-400"
                    style={{ width: `${(k.violations / maxCamp) * 100}%` }}
                  />
                </div>
                <p className="mt-1 text-xs text-zinc-500">
                  from {k.source_modules} modules · {k.enforced ? "has rule test" : "no rule test"}
                </p>
              </button>
            ))}
          </div>

          <div className="mt-4 flex items-start gap-3 rounded-2xl border border-white/10 bg-zinc-900/40 p-5 text-sm text-zinc-400">
            <Sparkles className="mt-0.5 size-4 shrink-0 text-indigo-300" />
            <p>
              Deterministic core: <code className="text-zinc-200">analysis.json</code> sha256{" "}
              <code className="text-zinc-200">{report.analysis.sha256.slice(0, 16)}…</code>. Re-running{" "}
              <code className="text-zinc-200">faultline explain</code> hits cache with zero extra LLM calls.
            </p>
          </div>
        </section>
      </div>
    </div>
  )
}
