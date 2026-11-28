export const fmt = (n: number) => n.toLocaleString("en-US")
export const pct = (p: number) => `p${(p * 100).toFixed(1)}`
export const dimLabel = (d: string) => (d === "change_risk" ? "change risk" : d)
export const short = (id: string) => id.replace(/^m:/, "")

/** Split `code` spans out of LLM text so identifiers render as code. */
export function codeSpans(text: string): { code: boolean; text: string }[] {
  return text.split(/(`[^`]+`)/g).filter(Boolean).map((t) =>
    t.startsWith("`") && t.endsWith("`") ? { code: true, text: t.slice(1, -1) } : { code: false, text: t },
  )
}

export function langOf(file: string) {
  return file.endsWith(".ts") ? "typescript" : file.endsWith(".java") ? "java" : "text"
}
