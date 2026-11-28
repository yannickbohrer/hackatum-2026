import { useState } from "react"
import { BadgeCheck, ChevronRight, ExternalLink } from "lucide-react"

import { DimensionPill } from "@/components/Pills"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { CodeBlock } from "@/components/ui/code-block"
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
      <header className="min-w-0">
        <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
          {f.rank !== undefined && <Badge className="font-mono">#{f.rank}</Badge>}
          <DimensionPill d={f.dimension} />
          {f.score !== undefined && (
            <span className="font-mono text-muted-foreground">score {f.score.toFixed(4)}</span>
          )}
        </div>
        <h2 className="mt-2 break-words text-2xl font-semibold tracking-tight text-heading">{f.entity.name}</h2>
        <div className="mt-1 flex flex-wrap items-center gap-2 font-mono text-xs text-muted-foreground">
          <span className="break-all">{f.entity.file ?? `module ${f.entity.module}`}</span>
          {onSelectModule && f.entity.module && (
            <button
              onClick={() => onSelectModule(f.entity.module)}
              className="rounded-sm text-link hover:underline"
            >
              ({f.entity.module})
            </button>
          )}
        </div>
      </header>

      <div className="grid min-w-0 gap-x-8 gap-y-8 border-y border-border py-6 xl:grid-cols-2 xl:divide-x xl:divide-border">
        <section className="flex min-w-0 flex-col gap-4 xl:pr-8">
          <h3 className="text-sm font-semibold text-heading">Measured facts</h3>
          <div>
            <ul className="flex flex-col gap-3.5">
              {f.facts.map((x) => (
                <li key={x.id} className={cn(x.converging === false && "opacity-50")}>
                  <div className="flex items-baseline justify-between gap-4 text-sm">
                    <span className="font-medium text-foreground">{x.label}</span>
                    <span className="shrink-0 font-mono text-xs text-muted-foreground" title="Percentile across the repo">
                      {x.pct !== undefined ? pct(x.pct) : x.value}
                    </span>
                  </div>
                  {x.pct !== undefined && (
                    <div className="mt-1.5 h-1.5 rounded-full bg-muted">
                      <div
                        className={cn("h-full rounded-full", x.converging !== false ? "bg-primary" : "bg-muted-foreground/40")}
                        style={{ width: `${x.pct * 100}%` }}
                      />
                    </div>
                  )}
                </li>
              ))}
            </ul>
            {f.downweight && <p className="mt-4 text-xs text-destructive">Downweighted: {f.downweight}</p>}
          </div>
        </section>

        <Judgment f={f} judgedTop={judgedTop} onCite={jump} />
      </div>

      <section className="flex min-w-0 flex-col gap-2.5">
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
              const citedCount = cites.filter((c) => c.snippet === s.id).length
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
                      <Badge variant="secondary" className="font-mono">
                        {s.id}
                      </Badge>
                      <span className="font-mono text-foreground">
                        L{s.start}–{s.end}
                      </span>
                      <span className="text-muted-foreground">{s.why}</span>
                      <span className="hidden truncate font-mono text-[11px] text-muted-foreground sm:inline">
                        {s.file}
                      </span>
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
                        highlightLines={highlights(s.id)}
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

function Judgment({ f, judgedTop, onCite }: { f: Finding; judgedTop: number; onCite: (sid: string) => void }) {
  const j = f.judgment
  if (!j)
    return (
      <div className="flex min-w-0 flex-col gap-2 text-sm text-muted-foreground xl:pl-8">
        <h3 className="text-sm font-semibold text-heading">LLM judgment</h3>
        {f.rank !== undefined && f.rank <= judgedTop
          ? "The LLM judgment was dropped because it failed the citation or fact checks."
          : `No LLM judgment: only the top ${judgedTop} findings are judged.`}
      </div>
    )
  if (j.abstain)
    return (
      <section className="min-w-0 xl:pl-8">
          <JudgmentHeader j={j} n={0} />
          <p className="mt-3 text-sm text-foreground">Abstained: {j.abstain_reason}</p>
      </section>
    )
  const fc = j.first_cut_refactor
  const n = j.root_cause_diagnosis.citations.length + fc.citations.length
  return (
    <section className="min-w-0 xl:pl-8">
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
    </section>
  )
}

function JudgmentHeader({ j, n }: { j: NonNullable<Finding["judgment"]>; n: number }) {
  return (
    <div className="flex flex-wrap items-center gap-2">
      <h3 className="text-sm font-semibold text-heading">LLM judgment</h3>
      {n > 0 && (
        <span className="inline-flex items-center gap-1 text-xs text-emerald-700 dark:text-emerald-400">
          <BadgeCheck className="size-3.5" />
          {n}/{n} citations verified
        </span>
      )}
      <span className="ml-auto font-mono text-[11px] text-muted-foreground">{j.model}</span>
    </div>
  )
}

function Block({ label, text, cites, onCite }: { label: string; text: string; cites?: Citation[]; onCite?: (sid: string) => void }) {
  return (
    <div>
      <dt className="mb-1 text-xs font-semibold text-muted-foreground">{label}</dt>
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
            title="Jump to the cited code"
            className="ml-1.5 inline-flex items-center rounded bg-accent px-1.5 py-0.5 font-mono text-[11px] text-accent-foreground transition-colors hover:bg-primary/15"
          >
            {c.snippet} L{c.start}–{c.end}
          </button>
        ))}
      </dd>
    </div>
  )
}
