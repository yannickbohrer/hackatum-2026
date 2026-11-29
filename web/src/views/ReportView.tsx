import { useState } from "react"
import { ChevronDown, Network } from "lucide-react"

import { Button } from "@/components/ui/button"
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible"
import { LineRefText } from "@/components/FindingDetail"
import { RepoSummary } from "@/components/RepoSummary"
import { humanize } from "@/lib/prose"
import { dimensionLabel } from "@/lib/config"
import { codeSpans, fmt } from "@/lib/format"
import { cn } from "@/lib/utils"
import type { Fact, Finding, Report } from "@/types"

const FIX_FIRST = 5
const LANG_NAMES: Record<string, string> = { java: "Java", ts: "TypeScript", js: "JavaScript", php: "PHP", ruby: "Ruby" }

const pct = (x: number) => `${Math.round(x * 100)}%`
/** A fact as a short clause, for the one-sentence summary of a finding (deterministic, from the facts only). */
const FACT_PHRASE: Record<string, (f: Fact) => string> = {
  fan_in_modules: (f) => `imported by ${fmt(f.value)} other modules`,
  fan_out_modules: (f) => `imports from ${fmt(f.value)} other modules`,
  churn: (f) => {
    const e = (f.evidence?.[0] ?? {}) as { commits?: number; fix_commits?: number }
    return e.commits != null ? `changed in ${fmt(e.commits)} commits (${e.fix_commits ?? 0} fixes)` : f.label
  },
  complexity: (f) => `cyclomatic complexity ${fmt(f.value)}`,
  worst_fn_ccn: (f) => `its most complex function scores ${fmt(f.value)}`,
  exposure: (f) => `${pct(f.value)} of its classes are used by other modules`,
  fix_commits: (f) => `${fmt(f.value)} bug-fix commits`,
  back_edge_imports: (f) => `${fmt(f.value)} imports point upward against the layering`,
  back_edge_weight: (f) => `${fmt(f.value)} imports point upward against the layering`,
  loc: (f) => `${fmt(f.value)} lines`,
  sdp_violation: (f) => `${fmt(f.value)} dependencies run from stable to volatile modules`,
  lcom4: (f) => `${fmt(f.value)} unrelated method groups`,
}

function factSummary(facts: Fact[]): string {
  const parts = facts.slice(0, 3).map((x) => FACT_PHRASE[x.id]?.(x) ?? x.label)
  if (parts.length === 0) return ""
  const text = parts.length === 1 ? parts[0] : `${parts.slice(0, -1).join(", ")} and ${parts[parts.length - 1]}`
  return `${text.charAt(0).toUpperCase()}${text.slice(1)}.`
}

interface Props {
  report: Report
  onOpenFinding: (module: string, findingId: string) => void
  onShowInGraph: (module: string) => void
  /** Optional: the bonus drift section, rendered at the end of the report. */
  drift?: React.ReactNode
}

function Code({ text, onLines }: { text: string; onLines?: (start: number, end: number) => void }) {
  return (
    <>
      {codeSpans(text).map((part, i) =>
        part.code ? (
          <code key={i} className="rounded bg-muted px-1 py-0.5 font-mono text-[0.85em] text-foreground">
            {part.text}
          </code>
        ) : (
          <span key={i}>
            <LineRefText text={humanize(part.text)} onLines={onLines} />
          </span>
        ),
      )}
    </>
  )
}


/** The findings to fix first: the LLM-judged list when the run has one, else the top of the deterministic
 *  ranking. Justified hubs (dismissed by the H3 check) are left out. */
function fixFirst(report: Report): { items: Finding[] } {
  const all = [...report.findings, ...Object.values(report.dimension_rankings ?? {}).flat()]
  const byId = new Map(all.map((f) => [f.id, f]))
  const ff = (report.fix_first ?? []).filter((x) => !x.justified_hub)
  if (ff.length > 0) {
    const items = ff.map((x) => byId.get(x.finding_id)).filter((f): f is Finding => !!f)
    return { items: items.slice(0, FIX_FIRST) }
  }
  const seen = new Set<string>()
  const items = report.findings
    .filter((f) => !f.rubric?.justified_hub && !seen.has(f.entity.file ?? f.id) && seen.add(f.entity.file ?? f.id))
    .slice(0, FIX_FIRST)
  return { items }
}

