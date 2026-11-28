import type { PastRun } from "@/App"
import { AnalysisForm } from "@/components/AnalysisForm"
import { SubHeading } from "@/components/layout"
import { PastRunsSection } from "@/components/PastRunsSection"
import type { UiConfig } from "@/types"

interface Props {
  config: UiConfig
  onConfigChange: (patch: Partial<UiConfig>) => void
  onRunAnalysis: () => void
  analyzing: boolean
  analysisStatus: string | null
  pastRuns: PastRun[]
  loadingRuns: boolean
  onSelectRun: (run: PastRun) => void
  onLoadReportFile: (file: File) => void
}

export function StartView({
  config,
  onConfigChange,
  onRunAnalysis,
  analyzing,
  analysisStatus,
  pastRuns,
  loadingRuns,
  onSelectRun,
  onLoadReportFile,
}: Props) {
  return (
    <div className="mx-auto grid max-w-5xl gap-x-12 gap-y-10 pt-4 sm:pt-10 lg:grid-cols-[1fr_20rem]">
      <section className="flex min-w-0 flex-col gap-4">
        <h1 className="text-2xl font-semibold tracking-tight text-heading">
          Past runs
          {pastRuns.length > 0 && <span className="ml-2 font-mono text-base font-normal text-muted-foreground">{pastRuns.length}</span>}
        </h1>
        <PastRunsSection
          pastRuns={pastRuns}
          loading={loadingRuns}
          onSelectRun={onSelectRun}
          onLoadReportFile={onLoadReportFile}
        />
      </section>

      <section className="flex flex-col gap-5 self-start rounded-xl bg-muted/60 p-5 lg:mt-1">
        <SubHeading>New analysis</SubHeading>
        <AnalysisForm
          layout="stack"
          config={config}
          onChange={onConfigChange}
          onRunAnalysis={onRunAnalysis}
          analyzing={analyzing}
          analysisStatus={analysisStatus}
        />
      </section>
    </div>
  )
}
