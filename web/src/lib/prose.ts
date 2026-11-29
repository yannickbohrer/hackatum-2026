/** Metric and check identifiers the LLM sometimes writes verbatim, in plain words (display only). */
const METRIC_WORDS: [RegExp, string | ((m: string, ...g: string[]) => string)][] = [
  [/\bchurn_(\d+)d\b/gi, "$1-day churn"],
  [/\bcyclomatic_complexity\b/gi, "cyclomatic complexity"],
  [/\bmodularity_q\b/gi, "modularity Q"],
  [/\bfan_out\b/gi, "fan-out"],
  [/\bfan_in\b/gi, "fan-in"],
  [/\bpropagation_cost\b/gi, "propagation cost"],
  [/\bback_edges?\b/gi, "back-edge"],
  [/\bsdp_violations?\b/gi, "SDP violations"],
  [/\bworst_fn\b/gi, "worst function"],
  [/\bcycle_path\b/gi, "cycle path"],
  [/\bin_cycle\b/gi, "in a cycle"],
  [/\bccn\b/g, "CCN"],
  [/\b[CH]\d_([A-Z][A-Z_]+)\b/g, (_m, name: string) => `“${name.toLowerCase().replace(/_/g, " ")}”`],
]
export const humanize = (t: string) => METRIC_WORDS.reduce((acc, [re, w]) => acc.replace(re, w as string), t)
/** a measured number: not part of a word or of "90-day", without trailing punctuation */
export const NUMBER = /((?<![\w.])\d+(?:[.,]\d+)*%?(?![\w-]))/g
