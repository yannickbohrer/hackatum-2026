import type { LastUnit, Schedule, ScheduleView, Timeline } from "@/types"

export const EVERY_LABELS: Record<Schedule["every"], string> = {
  day: "Every day",
  week: "Every week",
  "2weeks": "Every 2 weeks",
  month: "Every month",
  quarter: "Every quarter",
}

export const LAST_UNIT_LABELS: Record<LastUnit, string> = { day: "days", week: "weeks", month: "months" }

const STEP_DAYS = { day: 1, week: 7, "2weeks": 14, month: 30.4375, quarter: 91.3125 }
const UNIT_DAYS = { day: 1, week: 7, month: 30.4375 }

/** Rough number of points a schedule yields (the server resolves the exact commits and enforces the limit). */
export function estimatePoints(s: Schedule, today = new Date()): number {
  let days: number
  if (s.last) {
    days = s.last.n * UNIT_DAYS[s.last.unit]
  } else {
    if (!s.from) return 0
    const start = new Date(s.from)
    const end = s.to ? new Date(Math.min(new Date(s.to).getTime(), today.getTime())) : today
    if (Number.isNaN(start.getTime()) || end < start) return 0
    days = (end.getTime() - start.getTime()) / 86_400_000
  }
  return Math.floor(days / STEP_DAYS[s.every]) + 1 + (s.to ? 0 : 1)
}

export function describeSchedule(s: Schedule): string {
  const range = s.last ? `last ${s.last.n} ${LAST_UNIT_LABELS[s.last.unit]}` : `${s.from} → ${s.to ?? "newest"}`
  return `${range}, ${EVERY_LABELS[s.every].toLowerCase()}`
}

export async function listSchedules(): Promise<ScheduleView[] | null> {
  try {
    const res = await fetch("/api/schedules")
    return res.ok ? ((await res.json()) as ScheduleView[]) : null
  } catch {
    return null // static mode: no local server
  }
}

export async function saveSchedule(repo: string, s: Schedule): Promise<ScheduleView> {
  const res = await fetch(`/api/schedules/${encodeURIComponent(repo)}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(s),
  })
  const data = await res.json()
  if (!res.ok) throw new Error(data?.error ?? `HTTP ${res.status}`)
  return data as ScheduleView
}

/** Set a repo's history range: the timeline samples it, a single analysis looks at its end. */
export async function saveHistory(repo: string, from: string, until: string): Promise<ScheduleView> {
  const res = await fetch(`/api/history/${encodeURIComponent(repo)}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ history_from: from || null, history_until: until || null }),
  })
  const data = await res.json()
  if (!res.ok) throw new Error(data?.error ?? `HTTP ${res.status}`)
  return data as ScheduleView
}

export async function startTimeline(repo: string): Promise<ScheduleView> {
  const res = await fetch(`/api/timeline/${encodeURIComponent(repo)}/run`, { method: "POST" })
  const data = await res.json()
  if (!res.ok) throw new Error(data?.error ?? `HTTP ${res.status}`)
  return data as ScheduleView
}

export async function loadTimeline(repo: string): Promise<Timeline | null> {
  try {
    const res = await fetch(`/api/timeline/${encodeURIComponent(repo)}`)
    return res.ok ? ((await res.json()) as Timeline) : null
  } catch {
    return null
  }
}

export interface RepoDraft {
  url: string
  name?: string
  branch: string
  /** start of the history range */
  history_from: string
  /** end of the range; empty = the newest commit */
  history_until: string
  window_days: number
  schedule: Schedule
}

/** Add or update a repo (by its URL; the name defaults to the URL's last segment). */
export async function saveRepo(draft: RepoDraft): Promise<ScheduleView> {
  const res = await fetch("/api/repos", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(draft),
  })
  const data = await res.json()
  if (!res.ok) throw new Error(data?.error ?? `HTTP ${res.status}`)
  return data as ScheduleView
}

export async function deleteRepo(repo: string, deleteRuns = false): Promise<void> {
  const qs = deleteRuns ? "?delete_runs=1" : ""
  const res = await fetch(`/api/repos/${encodeURIComponent(repo)}${qs}`, { method: "DELETE" })
  if (!res.ok) throw new Error((await res.json().catch(() => null))?.error ?? `HTTP ${res.status}`)
}

/** owner/repo for GitHub URLs, else host/path. */
export function shortUrl(url: string | null): string {
  if (!url) return ""
  return url.replace(/^https?:\/\/(www\.)?github\.com\//, "").replace(/^https?:\/\//, "").replace(/\.git$/, "")
}
