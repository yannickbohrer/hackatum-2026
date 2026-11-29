import { useState } from "react"
import { AlertTriangle, ChevronDown, Loader2, Plus } from "lucide-react"

import { AnalysisProgressCard } from "@/components/AnalysisForm"
import { ConfirmDialog } from "@/components/ConfirmDialog"
import { Field } from "@/components/form"
import { DEFAULT_SCHEDULE, ScheduleFields } from "@/components/ScheduleFields"
import { Segmented } from "@/components/Segmented"
import { Button } from "@/components/ui/button"
import { Checkbox } from "@/components/ui/checkbox"
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { DEFAULT_CONFIG, estimateEvalSeconds, EVAL_MAX, formatDuration } from "@/lib/config"
import { type RepoDraft, saveRepo, shortUrl, startTimeline } from "@/lib/timeline"
import { codeSpans } from "@/lib/format"
import type { UiConfig } from "@/types"

interface Props {
  config: UiConfig
  onConfigChange: (patch: Partial<UiConfig>) => void
  /** analyse the repo's newest commit; resolves when the analysis is done (or failed) */
  onAnalyze: (repo: string) => Promise<void>
  analyzingRepo: string | null
  analysisStatus: string | null
  /** the repo list should reload */
  onAdded: (repo: string) => void
}

const EMPTY: RepoDraft = { url: "", name: "", branch: "", history_from: "2024-03-01", history_until: "", window_days: 365, schedule: DEFAULT_SCHEDULE }

