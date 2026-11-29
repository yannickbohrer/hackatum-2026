import { useEffect, useState } from "react"
import {
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  ExternalLink,
  HelpCircle,
  Loader2,
  Network,
  ShieldCheck,
  Sparkles,
  XCircle,
} from "lucide-react"

import { InfoTip } from "@/components/InfoTip"
import { DimensionPill } from "@/components/Pills"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { CodeBlock } from "@/components/ui/code-block"
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible"
import { codeSpans, fmt, instabilityLabel, langOf } from "@/lib/format"
import { cn } from "@/lib/utils"
import type { Citation, Fact, Finding, Report, RubricCheck, RubricCitation, RubricJudgment, Snippet, StructuralContext } from "@/types"

/** "L45" for a single line, "L45–52" for a range. */
const lines = (a: number, b: number) => (a === b ? `L${a}` : `L${a}–${b}`)

const CHECK_EXPLAINERS: Record<string, string> = {
  H3_JUSTIFIED_HUB:
    "False-positive gate evaluated first: checks whether high coupling is architecturally justified (e.g. pure façade, router, DI registry, or stateless utility).",
  C1_MIXED_RESPONSIBILITY:
    "Flags God-services that mix two or more distinct architectural concerns (e.g. request orchestration and direct database/I/O mutations).",
  C2_AVOIDABLE_CYCLE_LINK:
    "Checks whether this file directly calls a peer service inside a cycle where an interface, event, or shared helper would break the SCC.",
  C3_LAYER_LEAKAGE:
    "Confirms that this file bypasses an architectural boundary (e.g. reaching into another module's internal repository/service packages instead of its API).",
  H1_MONOLITHIC_METHOD:
    "Checks for a single method with deeply nested branching or multiple sequential sub-workflows that force co-edits on every change.",
  H2_HIGH_BLAST_RADIUS_STATE:
    "Checks whether high fan-in plus mutable shared state or wide signatures cause edits here to ripple into many callers.",
}

interface Props {
  finding: Finding
  repoName?: string
  repoSha?: string
  judgedTop: number
  onSelectModule?: (name: string) => void
  onShowInGraph?: () => void
  /** Module findings are judged through the module's files: all findings, to pick those that carry a judgment. */
  siblings?: Finding[]
  onSelectFinding?: (id: string) => void
  onRubricLoaded?: (
    findingId: string,
    filePath: string | null,
    rubric: RubricJudgment,
    snippets: Snippet[],
    receipt?: Report["receipt"],
  ) => void
}

function findSnippetForRange(snippets: Snippet[], start: number, end: number): Snippet | undefined {
  return snippets.find((s) => s.start <= start && end <= s.end) ?? snippets.find((s) => !(end < s.start || start > s.end))
}

