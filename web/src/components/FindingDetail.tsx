import { ExternalLink } from "lucide-react"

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
  const j = f.judgment
  const cites: Citation[] = j && !j.abstain ? [...j.root_cause_diagnosis.citations, ...j.first_cut_refactor.citations] : []
  const highlights = (sid: string) =>
    cites.filter((c) => c.snippet === sid).flatMap((c) => Array.from({ length: c.end - c.start + 1 }, (_, i) => c.start + i))
  const jump = (sid: string) => document.getElementById(`snip-${sid}`)?.scrollIntoView({ behavior: "smooth", block: "start" })

  return (
    <article className="flex min-w-0 flex-col gap-5">
      <header className="min-w-0">
        <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
          {f.rank !== undefined && <span className="font-mono">#{f.rank}</span>}
          <DimensionPill d={f.dimension} />
          {f.score !== undefined && (
            <span className="font-mono text-muted-foreground">score {f.score.toFixed(4)}</span>
          )}
        </div>
        <h3 className="mt-1.5 break-words text-xl font-bold tracking-tight text-[#022D94] dark:text-white">{f.entity.name}</h3>
        <div className="mt-1 flex flex-wrap items-center gap-2 font-mono text-xs text-muted-foreground">
          <span className="break-all">{f.entity.file ?? `module ${f.entity.module}`}</span>
          {onSelectModule && f.entity.module && (
            <button
              onClick={() => onSelectModule(f.entity.module)}
              className="text-[#005EA8] hover:underline dark:text-[#FFBB1C]"
            >
              ({f.entity.module})
            </button>
          )}
        </div>
      </header>

      <div className="grid min-w-0 gap-5 lg:grid-cols-2">
        <div className="flex min-w-0 flex-col gap-5">
          <Card className="min-w-0 border-[#022D94]/20 bg-[#F2F5FA]/70 dark:border-[#2A4B8D]/60 dark:bg-[#0D1C3D]">
            <CardHeader>
              <CardTitle className="font-mono text-[11px] font-semibold uppercase tracking-wider text-[#022D94] dark:text-[#93C5FD]">
                Measured facts
              </CardTitle>
            </CardHeader>
            <CardContent>
              <ul className="flex flex-col gap-3">
                {f.facts.map((x) => (
                  <li key={x.id} className={cn(x.converging === false && "opacity-50")}>
                    <div className="flex items-baseline justify-between gap-4 text-sm">
                      <span className="text-foreground">{x.label}</span>
                      <span className="shrink-0 font-mono text-xs text-muted-foreground">
                        {x.pct !== undefined ? pct(x.pct) : x.value}
                      </span>
                    </div>
                    {x.pct !== undefined && (
                      <div className="relative mt-1.5 h-1.5 rounded-full bg-muted">
                        <div
                          className={cn("h-full rounded-full", x.converging !== false ? "bg-[#022D94] dark:bg-[#4D8DFF]" : "bg-muted-foreground/40")}
                          style={{ width: `${x.pct * 100}%` }}
                        />
                      </div>
                    )}
                  </li>
                ))}
              </ul>
              {f.downweight && <p className="mt-3 text-xs text-amber-700 dark:text-[#FFBB1C]">Downweighted: {f.downweight}</p>}
            </CardContent>
          </Card>

          <JudgmentCard f={f} judgedTop={judgedTop} onCite={jump} />
        </div>

        <section className="flex min-w-0 flex-col gap-4">
          {(f.snippets ?? []).map((s) => (
            <div key={s.id} id={`snip-${s.id}`} className="min-w-0 scroll-mt-24">
              <p className="mb-1.5 text-xs text-muted-foreground">
                <span className="font-mono text-foreground">{s.id}</span> · L{s.start}–{s.end} · {s.why}
              </p>
              <div className="max-h-[480px] overflow-auto rounded-lg border border-border">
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
                        className="flex items-center gap-1 font-sans text-xs text-[#FFBB1C] hover:text-[#ffd25a]"
                      >
                        GitHub <ExternalLink className="size-3" />
                      </a>
                    )
                  }
                />
              </div>
            </div>
          ))}
          {!f.snippets?.length && (
            <Card className="border-dashed">
              <CardContent className="text-xs text-muted-foreground">No code snippets attached to this finding.</CardContent>
            </Card>
          )}
        </section>
      </div>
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
    <Card className="border-[#F5B800]/60 bg-[#FFF9E6]/70 dark:border-[#FFBB1C]/35 dark:bg-[#191914]">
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
      <Pill className="bg-[#FFBB1C] font-semibold text-[#07122B]">LLM judgment</Pill>
      {n > 0 && <span className="font-mono text-[11px] text-emerald-700 dark:text-emerald-400">✓ {n}/{n} verified</span>}
      <span className="ml-auto font-mono text-[11px] text-muted-foreground">{j.model}</span>
    </div>
  )
}

function Block({ label, text, cites, onCite }: { label: string; text: string; cites?: Citation[]; onCite?: (sid: string) => void }) {
  return (
    <div>
      <dt className="mb-1 font-mono text-[11px] font-semibold uppercase tracking-wider text-[#7A5200] dark:text-[#FFBB1C]/85">{label}</dt>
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
            className="ml-1.5 inline-flex items-center rounded bg-[#022D94]/10 px-1.5 py-0.5 font-mono text-[11px] text-[#022D94] hover:bg-[#022D94]/20 dark:bg-[#FFBB1C]/15 dark:text-[#FFBB1C] dark:hover:bg-[#FFBB1C]/25"
          >
            {c.snippet} L{c.start}–{c.end}
          </button>
        ))}
      </dd>
    </div>
  )
}
