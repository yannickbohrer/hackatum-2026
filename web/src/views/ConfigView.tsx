import { RotateCcw } from "lucide-react"

import type { PastRun } from "@/App"
import { AnalysisForm } from "@/components/AnalysisForm"
import { Field } from "@/components/form"
import { PageHeader, SettingsSection } from "@/components/layout"
import { PastRunsSection } from "@/components/PastRunsSection"
import { Segmented } from "@/components/Segmented"
import { Button } from "@/components/ui/button"
import { Checkbox } from "@/components/ui/checkbox"
import { Label } from "@/components/ui/label"
import { Slider } from "@/components/ui/slider"
import { isConfigModified } from "@/lib/config"
import type { Dimension, EdgeMode, Report, UiConfig } from "@/types"

interface Props {
  report: Report
  config: UiConfig
  onChange: (patch: Partial<UiConfig>) => void
  onReset: () => void
  onRunAnalysis: () => void
  analyzing: boolean
  analysisStatus: string | null
  pastRuns: PastRun[]
  activeRunId: string | null
  onSelectRun: (run: PastRun) => void
  onLoadReportFile: (file: File) => void
}

export function ConfigView({
  report,
  config,
  onChange,
  onReset,
  onRunAnalysis,
  analyzing,
  analysisStatus,
  pastRuns,
  activeRunId,
  onSelectRun,
  onLoadReportFile,
}: Props) {
  const modified = isConfigModified(config)

  return (
    <div className="mx-auto flex max-w-5xl flex-col gap-8">
      <PageHeader title="Config">
        {modified && (
          <Button variant="outline" size="sm" onClick={onReset}>
            <RotateCcw /> Reset filters and thresholds
          </Button>
        )}
      </PageHeader>

      <div>
        <SettingsSection title="Analysis">
          <AnalysisForm
            config={config}
            onChange={onChange}
            onRunAnalysis={onRunAnalysis}
            analyzing={analyzing}
            analysisStatus={analysisStatus}
          />
        </SettingsSection>

        <SettingsSection title="Past runs">
          <PastRunsSection
            pastRuns={pastRuns}
            activeRunId={activeRunId}
            onSelectRun={onSelectRun}
            onLoadReportFile={onLoadReportFile}
          />
        </SettingsSection>

        <SettingsSection title="Graph filters">
          <div className="grid gap-6 sm:grid-cols-2">
            <Field label="Edges">
              <Segmented<EdgeMode>
                label="Graph edges"
                value={config.edgeMode}
                onChange={(edgeMode) => onChange({ edgeMode })}
                options={[
                  ["back", "Back-edges"],
                  ["breaks", "Breaks"],
                  ["all", "All"],
                ]}
              />
            </Field>
            <Field label="Edge cap">
              <Segmented<number>
                label="Edge cap"
                value={config.edgeLimit}
                onChange={(edgeLimit) => onChange({ edgeLimit })}
                options={[
                  [12, "Top 12"],
                  [30, "Top 30"],
                  [Infinity, "All"],
                ]}
              />
            </Field>
            <Range
              label="Min edge weight"
              display={String(config.minEdgeWeight)}
              min={1}
              max={100}
              value={config.minEdgeWeight}
              onChange={(minEdgeWeight) => onChange({ minEdgeWeight })}
            />
            <div className="flex flex-col gap-3 sm:pt-6">
              <Label className="font-normal">
                <Checkbox checked={config.cycleOnly} onCheckedChange={(v) => onChange({ cycleOnly: v === true })} />
                Cycle members only
              </Label>
              <Label className="font-normal">
                <Checkbox checked={config.hideIsolated} onCheckedChange={(v) => onChange({ hideIsolated: v === true })} />
                Hide isolated modules
              </Label>
            </div>
          </div>
        </SettingsSection>

        <SettingsSection title="Findings">
          <Field label="Dimension">
            <Segmented<"all" | Dimension>
              label="Findings dimension"
              value={config.dimensionFilter}
              onChange={(dimensionFilter) => onChange({ dimensionFilter })}
              options={[
                ["all", "All"],
                ["coupling", "Coupling"],
                ["change_risk", "Change risk"],
              ]}
            />
          </Field>
        </SettingsSection>

        <SettingsSection title="Alert thresholds">
          <div className="grid gap-6 sm:grid-cols-3">
            <Range
              label="Boundary breaks"
              display={`≥ ${config.highBreaksThreshold}`}
              min={5}
              max={500}
              step={5}
              value={config.highBreaksThreshold}
              onChange={(highBreaksThreshold) => onChange({ highBreaksThreshold })}
            />
            <Range
              label="Exposure"
              display={`≥ ${config.highExposureThreshold}%`}
              min={10}
              max={100}
              step={5}
              value={config.highExposureThreshold}
              onChange={(highExposureThreshold) => onChange({ highExposureThreshold })}
            />
            <Range
              label="Incoming fan-in"
              display={`≥ ${config.highFanInThreshold}`}
              min={2}
              max={30}
              value={config.highFanInThreshold}
              onChange={(highFanInThreshold) => onChange({ highFanInThreshold })}
            />
          </div>
        </SettingsSection>

        <SettingsSection title="Loaded run">
          <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-1.5 text-sm">
            <dt className="text-muted-foreground">Repository</dt>
            <dd className="font-mono">{report.repo.name}</dd>
            <dt className="text-muted-foreground">Commit</dt>
            <dd className="font-mono">
              {report.repo.sha.slice(0, 10)} · {report.repo.committed_at.slice(0, 10)}
            </dd>
            <dt className="text-muted-foreground">Analysis sha256</dt>
            <dd className="font-mono">{report.analysis.sha256.slice(0, 16)}</dd>
          </dl>
        </SettingsSection>
      </div>
    </div>
  )
}

function Range({
  label,
  display,
  value,
  onChange,
  min,
  max,
  step = 1,
}: {
  label: string
  display: string
  value: number
  onChange: (v: number) => void
  min: number
  max: number
  step?: number
}) {
  return (
    <Field
      label={
        <span className="flex flex-1 items-baseline justify-between gap-3">
          {label}
          <span className="font-mono text-foreground">{display}</span>
        </span>
      }
    >
      <Slider
        aria-label={label}
        min={min}
        max={max}
        step={step}
        value={[value]}
        onValueChange={([v]) => onChange(v)}
        className="py-1.5"
      />
    </Field>
  )
}