export function FindingDetail({
  finding: f,
  repoName,
  repoSha,
  judgedTop,
  onSelectModule,
  onShowInGraph,
  siblings,
  onSelectFinding,
  onRubricLoaded,
}: Props) {
  const [openSnippets, setOpenSnippets] = useState<Record<string, boolean>>({})
  const [judging, setJudging] = useState(false)
  const [judgeError, setJudgeError] = useState<string | null>(null)

  const rubric = f.rubric
  const j = f.judgment
  const snippets = f.snippets ?? []

  const isModule = !f.entity.file && f.entity.kind === "module"
  const canEvaluate = Boolean((f.entity.file || isModule) && repoName && repoSha && onRubricLoaded)

  const runOnDemandJudge = async () => {
    if (!canEvaluate || judging) return
    setJudging(true)
    setJudgeError(null)
    try {
      const res = await fetch("/api/judge", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ repo: repoName, sha: repoSha, finding_id: f.id }),
      })
      const data = await res.json().catch(() => null)
      if (isModule) {
        const files = (data?.files ?? []) as { finding_id: string; file: string | null; rubric: RubricJudgment; snippets?: Snippet[] }[]
        if (!res.ok || files.length === 0) throw new Error(data?.error || `HTTP ${res.status}`)
        files.forEach((x, i) =>
          onRubricLoaded!(x.finding_id, x.file, x.rubric, x.snippets ?? [], i === files.length - 1 ? data.receipt : undefined),
        )
        if (files.every((x) => String(x.rubric.model ?? "").startsWith("stub"))) {
          setJudgeError("No LLM key is configured on the server, so these are still placeholder judgments.")
        }
        return
      }
      if (!res.ok || !data?.rubric) throw new Error(data?.error || `HTTP ${res.status}`)
      if (String(data.rubric.model ?? "").startsWith("stub")) {
        setJudgeError("No LLM key is configured on the server, so this is still a placeholder judgment.")
      } else if (!data.rubric.rank_rationale) {
        setJudgeError("The LLM's judgment sentence did not pass the fact checks (numbers or names it could not back up), so it was dropped.")
      }
      onRubricLoaded!(f.id, f.entity.file, data.rubric as RubricJudgment, (data.snippets ?? []) as Snippet[], data.receipt)
    } catch (err) {
      setJudgeError(err instanceof Error ? err.message : String(err))
    } finally {
      setJudging(false)
    }
  }

  const needsAction = Boolean(rubric && !rubric.recommended_action)
  useEffect(() => {
    if (needsAction && canEvaluate) void runOnDemandJudge()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [f.id, needsAction])

  const legacyCites: Citation[] =
    j && !j.abstain ? [...j.root_cause_diagnosis.citations, ...j.first_cut_refactor.citations] : []
  const rubricCites: RubricCitation[] = rubric
    ? [
        ...rubric.checks.filter((c) => c.verdict === "true").flatMap((c) => c.citations),
        ...(rubric.first_cut_refactor?.citations ?? []),
      ]
    : []

  const highlights = (s: Snippet): number[] => {
    const set = new Set<number>()
    for (const c of legacyCites) {
      if (c.snippet === s.id) {
        for (let ln = c.start; ln <= c.end; ln++) set.add(ln)
      }
    }
    for (const c of rubricCites) {
      if (c.start_line <= s.end && c.end_line >= s.start) {
        for (let ln = Math.max(s.start, c.start_line); ln <= Math.min(s.end, c.end_line); ln++) set.add(ln)
      }
    }
    return [...set].sort((a, b) => a - b)
  }

  const citeCountForSnippet = (s: Snippet): number => {
    const leg = legacyCites.filter((c) => c.snippet === s.id).length
    const rub = rubricCites.filter((c) => c.start_line <= s.end && c.end_line >= s.start).length
    return leg + rub
  }

  const toggleSnippet = (sid: string) => setOpenSnippets((prev) => ({ ...prev, [sid]: !prev[sid] }))

  const jumpToSnippet = (sid: string) => {
    setOpenSnippets((prev) => ({ ...prev, [sid]: true }))
    requestAnimationFrame(() => {
      document.getElementById(`snip-${sid}`)?.scrollIntoView({ behavior: "smooth", block: "start" })
    })
  }

  /** Open the code evidence that holds these lines; lines outside every snippet open on GitHub instead. */
  const jumpToLines = (start: number, end: number) => {
    const match = findSnippetForRange(snippets, start, end)
    if (match) return jumpToSnippet(match.id)
    const base = snippets.find((x) => x.permalink && x.file === f.entity.file)?.permalink?.replace(/#.*$/, "")
    if (base) window.open(`${base}#L${start}${end !== start ? `-L${end}` : ""}`, "_blank", "noopener")
  }

  const allOpen = snippets.length > 0 && snippets.every((s) => openSnippets[s.id])
  const toggleAllSnippets = () => {
    const next = !allOpen
    const map: Record<string, boolean> = {}
    for (const s of snippets) map[s.id] = next
    setOpenSnippets(map)
  }

  return (
    <article className="flex min-w-0 flex-col gap-6">
      {/* Header */}
      <header className="min-w-0">
        <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
          {rubric && <SeverityBadge severity={rubric.severity} justifiedHub={rubric.justified_hub} />}
          {f.rank !== undefined && <span className="font-mono">Rank #{f.rank}</span>}
          <DimensionPill d={f.dimension} />
        </div>
        <div className="mt-1.5 flex flex-wrap items-start justify-between gap-3">
          <h2 className="break-words text-2xl font-semibold tracking-tight text-heading sm:text-3xl">{f.entity.name}</h2>
          {onShowInGraph && (
            <Button variant="outline" size="sm" onClick={onShowInGraph}>
              <Network /> Show in graph
            </Button>
          )}
        </div>
        <div className="mt-1 flex flex-wrap items-center gap-2 font-mono text-xs text-muted-foreground">
          <span className="break-all">{f.entity.file ?? `module ${f.entity.module}`}</span>
          {onSelectModule && f.entity.module && (
            <button onClick={() => onSelectModule(f.entity.module)} className="rounded-sm text-link hover:underline">
              ({f.entity.module})
            </button>
          )}
        </div>
      </header>

      {/* Primary Section: Action + Failed Rubric Checks (passed checks collapsed) */}
      {rubric && (rubric.model?.startsWith("stub") || !rubric.rank_rationale) && canEvaluate && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-amber-500/30 bg-amber-500/5 px-4 py-3 text-sm">
          <div className="min-w-0">
            <p className="text-foreground">
              {rubric.model?.startsWith("stub")
                ? "Placeholder judgment: no LLM was configured when this was evaluated."
                : "No one-sentence judgment for this file yet."}
            </p>
            {judgeError && <p className="mt-1 text-xs text-destructive">{judgeError}</p>}
          </div>
          <Button variant="outline" size="sm" onClick={runOnDemandJudge} disabled={judging} className="shrink-0">
            {judging ? <Loader2 className="animate-spin" /> : <Sparkles />}
            {judging ? "Evaluating…" : "Evaluate with LLM"}
          </Button>
        </div>
      )}
      {isModule ? (
        <ModuleJudgment
          module={f.entity.module}
          files={(siblings ?? [])
            .filter((x) => x.entity.module === f.entity.module && x.entity.file && x.rubric?.rank_rationale)
            .filter((x, i, all) => all.findIndex((y) => y.entity.file === x.entity.file) === i)
            .sort((a, b) => (a.rank ?? 1e9) - (b.rank ?? 1e9))}
          canEvaluate={canEvaluate}
          judging={judging}
          error={judgeError}
          onEvaluate={runOnDemandJudge}
          onSelectFinding={onSelectFinding}
        />
      ) : rubric ? (
        <RubricSection
          rubric={rubric}
          onCiteLines={jumpToLines}
        />
      ) : j ? (
        <LegacyJudgment f={f} judgedTop={judgedTop} onCite={jumpToSnippet} />
      ) : (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border bg-muted/30 px-4 py-3 text-sm text-muted-foreground">
          <div className="min-w-0">
            <p>Not evaluated yet{judgedTop > 0 ? ` — only the top ${judgedTop} candidates are judged upfront.` : "."}</p>
            {judgeError && <p className="mt-1 text-xs text-destructive">{judgeError}</p>}
          </div>
          {canEvaluate && (
            <Button variant="outline" size="sm" onClick={runOnDemandJudge} disabled={judging} className="shrink-0">
              {judging ? <Loader2 className="animate-spin" /> : <Sparkles />}
              {judging ? "Evaluating…" : "Evaluate with LLM"}
            </Button>
          )}
        </div>
      )}

      {/* Compact Key Metrics + Visual Cycle Mini-Graph + Collapsible Callers/Violations */}
      {rubric?.structural_context ? (
        <StructuralContextCompact ctx={rubric.structural_context} onSelectModule={onSelectModule} />
      ) : (
        <ConcreteFactsCompact facts={f.facts} downweight={f.downweight} />
      )}

      {/* Code Evidence */}
      <section className="flex min-w-0 flex-col gap-2.5 border-t border-border pt-5">
        <div className="flex items-center justify-between gap-3">
          <h3 className="text-sm font-semibold text-heading">
            Code evidence <span className="font-mono text-xs font-normal text-muted-foreground">{snippets.length}</span>
          </h3>
          {snippets.length > 1 && (
            <Button variant="link" size="sm" onClick={toggleAllSnippets} className="h-auto px-0 text-link">
              {allOpen ? "Collapse all" : "Expand all"}
            </Button>
          )}
        </div>

        {snippets.length === 0 ? (
          <p className="rounded-lg border border-dashed border-border p-4 text-sm text-muted-foreground">
            No code snippets are attached to this finding.
          </p>
        ) : (
          <div className="flex flex-col gap-2">
            {snippets.map((s) => {
              const isOpen = !!openSnippets[s.id]
              const citedCount = citeCountForSnippet(s)
              return (
                <div
                  key={s.id}
                  id={`snip-${s.id}`}
                  className="min-w-0 scroll-mt-24 overflow-hidden rounded-lg border border-border bg-card"
                >
                  <button
                    onClick={() => toggleSnippet(s.id)}
                    aria-expanded={isOpen}
                    className="group flex w-full items-center justify-between gap-3 px-4 py-2.5 text-left transition-colors hover:bg-muted/50"
                  >
                    <span className="flex min-w-0 flex-wrap items-center gap-x-2.5 gap-y-1 text-xs">
                      <ChevronRight
                        className={cn("size-3.5 shrink-0 text-muted-foreground transition-transform", isOpen && "rotate-90")}
                      />
                      <span className="font-mono font-medium text-foreground">{lines(s.start, s.end)}</span>
                      <span className="text-muted-foreground">{s.why}</span>
                    </span>
                    <span className="flex shrink-0 items-center gap-2">
                      {citedCount > 0 && (
                        <Badge variant="secondary" className="bg-accent text-accent-foreground">
                          {citedCount} {citedCount === 1 ? "citation" : "citations"}
                        </Badge>
                      )}
                      <span className="text-xs text-muted-foreground group-hover:text-foreground">
                        {isOpen ? "Hide" : "Show code"}
                      </span>
                    </span>
                  </button>

                  {isOpen && (
                    <div className="max-h-[480px] overflow-auto border-t border-border">
                      <CodeBlock
                        language={langOf(s.file)}
                        filename={s.file}
                        code={s.code}
                        startingLineNumber={s.start}
                        highlightLines={highlights(s)}
                        headerRight={
                          s.permalink && (
                            <a
                              href={s.permalink}
                              target="_blank"
                              rel="noreferrer"
                              className="flex shrink-0 items-center gap-1 rounded-sm font-sans text-xs text-sky-300 hover:text-white"
                            >
                              GitHub <ExternalLink className="size-3" />
                            </a>
                          )
                        }
                      />
                    </div>
                  )}
                </div>
              )
            })}
          </div>
        )}
      </section>
    </article>
  )
}

function ModuleJudgment({
  module,
  files,
  canEvaluate,
  judging,
  error,
  onEvaluate,
  onSelectFinding,
}: {
  module: string
  files: Finding[]
  canEvaluate: boolean
  judging: boolean
  error: string | null
  onEvaluate: () => void
  onSelectFinding?: (id: string) => void
}) {
  if (files.length === 0) {
    return (
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border bg-muted/30 px-4 py-3 text-sm text-muted-foreground">
        <div className="min-w-0">
          <p>Not evaluated yet.</p>
          {error && <p className="mt-1 text-xs text-destructive">{error}</p>}
        </div>
        {canEvaluate && (
          <Button variant="outline" size="sm" onClick={onEvaluate} disabled={judging} className="shrink-0">
            {judging ? <Loader2 className="animate-spin" /> : <Sparkles />}
            {judging ? "Evaluating…" : "Evaluate top files"}
          </Button>
        )}
      </div>
    )
  }
  return (
    <section aria-label={`Judged files in ${module}`} className="flex flex-col gap-2">
      <h3 className="text-base font-semibold text-heading">Judged files in {module}</h3>
      <ul className="flex flex-col divide-y divide-border">
        {files.map((x) => (
          <li key={x.id} className="flex flex-col gap-1 py-3 first:pt-1">
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() => onSelectFinding?.(x.id)}
                className="cursor-pointer text-left font-semibold text-heading hover:text-link hover:underline"
              >
                {x.entity.name}
              </button>
              {x.rubric && <SeverityBadge severity={x.rubric.severity} justifiedHub={x.rubric.justified_hub} />}
              <span className="font-mono text-xs break-all text-muted-foreground">{x.entity.file}</span>
            </div>
            <p className="text-sm leading-relaxed text-foreground">{x.rubric?.rank_rationale}</p>
          </li>
        ))}
      </ul>
    </section>
  )
}

