import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"
import { cn } from "@/lib/utils"

interface Props<T extends string | number> {
  value: T
  onChange: (v: T) => void
  options: readonly (readonly [T, string])[]
  label?: string
  className?: string
}

/** Typed single-choice adapter over shadcn ToggleGroup (keeps one option always selected, supports numeric values). */
export function Segmented<T extends string | number>({ value, onChange, options, label, className }: Props<T>) {
  return (
    <ToggleGroup
      type="single"
      variant="outline"
      size="sm"
      spacing={0}
      aria-label={label}
      value={String(value)}
      onValueChange={(v) => {
        const hit = options.find(([o]) => String(o) === v)
        if (hit) onChange(hit[0])
      }}
      className={className}
    >
      {options.map(([v, text]) => (
        <ToggleGroupItem
          key={String(v)}
          value={String(v)}
          className={cn(
            "text-xs text-muted-foreground",
            "data-[state=on]:border-primary data-[state=on]:bg-primary data-[state=on]:text-primary-foreground",
          )}
        >
          {text}
        </ToggleGroupItem>
      ))}
    </ToggleGroup>
  )
}
