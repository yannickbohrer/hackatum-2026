import { ArrowRight, BadgeCheck, FileCode2, Network, Printer, ShieldCheck } from "lucide-react"

import { Button } from "@/components/ui/button"
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { dimensionLabel } from "@/lib/config"
import { codeSpans, fmt } from "@/lib/format"
import { cn } from "@/lib/utils"
import type { Finding, Report } from "@/types"

const FIX_FIRST = 5
const LANG_NAMES: Record<string, string> = { java: "Java", ts: "TypeScript", js: "JavaScript", php: "PHP", ruby: "Ruby" }

interface Props {
  report: Report
  onOpenFinding: (module: string, findingId: string) => void
  onShowInGraph: (module: string) => void
  /** Optional: the bonus drift section, rendered at the end of the report. */
  drift?: React.ReactNode
}

function Code({ text }: { text: string }) {
  return (
    <>
      {codeSpans(text).map((part, i) =>
        part.code ? (
          <code key={i} className="rounded bg-muted px-1 py-0.5 font-mono text-[0.85em] text-foreground">
            {part.text}
          </code>
        ) : (
          <span key={i}>{part.text}</span>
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
  const byLlm = items.filter((f) => f.rubric && !String(f.rubric.model ?? "").startsWith("stub")).length
  const repro = r.reproducibility
  const llmUsed = r.llm_backend !== "none" && r.judged > 0

  return (
    <article className="mx-auto flex max-w-5xl flex-col gap-8 print:max-w-none print:gap-6">
      {/* 1. What was analysed */}
      <header className="flex flex-wrap items-start justify-between gap-4 border-b border-border pb-6">
        <div className="flex min-w-0 flex-col gap-1.5">
          <p className="text-xs font-semibold tracking-wide text-muted-foreground uppercase">Quality report</p>
          <h1 className="text-3xl font-semibold tracking-tight text-heading">{report.repo.name}</h1>
          <p className="flex flex-wrap gap-x-4 gap-y-1 text-sm text-muted-foreground">
            <span>
              commit <span className="font-mono text-foreground/80">{report.repo.sha.slice(0, 10)}</span> ·{" "}
              {report.repo.committed_at.slice(0, 10)}
            </span>
            <span>
              history {report.window.from.slice(0, 10)} → {report.window.to.slice(0, 10)}
            </span>
          </p>
          <p className="flex flex-wrap gap-x-4 gap-y-1 text-sm">
            <span className="font-semibold text-foreground">{fmt(r.loc)} LOC</span>
            {langs.map(([lg, v]) => (
              <span key={lg} className="text-muted-foreground">
                {LANG_NAMES[lg] ?? lg} <span className="font-mono text-foreground/80">{fmt(v.loc)}</span>
              </span>
            ))}
            <span className="text-muted-foreground">
              <span className="font-mono text-foreground/80">{c.modules}</span> modules
            </span>
          </p>
        </div>
        <Button variant="outline" onClick={() => window.print()} className="print:hidden">
          <Printer /> Save as PDF
        </Button>
      </header>

      {/* 2. At a glance */}
      {report.repo_summary?.headline && (
        <section aria-labelledby="glance" className="flex flex-col gap-2">
          <h2 id="glance" className="text-sm font-semibold tracking-wide text-heading uppercase">
            At a glance
          </h2>
          <p className="text-lg leading-relaxed text-foreground">
            <Code text={report.repo_summary.headline} />
          </p>
          {report.repo_summary.bullets.length > 0 && (
            <ul className="ml-5 list-disc text-sm leading-relaxed text-muted-foreground">
              {report.repo_summary.bullets.map((b, i) => (
                <li key={i}>
                  <Code text={b} />
                </li>
              ))}
            </ul>
          )}
        </section>
      )}

      {/* 3. Fix first */}
      <section aria-labelledby="fix-first" className="flex flex-col gap-3">
        <div className="flex flex-col gap-1">
          <h2 id="fix-first" className="text-xl font-semibold tracking-tight text-heading">
            Fix first
          </h2>
          {items.length > 0 && (
            <p className="text-sm text-muted-foreground">
              The {items.length === 1 ? "place" : `${items.length} places`} to fix first, most important first.
            </p>
          )}
        </div>
        {items.length === 0 ? (
          <p className="text-sm text-muted-foreground">No findings in this run.</p>
        ) : (
          <ol className="flex flex-col gap-3">
            {items.map((f, i) => (
              <FixFirstCard key={f.id} f={f} n={i + 1} onOpenFinding={onOpenFinding} onShowInGraph={onShowInGraph} />
            ))}
          </ol>
        )}
      </section>

      {/* 4. Can you trust it? */}
      <section aria-labelledby="trust" className="grid gap-4 sm:grid-cols-2">
        <h2 id="trust" className="sr-only">
          How far to trust this report
        </h2>
        <Card className="gap-3 py-5">
          <CardHeader className="px-5">
            <CardTitle className="flex items-center gap-1.5 text-heading">
              <ShieldCheck className="size-4" /> Reproducible
            </CardTitle>
          </CardHeader>
          <CardContent className="flex flex-col gap-1.5 px-5 text-sm text-muted-foreground">
            {repro?.report_current === false && (
              <p className="font-medium text-amber-700 dark:text-amber-300">
                This report was built from an older analysis; re-run the analysis to refresh it.
              </p>
            )}
            {repro && repro.analyses > 1 ? (
              <p className={cn("font-medium", repro.identical ? "text-emerald-700 dark:text-emerald-400" : "text-amber-700 dark:text-amber-300")}>
                {repro.identical
                  ? `${repro.analyses} analyses of this commit, all byte-identical.`
                  : `${repro.analyses} analyses of this commit gave ${repro.distinct} different results.`}
              </p>
            ) : (
              <p>Analysed once at this commit so far; every re-run is recorded and compared.</p>
            )}
            <p>
              The facts and the ranking are deterministic: the same commit always gives the same analysis (sha256{" "}
              <span className="font-mono text-foreground/80">{report.analysis.sha256.slice(0, 12)}</span>) and the
              same top findings. LLM judgments are cached per prompt version, so they don't change between runs either.
            </p>
          </CardContent>
        </Card>
        <Card className="gap-3 py-5">
          <CardHeader className="px-5">
            <CardTitle className="flex items-center gap-1.5 text-heading">
              <BadgeCheck className="size-4" /> How it was judged
            </CardTitle>
          </CardHeader>
          <CardContent className="flex flex-col gap-1.5 px-5 text-sm text-muted-foreground">
            <p>
              Parsed {fmt(r.parse_coverage.files)} files ({(r.parse_coverage.files_ok * 100).toFixed(1)}% without errors).
              Dependencies, cycles, churn and complexity are measured from the code and its git history.
            </p>
            <p>
              The order of „Fix first“ comes from the measured facts alone; the LLM never reorders it, it only
              judges the listed files against their code
              {items.length > 0 ? ` (${byLlm} of ${items.length} here, marked „Judged by LLM“)` : ""}.
            </p>
            <p>
              {llmUsed
                ? `The LLM (${r.model}) judged ${r.judged} ${r.judged === 1 ? "file" : "files"} on top of these facts; ${r.citations_verified} of its line citations were verified against the code, ${r.llm_calls} ${r.llm_calls === 1 ? "call" : "calls"}, €${(r.cost_eur ?? 0).toFixed(3)}.`
                : "No LLM was used for this run: everything shown is measured."}
            </p>
          </CardContent>
        </Card>
      </section>

      {drift}
    </article>
  )
}

function FixFirstCard({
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
  const cites = [
    ...new Map(
      (rb?.failed_checks ?? [])
        .flatMap((c) => c.citations)
        .map((c) => [`${c.start_line}-${c.end_line}`, c] as const),
    ).values(),
  ].slice(0, 3)
  return (
    <li>
      <Card className="gap-3 py-5 break-inside-avoid">
        <CardHeader className="px-5 print:flex print:flex-col print:gap-1">
          <CardTitle className="flex flex-wrap items-center gap-2 text-base text-heading">
            <span className="font-mono text-sm text-muted-foreground">{n}</span>
            {f.entity.name}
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
            {rb && !String(rb.model ?? "").startsWith("stub") && (
              <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/10 px-2 py-0.5 text-[11px] font-medium text-emerald-700 dark:text-emerald-400">
                <BadgeCheck className="size-3" /> Judged by LLM
              </span>
            )}
          </CardTitle>
          <CardDescription className="flex flex-col gap-0.5">
            <span>
              in {f.entity.module} · {dimensionLabel(f.dimension)}
            </span>
            {f.entity.file && <span className="font-mono text-[11px] break-all">{f.entity.file}</span>}
          </CardDescription>
          <CardAction className="flex gap-2 print:hidden">
            <Button variant="outline" size="sm" onClick={() => onShowInGraph(f.entity.module)}>
              <Network /> Graph
            </Button>
            <Button size="sm" onClick={() => onOpenFinding(f.entity.module, f.id)}>
              Open <ArrowRight />
            </Button>
          </CardAction>
        </CardHeader>
        <CardContent className="flex flex-col gap-2.5 px-5 text-sm">
          {rb?.rank_rationale ? (
            <p className="leading-relaxed text-foreground">
              <Code text={rb.rank_rationale} />
            </p>
          ) : (
            <ul className="ml-5 list-disc leading-relaxed text-muted-foreground">
              {f.facts.slice(0, 3).map((x) => (
                <li key={x.id}>{x.label}</li>
              ))}
            </ul>
          )}
          {rb?.recommended_action && !rb.justified_hub && (
            <p className="leading-relaxed text-muted-foreground">
              <span className="font-medium text-foreground">Fix: </span>
              <Code text={rb.recommended_action} />
            </p>
          )}
          {cites.length > 0 && (
            <p className="flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
              <FileCode2 className="size-3.5" /> verified lines
              {cites.map((c) => (
                <button
                  key={`${c.start_line}-${c.end_line}`}
                  type="button"
                  onClick={() => onOpenFinding(f.entity.module, f.id)}
                  className="rounded bg-emerald-500/10 px-1.5 py-0.5 font-mono text-emerald-700 hover:bg-emerald-500/20 dark:text-emerald-400"
                >
                  L{c.start_line}–{c.end_line}
                </button>
              ))}
            </p>
          )}
        </CardContent>
      </Card>
    </li>
  )
}
