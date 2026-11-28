import { ExternalLink } from "lucide-react"

import { BorderBeam } from "@/components/ui/border-beam"
import { CodeBlock } from "@/components/ui/code-block"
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
    <article className="flex flex-col gap-6">
      <header>
        <div className="flex flex-wrap items-center gap-2 text-sm text-zinc-400">
          {f.rank !== undefined && <span className="font-mono">Finding #{f.rank}</span>}
          <DimensionPill d={f.dimension} />
          {f.score !== undefined && (
            <span>
              score {f.score.toFixed(4)}
              {f.convergence !== undefined ? ` · ${f.convergence} converging facts` : ""}
            </span>
          )}
        </div>
        <h3 className="mt-2 text-2xl font-semibold tracking-tight md:text-3xl">{f.entity.name}</h3>
        <div className="mt-1 flex flex-wrap items-center gap-2 font-mono text-xs text-zinc-500">
          <span className="break-all">{f.entity.file ?? `module ${f.entity.module}`}</span>
          {onSelectModule && f.entity.module && (
            <button
              onClick={() => onSelectModule(f.entity.module)}
              className="rounded-md bg-white/[0.06] px-2 py-0.5 text-indigo-300 transition-colors hover:bg-indigo-500/20"
            >
              module: {f.entity.module}
            </button>
          )}
        </div>
      </header>

      <div className="grid gap-6 2xl:grid-cols-2">
        <div className="flex flex-col gap-6">
          {/* 1 · deterministic facts */}
          <section className="relative overflow-hidden rounded-2xl border border-white/10 bg-black p-6">
            <BorderBeam size={120} duration={9} colorFrom="#818cf8" colorTo="#f472b6" />
            <h4 className="mb-4 text-xs font-medium uppercase tracking-widest text-zinc-500">Measured facts</h4>
            <ul className="flex flex-col gap-4">
              {f.facts.map((x) => (
                <li key={x.id} className={cn(x.converging === false && "opacity-50")}>
                  <div className="flex items-baseline justify-between gap-4">
                    <span className="text-[15px] text-zinc-100">{x.label}</span>
                    <span className="shrink-0 font-mono text-xs text-zinc-500">
                      {x.id}
                      {x.pct !== undefined ? ` · ${pct(x.pct)}` : ""}
                    </span>
                  </div>
                  {x.pct !== undefined && (
                    <div className="relative mt-2 h-1.5 rounded-full bg-white/10">
                      <div
                        className={cn("h-full rounded-full", x.converging !== false ? "bg-indigo-400" : "bg-zinc-600")}
                        style={{ width: `${x.pct * 100}%` }}
                      />
                      <span className="absolute -top-1 left-[90%] h-3.5 w-px bg-zinc-400" />
                    </div>
                  )}
                </li>
              ))}
            </ul>
            {f.downweight && <p className="mt-4 text-sm text-amber-300/80">Downweighted: {f.downweight}</p>}
          </section>

          {/* 2 · LLM judgment */}
          <JudgmentCard f={f} judgedTop={judgedTop} onCite={jump} />
        </div>

        {/* 3 · cited code snippets */}
        <section className="flex flex-col gap-4">
          {(f.snippets ?? []).map((s) => (
            <div key={s.id} id={`snip-${s.id}`} className="scroll-mt-40">
              <p className="mb-1.5 text-xs text-zinc-500">
                <span className="font-mono text-zinc-300">{s.id}</span> · L{s.start}–{s.end} · {s.why}
              </p>
              <div className="max-h-[520px] overflow-auto rounded-lg">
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
                        className="flex items-center gap-1 font-sans text-xs text-indigo-300 hover:text-indigo-200"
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
            <p className="rounded-2xl border border-dashed border-white/10 p-6 text-sm text-zinc-500">
              No code embedded: only judged top findings carry source snippets.
            </p>
          )}
        </section>
      </div>
    </article>
  )
}

function JudgmentCard({ f, judgedTop, onCite }: { f: Finding; judgedTop: number; onCite: (sid: string) => void }) {
  const j = f.judgment
  const frame = "rounded-2xl border border-violet-500/40 bg-violet-500/[0.04] p-6"
  if (!j)
    return (
      <section className={cn(frame, "border-dashed border-white/15 bg-transparent text-sm text-zinc-400")}>
        {f.rank !== undefined && f.rank <= judgedTop
          ? "The judgment for this finding was dropped by the validators (a citation, name or number did not check out)."
          : `Not judged: only the top ${judgedTop} findings get an LLM judgment. The facts above stand on their own.`}
      </section>
    )
  if (j.abstain)
    return (
      <section className={frame}>
        <JudgmentHeader j={j} n={0} />
        <p className="mt-3 text-zinc-300">The model abstained: {j.abstain_reason}</p>
      </section>
    )
  const fc = j.first_cut_refactor
  const n = j.root_cause_diagnosis.citations.length + fc.citations.length
  return (
    <section className={frame}>
      <JudgmentHeader j={j} n={n} />
      <dl className="mt-4 flex flex-col gap-4 text-[15px] leading-relaxed">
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
      <Pill className="bg-violet-500/20 text-violet-200">LLM judgment</Pill>
      {n > 0 && <Pill className="bg-emerald-500/15 text-emerald-300">✓ {n}/{n} citations verified</Pill>}
      <span className="ml-auto font-mono text-xs text-zinc-500">
        {j.model} · {j.prompt_version}
      </span>
    </div>
  )
}

function Block({ label, text, cites, onCite }: { label: string; text: string; cites?: Citation[]; onCite?: (sid: string) => void }) {
  return (
    <div>
      <dt className="mb-1 font-mono text-[11px] uppercase tracking-widest text-zinc-500">{label}</dt>
      <dd className="text-zinc-200">
        {codeSpans(text).map((p, i) =>
          p.code ? (
            <code key={i} className="rounded bg-white/10 px-1 py-0.5 font-mono text-[13px] text-zinc-100">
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
            className="ml-2 inline-flex items-center rounded-md bg-indigo-500/15 px-1.5 py-0.5 font-mono text-xs text-indigo-300 hover:bg-indigo-500/25"
          >
            {c.snippet} L{c.start}–{c.end}
            {c.verified && " ✓"}
          </button>
        ))}
      </dd>
    </div>
  )
}
