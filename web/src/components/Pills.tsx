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
        d === "coupling"
          ? "bg-accent text-accent-foreground"
          : d === "code_smells"
            ? "bg-amber-500/10 text-amber-800 dark:bg-amber-500/15 dark:text-amber-300"
            : d === "hidden_coupling"
              ? "bg-violet-500/10 text-violet-800 dark:bg-violet-500/15 dark:text-violet-300"
              : "bg-sky-500/10 text-sky-800 dark:bg-sky-500/15 dark:text-sky-300",
        className,
      )}
    >
      {dimLabel(d)}
    </Badge>
  )
}
