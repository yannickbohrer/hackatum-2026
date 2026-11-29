import type { PastRun } from "@/App"
import { AddRepoPanel } from "@/components/AddRepoPanel"
import { SubHeading } from "@/components/layout"
import { RepoTable } from "@/components/RepoTable"
import type { UiConfig } from "@/types"

interface Props {
  config: UiConfig
  onConfigChange: (patch: Partial<UiConfig>) => void
  onAnalyze: (repo: string) => Promise<void>
  analyzingRepo: string | null
  analysisStatus: string | null
  pastRuns: PastRun[]
  loadingRuns: boolean
  onSelectRun: (run: PastRun) => void
  onLoadReportFile: (file: File) => void
  onOpenTimeline: (repo: string) => void
  refreshKey: number
  onReposChanged: () => void
  onRepoRemoved?: (repo: string) => void
}

export function StartView({
  config,
  onConfigChange,
  onAnalyze,
  analyzingRepo,
  analysisStatus,
  pastRuns,
  loadingRuns,
  onSelectRun,
  onLoadReportFile,
  onOpenTimeline,
  refreshKey,
  onReposChanged,
  onRepoRemoved,
}: Props) {
  return (
    <div className="mx-auto grid max-w-6xl gap-x-12 gap-y-10 pt-4 sm:pt-10 lg:grid-cols-[minmax(0,1fr)_21rem]">
      <section className="flex min-w-0 flex-col gap-4">
        <h1 className="text-2xl font-semibold tracking-tight text-heading">Repositories</h1>
        <RepoTable
          pastRuns={pastRuns}
          loading={loadingRuns}
          onSelectRun={onSelectRun}
          onLoadReportFile={onLoadReportFile}
          onOpenTimeline={onOpenTimeline}
          onAnalyze={onAnalyze}
          analyzingRepo={analyzingRepo}
          refreshKey={refreshKey}
          onRepoRemoved={onRepoRemoved}
        />
      </section>

      <section className="flex flex-col gap-5 self-start rounded-xl bg-muted/60 p-5 lg:mt-1">
        <SubHeading>Add repository</SubHeading>
        <AddRepoPanel
          config={config}
          onConfigChange={onConfigChange}
          onAnalyze={onAnalyze}
          analyzingRepo={analyzingRepo}
          analysisStatus={analysisStatus}
          onAdded={onReposChanged}
        />
      </section>
    </div>
  )
}
