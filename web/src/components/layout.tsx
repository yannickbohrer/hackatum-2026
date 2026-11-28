import { cn } from "@/lib/utils"

/** Title row at the top of a view: title (+ optional count) left, controls right. */
export function PageHeader({
  title,
  count,
  children,
  className,
}: {
  title: React.ReactNode
  count?: React.ReactNode
  children?: React.ReactNode
  className?: string
}) {
  return (
    <div className={cn("flex flex-wrap items-end justify-between gap-x-6 gap-y-3", className)}>
      <h1 className="text-2xl font-semibold tracking-tight text-heading">
        {title}
        {count !== undefined && <span className="ml-2 font-mono text-base font-normal text-muted-foreground">{count}</span>}
      </h1>
      {children && <div className="flex w-full flex-wrap items-center gap-2 sm:w-auto">{children}</div>}
    </div>
  )
}

/** Settings-page row: heading in a left column, content on the right, ruled from the next section. */
export function SettingsSection({
  title,
  action,
  children,
}: {
  title: string
  action?: React.ReactNode
  children: React.ReactNode
}) {
  return (
    <section className="grid gap-x-10 gap-y-4 border-t border-border py-8 first:border-t-0 first:pt-0 md:grid-cols-[14rem_1fr]">
      <div className="flex items-start justify-between gap-3 md:flex-col md:justify-start">
        <h2 className="text-sm font-semibold text-heading">{title}</h2>
        {action}
      </div>
      <div className="min-w-0">{children}</div>
    </section>
  )
}

/** Small section heading used inside a page. */
export function SubHeading({ children, count, className }: { children: React.ReactNode; count?: React.ReactNode; className?: string }) {
  return (
    <h2 className={cn("text-sm font-semibold text-heading", className)}>
      {children}
      {count !== undefined && <span className="ml-1.5 font-mono text-xs font-normal text-muted-foreground">{count}</span>}
    </h2>
  )
}
