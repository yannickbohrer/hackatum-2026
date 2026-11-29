import { useEffect, useId, useLayoutEffect, useMemo, useRef, useState } from "react"
import { AlertTriangle, ChevronDown, Loader2, Pause, Play } from "lucide-react"

import { Button } from "@/components/ui/button"
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select"
import { Slider } from "@/components/ui/slider"
import { fmt } from "@/lib/format"
import { cn } from "@/lib/utils"
import type { Timeline, TimelineChange } from "@/types"

interface Props {
  timeline: Timeline
  /** sha of the report on screen */
  activeSha: string
  /** called once the slider rests on a point (debounced), not while dragging */
  onSelect: (sha: string) => void
  loading: boolean
}

const CHART_H = 72
const PAD_Y = 8
/** Half the slider thumb (size-3): Radix keeps the thumb inside the track, so its centre runs from 6px to width−6px. */
const INSET = 6
/** a YYYY-MM-DD label at 11px mono is about 67px wide */
const LABEL_W = 68
const LABEL_GAP = 12
/** how long autoplay rests on each point */
const STEP_MS = 900
const OPEN_KEY = "faultline.timeline.open"

function useWidth<T extends HTMLElement>() {
  const ref = useRef<T>(null)
  const [width, setWidth] = useState(0)
  useLayoutEffect(() => {
    const el = ref.current
    if (!el) return
    setWidth(el.clientWidth)
    const obs = new ResizeObserver(([e]) => setWidth(e.contentRect.width))
    obs.observe(el)
    return () => obs.disconnect()
  }, [])
  return [ref, width] as const
}

const day = (iso: string) => iso.slice(0, 10)
const value = (v: number | null | undefined) => (v == null ? "–" : fmt(v))

/** x position of point i, matching the slider thumb's centre. */
const xOf = (i: number, n: number, w: number) => (n <= 1 ? w / 2 : INSET + (i / (n - 1)) * (w - 2 * INSET))

