// Shape of report.json (faultline.report/2) with forward-compatible optional fields
// for upcoming system-component clustering and multi-snapshot timelines.

export type Dimension = "coupling" | "change_risk" | "code_smells" | "hidden_coupling"

export interface Fact {
  id: string
  dimension: Dimension
  value: number
  pct?: number
  converging?: boolean
  label: string
  evidence?: Record<string, unknown>[]
}

export interface RubricCitation {
  file: string
  start_line: number
  end_line: number
}

export interface RubricCheck {
  check_id: string
  dimension: string
  title: string
  citations: RubricCitation[]
  reasoning: string
  verdict: "true" | "false" | "abstain"
}

export interface StructuralContext {
  file_path: string
  stage5_rank: number
  module: string
  module_instability?: number
  metrics: {
    fan_in: number
    fan_out: number
    churn_90d: number
    fix_commits?: number
    weighted_churn?: number
    cyclomatic_complexity: number
    loc: number
    back_edge_imports?: number
  }
  scc_context: {
    in_cycle: boolean
    cycle_path: string[]
    cycle_imports: { symbol: string; line?: number; edge?: string[] }[]
  }
  layer_violations: { kind: string; target: string; line?: number; detail?: string }[]
  top_callers: { file?: string; entity?: string; module: string; instability?: number }[]
  worst_fn?: { name: string; ccn: number; start: number; end: number } | null
  data_class?: boolean
}

export interface FirstCutRefactor {
  tactic:
    | "extract_api_facade"
    | "invert_dependency"
    | "replace_call_with_event"
    | "split_class"
    | "move_class"
    | "accept_as_intentional"
  tactic_label?: string
  action: string
  citations: RubricCitation[]
  target_module: string
}

export interface RepoSummary {
  headline: string
  bullets: string[]
  verified: boolean
}

export interface RubricJudgment {
  severity: "HIGH" | "MEDIUM" | "LOW"
  justified_hub: boolean
  failed_check_count: number
  checks: RubricCheck[]
  failed_checks: RubricCheck[]
  rank_rationale?: string | null
  first_cut_refactor?: FirstCutRefactor | null
  recommended_action: string
  structural_context: StructuralContext
  allowed_ranges: [number, number][]
  model: string
  rubric_version: string
}

export interface FixFirstItem {
  stage5_rank: number
  finding_id: string
  file: string
  node_id: string
  name: string
  module: string
  dimension: Dimension
  severity: "HIGH" | "MEDIUM" | "LOW"
  justified_hub: boolean
  failed_check_count: number
  checks: RubricCheck[]
  failed_checks: RubricCheck[]
  rank_rationale?: string | null
  first_cut_refactor?: FirstCutRefactor | null
  recommended_action: string
  structural_context: StructuralContext
  allowed_ranges: [number, number][]
  snippets: Snippet[]
  model: string
  rubric_version: string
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
  /** ADR 0017 grounded 6-check atomic rubric judgment */
  rubric?: RubricJudgment | null
  /** true while the ranking is a placeholder (ADR 0009) */
  mock?: boolean
}

export interface Module {
  scc?: number | null
  id: string
  name: string
  layer: number
  /** Robert C. Martin instability I = Ce / (Ca + Ce) in [0, 1] (ADR 0015) */
  instability?: number
  classes: number
  loc: number
  exposure: number
  fan_in_modules: number
  fan_out_modules: number
  has_rule_test: boolean
  in_largest_scc: boolean
  top_classes: string[]
  deployable_unit?: string
}

export type ModuleEdge = [
  string,
  string,
  number,
  { back_edge: boolean; sdp_violation?: boolean; flags?: string[]; kind?: "imports" | "rest" },
]

export interface MonthlyChurnPoint {
  month: string
  commits: number
  lines: number
}

export interface KpiDelta {
  s0: number
  s1: number
  delta: number
}

