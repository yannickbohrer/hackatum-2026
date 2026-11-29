import { Field } from "@/components/form"
import { Segmented } from "@/components/Segmented"
import { Input } from "@/components/ui/input"
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select"
import { EVERY_LABELS, LAST_UNIT_LABELS, estimatePoints } from "@/lib/timeline"
import type { LastUnit, Schedule, ScheduleEvery } from "@/types"

const SECONDS_PER_POINT = 20

export const DEFAULT_SCHEDULE: Schedule = { last: { n: 3, unit: "month" }, from: null, to: null, every: "week" }

export const sameSchedule = (a: Schedule, b: Schedule | null | undefined) =>
  !!b && a.every === b.every && a.last?.n === b.last?.n && a.last?.unit === b.last?.unit && (a.from ?? "") === (b.from ?? "") && (a.to ?? "") === (b.to ?? "")

export function duration(points: number): [string, string] {
  const s = points * SECONDS_PER_POINT
  return s < 90 ? [String(s), "s"] : s < 5400 ? [String(Math.round(s / 60)), "min"] : [(s / 3600).toFixed(1), "h"]
}

/** Range (last N or fixed dates) and frequency of a repo's timeline. */
export function ScheduleFields({ value, onChange, idBase, compact = false }: { value: Schedule; onChange: (s: Schedule) => void; idBase: string; compact?: boolean }) {
  const patch = (p: Partial<Schedule>) => onChange({ ...value, ...p })
  const estimate = estimatePoints(value)
  const [num, unit] = duration(estimate)
  return (
    <div className="flex flex-col gap-4">
      <Field label="Range">
        <Segmented<"last" | "fixed">
          label="Range"
          value={value.last ? "last" : "fixed"}
          onChange={(m) => (m === "last" ? patch({ last: { n: 3, unit: "month" }, from: null, to: null }) : patch({ last: null, from: value.from ?? "2025-03-01" }))}
          options={[
            ["last", "Last N"],
            ["fixed", "Fixed dates"],
          ]}
        />
      </Field>
      <div className={compact ? "grid grid-cols-2 gap-3" : "grid gap-4 sm:grid-cols-2"}>
        {value.last ? (
          <>
            <Field label="Last" htmlFor={`${idBase}-n`}>
              <Input
                id={`${idBase}-n`}
                type="number"
                inputMode="numeric"
                min={1}
                max={120}
                value={value.last.n}
                onChange={(e) => patch({ last: { n: Math.max(1, Number(e.target.value) || 1), unit: value.last!.unit } })}
                className="font-mono tabular-nums"
              />
            </Field>
            <Field label="Unit" htmlFor={`${idBase}-unit`}>
              <NativeSelect id={`${idBase}-unit`} className="w-full" value={value.last.unit} onChange={(e) => patch({ last: { n: value.last!.n, unit: e.target.value as LastUnit } })}>
                {(Object.keys(LAST_UNIT_LABELS) as LastUnit[]).map((u) => (
                  <NativeSelectOption key={u} value={u}>
                    {LAST_UNIT_LABELS[u]}
                  </NativeSelectOption>
                ))}
              </NativeSelect>
            </Field>
          </>
        ) : (
          <>
            <Field label="From" htmlFor={`${idBase}-from`}>
              <Input id={`${idBase}-from`} type="date" value={value.from ?? ""} onChange={(e) => patch({ from: e.target.value || null })} className="font-mono tabular-nums dark:[color-scheme:dark]" />
            </Field>
            <Field label="Until" htmlFor={`${idBase}-to`}>
              <Input id={`${idBase}-to`} type="date" value={value.to ?? ""} onChange={(e) => patch({ to: e.target.value || null })} className="font-mono tabular-nums dark:[color-scheme:dark]" />
            </Field>
          </>
        )}
        <Field label="How often" htmlFor={`${idBase}-every`} className={compact ? "col-span-2" : undefined}>
          <NativeSelect id={`${idBase}-every`} className="w-full" value={value.every} onChange={(e) => patch({ every: e.target.value as ScheduleEvery })}>
            {(Object.keys(EVERY_LABELS) as ScheduleEvery[]).map((k) => (
              <NativeSelectOption key={k} value={k}>
                {EVERY_LABELS[k]}
              </NativeSelectOption>
            ))}
          </NativeSelect>
        </Field>
      </div>
      <p className="text-xs text-muted-foreground">
        {value.last ? "Counted back from the newest commit. " : "Empty Until = newest commit. "}
        ≈ <span className="font-mono text-foreground tabular-nums">{estimate}</span> points, up to <span className="font-mono tabular-nums">{num}</span> {unit} for a first run.
        Points already analysed are reused.
      </p>
    </div>
  )
}