function SeverityBadge({ severity, justifiedHub }: { severity: "HIGH" | "MEDIUM" | "LOW"; justifiedHub: boolean }) {
  if (justifiedHub) {
    return (
      <Badge variant="outline" className="border-emerald-600/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300">
        <ShieldCheck className="mr-1 size-3" />
        Justified hub
      </Badge>
    )
  }
  const tone =
    severity === "HIGH"
      ? "border-rose-500/35 bg-rose-500/10 text-rose-700 dark:text-rose-300"
      : severity === "MEDIUM"
        ? "border-amber-500/35 bg-amber-500/10 text-amber-700 dark:text-amber-300"
        : "border-border bg-muted text-muted-foreground"
  return (
    <Badge variant="outline" className={cn("font-mono font-semibold", tone)}>
      {severity}
    </Badge>
  )
}

/** "lines 96-114", "line 31", "lines 634–653": a line reference inside LLM prose. */
const LINE_REF = /\blines?\s+(\d+)(?:\s*(?:[-–]|to)\s*(\d+))?/gi

/** Plain text with its line references as buttons (when `onLines` is given). */
export function LineRefText({ text, onLines }: { text: string; onLines?: (start: number, end: number) => void }) {
  if (!onLines) return <>{text}</>
  const out: React.ReactNode[] = []
  let last = 0
  for (const m of text.matchAll(LINE_REF)) {
    const start = Number(m[1])
    const end = Number(m[2] ?? m[1])
    if (m.index > last) out.push(text.slice(last, m.index))
    out.push(
      <button
        key={m.index}
        type="button"
        onClick={() => onLines(start, end)}
        title={`Show ${lines(start, end)}`}
        className="inline cursor-pointer whitespace-nowrap text-link underline decoration-link/40 underline-offset-2 hover:decoration-link"
      >
        {m[0]}
      </button>,
    )
    last = m.index + m[0].length
  }
  if (last < text.length) out.push(text.slice(last))
  return <>{out}</>
}

