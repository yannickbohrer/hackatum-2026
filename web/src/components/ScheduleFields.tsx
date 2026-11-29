import { Field } from "@/components/form"
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select"
import { EVERY_LABELS, estimatePoints } from "@/lib/timeline"
import type { Schedule, ScheduleEvery } from "@/types"

const SECONDS_PER_POINT = 20

/** A timeline samples the repo's history range (History from → Until); only the frequency is chosen here. */
export const DEFAULT_SCHEDULE: Schedule = { last: null, from: null, to: null, every: "week" }

export const sameSchedule = (a: Schedule, b: Schedule | null | undefined) =>
  !!b && a.every === b.every && a.last?.n === b.last?.n && a.last?.unit === b.last?.unit && (a.from ?? "") === (b.from ?? "") && (a.to ?? "") === (b.to ?? "")

export function duration(points: number): [string, string] {
  const s = points * SECONDS_PER_POINT
  return s < 90 ? [String(s), "s"] : s < 5400 ? [String(Math.round(s / 60)), "min"] : [(s / 3600).toFixed(1), "h"]
}

/** The timeline's frequency over the repo's history range, with the resulting number of points. */
export function ScheduleFields({
  every,
  onChange,
  from,
  until,
  idBase,
}: {
  every: ScheduleEvery
  onChange: (every: ScheduleEvery) => void
  from: string
  until: string
  idBase: string
}) {
  const estimate = estimatePoints({ last: null, from: from || null, to: until || null, every })
  const [num, unit] = duration(estimate)
  return (
    <div className="flex flex-col gap-3">
      <Field label="How often" htmlFor={`${idBase}-every`}>
        <NativeSelect id={`${idBase}-every`} className="w-full" value={every} onChange={(e) => onChange(e.target.value as ScheduleEvery)}>
          {(Object.keys(EVERY_LABELS) as ScheduleEvery[]).map((k) => (
            <NativeSelectOption key={k} value={k}>
              {EVERY_LABELS[k]}
            </NativeSelectOption>
          ))}
        </NativeSelect>
      </Field>
      <p className="text-xs text-muted-foreground">
        From <span className="font-mono tabular-nums">{from || "—"}</span> to{" "}
        <span className="font-mono tabular-nums">{until || "the newest commit"}</span>: ≈{" "}
        <span className="font-mono text-foreground tabular-nums">{estimate}</span> points, up to{" "}
        <span className="font-mono tabular-nums">{num}</span> {unit} for a first run. Points already analysed are reused.
      </p>
    </div>
  )
}
