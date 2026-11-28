import { ArrowRight, GitBranch, Layers, Repeat, ShieldAlert, Sparkles } from "lucide-react"

import { BentoGrid } from "@/components/ui/bento-grid"
import { BlurFade } from "@/components/ui/blur-fade"
import { DotPattern } from "@/components/ui/dot-pattern"
import { GlowingEffect } from "@/components/ui/glowing-effect"
import { MagicCard } from "@/components/ui/magic-card"
import { NumberTicker } from "@/components/ui/number-ticker"
import { Spotlight } from "@/components/ui/spotlight-new"
import { DimensionPill, TacticPill } from "@/components/Pills"
import { cn } from "@/lib/utils"
import { fmt } from "@/lib/format"
import type { Report } from "@/types"
import type { View } from "@/App"

interface Props {
  report: Report
  onFinding: (id: string) => void
  onModule: (name: string) => void
  onView: (v: View) => void
}

export function Overview({ report, onFinding, onModule, onView }: Props) {
  const c = report.counts
  const top = report.findings.slice(0, 5)
  const camps = report.campaigns.slice(0, 5)
  const maxCamp = camps[0]?.violations ?? 1
  const breakShare = c.boundary_breaks / c.cross_module_imports

  const stats = [
    { label: "modules", value: c.modules, icon: Layers, note: `${fmt(c.java_main_files)} Java files · ${fmt(c.ts_files)} TS files` },
    { label: "modules in one dependency cycle", value: c.largest_scc, icon: Repeat, note: "cycle membership means nothing; leverage does", danger: true },
    { label: "cross-module imports break the api/domain/dto rule", value: c.boundary_breaks, icon: ShieldAlert, note: `${(breakShare * 100).toFixed(0)}% of ${fmt(c.cross_module_imports)}`, danger: true },
    { label: "upward back-edges (feedback arc set)", value: c.back_edges, icon: GitBranch, note: "the imports to cut first" },
  ]

  return (
    <div className="flex flex-col gap-10">
      <section className="relative overflow-hidden rounded-3xl border border-white/10 bg-zinc-900/40 px-8 py-12">
        <Spotlight />
        <DotPattern className="[mask-image:radial-gradient(600px_circle_at_center,white,transparent)] opacity-40" />
        <BlurFade delay={0.05} inView>
          <p className="font-mono text-sm text-indigo-300">ls1intum/{report.repo.name} · develop · {report.repo.committed_at.slice(0, 10)}</p>
          <h1 className="mt-3 max-w-4xl text-4xl font-semibold leading-tight tracking-tight md:text-5xl">
            {fmt(report.counts.findings)} entities show converging evidence.{" "}
            <span className="text-zinc-400">These five matter most.</span>
          </h1>
          <p className="mt-4 max-w-3xl text-lg text-zinc-400">
            Static facts from tree-sitter, lizard and git are fused per entity and ranked by a fixed formula. The LLM only
            explains the top findings, and every citation is checked against the code it was shown.
          </p>
        </BlurFade>
      </section>

      <BentoGrid className="auto-rows-auto grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-4">
        {stats.map((s, i) => (
          <BlurFade key={s.label} delay={0.1 + i * 0.05} inView>
            <MagicCard className="h-full rounded-2xl" gradientColor="#27272a">
              <div className="flex h-full flex-col gap-3 p-6">
                <s.icon className={cn("size-6", s.danger ? "text-rose-400" : "text-indigo-300")} />
                <NumberTicker
                  value={s.value}
                  className={cn("text-6xl font-semibold tracking-tight", s.danger ? "text-rose-400 dark:text-rose-400" : "text-zinc-50 dark:text-zinc-50")}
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
          <SectionHead title="Top findings" action="All findings" onAction={() => onView("findings")} />
          <ul className="flex flex-col gap-3">
            {top.map((f, i) => (
              <BlurFade key={f.id} delay={0.15 + i * 0.05} inView>
                <li className="relative rounded-2xl border border-white/10 p-px">
                  <GlowingEffect spread={40} glow disabled={false} proximity={64} inactiveZone={0.01} borderWidth={2} />
                  <button
                    onClick={() => onFinding(f.id)}
                    className="relative grid w-full grid-cols-[3rem_1fr_auto] items-center gap-4 rounded-2xl bg-zinc-950 px-5 py-4 text-left"
                  >
                    <span className="grid size-10 place-items-center rounded-full bg-zinc-100 text-lg font-semibold text-zinc-950">
                      {f.rank}
                    </span>
                    <span className="min-w-0">
                      <span className="block truncate text-lg font-medium">{f.entity.name}</span>
                      <span className="mt-1 flex flex-wrap items-center gap-2 text-sm text-zinc-400">
                        <DimensionPill d={f.dimension} />
                        {f.convergence} converging facts · {f.entity.module}
                        {f.judgment && <TacticPill j={f.judgment} />}
                      </span>
                    </span>
                    <span className="font-mono text-lg text-zinc-300">{f.score.toFixed(4)}</span>
                  </button>
                </li>
              </BlurFade>
            ))}
          </ul>
        </section>

        <section>
          <SectionHead title="Campaigns" action="All campaigns" onAction={() => onView("campaigns")} />
          <div className="flex flex-col gap-2 rounded-2xl border border-white/10 bg-zinc-900/40 p-5">
            <p className="mb-2 text-sm text-zinc-400">
              {fmt(c.boundary_breaks)} rule breaks, rolled up by the module they reach into.
            </p>
            {camps.map((k) => (
              <button key={k.id} onClick={() => onModule(k.target_module)} className="group text-left">
                <div className="flex items-baseline justify-between gap-3">
                  <span className="text-base group-hover:text-indigo-300">{k.title}</span>
                  <span className="font-mono text-zinc-300">{fmt(k.violations)}</span>
                </div>
                <div className="mt-1.5 h-2 overflow-hidden rounded-full bg-white/5">
                  <div className="h-full rounded-full bg-gradient-to-r from-indigo-500 to-rose-400" style={{ width: `${(k.violations / maxCamp) * 100}%` }} />
                </div>
                <p className="mt-1 text-xs text-zinc-500">
                  from {k.source_modules} modules · {k.enforced ? "has an ArchUnit rule test" : "no rule test"}
                </p>
              </button>
            ))}
          </div>
          <div className="mt-4 flex items-start gap-3 rounded-2xl border border-white/10 bg-zinc-900/40 p-5 text-sm text-zinc-400">
            <Sparkles className="mt-0.5 size-4 shrink-0 text-indigo-300" />
            <p>
              Run it again: <code className="text-zinc-200">faultline analyze</code> produces the same{" "}
              <code className="text-zinc-200">analysis.json</code> byte for byte (sha256{" "}
              <code className="text-zinc-200">{report.analysis.sha256.slice(0, 16)}…</code>), and a second{" "}
              <code className="text-zinc-200">explain</code> makes zero LLM calls.
            </p>
          </div>
        </section>
      </div>
    </div>
  )
}

export function SectionHead({ title, action, onAction }: { title: string; action?: string; onAction?: () => void }) {
  return (
    <div className="mb-3 flex items-baseline justify-between">
      <h2 className="text-sm font-medium uppercase tracking-widest text-zinc-500">{title}</h2>
      {action && (
        <button onClick={onAction} className="flex items-center gap-1 text-sm text-zinc-400 hover:text-zinc-100">
          {action} <ArrowRight className="size-3.5" />
        </button>
      )}
    </div>
  )
}
