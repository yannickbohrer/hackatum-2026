import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select"
import { DIMENSION_OPTIONS } from "@/lib/config"
import type { Dimension } from "@/types"

interface Props {
  value: Dimension
  onChange: (value: Dimension) => void
  size?: "sm" | "default"
  className?: string
}

/** Shared ranking-dimension selector reused across GraphView, SystemModules, and ModuleDetail. */
export function DimensionSelect({ value, onChange, size = "sm", className }: Props) {
  return (
    <NativeSelect
      size={size}
      aria-label="Ranking dimension"
      value={value}
      onChange={(e) => onChange(e.target.value as Dimension)}
      className={className}
    >
      {DIMENSION_OPTIONS.map(([id, label]) => (
        <NativeSelectOption key={id} value={id}>
          {label}
        </NativeSelectOption>
      ))}
    </NativeSelect>
  )
}