export interface DriftDiff {
  s0: { sha: string; committed_at: string }
  s1: { sha: string; committed_at: string }
  kpis: Record<string, KpiDelta>
  D1_NEW_CYCLES_INTRODUCED: { largest_scc_delta: number; back_edges_delta: number; new_modules_in_largest_scc: string[]; new_back_edges: [string, string][]; triggered: boolean }
  D2_CROSS_MODULE_EROSION: { sdp_violations_delta: number; triggered: boolean }
  D3_CONCENTRATED_HOTSPOT_GROWTH: { top_growing_hotspots: { entity_id: string; name: string; module: string; churn_delta: number; complexity_delta: number }[]; triggered: boolean }
}

export interface DriftReport {
  s0: { sha: string; committed_at: string }
  s1: { sha: string; committed_at: string }
  kpis: Record<string, KpiDelta>
  checks: Record<string, { verdict: "true" | "false" | "abstain"; explanation: string; triggered: boolean }>
  summary: string
  model: string
  drift_version: string
}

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
    back_edges: number
    sdp_violations?: number
    propagation_cost?: number
    modularity_q?: number
    findings: number
    /** product entities and LOC per language */
    languages?: Record<string, { entities: number; loc: number }>
  }
  receipt: {
    loc: number
    static_runtime_s: number | null
    llm_backend: string
    model: string
    llm_calls: number
    calls?: number
    cache_hits: number
    cost_eur: number
    citations_verified: string
    verified_citations?: number
    retries?: number
    downgraded_to_abstain?: number
    dismissed_hubs?: number
    verified_refactors?: number
    dropped_refactors?: number
    verified_rationales?: number
    abstained_rationales?: number
    summary_verified?: boolean
    dropped_summary_items?: number
    judged: number
    abstained: number
    dropped: number
    parse_coverage: { files: number; files_ok: number }
    /** analyses recorded at this commit (run.json) and whether they all produced the same analysis.json */
    reproducibility?: { analyses: number; distinct: number; identical: boolean; sha256: string; report_current?: boolean }
  }
  modules: Module[]
  module_edges: ModuleEdge[]
  module_roles: Record<string, string>
  dsm: { order: string[] }
  findings: Finding[]
  /** Deterministic multi-dimension rankings (Phase 1: coupling, change_risk, code_smells) */
  dimension_rankings?: Partial<Record<Dimension, Finding[]>>
  /** ADR 0017 Fix-First judged candidates (ordered by deterministic stage5_rank) */
  fix_first?: FixFirstItem[]
  /** ADR 0017 Stage 7 jury-facing repo executive summary */
  repo_summary?: RepoSummary | null
  /** ADR 0017 Stage 7 module-level summaries for modules with judged findings */
  module_summaries?: Record<string, string>
  monthly_churn?: MonthlyChurnPoint[]
  drift_diff?: DriftDiff | null
  drift_report?: DriftReport | null
  snapshots?: Snapshot[]
  foundation?: "components" | "declared_modules"
  /** non-trivial cycles of the module map, one list of module ids each (ADR 0018) */
  sccs?: string[][]
  largest_scc_by_artifact?: Record<string, number>
  features?: Features
  lens?: LensSummary
  lens_findings?: LensFinding[]
  /** present while scores/ranks are placeholders until the ranking is designed (ADR 0009) */
  ranking?: { mock: boolean; note: string }
  /** artifacts, runtime-role candidates and dev-tool marks (ADR 0011/0013) */
  units?: Units
  /** system components inside executable artifacts (ADR 0011) */
  components?: Components | null
}

// ---- units: artifacts, runtime roles, candidates (faultline units) ----------------------------

export interface DevToolMark {
  tool: string
  category: string
  kind?: "prod_critical" | "lingering"
  relation?: "depends_on" | "exposes_to"
  depends_on_evidence?: string[]
  exposes_to?: string[]
}

