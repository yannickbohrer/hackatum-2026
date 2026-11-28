import { useState } from "react"
import { ChevronDown, ChevronRight, Code2, ExternalLink } from "lucide-react"

import { CodeBlock } from "@/components/ui/code-block"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { DimensionPill, Pill } from "@/components/Pills"
import { cn } from "@/lib/utils"
import { codeSpans, langOf, pct } from "@/lib/format"
import type { Citation, Finding } from "@/types"

interface Props {
  finding: Finding
  judgedTop: number
  onSelectModule?: (name: string) => void
}

export function FindingDetail({ finding: f, judgedTop, onSelectModule }: Props) {
  const [openSnippets, setOpenSnippets] = useState<Record<string, boolean>>({})

  const j = f.judgment
  const cites: Citation[] = j && !j.abstain ? [...j.root_cause_diagnosis.citations, ...j.first_cut_refactor.citations] : []
  const highlights = (sid: string) =>
    cites.filter((c) => c.snippet === sid).flatMap((c) => Array.from({ length: c.end - c.start + 1 }, (_, i) => c.start + i))

  const toggleSnippet = (sid: string) =>
    setOpenSnippets((prev) => ({ ...prev, [sid]: !prev[sid] }))

  const jump = (sid: string) => {
    setOpenSnippets((prev) => ({ ...prev, [sid]: true }))
    requestAnimationFrame(() => {
      document.getElementById(`snip-${sid}`)?.scrollIntoView({ behavior: "smooth", block: "start" })
    })
  }

  const snippets = f.snippets ?? []
  const allOpen = snippets.length > 0 && snippets.every((s) => openSnippets[s.id])
  const toggleAllSnippets = () => {
    const next = !allOpen
    const map: Record<string, boolean> = {}
    for (const s of snippets) map[s.id] = next
    setOpenSnippets(map)
  }

  return (
    <article className="flex min-w-0 flex-col gap-6">
      <header className="min-w-0 border-b border-border pb-4">
        <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
          {f.rank !== undefined && (
            <span className="rounded bg-[#022D94] px-1.5 py-0.5 font-mono text-[11px] font-bold text-white dark:bg-[#3B82F6]">
              #{f.rank}
            </span>
          )}
          <DimensionPill d={f.dimension} />
          {f.score !== undefined && (
            <span className="font-mono text-muted-foreground">score {f.score.toFixed(4)}</span>
          )}
        </div>
        <h2 className="mt-2 break-words text-2xl font-bold tracking-tight text-[#022D94] dark:text-white">{f.entity.name}</h2>
        <div className="mt-1 flex flex-wrap items-center gap-2 font-mono text-xs text-muted-foreground">
          <span className="break-all">{f.entity.file ?? `module ${f.entity.module}`}</span>
          {onSelectModule && f.entity.module && (
            <button
              onClick={() => onSelectModule(f.entity.module)}
              className="text-[#005EA8] hover:underline dark:text-[#60A5FA]"
            >
              ({f.entity.module})
            </button>
          )}
        </div>
      </header>

      <div className="grid min-w-0 gap-5 lg:grid-cols-2">
        <Card className="min-w-0 border-[#022D94]/20 bg-[#F2F5FA]/70 shadow-xs dark:border-[#262B35] dark:bg-[#13161C]">
          <CardHeader className="pb-2">
            <CardTitle className="font-mono text-[11px] font-bold uppercase tracking-wider text-[#022D94] dark:text-[#93C5FD]">
              Measured facts
            </CardTitle>
          </CardHeader>
          <CardContent>
            <ul className="flex flex-col gap-3.5">
              {f.facts.map((x) => (
                <li key={x.id} className={cn(x.converging === false && "opacity-50")}>
                  <div className="flex items-baseline justify-between gap-4 text-sm">
                    <span className="font-medium text-foreground">{x.label}</span>
                    <span className="shrink-0 font-mono text-xs font-semibold text-muted-foreground">
                      {x.pct !== undefined ? pct(x.pct) : x.value}
                    </span>
                  </div>
                  {x.pct !== undefined && (
                    <div className="relative mt-1.5 h-1.5 rounded-full bg-border/70 dark:bg-muted">
                      <div
                        className={cn("h-full rounded-full", x.converging !== false ? "bg-[#022D94] dark:bg-[#3B82F6]" : "bg-muted-foreground/40")}
                        style={{ width: `${x.pct * 100}%` }}
                      />
                    </div>
                  )}
                </li>
              ))}
            </ul>
            {f.downweight && <p className="mt-3 text-xs text-rose-600 dark:text-rose-400">Downweighted: {f.downweight}</p>}
          </CardContent>
        </Card>

        <JudgmentCard f={f} judgedTop={judgedTop} onCite={jump} />
      </div>

      <section className="flex min-w-0 flex-col gap-2.5">
        <div className="flex items-center justify-between gap-3">
          <h3 className="flex items-center gap-2 font-mono text-[11px] font-bold uppercase tracking-wider text-muted-foreground">
            <Code2 className="size-3.5 text-[#022D94] dark:text-[#60A5FA]" />
            Code evidence ({snippets.length})
          </h3>
          {snippets.length > 1 && (
            <button
              onClick={toggleAllSnippets}
              className="text-xs font-medium text-[#005EA8] hover:underline dark:text-[#60A5FA]"
            >
              {allOpen ? "Collapse all" : "Expand all"}
            </button>
          )}
        </div>

        {snippets.length === 0 ? (
          <Card className="border-dashed">
            <CardContent className="text-xs text-muted-foreground">No code snippets attached to this finding.</CardContent>
          </Card>
        ) : (
          <div className="flex flex-col gap-2">
            {snippets.map((s) => {
              const isOpen = !!openSnippets[s.id]
              const citedCount = cites.filter((c) => c.snippet === s.id).length
              return (
                <div
                  key={s.id}
                  id={`snip-${s.id}`}
                  className="min-w-0 scroll-mt-20 overflow-hidden rounded-lg border border-border bg-card shadow-2xs"
                >
                  <button
                    onClick={() => toggleSnippet(s.id)}
                    aria-expanded={isOpen}
                    className="flex w-full items-center justify-between gap-3 px-4 py-2.5 text-left transition-colors hover:bg-muted/50"
                  >
                    <span className="flex min-w-0 flex-wrap items-center gap-x-2.5 gap-y-1 text-xs">
                      {isOpen ? (
                        <ChevronDown className="size-3.5 shrink-0 text-muted-foreground" />
                      ) : (
                        <ChevronRight className="size-3.5 shrink-0 text-muted-foreground" />
                      )}
                      <span className="rounded bg-secondary px-1.5 py-0.5 font-mono text-[11px] font-semibold text-secondary-foreground">
                        {s.id}
                      </span>
                      <span className="font-mono text-foreground">
                        L{s.start}–{s.end}
                      </span>
                      <span className="text-muted-foreground">{s.why}</span>
                      <span className="hidden truncate font-mono text-[11px] text-muted-foreground/80 sm:inline">
                        {s.file}
                      </span>
                    </span>
                    <span className="flex shrink-0 items-center gap-2">
                      {citedCount > 0 && (
                        <span className="rounded bg-[#022D94]/10 px-1.5 py-0.5 font-mono text-[10px] font-medium text-[#022D94] dark:bg-[#3B82F6]/20 dark:text-[#93C5FD]">
                          {citedCount} {citedCount === 1 ? "citation" : "citations"}
                        </span>
                      )}
                      <span className="text-[11px] text-muted-foreground">{isOpen ? "Hide" : "Show code"}</span>
                    </span>
                  </button>

                  {isOpen && (
                    <div className="max-h-[480px] overflow-auto border-t border-border">
                      <CodeBlock
                        language={langOf(s.file)}
                        filename={s.file}
                        code={s.code}
                        startingLineNumber={s.start}
                        highlightLines={highlights(s.id)}
                        headerRight={
                          s.permalink && (
                            <a
                              href={s.permalink}
                              target="_blank"
                              rel="noreferrer"
                              className="flex shrink-0 items-center gap-1 font-sans text-xs text-[#93C5FD] hover:text-white"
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

function JudgmentCard({ f, judgedTop, onCite }: { f: Finding; judgedTop: number; onCite: (sid: string) => void }) {
  const j = f.judgment
  if (!j)
    return (
      <Card className="border-dashed">
        <CardContent className="text-xs text-muted-foreground">
          {f.rank !== undefined && f.rank <= judgedTop
            ? "Judgment dropped by citation/fact validators."
            : `Not judged (top ${judgedTop} findings are judged).`}
        </CardContent>
      </Card>
    )
  if (j.abstain)
    return (
      <Card>
        <CardContent>
          <JudgmentHeader j={j} n={0} />
          <p className="mt-2.5 text-sm text-foreground">Abstained: {j.abstain_reason}</p>
        </CardContent>
      </Card>
    )
  const fc = j.first_cut_refactor
  const n = j.root_cause_diagnosis.citations.length + fc.citations.length
  return (
    <Card className="border-t-2 border-t-[#022D94] bg-card shadow-xs dark:border-t-[#3B82F6]">
      <CardContent>
        <JudgmentHeader j={j} n={n} />
        <dl className="mt-3.5 flex flex-col gap-3.5 text-sm leading-relaxed">
          <Block label="Symptom" text={j.symptom_summary} />
          <Block label="Root cause" text={j.root_cause_diagnosis.text} cites={j.root_cause_diagnosis.citations} onCite={onCite} />
          <Block
            label={`First cut · ${fc.tactic}${fc.target_module ? ` → ${fc.target_module}` : ""}`}
            text={fc.text}
            cites={fc.citations}
            onCite={onCite}
          />
        </dl>
      </CardContent>
    </Card>
  )
}

function JudgmentHeader({ j, n }: { j: NonNullable<Finding["judgment"]>; n: number }) {
  return (
    <div className="flex flex-wrap items-center gap-2">
      <Pill className="bg-[#022D94] font-semibold text-white dark:bg-[#3B82F6]">LLM judgment</Pill>
      {n > 0 && <span className="font-mono text-[11px] text-emerald-700 dark:text-emerald-400">✓ {n}/{n} verified</span>}
      <span className="ml-auto font-mono text-[11px] text-muted-foreground">{j.model}</span>
    </div>
  )
}

function Block({ label, text, cites, onCite }: { label: string; text: string; cites?: Citation[]; onCite?: (sid: string) => void }) {
  return (
    <div>
      <dt className="mb-1 font-mono text-[11px] font-semibold uppercase tracking-wider text-[#022D94] dark:text-[#93C5FD]">{label}</dt>
      <dd className="text-foreground/90">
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
            className="ml-1.5 inline-flex items-center rounded bg-[#022D94]/10 px-1.5 py-0.5 font-mono text-[11px] text-[#022D94] hover:bg-[#022D94]/20 dark:bg-[#3B82F6]/20 dark:text-[#93C5FD] dark:hover:bg-[#3B82F6]/30"
          >
            {c.snippet} L{c.start}–{c.end}
          </button>
        ))}
      </dd>
    </div>
  )
}
