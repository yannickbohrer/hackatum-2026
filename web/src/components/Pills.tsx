import { Badge } from "@/components/ui/badge"
import { dimLabel } from "@/lib/format"
import { cn } from "@/lib/utils"
import type { Dimension } from "@/types"

export function DimensionPill({ d, className }: { d: Dimension; className?: string }) {
  return (
    <Badge
      variant="secondary"
      className={cn(
        "font-normal",
        d === "coupling" ? "bg-accent text-accent-foreground" : "bg-sky-500/10 text-sky-800 dark:bg-sky-500/15 dark:text-sky-300",
        className,
      )}
    >
      {dimLabel(d)}
    </Badge>
  )
}