export interface Artifact {
  id: string
  name: string
  kind: string
  type: "executable" | "library"
  runtime: string
  build: string[]
  root: string
  source_roots: string[]
  files: number
  loc: number
  languages: [string, number][]
  uses_in_repo: string[]
  bundles: string[]
  external_deps: { name: string; dev_tool: DevToolMark | null }[]
}

export interface DeploymentRole {
  artifact: string
  distinguishing_keys: string[]
  workloads: { workload: string; kind: string; file: string; container: string; distinguishing_config: Record<string, string> }[]
}

export interface ExternalService {
  name: string
  image: string
  build: string
  dev_tool: DevToolMark | null
}

export interface Signal {
  pass: boolean
  evidence?: string[]
  check?: string
  inbound_behaviour_edges?: number
  inbound_data_only_edges?: number
  inbound_utility_edges?: number
  in_process_users?: string[]
}

export interface RoleCandidate {
  id: string
  level: "artifact" | "module"
  name: string
  artifact: string
  lang?: string
  passes: number
  size: { files: number; loc: number }
  signals: { A: Signal; B: Signal; C: Signal }
  framework?: Record<string, string>
}

export interface Variant {
  components: string[]
  count: number
  nested_pairs: [string, string][]
  files_counted_more_than_once: number
  framework_check: { confirmed_process: string[]; contradicted_switch_only: string[]; process_not_selected: string[] }
}

export interface Units {
  artifacts: Artifact[]
  deployment_roles?: DeploymentRole[]
  external_services: ExternalService[]
  candidates: RoleCandidate[]
  variants: Record<"any_one" | "two_of_three" | "all_three", Variant>
}

// ---- components: clustering inside artifacts ---------------------------------------------------

export interface SystemComponent {
  id: string
  name: string
  members: string[]
  folders: [string, number][]
  files: number
  loc: number
}

export interface Disagreement {
  kind: "merge" | "split" | "misplaced"
  folder?: string
  folders?: string[]
  component?: string
  components?: string[]
  entity?: string
  folder_home?: string
  evidence: unknown
}

export interface ArtifactComponents {
  artifact: string
  entities: number
  components: SystemComponent[]
  component_edges: [string, string, number, { data_only: number; utility: number; behaviour: number }][]
  agreement: { adjusted_rand_index: number; share_in_folder_home_component: number; folders: number; components: number }
  disagreements: Disagreement[]
  misplaced_total: number
}

export interface Components {
  method: Record<string, unknown>
  per_artifact: ArtifactComponents[]
  client_server_pairs: [string, string, number][]
}

export type EdgeMode = "back" | "sdp" | "all"
export type ArtifactFilter = "all" | "server" | "web"
export type TimelineMode = "date_range" | "commits"

export interface UiConfig {
  // Analysis target & timeline
  repo: string
  customRepoUrl?: string
  timelineMode: TimelineMode
  startDate: string // YYYY-MM-DD
  endDate: string // YYYY-MM-DD
  lastCommits: number
  /** Files to judge via LLM per run; 0 = every file shown in the rankings. */
  evalTop: number

  // Graph & module filters
  edgeMode: EdgeMode
  edgeLimit: number
  minEdgeWeight: number
  cycleOnly: boolean
  hideIsolated: boolean
  showHealthyNodes: boolean
  artifactFilter: ArtifactFilter
  activeDimension: Dimension
  dimensionFilter: "all" | Dimension
  showDismissedHubs: boolean
}

// ---- ADR 0018: declared map (roles → features → modules) and the clustering lens ----------------------

export interface FeaturePart {
  tier: "server" | "web" | "library"
  module: string
}

export interface Feature {
  id: string
  name: string
  tiers: string[]
  artifacts: string[]
  parts: FeaturePart[]
  size: { classes: number; files: number; loc: number }
  alignment: { method: "cross_tier" | "library" | "single_tier"; [k: string]: unknown }
  internal: { import_edges: number; imports: number; rest_edges: number; rest_calls: number }
  roles: string[]
  scc: number | null
}