function InlineCodeText({ text, onLines }: { text: string; onLines?: (start: number, end: number) => void }) {
  return (
    <>
      {codeSpans(text).map((part, i) =>
        part.code ? (
          <code key={i} className="rounded bg-muted px-1 py-0.5 font-mono text-[0.9em] text-foreground">
            {part.text}
          </code>
        ) : (
          <span key={i}>
            <LineRefText text={part.text} onLines={onLines} />
          </span>
        ),
      )}
    </>
  )
}

function RubricSection({
  rubric,
  onCiteLines,
}: {
  rubric: NonNullable<Finding["rubric"]>
  onCiteLines: (start: number, end: number) => void
}) {
  const [showClean, setShowClean] = useState(false)

  const structural = rubric.checks.filter((c) => c.check_id !== "H3_JUSTIFIED_HUB")
  const failed = structural.filter((c) => c.verdict === "true")
  const rest = rubric.checks.filter((c) => !(c.check_id !== "H3_JUSTIFIED_HUB" && c.verdict === "true"))
  const fc = rubric.first_cut_refactor
  const actionText = fc?.action || rubric.recommended_action
  const verifiedTotal =
    failed.reduce((sum, c) => sum + c.citations.length, 0) + (fc?.citations?.length ?? 0)

  return (
    <section className="flex min-w-0 flex-col gap-4">
      {/* One verdict: the judgment sentence, then the fix, in the same voice; checks below are the evidence */}
      {(rubric.rank_rationale || actionText) && (
        <div className="flex flex-col gap-2">
          <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
            <h3 className="text-base font-semibold text-heading">
              {rubric.justified_hub ? "Dismissed as justified hub" : "Verdict"}
            </h3>
            <span className="flex flex-wrap items-center gap-x-3 text-xs text-muted-foreground">
              {verifiedTotal > 0 && (
                <span>
                  <span className="font-mono text-foreground/80">{verifiedTotal}</span> verified citations
                </span>
              )}
              <span className="font-mono">{rubric.model}</span>
            </span>
          </div>
          {rubric.rank_rationale && (
            <p className="max-w-[75ch] text-sm leading-relaxed text-foreground">
              <InlineCodeText text={rubric.rank_rationale} onLines={onCiteLines} />
            </p>
          )}
          {actionText && (
            <p className="max-w-[75ch] text-sm leading-relaxed text-foreground">
              <span className="font-semibold text-heading">{rubric.justified_hub ? "Why: " : "Fix: "}</span>
              <InlineCodeText text={actionText} onLines={onCiteLines} />
              {fc?.tactic && <span className="text-muted-foreground"> ({fc.tactic_label ?? fc.tactic}{fc.target_module ? ` → ${fc.target_module}` : ""})</span>}
              {fc?.citations.map((c, i) => (
                <button
                  key={i}
                  type="button"
                  onClick={() => onCiteLines(c.start_line, c.end_line)}
                  title="Jump to verified lines in Code evidence"
                  className="ml-1.5 rounded bg-muted px-1.5 py-0.5 font-mono text-xs text-link hover:underline"
                >
                  {lines(c.start_line, c.end_line)}
                </button>
              ))}
            </p>
          )}
        </div>
      )}

      {/* Only Failed Checks visible by default */}
      {failed.length > 0 ? (
        <div className="flex flex-col divide-y divide-border border-y border-border">
          {failed.map((chk) => (
            <RubricCheckRow key={chk.check_id} check={chk} onCiteLines={onCiteLines} />
          ))}
        </div>
      ) : (
        <p className="text-sm text-muted-foreground">No structural rubric checks failed for this file.</p>
      )}

      {/* Quiet toggle for passed / abstained / H3 checks */}
      {rest.length > 0 && (
        <div>
          <button
            type="button"
            onClick={() => setShowClean((v) => !v)}
            className="inline-flex items-center gap-1 text-xs text-muted-foreground transition-colors hover:text-foreground"
          >
            <ChevronRight className={cn("size-3.5 transition-transform", showClean && "rotate-90")} />
            {showClean ? "Hide" : "Show"} {rest.length} passed / clean checks
          </button>
          {showClean && (
            <div className="mt-2 flex flex-col divide-y divide-border border-y border-border">
              {rest.map((chk) => (
                <RubricCheckRow
                  key={chk.check_id}
                  check={chk}
                  isGate={chk.check_id === "H3_JUSTIFIED_HUB"}
                  onCiteLines={onCiteLines}
                />
              ))}
            </div>
          )}
        </div>
      )}
    </section>
  )
}