export function ReportView({ report, onOpenFinding, onShowInGraph, drift }: Props) {
  const c = report.counts
  const r = report.receipt
  const langs = Object.entries(c.languages ?? {}).sort((a, b) => b[1].loc - a[1].loc)
  const { items } = fixFirst(report)
  const [details, setDetails] = useState(false)

  return (
    <article className="flex flex-col gap-8 print:gap-6">
      <Collapsible open={details} onOpenChange={setDetails} asChild>
        <header className="flex flex-col gap-2 border-b border-border pb-6">
          <div className="flex flex-wrap items-center gap-3">
            <h1 className="text-3xl font-semibold tracking-tight text-heading">{report.repo.name}</h1>
            <CollapsibleTrigger asChild>
              <Button variant="ghost" size="sm" className="group text-muted-foreground print:hidden">
                Details
                <ChevronDown className="transition-transform group-data-[state=open]:rotate-180" />
              </Button>
            </CollapsibleTrigger>
          </div>
          <CollapsibleContent className="flex flex-col gap-1 text-sm text-muted-foreground print:!block">
            <p>
              commit <span className="font-mono text-foreground/80">{report.repo.sha.slice(0, 10)}</span> ·{" "}
              {report.repo.committed_at.slice(0, 10)} · history {report.window.from.slice(0, 10)} →{" "}
              {report.window.to.slice(0, 10)}
            </p>
            <p className="flex flex-wrap gap-x-4 gap-y-1">
              <span>
                <span className="font-mono text-foreground">{fmt(r.loc)}</span> LOC
              </span>
              <span>
                <span className="font-mono text-foreground">{c.modules}</span> modules
              </span>
              {langs.map(([lg, v]) => (
                <span key={lg}>
                  {LANG_NAMES[lg] ?? lg} <span className="font-mono text-foreground/80">{fmt(v.loc)}</span>
                </span>
              ))}
            </p>
          </CollapsibleContent>
        </header>
      </Collapsible>

      {report.repo_summary && <RepoSummary summary={report.repo_summary} />}

      <section aria-labelledby="fix-first" className="flex flex-col gap-2">
        <h2 id="fix-first" className="text-xl font-semibold tracking-tight text-heading">
          Check first
        </h2>
        {items.length === 0 ? (
          <p className="text-sm text-muted-foreground">No findings in this run.</p>
        ) : (
          <ol className="flex flex-col divide-y divide-border">
            {items.map((f, i) => (
              <FixFirstItem key={f.id} f={f} n={i + 1} onOpenFinding={onOpenFinding} onShowInGraph={onShowInGraph} />
            ))}
          </ol>
        )}
      </section>

      {drift}
    </article>
  )
}

function FixFirstItem({
  f,
  n,
  onOpenFinding,
  onShowInGraph,
}: {
  f: Finding
  n: number
  onOpenFinding: (module: string, findingId: string) => void
  onShowInGraph: (module: string) => void
}) {
  const rb = f.rubric
  const judged = rb && !String(rb.model ?? "").startsWith("stub")
  return (
    <li className="grid grid-cols-[2rem_minmax(0,1fr)] gap-x-2 py-5 break-inside-avoid first:pt-3">
      <span className="pt-0.5 font-mono text-sm text-muted-foreground tabular-nums">{n}</span>
      <div className="flex min-w-0 flex-col gap-2">
        <div className="flex flex-col gap-0.5">
          <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
            <h3 className="flex flex-wrap items-center gap-2 text-base font-semibold text-heading">
              <button
                type="button"
                onClick={() => onOpenFinding(f.entity.module, f.id)}
                className="cursor-pointer text-left hover:text-link hover:underline"
              >
                {f.entity.name}
              </button>
              {rb?.severity && (
                <span
                  className={cn(
                    "rounded border px-1.5 font-mono text-[10px] font-semibold",
                    rb.severity === "HIGH"
                      ? "border-rose-500/30 text-rose-700 dark:text-rose-300"
                      : rb.severity === "MEDIUM"
                        ? "border-amber-500/30 text-amber-700 dark:text-amber-300"
                        : "border-border text-muted-foreground",
                  )}
                >
                  {rb.severity}
                </span>
              )}
            </h3>
            <button
              type="button"
              onClick={() => onShowInGraph(f.entity.module)}
              className="inline-flex cursor-pointer items-center gap-1 text-sm text-link hover:underline print:hidden"
            >
              <Network className="size-3.5" /> Show in graph
            </button>
          </div>
          <p className="flex min-w-0 flex-wrap items-baseline gap-x-1.5 text-sm text-muted-foreground">
            <span className="text-foreground/80">{f.entity.module}</span>
            <span aria-hidden>·</span>
            <span>{dimensionLabel(f.dimension)}</span>
            {judged && (
              <>
                <span aria-hidden>·</span>
                <span>judged by LLM</span>
              </>
            )}
          </p>
          {f.entity.file && (
            <p className="truncate font-mono text-xs text-muted-foreground" title={f.entity.file}>
              {f.entity.file}
            </p>
          )}
        </div>

        <p className="max-w-[75ch] text-sm leading-relaxed text-foreground">
          {rb?.rank_rationale ? <Code text={rb.rank_rationale} onLines={() => onOpenFinding(f.entity.module, f.id)} /> : factSummary(f.facts)}
        </p>
        {rb?.recommended_action && !rb.justified_hub && (
          <p className="max-w-[75ch] text-sm leading-relaxed text-foreground">
            <span className="font-semibold text-heading">Fix: </span>
            <Code text={rb.recommended_action} onLines={() => onOpenFinding(f.entity.module, f.id)} />
          </p>
        )}
      </div>
    </li>
  )
}
