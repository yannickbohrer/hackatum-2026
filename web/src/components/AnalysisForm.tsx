import { useEffect, useState } from "react"
import { CheckCircle2, Circle, Loader2, Play } from "lucide-react"

import { Field } from "@/components/form"
import { Segmented } from "@/components/Segmented"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select"
import { DEFAULT_CONFIG, estimateEvalSeconds, EVAL_MAX, formatDuration, REPOS } from "@/lib/config"
import { codeSpans } from "@/lib/format"
import { cn } from "@/lib/utils"
import type { TimelineMode, UiConfig } from "@/types"

const STAGES = [
  { label: "Cloning repository & checking out snapshot", at: 0 },
  { label: "Parsing source files & building import graph", at: 8 },
  { label: "Discovering artifacts & clustering components", at: 24 },
  { label: "Computing cycles, instability & change risk", at: 44 },
  { label: "Generating report & evaluating top findings", at: 64 },
] as const

const DEFAULT_ESTIMATE_S = 75

export function AnalysisProgressCard({ repoLabel }: { repoLabel: string }) {
  const [elapsed, setElapsed] = useState(0)

  useEffect(() => {
    const started = Date.now()
    setElapsed(0)
    const id = window.setInterval(() => {
      setElapsed(Math.floor((Date.now() - started) / 1000))
    }, 500)
    return () => window.clearInterval(id)
  }, [])

  // Smooth asymptotic progress: climbs steadily through stages, eases toward 96% for large repos
  const progress = Math.min(96, Math.round(96 * (1 - Math.exp(-elapsed / 42))))
  const activeIdx = STAGES.reduce((acc, st, i) => (elapsed >= st.at ? i : acc), 0)
  const estTotal = elapsed < DEFAULT_ESTIMATE_S - 10 ? DEFAULT_ESTIMATE_S : Math.ceil((elapsed + 20) / 15) * 15
  const remaining = Math.max(0, estTotal - elapsed)

  return (
    <div
      role="status"
      aria-live="polite"
      className="flex flex-col gap-3 rounded-xl border border-border bg-card p-3.5 shadow-xs"
    >
      <div className="flex items-center justify-between gap-2">
        <div className="flex min-w-0 items-center gap-2">
          <Loader2 className="size-4 shrink-0 animate-spin text-primary" />
          <span className="truncate text-xs font-semibold text-heading">
            Analyzing {repoLabel}
          </span>
        </div>
        <span className="shrink-0 font-mono text-xs font-medium text-primary">
          {progress}%
        </span>
      </div>

      <div className="h-2 w-full overflow-hidden rounded-full bg-muted">
        <div
          className="h-full rounded-full bg-primary transition-all duration-500 ease-out"
          style={{ width: `${Math.max(4, progress)}%` }}
        />
      </div>

      <div className="flex items-center justify-between font-mono text-[11px] text-muted-foreground">
        <span>Elapsed {formatDuration(elapsed)}</span>
        <span>{elapsed >= 90 ? "Almost done…" : `Est. ~${formatDuration(remaining)} left`}</span>
      </div>

      <ul className="flex flex-col gap-1.5 border-t border-border/70 pt-2.5">
        {STAGES.map((st, idx) => {
          const done = idx < activeIdx
          const current = idx === activeIdx
          return (
            <li
              key={st.label}
              className={cn(
                "flex items-center gap-2 text-[11px] transition-colors",
                done
                  ? "text-muted-foreground"
                  : current
                    ? "font-medium text-foreground"
                    : "text-muted-foreground/55",
              )}
            >
              {done ? (
                <CheckCircle2 className="size-3.5 shrink-0 text-emerald-500" />
              ) : current ? (
                <Loader2 className="size-3.5 shrink-0 animate-spin text-primary" />
              ) : (
                <Circle className="size-3.5 shrink-0 opacity-40" />
              )}
              <span className="truncate">{st.label}</span>
            </li>
          )
        })}
      </ul>
    </div>
  )
}

interface Props {
  config: UiConfig
  onChange: (patch: Partial<UiConfig>) => void
  onRunAnalysis: () => void
  analyzing: boolean
  analysisStatus: string | null
  /** "stack": one column (narrow panel). "grid": two columns (settings page). */
  layout?: "stack" | "grid"
}