function RubricCheckRow({
  check,
  isGate = false,
  onCiteLines,
}: {
  check: RubricCheck
  isGate?: boolean
  onCiteLines: (start: number, end: number) => void
}) {
  const isTrue = check.verdict === "true"
  const isAbstain = check.verdict === "abstain"

  const icon = isGate ? (
    isTrue ? (
      <ShieldCheck className="mt-0.5 size-4 shrink-0 text-emerald-600 dark:text-emerald-400" />
    ) : (
      <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-muted-foreground/60" />
    )
  ) : isTrue ? (
    <XCircle className="mt-0.5 size-4 shrink-0 text-rose-600 dark:text-rose-400" />
  ) : isAbstain ? (
    <HelpCircle className="mt-0.5 size-4 shrink-0 text-amber-600 dark:text-amber-400" />
  ) : (
    <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-emerald-600/70 dark:text-emerald-400/70" />
  )

  return (
    <div className="flex gap-3 py-3 text-sm">
      {icon}
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="font-semibold text-foreground">{check.title}</span>
          {CHECK_EXPLAINERS[check.check_id] && (
            <InfoTip title={check.title}>{CHECK_EXPLAINERS[check.check_id]}</InfoTip>
          )}
          {check.citations.length > 0 && (
            <span className="ml-auto flex flex-wrap gap-1">
              {check.citations.map((c, i) => (
                <button
                  key={i}
                  type="button"
                  onClick={() => onCiteLines(c.start_line, c.end_line)}
                  title="Jump to verified lines in Code evidence"
                  className="rounded bg-muted px-1.5 py-0.5 font-mono text-xs text-link hover:underline"
                >
                  {lines(c.start_line, c.end_line)}
                </button>
              ))}
            </span>
          )}
        </div>
        {check.reasoning && <p className="mt-1 max-w-[75ch] text-sm leading-relaxed text-muted-foreground">{check.reasoning}</p>}
      </div>
    </div>
  )
}

