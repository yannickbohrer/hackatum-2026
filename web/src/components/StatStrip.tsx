import { InfoTip } from "@/components/InfoTip"
import { cn } from "@/lib/utils"

export interface Stat {
  label: string
  value: string
  sub?: string
  tone?: "danger" | "warn" | "good"
  /** Short definition, shown via an accessible (i) popover. */
  hint?: string
}

/** Headline numbers laid straight on the page, separated by hairlines on wide screens. */
export function StatStrip({ stats, className, size = "lg" }: { stats: Stat[]; className?: string; size?: "lg" | "md" }) {
  return (
    <dl
      className={cn(
        "grid grid-cols-2 gap-x-6 gap-y-5 sm:grid-cols-3 lg:flex lg:gap-0 lg:divide-x lg:divide-border",
        className,
      )}
    >
      {stats.map((s) => (
        <div key={s.label} className="flex min-w-0 flex-col gap-0.5 lg:flex-1 lg:px-6 lg:first:pl-0 lg:last:pr-0">
          <dt className="flex items-center gap-1 text-xs text-muted-foreground">
            <span>{s.label}</span>
            {s.hint && <InfoTip title={s.label}>{s.hint}</InfoTip>}
          </dt>
          <dd
            className={cn(
              "font-semibold tracking-tight tabular-nums",
              size === "lg" ? "text-4xl" : "text-2xl",
              s.tone === "danger"
                ? "text-destructive"
                : s.tone === "warn"
                  ? "text-amber-700 dark:text-amber-300"
                  : s.tone === "good"
                    ? "text-emerald-700 dark:text-emerald-400"
                    : "text-heading",
            )}
          >
            {s.value}
          </dd>
          {s.sub && <dd className="text-xs text-muted-foreground">{s.sub}</dd>}
        </div>
      ))}
    </dl>
  )
}