function Chart({ values, labels, index, width, onPick }: { values: (number | null)[]; labels: string[]; index: number; width: number; onPick: (i: number) => void }) {
  const id = useId().replace(/:/g, "")
  const nums = values.filter((v): v is number => v != null)
  if (width === 0 || nums.length === 0) return <div style={{ height: CHART_H }} />
  const lo = Math.min(...nums)
  const hi = Math.max(...nums)
  const y = (v: number) => CHART_H - PAD_Y - (hi === lo ? 0.5 : (v - lo) / (hi - lo)) * (CHART_H - 2 * PAD_Y)
  const pts = values.map((v, i) => (v == null ? null : ([xOf(i, values.length, width), y(v)] as const)))
  const drawn = pts.filter((p): p is readonly [number, number] => p != null)
  const line = drawn.map((p, i) => `${i ? "L" : "M"}${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(" ")
  const area = drawn.length > 1 ? `${line} L${drawn[drawn.length - 1][0].toFixed(1)},${CHART_H} L${drawn[0][0].toFixed(1)},${CHART_H} Z` : ""
  const sel = pts[index]
  const cut = xOf(index, values.length, width) // everything up to the selected point is filled dark blue
  const full = { y: -PAD_Y, height: CHART_H + 2 * PAD_Y }

  return (
    <svg width={width} height={CHART_H} className="block overflow-visible" aria-hidden>
      <defs>
        <linearGradient id={`${id}-fill`} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" style={{ stopColor: "var(--primary)", stopOpacity: 0.32 }} />
          <stop offset="100%" style={{ stopColor: "var(--primary)", stopOpacity: 0.03 }} />
        </linearGradient>
        <clipPath id={`${id}-past`}>
          <rect x={-INSET} width={cut + INSET} {...full} />
        </clipPath>
        <clipPath id={`${id}-future`}>
          <rect x={cut} width={Math.max(0, width - cut + INSET)} {...full} />
        </clipPath>
      </defs>
      {area && <path d={area} className="fill-muted-foreground/[0.05]" clipPath={`url(#${id}-future)`} />}
      {area && <path d={area} fill={`url(#${id}-fill)`} clipPath={`url(#${id}-past)`} />}
      <path d={line} fill="none" className="stroke-muted-foreground/35" strokeWidth={1.5} strokeDasharray="3 4" strokeLinejoin="round" clipPath={`url(#${id}-future)`} />
      <path d={line} fill="none" className="stroke-primary" strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" clipPath={`url(#${id}-past)`} />
      {pts.map((p, i) =>
        p && i !== index ? (
          <g key={i} onClick={() => onPick(i)} className="group cursor-pointer">
            <title>{`${labels[i]}: ${value(values[i])}`}</title>
            <circle cx={p[0]} cy={p[1]} r={10} fill="transparent" />
            <circle cx={p[0]} cy={p[1]} r={2.5} className={cn(i < index ? "fill-primary" : "fill-muted-foreground/45", "group-hover:fill-link")} />
          </g>
        ) : null,
      )}
      {sel && <circle cx={sel[0]} cy={sel[1]} r={4.5} className="fill-primary stroke-background" strokeWidth={2} />}
    </svg>
  )
}

/** Date labels under the track: the first and last point, plus month starts where a label fits without touching another. */
function Axis({ dates, width }: { dates: string[]; width: number }) {
  const n = dates.length
  if (width === 0 || n === 0) return <div className="h-4" />
  const last = n - 1
  // horizontal extent of a label: the first is left-aligned, the last right-aligned, the rest centred
  const extent = (i: number): [number, number] => {
    const x = xOf(i, n, width)
    return i === 0 ? [0, LABEL_W] : i === last ? [width - LABEL_W, width] : [x - LABEL_W / 2, x + LABEL_W / 2]
  }
  const picks: number[] = []
  const tryAdd = (i: number) => {
    const [a, b] = extent(i)
    if (picks.every((j) => { const [c, d] = extent(j); return b + LABEL_GAP <= c || d + LABEL_GAP <= a })) picks.push(i)
  }
  tryAdd(0)
  if (n > 1) tryAdd(last)
  for (let i = 1; i < last; i++) if (dates[i].slice(0, 7) !== dates[i - 1].slice(0, 7)) tryAdd(i)
  return (
    <div className="relative h-4 font-mono text-[11px] text-muted-foreground tabular-nums" aria-hidden>
      {picks.map((i) => (
        <span
          key={i}
          className={cn("absolute top-0 whitespace-nowrap", i === 0 ? "" : i === last ? "-translate-x-full" : "-translate-x-1/2")}
          style={{ left: i === 0 ? 0 : i === last ? width : xOf(i, n, width) }}
        >
          {day(dates[i])}
        </span>
      ))}
    </div>
  )
}

function changeFacts(change: TimelineChange): { text: string; danger?: boolean }[] {
  const facts: { text: string; danger?: boolean }[] = []
  const nc = change.cycles_added.length
  const gc = change.cycles_removed.length
  if (nc) facts.push({ text: `${nc} new cycle${nc > 1 ? "s" : ""}`, danger: true })
  if (gc) facts.push({ text: `${gc} cycle${gc > 1 ? "s" : ""} gone` })
  if (change.edges_added || change.edges_removed) facts.push({ text: `+${fmt(change.edges_added)} / −${fmt(change.edges_removed)} module edges` })
  if (change.modules_added.length || change.modules_removed.length)
    facts.push({ text: `+${change.modules_added.length} / −${change.modules_removed.length} modules` })
  if (change.lens_added.length || change.lens_removed.length)
    facts.push({ text: `+${change.lens_added.length} / −${change.lens_removed.length} lens findings` })
  return facts
}

function readOpen(): boolean {
  try {
    return localStorage.getItem(OPEN_KEY) === "1"
  } catch {
    return false
  }
}

/** A repo's history on one ruled band: the chosen metric over time, a slider over the points, and what changed. */
export function TimelineScrubber({ timeline, activeSha, onSelect, loading }: Props) {
  const { points } = timeline
  const activeIndex = Math.max(0, points.findIndex((p) => p.sha === activeSha))
  const [index, setIndex] = useState(activeIndex)
  const [metric, setMetric] = useState(timeline.metrics.find((m) => m.key === "largest_scc")?.key ?? timeline.metrics[0].key)
  const [trackRef, width] = useWidth<HTMLDivElement>()
  const timer = useRef<number | null>(null)

  useEffect(() => setIndex(activeIndex), [activeIndex])
  useEffect(
    () => () => {
      if (timer.current) window.clearTimeout(timer.current)
    },
    [],
  )

  const move = (i: number) => {
    setIndex(i)
    if (timer.current) window.clearTimeout(timer.current)
    timer.current = window.setTimeout(() => points[i].sha !== activeSha && onSelect(points[i].sha), 250)
  }

  // Autoplay: one point at a time, stopping at the newest one. Any manual move pauses it.
  const [playing, setPlaying] = useState(false)
  const last = points.length - 1
  useEffect(() => {
    if (!playing) return
    if (index >= last) {
      setPlaying(false)
      return
    }
    const t = window.setTimeout(() => move(index + 1), STEP_MS)
    return () => window.clearTimeout(t)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [playing, index, last])
  const togglePlay = () => {
    if (playing) return setPlaying(false)
    if (index >= last) move(0)
    setPlaying(true)
  }
  const userMove = (i: number) => {
    setPlaying(false)
    move(i)
  }

  const [open, setOpen] = useState(readOpen)
  const toggleOpen = () =>
    setOpen((o) => {
      try {
        localStorage.setItem(OPEN_KEY, o ? "0" : "1")
      } catch {
        // storage blocked: the panel still toggles for this visit
      }
      return !o
    })

  const point = points[index]
  const values = useMemo(() => points.map((p) => p.metrics[metric] ?? null), [points, metric])
  const dates = useMemo(() => points.map((p) => p.committed_at), [points])
  const labels = useMemo(() => points.map((p) => day(p.committed_at)), [points])
  const metricLabel = timeline.metrics.find((m) => m.key === metric)?.label ?? metric
  const cur = point.metrics[metric]
  const prev = index > 0 ? points[index - 1].metrics[metric] : null
  const delta = prev != null && cur != null ? cur - prev : null
  const lowParse = point.parse.files_ok < 0.97

  const facts = index > 0 ? changeFacts(timeline.changes[index - 1]) : []
  const panelId = useId()
  const row = open ? "row-start-2" : "row-start-1"

  return (
    <section aria-label={`${timeline.repo} timeline`} className="mb-8 flex flex-col gap-4 border-b border-border pb-5">
      {open && (
        <div id={panelId} className="flex flex-col gap-4">
          <div className="flex flex-wrap items-start justify-between gap-x-10 gap-y-4">
            <dl className="flex min-w-0 flex-wrap items-start gap-x-10 gap-y-4">
              <div className="flex flex-col gap-0.5">
                <dt className="text-xs text-muted-foreground">{metricLabel}</dt>
                <dd className="text-4xl font-semibold tracking-tight text-heading tabular-nums">{value(cur)}</dd>
              </div>
              <div className="flex max-w-md flex-col gap-1 text-xs text-muted-foreground">
                <dt className="sr-only">Change since the previous point</dt>
                <dd>
                  <span className="font-mono text-foreground tabular-nums">
                    {delta == null ? "First point" : delta === 0 ? "±0" : `${delta > 0 ? "+" : "−"}${fmt(Math.abs(delta))}`}
                  </span>
                  {index > 0 && (
                    <>
                      {" "}since <span className="font-mono tabular-nums">{labels[index - 1]}</span>
                    </>
                  )}
                </dd>
                {index > 0 && (
                  <dd className="flex flex-wrap gap-x-3 gap-y-0.5 font-mono tabular-nums">
                    {facts.length === 0 ? (
                      <span className="font-sans">No structural change</span>
                    ) : (
                      facts.map((f) => (
                        <span key={f.text} className={f.danger ? "text-destructive" : "text-foreground"}>
                          {f.text}
                        </span>
                      ))
                    )}
                  </dd>
                )}
              </div>
              <div className="flex flex-col gap-1 text-xs text-muted-foreground">
                <dt className="sr-only">Commit</dt>
                <dd className="font-mono text-foreground tabular-nums">{day(point.committed_at)}</dd>
                <dd>
                  commit <span className="font-mono tabular-nums">{point.sha.slice(0, 10)}</span>
                </dd>
              </div>
            </dl>
            <NativeSelect aria-label="Metric" value={metric} onChange={(e) => setMetric(e.target.value)} className="w-full sm:w-56">
              {timeline.metrics.map((m) => (
                <NativeSelectOption key={m.key} value={m.key}>
                  {m.label}
                </NativeSelectOption>
              ))}
            </NativeSelect>
          </div>
        </div>
      )}

      {/* one grid so the chart, the slider and the date axis share the same column and line up point for point */}
      <div className="grid grid-cols-[auto_minmax(0,1fr)_auto_auto] items-center gap-x-3 gap-y-1.5">
        {open && (
          <div className="col-start-2 row-start-1">
            <Chart values={values} labels={labels} index={index} width={width} onPick={userMove} />
          </div>
        )}
        <Button
          size="icon"
          onClick={togglePlay}
          aria-label={playing ? "Pause timeline" : index >= last ? "Replay timeline from the start" : "Play timeline"}
          aria-pressed={playing}
          className={cn("col-start-1 size-8 shrink-0 rounded-full", row)}
        >
          {playing ? <Pause className="fill-current" /> : <Play className="translate-x-px fill-current" />}
        </Button>
        <div ref={trackRef} className={cn("col-start-2 min-w-0", row)}>
          <Slider
            min={0}
            max={last}
            step={1}
            value={[index]}
            onValueChange={([v]) => userMove(v)}
            aria-label={`${timeline.repo} timeline point`}
            aria-valuetext={`${labels[index]}, ${metricLabel} ${value(cur)}`}
          />
        </div>
        <span className={cn("col-start-3 flex shrink-0 items-center gap-1.5 text-xs text-muted-foreground", row)}>
          <span className="font-mono text-foreground tabular-nums">{day(point.committed_at)}</span>
          <span className="hidden font-mono tabular-nums sm:inline">
            {index + 1}/{points.length}
          </span>
          {loading && <Loader2 className="size-3 animate-spin" aria-label="Loading report" />}
        </span>
        <Button
          variant="ghost"
          size="icon-sm"
          onClick={toggleOpen}
          aria-expanded={open}
          aria-controls={panelId}
          aria-label={open ? "Hide timeline details" : "Show timeline details"}
          className={cn("col-start-4 shrink-0 text-muted-foreground", row)}
        >
          <ChevronDown className={cn("transition-transform duration-200", open && "rotate-180")} />
        </Button>
        {open && (
          <div className="col-start-2 row-start-3">
            <Axis dates={dates} width={width} />
          </div>
        )}
      </div>

      {open && (point.partial_window || lowParse) && (
        <p className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
          {point.partial_window && (
            <span className="inline-flex items-center gap-1.5">
              <AlertTriangle className="size-3.5" aria-hidden />
              Churn is understated here: the {point.window?.days ?? 365}-day window starts before the cloned history.
            </span>
          )}
          {lowParse && (
            <span className="inline-flex items-center gap-1.5">
              <AlertTriangle className="size-3.5" aria-hidden />
              Only <span className="font-mono tabular-nums">{(point.parse.files_ok * 100).toFixed(1)}%</span> of files parsed at this commit; counts may be low.
            </span>
          )}
        </p>
      )}
    </section>
  )
}
