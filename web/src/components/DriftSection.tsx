import { useEffect, useState } from "react"
import { ArrowDownRight, ArrowRight, ArrowUpRight, History } from "lucide-react"

import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { AI_CUTOFF, driftSince, type Direction, type DriftSummary } from "@/lib/drift"
import { fmt } from "@/lib/format"
import { loadTimeline } from "@/lib/timeline"
import { cn } from "@/lib/utils"

const DIR_STYLE: Record<Direction, string> = {
  better: "text-emerald-700 dark:text-emerald-400",
  worse: "text-rose-700 dark:text-rose-300",
  same: "text-muted-foreground",
}
const DIR_ICON = { better: ArrowDownRight, worse: ArrowUpRight, same: ArrowRight }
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

  return (
    <section aria-labelledby="drift" className="flex flex-col gap-3 print:break-before-auto">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 id="drift" className="flex items-center gap-2 text-xl font-semibold tracking-tight text-heading">
          <History className="size-5" /> Better or worse after AI?
        </h2>
        {d && (
          <span className={cn("text-sm font-semibold", d.verdict === "worse" ? DIR_STYLE.worse : d.verdict === "better" ? DIR_STYLE.better : "text-foreground")}>
            {VERDICT[d.verdict]}
          </span>
        )}
      </div>
      {!d ? (
        <p className="rounded-lg border border-dashed border-border px-4 py-5 text-sm text-muted-foreground">
          {state.hasTimeline
            ? `The timeline has no point before ${AI_CUTOFF}. Build it with a range that starts earlier (Runs → Timeline).`
            : `No timeline for ${repo} yet. Build one on the Runs page with a range that starts before ${AI_CUTOFF}.`}
        </p>
      ) : (
        <Card className="gap-4 py-5">
          <CardHeader className="px-5">
            <CardTitle className="text-heading">
              {day(d.before.committed_at)} → {day(d.after.committed_at)}
            </CardTitle>
            <CardDescription>
              The last analysed commit before March 2025 against the newest one. The code grew from{" "}
              {fmt(d.growth.modules[0])} to {fmt(d.growth.modules[1])} modules and {fmt(d.growth.loc[0])} to{" "}
              {fmt(d.growth.loc[1])} lines; growth alone is not counted as worse, so the structure is compared as
              shares of the system's size.
            </CardDescription>
          </CardHeader>
          <CardContent className="flex flex-col gap-5 px-5 text-sm">
            <div className="flex flex-col gap-1.5">
              <h3 className="text-xs font-semibold tracking-wide text-heading uppercase">Architectural drift</h3>
              <ul className="flex flex-col divide-y divide-border">
                {d.metrics.map((m) => {
                  const Icon = DIR_ICON[m.dir]
                  return (
                    <li key={m.key} className="flex items-center justify-between gap-3 py-1.5">
                      <span className="text-foreground">{m.label}</span>
                      <span className={cn("inline-flex shrink-0 items-center gap-1 font-mono text-xs", DIR_STYLE[m.dir])}>
                        {m.note} <Icon className="size-3.5" /> {m.dir}
                      </span>
                    </li>
                  )
                })}
              </ul>
              {(d.cyclesAdded.length > 0 || d.cyclesRemoved.length > 0 || d.modulesAdded.length > 0) && (
                <p className="text-xs leading-relaxed text-muted-foreground">
                  {d.cyclesAdded.length > 0 && `${d.cyclesAdded.length} new dependency cycle(s). `}
                  {d.cyclesRemoved.length > 0 && `${d.cyclesRemoved.length} cycle(s) resolved. `}
                  {d.modulesAdded.length > 0 && `New modules: ${d.modulesAdded.slice(0, 8).join(", ")}${d.modulesAdded.length > 8 ? "…" : ""}. `}
                  {d.modulesRemoved.length > 0 && `Removed: ${d.modulesRemoved.slice(0, 8).join(", ")}. `}
                </p>
              )}
              <p className="text-xs leading-relaxed text-muted-foreground">
                Drift isn't automatically bad:{" "}
                {d.metrics.find((m) => m.key === "modularity_q")?.dir !== "worse" && d.modulesAdded.length > 0
                  ? "new modules arrived while the modules stayed as cleanly separated as before, which reads as healthy restructuring."
                  : "a change only counts as worse here when a larger share of the system is caught in cycles, upward or stable-to-volatile dependencies, or reached by a change."}
              </p>
            </div>

            <div className="flex flex-col gap-1.5">
              <h3 className="text-xs font-semibold tracking-wide text-heading uppercase">Emerging hotspots</h3>
              {d.hotspots.length === 0 ? (
                <p className="text-muted-foreground">No module's churn grew between the two points.</p>
              ) : (
                <ul className="flex flex-col divide-y divide-border">
                  {d.hotspots.map((h) => (
                    <li key={h.module} className="flex items-center justify-between gap-3 py-1.5">
                      <span className="text-foreground">{h.module}</span>
                      <span className="font-mono text-xs text-rose-700 dark:text-rose-300">
                        churn {h.before.toFixed(1)} → {h.after.toFixed(1)}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </div>

            {d.commitRate && (
              <div className="flex flex-col gap-1.5">
                <h3 className="text-xs font-semibold tracking-wide text-heading uppercase">AI-era change rate</h3>
                <p className="text-foreground">
                  {d.commitRate.before.toFixed(0)} → {d.commitRate.after.toFixed(0)} commits per 30 days
                </p>
                <p className="text-xs text-muted-foreground">
                  The repository does not record which code was AI-generated. The change rate, together with the hotspots
                  above, is what can be measured: more change concentrated in fewer modules is where AI-era risk would
                  show.
                </p>
              </div>
            )}
          </CardContent>
        </Card>
      )}
    </section>
  )
}
