// Shape of report.json (faultline.report/2) with forward-compatible optional fields
// for upcoming system-component clustering and multi-snapshot timelines.

export type Dimension = "coupling" | "change_risk"

export interface Fact {
  id: string
  dimension: Dimension
  value: number
  pct?: number
  converging?: boolean
  label: string
}

export interface Snippet {
  id: string
  file: string
  start: number
  end: number
  why: string
  permalink: string | null
  code: string
}

export interface Citation {
  snippet: string
  start: number
  end: number
  verified?: boolean
}

export interface Judgment {
  abstain: boolean
  abstain_reason: string
  symptom_summary: string
  root_cause_diagnosis: { text: string; citations: Citation[] }
  first_cut_refactor: {
    tactic: string
    text: string
    target_module: string
    intentional_reason: string
    method_groups: string[][]
    citations: Citation[]
  }
  model: string
  prompt_version: string
  cache_key: string
}

export interface Finding {
  id: string
  rank?: number
  dimension: Dimension
  score?: number
  convergence?: number
  downweight: string | null
  entity: { id: string; kind: string; name: string; module: string; file: string | null }
  facts: Fact[]
  modules: string[]
  snippets?: Snippet[]
  judgment?: Judgment | null
}

export interface Module {
  id: string
  name: string
  layer: number
  classes: number
  loc: number
  exposure: number
  fan_in_modules: number
  fan_out_modules: number
  boundary_breaks_in: number
  has_rule_test: boolean
  in_largest_scc: boolean
  top_classes: string[]
  deployable_unit?: string
}

export interface Campaign {
  id: string
  title: string
  target_module: string
  violations: number
  enforced: boolean
  source_modules: number
  top_sources: [string, number][]
  top_targets: [string, number][]
}

export type ModuleEdge = [string, string, number, { back_edge: boolean; breaks: number }]

export interface Snapshot {
  id: string
  label: string
  sha: string
  committed_at: string
  counts?: Partial<Report["counts"]>
  modules?: Module[]
  module_edges?: ModuleEdge[]
}

export interface Report {
  schema: string
  repo: { name: string; sha: string; committed_at: string; github: string | null }
  window: { from: string; to: string; days: number }
  analysis: { sha256: string }
  counts: {
    java_main_files: number
    java_loc: number
    ts_files: number
    ts_loc: number
    class_edges: number
    modules: number
    module_edges: number
    largest_scc: number
    cross_module_imports: number
    boundary_breaks: number
    back_edges: number
    findings: number
  }
  receipt: {
    loc: number
    static_runtime_s: number | null
    llm_backend: string
    model: string
    llm_calls: number
    cache_hits: number
    cost_eur: number
    citations_verified: string
    judged: number
    abstained: number
    dropped: number
    parse_coverage: { files: number; files_ok: number }
  }
  modules: Module[]
  module_edges: ModuleEdge[]
  module_roles: Record<string, string>
  dsm: { order: string[] }
  campaigns: Campaign[]
  findings: Finding[]
  snapshots?: Snapshot[]
}

export type EdgeMode = "back" | "breaks" | "all"
export type TimelineDuration = "90d" | "6m" | "1y" | "2y" | "all"
export type TimelineGranularity = "monthly" | "quarterly" | "release"

export interface UiConfig {
  // Graph & module filters
  edgeMode: EdgeMode
  edgeLimit: number // Infinity for all
  minEdgeWeight: number
  cycleOnly: boolean
  hideIsolated: boolean
  dimensionFilter: "all" | Dimension

  // Visual highlight thresholds (never mutate deterministic facts)
  highBreaksThreshold: number
  highExposureThreshold: number // 0..100 percent
  highFanInThreshold: number

  // Timeline configuration (ready for multi-snapshot scrubbing)
  timelineDuration: TimelineDuration
  timelineGranularity: TimelineGranularity
}
