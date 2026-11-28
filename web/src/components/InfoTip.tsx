import { Info } from "lucide-react"

import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover"
import { cn } from "@/lib/utils"

interface Props {
  title?: string
  children: React.ReactNode
  className?: string
  align?: "start" | "center" | "end"
}

/** Small (i) button that opens a concise plain-English explanation popover. */
export function InfoTip({ title, children, className, align = "center" }: Props) {
  return (
    <Popover>
      <PopoverTrigger asChild>
        <button
          type="button"
          onClick={(e) => e.stopPropagation()}
          aria-label={title ? `About ${title}` : "More information"}
          className={cn(
            "inline-flex size-4 shrink-0 items-center justify-center rounded-full text-muted-foreground/80 transition-colors hover:bg-muted hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
            className,
          )}
        >
          <Info className="size-3.5" />
        </button>
      </PopoverTrigger>
      <PopoverContent align={align} className="w-72 text-xs leading-relaxed text-muted-foreground">
        {title && <p className="mb-1 font-semibold text-heading">{title}</p>}
        <div>{children}</div>
      </PopoverContent>
    </Popover>
  )
}