export interface FeatureEdge {
  source: string
  target: string
  kind: "imports" | "rest"
  weight: number
  back_edges: number
}

export interface RuntimeRole {
  id: string
  name: string
  artifact: string
  candidate: string
  modules: string[]
  selected_by: string[]
  evidence: Record<string, unknown>
}

export interface Features {
  roles: RuntimeRole[]
  not_selected_roles: { candidate: string; module: string; reason: string }[]
  features: Feature[]
  feature_edges: FeatureEdge[]
  feature_sccs: string[][]
  ambiguous: { module: string; reason: string; rest_calls_total: number; candidates: { module: string; calls: number }[] }[]
  counts: Record<string, unknown>
}

export interface LensSnippet {
  id: string
  file: string
  start: number
  end: number
  why: string
  permalink: string | null
  code: string
}

export interface LensFinding {
  id: string
  kind: "fused" | "split"
  name: string
  artifact: string
  modules: string[]
  support: number
  facts: { behaviour_edges_between?: number; same_scc?: boolean; edges_inside_parts?: number; edges_between_parts?: number }
  detail: Record<string, unknown>
  mock: boolean
  snippets?: LensSnippet[]
}

export interface LensSummary {
  method: Record<string, unknown>
  stability: Record<string, { runs: number; mean_pairwise_ari: number; ari_vs_base: number[] }>
  misplaced: Record<string, { total: number; listed: { id: string; entity: string; file: string; module: string; name: string; support: number }[] }>
}

// ---- timeline (faultline.timeline/1, out/<repo>/timeline.json) and schedules (/api/schedules) ----------------
export type ScheduleEvery = "day" | "week" | "2weeks" | "month" | "quarter"
export type LastUnit = "day" | "week" | "month"

/** The range is either the last N days/weeks/months before the newest commit (`last`), or fixed dates. */
export interface Schedule {
  last: { n: number; unit: LastUnit } | null
  from: string | null
  to: string | null
  every: ScheduleEvery
}

export interface JobStatus {
  state: "idle" | "resolving" | "running" | "done" | "error"
  done?: number
  total?: number
  current?: string | null
  error?: string | null
}

export interface ScheduleView {
  repo: string
  /** has git metadata (repos.yaml, added on the page, or pinned); false: results in out/ only */
  configured: boolean
  /** added on the runs page (out/custom_repos.json) */
  added: boolean
  url: string | null
  github: string | null
  branch: string | null
  /** start of the history range: the timeline starts here, the clone reaches one churn window further back */
  history_from: string
  /** end of the range: the timeline ends and a single analysis looks here; null = the newest commit */
  history_until: string | null
  window_days: number
  schedule: Schedule | null
  cloned: boolean
  points: number
  built_for: Schedule | null
  first: string | null
  last: string | null
  last_sha: string | null
  job: JobStatus
}

export interface TimelinePoint {
  label: string
  sha: string
  committed_at: string
  partial_window: boolean
  window?: { from: string; to: string; days: number }
  parse: { files: number; files_ok: number }
  metrics: Record<string, number | null>
  lens_kinds: Record<string, number>
}

export interface TimelineChange {
  from: string
  to: string
  cycles_added: string[][]
  cycles_removed: string[][]
  edges_added: number
  edges_removed: number
  modules_added: string[]
  modules_removed: string[]
  lens_added: { id: string; kind: string; name: string }[]
  lens_removed: { id: string; kind: string; name: string }[]
  churn_growth: { module: string; churn_from: number; churn_to: number }[]
}

export interface Timeline {
  schema: string
  repo: string
  schedule: Schedule
  metrics: { key: string; label: string }[]
  points: TimelinePoint[]
  changes: TimelineChange[]
  /** per declared module: one value per point (null where the module did not exist yet) */
  modules?: Record<string, { name: string; churn?: (number | null)[]; loc?: (number | null)[] }>
}