export function AnalysisForm({ config, onChange, onRunAnalysis, analyzing, analysisStatus, layout = "grid" }: Props) {
  return (
    <div className={cn("grid gap-5", layout === "grid" && "sm:grid-cols-2")}>
      <Field label="Repository" htmlFor="af-repo">
        <div className="flex flex-col gap-2">
          <NativeSelect id="af-repo" className="w-full" value={config.repo} onChange={(e) => onChange({ repo: e.target.value })}>
            {REPOS.map((r) => (
              <NativeSelectOption key={r} value={r}>
                {r}
              </NativeSelectOption>
            ))}
            <NativeSelectOption value="custom">Custom Git URL…</NativeSelectOption>
          </NativeSelect>
          {config.repo === "custom" && (
            <Input
              id="af-custom-url"
              type="url"
              value={config.customRepoUrl ?? ""}
              onChange={(e) => onChange({ customRepoUrl: e.target.value })}
              placeholder="https://github.com/owner/repo"
              aria-label="Custom Git repository URL"
              className="font-mono text-xs"
            />
          )}
        </div>
      </Field>

      <Field label="Timeline">
        <Segmented<TimelineMode>
          label="Timeline mode"
          value={config.timelineMode}
          onChange={(timelineMode) => onChange({ timelineMode })}
          options={[
            ["date_range", "Date range"],
            ["commits", "Last N commits"],
          ]}
        />
      </Field>

      {config.timelineMode === "date_range" ? (
        <>
          <Field label="Start date" htmlFor="af-start">
            <Input
              id="af-start"
              type="date"
              value={config.startDate}
              onChange={(e) => onChange({ startDate: e.target.value })}
              className="font-mono dark:[color-scheme:dark]"
            />
          </Field>
          <Field label="End date" htmlFor="af-end">
            <Input
              id="af-end"
              type="date"
              value={config.endDate}
              onChange={(e) => onChange({ endDate: e.target.value })}
              className="font-mono dark:[color-scheme:dark]"
            />
          </Field>
        </>
      ) : (
        <Field label="Number of commits" htmlFor="af-commits">
          <Input
            id="af-commits"
            type="number"
            min={1}
            max={50000}
            value={config.lastCommits}
            onChange={(e) => onChange({ lastCommits: Math.max(1, Number(e.target.value) || 1) })}
            className="font-mono"
          />
        </Field>
      )}

      <Field label="LLM evaluation">
        <div className="flex flex-col gap-2">
          <div className="flex items-center gap-2">
            <Segmented<"top" | "all">
              label="Files to evaluate"
              value={config.evalTop === 0 ? "all" : "top"}
              onChange={(m) => onChange({ evalTop: m === "all" ? 0 : DEFAULT_CONFIG.evalTop })}
              options={[
                ["top", "Top files"],
                ["all", "All"],
              ]}
            />
            {config.evalTop > 0 && (
              <Input
                id="af-top"
                type="number"
                min={1}
                max={EVAL_MAX}
                aria-label="Number of files to evaluate"
                value={config.evalTop}
                onChange={(e) => onChange({ evalTop: Math.min(EVAL_MAX, Math.max(1, Math.floor(Number(e.target.value)) || 1)) })}
                className="h-7 w-20 font-mono"
              />
            )}
          </div>
          <p className="text-xs text-muted-foreground">≈ {formatDuration(estimateEvalSeconds(config.evalTop))} extra</p>
        </div>
      </Field>

      <div className={cn("flex flex-col gap-3", layout === "grid" && "sm:col-span-2")}>
        <Button onClick={onRunAnalysis} disabled={analyzing} className="w-fit">
          {analyzing ? <Loader2 className="animate-spin" /> : <Play />}
          {analyzing ? "Running…" : "Run analysis"}
        </Button>
        {analyzing && (
          <AnalysisProgressCard
            repoLabel={
              config.repo === "custom"
                ? (config.customRepoUrl?.trim().replace(/^https?:\/\/(www\.)?/, "").replace(/\.git$/, "") || "custom repo")
                : config.repo
            }
          />
        )}
        {!analyzing && analysisStatus && (
          <p role="status" className="rounded-lg bg-muted px-3.5 py-2.5 text-xs leading-relaxed text-foreground">
            {codeSpans(analysisStatus).map((part, i) =>
              part.code ? (
                <code key={i} className="rounded bg-background px-1 py-0.5 font-mono text-[11px]">
                  {part.text}
                </code>
              ) : (
                <span key={i}>{part.text}</span>
              ),
            )}
          </p>
        )}
      </div>
    </div>
  )
}
