export const fmt = (n: number) => n.toLocaleString("en-US")
export const dimLabel = (d: string) =>
  d === "change_risk"
    ? "change risk"
    : d === "code_smells"
      ? "code smells"
      : d === "hidden_coupling"
        ? "hidden coupling"
        : d

/** Classify Robert C. Martin instability I in [0, 1] into a human-readable band. */
export function instabilityLabel(i: number | undefined): { short: string; label: string; tone: "stable" | "balanced" | "volatile" } {
  const v = i ?? 0
  if (v < 0.35) return { short: v.toFixed(2), label: "Stable", tone: "stable" }
  if (v <= 0.65) return { short: v.toFixed(2), label: "Balanced", tone: "balanced" }
  return { short: v.toFixed(2), label: "Volatile", tone: "volatile" }
}

/** Split `code` spans out of LLM text so identifiers render as code. */
export function codeSpans(text: string): { code: boolean; text: string }[] {
  return text.split(/(`[^`]+`)/g).filter(Boolean).map((t) =>
    t.startsWith("`") && t.endsWith("`") ? { code: true, text: t.slice(1, -1) } : { code: false, text: t },
  )
}

export function langOf(file: string) {
  if (file.endsWith(".ts") || file.endsWith(".tsx")) return "typescript"
  if (file.endsWith(".js") || file.endsWith(".jsx")) return "javascript"
  if (file.endsWith(".java")) return "java"
  if (file.endsWith(".php")) return "php"
  if (file.endsWith(".rb")) return "ruby"
  return "text"
}
