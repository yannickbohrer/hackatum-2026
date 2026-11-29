import { humanize } from "@/lib/prose"
import type { Report } from "@/types"

const sentence = (t: string) => {
  const h = humanize(t)
  return h.charAt(0).toUpperCase() + h.slice(1)
}

/** The repo's LLM summary ("At a glance"): one headline and a few grounded bullets. */
export function RepoSummary({ summary }: { summary: NonNullable<Report["repo_summary"]> }) {
  if (!summary.headline && summary.bullets.length === 0) return null
  return (
    <section aria-label="Executive summary" className="rounded-lg border border-border bg-card px-4 py-3.5">
      <div className="mb-1.5 text-xs">
        <span className="font-semibold uppercase tracking-wide text-heading">At a glance</span>
      </div>
      {summary.headline && <p className="text-sm font-medium leading-relaxed text-foreground">{sentence(summary.headline)}</p>}
      {summary.bullets.length > 0 && (
        <ul className="mt-2 list-disc space-y-1 pl-4 text-xs leading-relaxed text-muted-foreground">
          {summary.bullets.map((b, i) => (
            <li key={i}>{sentence(b)}</li>
          ))}
        </ul>
      )}
    </section>
  )
}
