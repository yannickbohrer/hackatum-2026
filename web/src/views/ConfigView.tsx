import { BadgeCheck, ChevronDown } from "lucide-react"

import type { PastRun } from "@/App"
import { InfoTip } from "@/components/InfoTip"
import { PageHeader, SettingsSection } from "@/components/layout"
import { RepoTable } from "@/components/RepoTable"
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible"
import { fmt } from "@/lib/format"
import type { Report } from "@/types"
import { ComponentsView } from "@/views/Components"

interface Props {
  report: Report
  pastRuns: PastRun[]
  activeRunId: string | null
  onSelectRun: (run: PastRun) => void
  onLoadReportFile: (file: File) => void
  onSelectModule?: (name: string) => void
  onOpenTimeline?: (repo: string) => void
  onRepoRemoved?: (repo: string) => void
}

export function ConfigView({ report, pastRuns, activeRunId, onSelectRun, onLoadReportFile, onSelectModule, onOpenTimeline, onRepoRemoved }: Props) {
  const rc = report.receipt

  return (
    <div className="mx-auto flex max-w-5xl flex-col gap-8">
      <PageHeader title="Runs & Receipt" />

      <div>
        <SettingsSection title="Repositories">
          <RepoTable pastRuns={pastRuns} activeRunId={activeRunId} onSelectRun={onSelectRun} onLoadReportFile={onLoadReportFile} onOpenTimeline={onOpenTimeline} onRepoRemoved={onRepoRemoved} />
        </SettingsSection>

        <SettingsSection title="Verification receipt">
          <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-2 text-sm">
            <dt className="text-muted-foreground">Repository</dt>
            <dd className="font-mono">{report.repo.name}</dd>
            <dt className="text-muted-foreground">Commit</dt>
            <dd className="font-mono">
              {report.repo.sha.slice(0, 10)} · {report.repo.committed_at.slice(0, 10)}
            </dd>
            <dt className="flex items-center gap-1 text-muted-foreground">
              Analysis SHA-256
              <InfoTip title="Deterministic analysis fingerprint">
                Stages 1–5 are 100% deterministic and produce byte-identical analysis.json for the same commit SHA.
              </InfoTip>
            </dt>
            <dd className="font-mono">{report.analysis.sha256.slice(0, 20)}</dd>
            <dt className="text-muted-foreground">Parsed files</dt>
            <dd className="font-mono">
              {fmt(rc.parse_coverage.files)} ({(rc.parse_coverage.files_ok * 100).toFixed(2)}% ok) · {fmt(rc.loc)} LOC
            </dd>
            <dt className="text-muted-foreground">LLM Judge</dt>
            <dd className="font-mono">
              {rc.llm_backend} / {rc.model} · {rc.judged} candidates judged · {rc.llm_calls} calls ({rc.cache_hits} cache hits)
            </dd>
            <dt className="flex items-center gap-1 text-muted-foreground">
              Citation verification
              <InfoTip title="Mechanical interval verification (ADR 0017)">
                Every positive rubric check must cite exact line ranges inside the sent code slice. Invalid citations are stripped; checks with 0 valid citations get at most 1 retry and are otherwise downgraded to abstain.
              </InfoTip>
            </dt>
            <dd className="inline-flex items-center gap-1.5 font-mono text-emerald-700 dark:text-emerald-400">
              <BadgeCheck className="size-3.5" />
              {rc.citations_verified} verified · {rc.retries ?? 0} retries · {rc.downgraded_to_abstain ?? 0} downgraded ·{" "}
              {rc.dismissed_hubs ?? 0} hubs dismissed
            </dd>
          </dl>
        </SettingsSection>

        <SettingsSection title="Debug: Components & Artifacts">
          <Collapsible>
            <CollapsibleTrigger className="group inline-flex items-center gap-1.5 text-sm font-medium text-muted-foreground transition-colors hover:text-foreground">
              <ChevronDown className="size-4 transition-transform group-data-[state=closed]:-rotate-90" />
              Inspect build artifacts, role candidates &amp; clustering details
            </CollapsibleTrigger>
            <CollapsibleContent className="mt-6 border-t border-border pt-6">
              <ComponentsView report={report} onSelectModule={onSelectModule} />
            </CollapsibleContent>
          </Collapsible>
        </SettingsSection>
      </div>
    </div>
  )
}
