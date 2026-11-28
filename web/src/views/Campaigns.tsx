import { BlurFade } from "@/components/ui/blur-fade"
import { Pill } from "@/components/Pills"
import { fmt } from "@/lib/format"
import type { Report } from "@/types"

export function Campaigns({ report, onModule }: { report: Report; onModule: (m: string) => void }) {
  const max = report.campaigns[0]?.violations ?? 1
  return (
    <div className="flex flex-col gap-4">
      <p className="max-w-3xl text-zinc-400">
        {fmt(report.counts.boundary_breaks)} imports bypass another module's <code className="text-zinc-200">api</code>,{" "}
        <code className="text-zinc-200">domain</code> or <code className="text-zinc-200">dto</code> packages (Artemis' own ArchUnit
        rule). Rolled up by the module they reach into, they become {report.campaigns.length} campaigns.
      </p>
      <div className="grid gap-3 md:grid-cols-2 2xl:grid-cols-3">
        {report.campaigns.map((c, i) => (
          <BlurFade key={c.id} delay={Math.min(i, 12) * 0.03} inView>
            <button
              onClick={() => onModule(c.target_module)}
              className="flex h-full w-full flex-col gap-3 rounded-2xl border border-white/10 bg-zinc-900/40 p-5 text-left transition-colors hover:border-white/25"
            >
              <div className="flex items-start justify-between gap-3">
                <h3 className="text-lg font-medium">{c.title}</h3>
                <span className="font-mono text-2xl text-zinc-100">{fmt(c.violations)}</span>
              </div>
              <div className="h-1.5 overflow-hidden rounded-full bg-white/5">
                <div className="h-full rounded-full bg-gradient-to-r from-indigo-500 to-rose-400" style={{ width: `${(c.violations / max) * 100}%` }} />
              </div>
              <div className="flex flex-wrap items-center gap-2 text-sm text-zinc-400">
                {c.enforced ? (
                  <Pill className="bg-emerald-500/15 text-emerald-300">rule test</Pill>
                ) : (
                  <Pill className="bg-rose-500/15 text-rose-300">no rule test</Pill>
                )}
                from {c.source_modules} modules
              </div>
              <p className="text-sm text-zinc-500">
                Top importers: {c.top_sources.map(([m, n]) => `${m} ${n}`).join(", ")}
              </p>
              <p className="text-sm text-zinc-500">
                Most-imported internals: {c.top_targets.slice(0, 3).map(([t, n]) => `${t.split(".").pop()} ${n}`).join(", ")}
              </p>
            </button>
          </BlurFade>
        ))}
      </div>
    </div>
  )
}