function StructuralContextCompact({
  ctx,
  onSelectModule,
}: {
  ctx: StructuralContext
  onSelectModule?: (name: string) => void
}) {
  const m = ctx.metrics
  const violations = ctx.layer_violations
  const inst = instabilityLabel(ctx.module_instability)
  const detailCount = ctx.top_callers.length + violations.length

  return (
    <section className="flex flex-col gap-3 border-t border-border pt-4">
      <Collapsible>
        <CollapsibleTrigger className="group inline-flex items-center gap-1.5 text-xs text-muted-foreground transition-colors hover:text-foreground">
          <ChevronDown className="size-3.5 transition-transform group-data-[state=closed]:-rotate-90" />
          Metrics, callers &amp; violations{detailCount > 0 ? ` (${detailCount})` : ""}
        </CollapsibleTrigger>
        <CollapsibleContent className="mt-3 flex flex-col gap-4">
          <dl className="flex flex-wrap items-baseline gap-x-6 gap-y-2 text-xs text-muted-foreground">
            <div>
              <dd className="inline font-mono text-sm font-semibold text-foreground">{fmt(m.loc)}</dd>{" "}
              <dt className="inline">LOC</dt>
            </div>
            <div>
              <dd className="inline font-mono text-sm font-semibold text-foreground">{fmt(m.cyclomatic_complexity)}</dd>{" "}
              <dt className="inline">
                CCN{ctx.worst_fn ? ` (peak ${ctx.worst_fn.ccn} in ${ctx.worst_fn.name})` : ""}
              </dt>
            </div>
            <div>
              <dd className="inline font-mono text-sm font-semibold text-foreground">{m.churn_90d}</dd>{" "}
              <dt className="inline">commits{m.fix_commits ? ` (${m.fix_commits} fixes)` : ""}</dt>
            </div>
            <div>
              <dd className="inline font-mono text-sm font-semibold text-foreground">
                {m.fan_in} in / {m.fan_out} out
              </dd>{" "}
              <dt className="inline">modules · I={inst.short}</dt>
            </div>
          </dl>

          {detailCount > 0 && (
            <div className="grid gap-4 md:grid-cols-2">
              {ctx.top_callers.length > 0 && (
                <div className="rounded-lg border border-border bg-card px-3.5 py-3">
                  <p className="mb-2 text-xs font-semibold text-heading">Top callers</p>
                  <ul className="flex flex-col gap-1.5 text-xs">
                    {ctx.top_callers.map((c, i) => (
                      <li key={i} className="flex items-center justify-between gap-2">
                        <span className="truncate font-mono text-foreground" title={c.file ?? c.module}>
                          {c.file ? c.file.split("/").pop() : c.module}
                        </span>
                        {c.module && (
                          <button
                            type="button"
                            onClick={() => onSelectModule?.(c.module)}
                            className="shrink-0 text-muted-foreground hover:text-link hover:underline"
                          >
                            {c.module}
                          </button>
                        )}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              {violations.length > 0 && (
                <div className="rounded-lg border border-border bg-card px-3.5 py-3">
                  <p className="mb-2 text-xs font-semibold text-heading">
                    Violations <span className="font-mono font-normal text-muted-foreground">{violations.length}</span>
                  </p>
                  <ul className="flex flex-col gap-1.5 text-xs">
                    {violations.slice(0, 6).map((v, i) => (
                      <li key={i} className="flex items-baseline justify-between gap-2">
                        <span className="truncate font-mono text-foreground" title={v.detail ?? v.target}>
                          {v.detail ?? v.target.split(".").pop()}
                        </span>
                        <span className="shrink-0 font-mono text-[11px] text-muted-foreground">
                          {v.line ? `L${v.line}` : v.kind.replace(/_/g, " ")}
                        </span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          )}
        </CollapsibleContent>
      </Collapsible>
    </section>
  )
}

const FACT_TITLES: Record<string, string> = {
  churn: "Churn",
  fix_commits: "Bug fixes",
  complexity: "Total complexity",
  worst_fn_ccn: "Worst function",
  fan_in_modules: "Fan-in",
  fan_out_modules: "Fan-out",
  exposure: "Exposure",
  back_edge_imports: "Back-edge imports",
  back_edge_weight: "Back-edge weight",
  sdp_violation: "SDP violations",
  lcom4: "Cohesion (LCOM4)",
  loc: "Size",
  lens_misplaced: "Misplaced",
  lens_fused: "Fused",
  lens_split: "Split",
  co_change_jaccard: "Co-change",
  co_change_commits: "Shared commits",
}

function ConcreteFactsCompact({ facts, downweight }: { facts: Fact[]; downweight: string | null }) {
  return (
    <section className="border-t border-border pt-5">
      {facts.length > 0 ? (
        <ul className="grid gap-2 sm:grid-cols-2">
          {facts.map((x) => (
            <li key={x.id} className="rounded-lg border border-border bg-card px-3 py-2.5">
              <p className="text-[11px] font-medium uppercase tracking-wide text-muted-foreground">
                {FACT_TITLES[x.id] ?? x.id.replace(/_/g, " ")}
              </p>
              <p className="mt-0.5 text-sm leading-snug text-foreground">{x.label}</p>
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-sm text-muted-foreground">No measured facts recorded for this finding.</p>
      )}
      {downweight && <p className="mt-3 text-xs text-destructive">Downweighted: {downweight}</p>}
    </section>
  )
}

function LegacyJudgment({
  f,
  judgedTop,
  onCite,
}: {
  f: Finding
  judgedTop: number
  onCite: (sid: string) => void
}) {
  const j = f.judgment
  if (!j)
    return (
      <p className="text-sm text-muted-foreground">
        {judgedTop === 0
          ? "Not yet evaluated by the LLM judge."
          : `Not evaluated — only the top ${judgedTop} Stage 5 candidates are judged.`}
      </p>
    )
  if (j.abstain)
    return <p className="text-sm text-muted-foreground">Abstained: {j.abstain_reason}</p>
  const fc = j.first_cut_refactor
  return (
    <section className="flex flex-col gap-3 rounded-lg border border-border bg-card p-4 text-sm">
      <p className="text-foreground">{j.symptom_summary}</p>
      <LegacyBlock label="Root cause" text={j.root_cause_diagnosis.text} cites={j.root_cause_diagnosis.citations} onCite={onCite} />
      <LegacyBlock label={`First cut · ${fc.tactic}`} text={fc.text} cites={fc.citations} onCite={onCite} />
    </section>
  )
}

function LegacyBlock({
  label,
  text,
  cites,
  onCite,
}: {
  label: string
  text: string
  cites?: Citation[]
  onCite?: (sid: string) => void
}) {
  return (
    <div>
      <p className="mb-0.5 text-xs font-semibold text-muted-foreground">{label}</p>
      <p className="text-foreground/90">
        {codeSpans(text).map((p, i) =>
          p.code ? (
            <code key={i} className="rounded bg-muted px-1 py-0.5 font-mono text-xs text-foreground">
              {p.text}
            </code>
          ) : (
            <span key={i}>{p.text}</span>
          ),
        )}
        {cites?.map((c, i) => (
          <button
            key={i}
            onClick={() => onCite?.(c.snippet)}
            className="ml-1.5 inline-flex items-center rounded bg-accent px-1.5 py-0.5 font-mono text-[11px] text-accent-foreground hover:bg-primary/15"
          >
            {c.snippet} {lines(c.start, c.end)}
          </button>
        ))}
      </p>
    </div>
  )
}