/** Add any Git repository: it is cloned on first use, its source roots are discovered by the analysis. */
export function AddRepoPanel({ config, onConfigChange, onAnalyze, analyzingRepo, analysisStatus, onAdded }: Props) {
  const [draft, setDraft] = useState<RepoDraft>(EMPTY)
  const [analyzeNow, setAnalyzeNow] = useState(true)
  const [buildTimeline, setBuildTimeline] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const patch = (p: Partial<RepoDraft>) => setDraft((d) => ({ ...d, ...p }))

  const [confirming, setConfirming] = useState(false)
  // Analysing and building a timeline take minutes, so they are confirmed; adding alone is not.
  const submit = (e: React.FormEvent) => {
    e.preventDefault()
    if (analyzeNow || buildTimeline) setConfirming(true)
    else void add()
  }

  const add = async () => {
    setConfirming(false)
    setBusy(true)
    setError(null)
    try {
      const saved = await saveRepo({ ...draft, url: draft.url.trim(), name: draft.name?.trim() || undefined })
      onAdded(saved.repo)
      setDraft(EMPTY)
      // one after the other: both need the clone, and the analysis makes it
      if (analyzeNow) await onAnalyze(saved.repo)
      if (buildTimeline) await startTimeline(saved.repo)
      onAdded(saved.repo)
    } catch (err) {
      setError(String(err instanceof Error ? err.message : err))
    } finally {
      setBusy(false)
    }
  }

  const repoLabel = shortUrl(draft.url) || "repository"

  const actions = [analyzeNow && "analyse its newest commit", buildTimeline && "build its timeline"].filter(Boolean).join(" and ")

  return (
    <form onSubmit={submit} className="flex flex-col gap-5">
      <ConfirmDialog
        open={confirming}
        title={`Add ${shortUrl(draft.url) || "the repository"}?`}
        description={<p>This clones the repository and will {actions}. That takes a few minutes; you can keep using the page meanwhile.</p>}
        confirmLabel={analyzeNow ? "Add and analyse" : "Add and build timeline"}
        onConfirm={() => void add()}
        onCancel={() => setConfirming(false)}
      />
      <Field label="Git URL" htmlFor="ar-url">
        <Input
          id="ar-url"
          value={draft.url}
          onChange={(e) => patch({ url: e.target.value })}
          placeholder="https://github.com/owner/repo"
          className="font-mono"
          required
          autoComplete="off"
          spellCheck={false}
        />
      </Field>

      <div className="grid grid-cols-2 gap-3">
        <Field label="History from" htmlFor="ar-since">
          <Input id="ar-since" type="date" value={draft.history_from} onChange={(e) => patch({ history_from: e.target.value })} className="font-mono tabular-nums dark:[color-scheme:dark]" required />
        </Field>
        <Field label="Until (empty = newest)" htmlFor="ar-until">
          <Input id="ar-until" type="date" value={draft.history_until} min={draft.history_from} onChange={(e) => patch({ history_until: e.target.value })} className="font-mono tabular-nums dark:[color-scheme:dark]" />
        </Field>
      </div>

      <Collapsible>
        <CollapsibleTrigger className="group inline-flex items-center gap-1 text-xs text-muted-foreground transition-colors hover:text-foreground">
          <ChevronDown className="size-3.5 transition-transform group-data-[state=closed]:-rotate-90" />
          Name, branch and churn window
        </CollapsibleTrigger>
        <CollapsibleContent className="mt-3 grid gap-4">
          <Field label="Name (default: from the URL)" htmlFor="ar-name">
            <Input id="ar-name" value={draft.name} onChange={(e) => patch({ name: e.target.value.toLowerCase() })} className="font-mono" />
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Branch" htmlFor="ar-branch">
              <Input id="ar-branch" value={draft.branch} onChange={(e) => patch({ branch: e.target.value })} placeholder="default" className="font-mono" />
            </Field>
            <Field label="Churn window (days)" htmlFor="ar-window">
              <Input id="ar-window" type="number" min={7} max={1095} value={draft.window_days} onChange={(e) => patch({ window_days: Number(e.target.value) || 365 })} className="font-mono tabular-nums" />
            </Field>
          </div>
        </CollapsibleContent>
      </Collapsible>

      <div className="flex flex-col gap-3 border-t border-border pt-4">
        <div className="flex items-center gap-2">
          <Checkbox id="ar-analyze" checked={analyzeNow} onCheckedChange={(v) => setAnalyzeNow(v === true)} />
          <Label htmlFor="ar-analyze" className="text-sm font-normal">
            {draft.history_until ? `Analyse the last commit up to ${draft.history_until}` : "Analyse the newest commit"}
          </Label>
        </div>
        {analyzeNow && (
          <div className="flex flex-col gap-2 pl-6">
            <div className="flex items-center gap-2">
              <Segmented<"top" | "all">
                label="Files the LLM evaluates"
                value={config.evalTop === 0 ? "all" : "top"}
                onChange={(m) => onConfigChange({ evalTop: m === "all" ? 0 : DEFAULT_CONFIG.evalTop })}
                options={[
                  ["top", "Top files"],
                  ["all", "All"],
                ]}
              />
              {config.evalTop > 0 && (
                <Input
                  type="number"
                  min={1}
                  max={EVAL_MAX}
                  aria-label="Number of files the LLM evaluates"
                  value={config.evalTop}
                  onChange={(e) => onConfigChange({ evalTop: Math.min(EVAL_MAX, Math.max(1, Math.floor(Number(e.target.value)) || 1)) })}
                  className="h-7 w-20 font-mono"
                />
              )}
            </div>
            <p className="text-xs text-muted-foreground">LLM review ≈ {formatDuration(estimateEvalSeconds(config.evalTop))} extra</p>
          </div>
        )}

        <div className="flex items-center gap-2">
          <Checkbox id="ar-timeline" checked={buildTimeline} onCheckedChange={(v) => setBuildTimeline(v === true)} />
          <Label htmlFor="ar-timeline" className="text-sm font-normal">
            Build a timeline
          </Label>
        </div>
        {buildTimeline && (
          <div className="pl-6">
            <ScheduleFields
              every={draft.schedule.every}
              onChange={(every) => patch({ schedule: { ...draft.schedule, every } })}
              from={draft.history_from}
              until={draft.history_until}
              idBase="ar-sched"
            />
          </div>
        )}
      </div>

      <Button type="submit" disabled={busy || !draft.url.trim()} className="w-fit">
        {busy ? <Loader2 className="animate-spin" /> : <Plus />}
        Add repository
      </Button>

      {analyzingRepo && <AnalysisProgressCard repoLabel={analyzingRepo || repoLabel} />}
      {error && (
        <p role="alert" className="flex items-start gap-1.5 text-xs text-destructive">
          <AlertTriangle className="mt-0.5 size-3.5 shrink-0" aria-hidden /> {error}
        </p>
      )}
      {analysisStatus && !analyzingRepo && (
        <p role="status" className="rounded-lg bg-background px-3.5 py-2.5 text-xs leading-relaxed text-foreground">
          {codeSpans(analysisStatus).map((part, i) =>
            part.code ? (
              <code key={i} className="rounded bg-muted px-1 py-0.5 font-mono text-[11px]">
                {part.text}
              </code>
            ) : (
              <span key={i}>{part.text}</span>
            ),
          )}
        </p>
      )}
    </form>
  )
}
