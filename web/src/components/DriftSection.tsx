import { useEffect, useState } from "react"

import { AI_CUTOFF, driftSince, type Direction, type DriftSummary, type MetricDrift } from "@/lib/drift"
import { fmt } from "@/lib/format"
import { loadTimeline } from "@/lib/timeline"
import { cn } from "@/lib/utils"

const WORSE = "text-rose-700 dark:text-rose-300"
const DIR_STYLE: Record<Direction, string> = { better: "text-foreground", worse: WORSE, same: "text-muted-foreground" }
const VERDICT: Record<DriftSummary["verdict"], string> = {
  better: "Better since March 2025",
  worse: "Worse since March 2025",
  mixed: "Mixed since March 2025",
  same: "About the same since March 2025",
}

/** Bonus: is the codebase better or worse since AI coding took off (March 2025)? Read from the repo's timeline. */
export function DriftSection({ repo }: { repo: string }) {
  const [state, setState] = useState<{ repo: string; drift: DriftSummary | null; hasTimeline: boolean } | null>(null)

  useEffect(() => {
    let active = true
    loadTimeline(repo).then((tl) => {
      if (active) setState({ repo, drift: tl ? driftSince(tl) : null, hasTimeline: !!tl })
    })
    return () => {
      active = false
    }
  }, [repo])

  if (!state || state.repo !== repo) return null
  const d = state.drift
  const day = (s: string) => s.slice(0, 10)

  const list = (xs: string[], n = 4) => xs.slice(0, n).join(", ") + (xs.length > n ? ` and ${xs.length - n} more` : "")
  const fmtUnit = (m: MetricDrift, x: number) => (m.unit === "share" ? `${(x * 100).toFixed(1)}%` : m.unit === "q" ? x.toFixed(2) : fmt(x))
  const healthy = d
    ? d.metrics.find((m) => m.key === "modularity_q")?.dir !== "worse" && d.modulesAdded.length > 0
    : false

  return (
    <section aria-labelledby="drift" className="flex flex-col gap-4 border-t border-border pt-8 print:break-before-auto">
      <div className="flex flex-col gap-1">
        <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
          <h2 id="drift" className="text-xl font-semibold tracking-tight text-heading">
            Better or worse after AI?
          </h2>
          {d && (
            <span className={cn("text-sm font-semibold", d.verdict === "worse" ? WORSE : "text-foreground")}>
              {VERDICT[d.verdict]}
            </span>
          )}
        </div>
        {d && (
          <p className="flex flex-wrap gap-x-4 gap-y-1 text-sm text-muted-foreground">
            <span className="font-mono text-foreground/80">
              {day(d.before.committed_at)} → {day(d.after.committed_at)}
            </span>
            <span>
              modules <span className="font-mono text-foreground/80">{fmt(d.growth.modules[0])} → {fmt(d.growth.modules[1])}</span>
            </span>
            <span>
              LOC <span className="font-mono text-foreground/80">{fmt(d.growth.loc[0])} → {fmt(d.growth.loc[1])}</span>
            </span>
            {d.commitRate && (
              <span>
                commits / 30 days{" "}
                <span className="font-mono text-foreground/80">
                  {d.commitRate.before.toFixed(0)} → {d.commitRate.after.toFixed(0)}
                </span>
              </span>
            )}
          </p>
        )}
      </div>

      {!d ? (
        <p className="text-sm text-muted-foreground">
          {state.hasTimeline
            ? `The timeline has no point before ${AI_CUTOFF}. Build it with a range that starts earlier (Runs → Timeline).`
            : `No timeline for ${repo} yet. Build one on the Runs page with a range that starts before ${AI_CUTOFF}.`}
        </p>
      ) : (
        <div className="grid gap-x-10 gap-y-8 text-sm lg:grid-cols-[minmax(0,1fr)_16rem]">
          <div className="flex min-w-0 flex-col gap-2">
            <h3 className="text-base font-semibold text-heading">Architectural drift</h3>
            <table className="w-full border-collapse">
              <thead>
                <tr className="border-b border-border text-xs text-muted-foreground">
                  <th className="py-1.5 pr-3 text-left font-normal">Share of the system</th>
                  <th className="px-3 py-1.5 text-right font-normal">Before</th>
                  <th className="px-3 py-1.5 text-right font-normal">After</th>
                  <th className="py-1.5 pl-3 text-right font-normal">Change</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {d.metrics.map((m) => (
                  <tr key={m.key}>
                    <td className="py-2 pr-3 text-foreground">{m.label}</td>
                    <td className="px-3 py-2 text-right font-mono text-muted-foreground tabular-nums">{fmtUnit(m, m.before)}</td>
                    <td className="px-3 py-2 text-right font-mono text-foreground tabular-nums">{fmtUnit(m, m.after)}</td>
                    <td className={cn("py-2 pl-3 text-right text-xs font-medium whitespace-nowrap", DIR_STYLE[m.dir])}>{m.dir}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="text-xs leading-relaxed text-muted-foreground">
              {[
                d.cyclesAdded.length > 0 && `${d.cyclesAdded.length} new dependency cycle${d.cyclesAdded.length === 1 ? "" : "s"}.`,
                d.cyclesRemoved.length > 0 && `${d.cyclesRemoved.length} cycle${d.cyclesRemoved.length === 1 ? "" : "s"} resolved.`,
                d.modulesAdded.length > 0 &&
                  `New modules: ${list(d.modulesAdded)}.`,
                d.modulesRemoved.length > 0 && `Removed: ${list(d.modulesRemoved)}.`,
                healthy
                  ? "Modules stayed as cleanly separated as before: healthy restructuring."
                  : "Growth alone does not count as worse; structure is compared as shares of the system.",
              ]
                .filter(Boolean)
                .join(" ")}
            </p>
          </div>

          <div className="flex min-w-0 flex-col gap-2">
            <h3 className="text-base font-semibold text-heading">Emerging hotspots</h3>
            {d.hotspots.length === 0 ? (
              <p className="text-muted-foreground">No module's churn grew between the two points.</p>
            ) : (
              <table className="w-full border-collapse">
                <thead>
                  <tr className="border-b border-border text-xs text-muted-foreground">
                    <th className="py-1.5 pr-3 text-left font-normal">Module</th>
                    <th className="py-1.5 pl-3 text-right font-normal">Churn</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {d.hotspots.map((h) => (
                    <tr key={h.module}>
                      <td className="py-2 pr-3 text-foreground">{h.module}</td>
                      <td className="py-2 pl-3 text-right font-mono whitespace-nowrap tabular-nums">
                        <span className="text-muted-foreground">{h.before.toFixed(1)} → </span>
                        <span className={WORSE}>{h.after.toFixed(1)}</span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </div>
      )}
    </section>
  )
}
