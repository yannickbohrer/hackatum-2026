"""Stages 6-7: Grounded LLM-as-a-Judge rubric & mechanical interval citation verifier (ADR 0017).

Reads deterministic `analysis.json`, builds Stage 5->6 candidate payloads (Structural Context Card
+ AST-guided multi-chunk slices with `allowed_ranges`), evaluates each candidate in 1 structured
JSON call with anti-halo ordering, mechanically verifies every citation against `allowed_ranges`
(strip -> max 1 retry -> abstain downgrade), and writes `report.json` without ever modifying
`analysis.json` or mutating `stage5_rank`.
"""

from __future__ import annotations

import json
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import jsonio, llm, report

RUBRIC_VERSION = "rubric/5"
DEFAULT_TOP_N = 12


def default_top_n() -> int:
    """How many files to judge upfront: $FAULTLINE_EXPLAIN_TOP, else 12. 0 = every file in the ranked lists."""
    raw = os.environ.get("FAULTLINE_EXPLAIN_TOP", "").strip()
    try:
        return max(0, int(raw)) if raw else DEFAULT_TOP_N
    except ValueError:
        return DEFAULT_TOP_N


SUMMARY_VERSION = "summary/2"

TACTICS = [
    "extract_api_facade",
    "invert_dependency",
    "replace_call_with_event",
    "split_class",
    "move_class",
    "accept_as_intentional",
]

TACTIC_LABELS = {
    "extract_api_facade": "Extract API facade",
    "invert_dependency": "Invert dependency",
    "replace_call_with_event": "Replace call with event",
    "split_class": "Split class",
    "move_class": "Move class",
    "accept_as_intentional": "Accept as intentional",
}

CHECK_IDS = [
    "H3_JUSTIFIED_HUB",
    "C1_MIXED_RESPONSIBILITY",
    "C2_AVOIDABLE_CYCLE_LINK",
    "C3_LAYER_LEAKAGE",
    "H1_MONOLITHIC_METHOD",
    "H2_HIGH_BLAST_RADIUS_STATE",
]
STRUCTURAL_CHECKS = CHECK_IDS[1:]

CHECK_META = {
    "H3_JUSTIFIED_HUB": {
        "dimension": "false_positive_gate",
        "title": "Justified hub",
        "question": "Is this file's high coupling architecturally justified (e.g., pure façade, central router, DI registry, or stateless utility)?",
    },
    "C1_MIXED_RESPONSIBILITY": {
        "dimension": "coupling",
        "title": "Mixed responsibility",
        "question": "Does this file combine two or more distinct architectural concerns (e.g., request orchestration AND direct DB queries/external I/O)?",
    },
    "C2_AVOIDABLE_CYCLE_LINK": {
        "dimension": "coupling",
        "title": "Avoidable cycle link",
        "question": "Does this file directly invoke a peer service where an interface, event, or shared helper would break the SCC?",
    },
    "C3_LAYER_LEAKAGE": {
        "dimension": "coupling",
        "title": "Layer leakage",
        "question": "Does this file bypass an architectural boundary (e.g., Controller calling Repository directly, or bypassing a module's API)?",
    },
    "H1_MONOLITHIC_METHOD": {
        "dimension": "change_risk",
        "title": "Monolithic method",
        "question": "Does the slice contain a single method with deeply nested branching or multiple sequential sub-workflows that must change together?",
    },
    "H2_HIGH_BLAST_RADIUS_STATE": {
        "dimension": "change_risk",
        "title": "High blast-radius state",
        "question": "Given its high fan-in and callers, does this file expose mutable shared state or wide, tightly coupled signatures that force caller edits?",
    },
}

_CITATION_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["file", "start_line", "end_line"],
    "properties": {
        "file": {"type": "string"},
        "start_line": {"type": "integer"},
        "end_line": {"type": "integer"},
    },
}

# Anti-halo ordering inside every check: citations -> reasoning -> verdict
_CHECK_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["citations", "reasoning", "verdict"],
    "properties": {
        "citations": {"type": "array", "items": _CITATION_SCHEMA},
        "reasoning": {"type": "string"},
        "verdict": {"type": "string", "enum": ["true", "false", "abstain"]},
    },
}

_REFACTOR_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["tactic", "action", "citations", "target_module"],
    "properties": {
        "tactic": {"type": "string", "enum": TACTICS},
        "action": {"type": "string"},
        "citations": {"type": "array", "items": _CITATION_SCHEMA},
        "target_module": {"type": "string"},
    },
}

# Anti-halo ordering across checks: H3_JUSTIFIED_HUB FIRST, then C1-C3, H1-H2, then Stage 7 rank_rationale & first_cut_refactor.
# Without a verified first_cut_refactor, the action is derived deterministically (derive_recommended_action).
RUBRIC_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": [*CHECK_IDS, "rank_rationale", "first_cut_refactor"],
    "properties": {
        **{cid: _CHECK_SCHEMA for cid in CHECK_IDS},
        "rank_rationale": {"type": "string"},
        "first_cut_refactor": _REFACTOR_SCHEMA,
    },
}

SUMMARY_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["repo_summary", "module_summaries"],
    "properties": {
        "repo_summary": {
            "type": "object",
            "additionalProperties": False,
            "required": ["headline", "bullets"],
            "properties": {
                "headline": {"type": "string"},
                "bullets": {"type": "array", "items": {"type": "string"}},
            },
        },
        "module_summaries": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["module", "summary"],
                "properties": {
                    "module": {"type": "string"},
                    "summary": {"type": "string"},
                },
            },
        },
    },
}

RUBRIC_PROMPT = """You are a grounded software architecture judge evaluating ONE candidate file from {repo}.
Deterministic static analysis produced the Structural Context Card and the line-numbered code slice below.
Your job is to answer 6 orthogonal atomic binary checks ("true", "false", or "abstain") AND provide Stage 7 grounded explanations (`rank_rationale` and `first_cut_refactor`).

STRICT RULES:
1. Evaluate H3_JUSTIFIED_HUB FIRST before judging failure modes.
2. Inside every check, provide `citations` and `reasoning` BEFORE `verdict`.
3. Every check with verdict "true" MUST include at least one citation `{{"file": "{file_path}", "start_line": <int>, "end_line": <int>}}` whose `[start_line, end_line]` falls strictly inside one of the `allowed_ranges` shown below. Never cite omitted lines or other files.
4. If the slice does not show enough code to decide a check confidently, set its verdict to "abstain".
5. Keep reasoning concise (1-2 sentences) and grounded ONLY in the Structural Context Card and the shown lines.
6. `rank_rationale` is THE JUDGMENT: exactly 2 sentences in this shape. (1) The 2-3 strongest measured facts from STRUCTURAL_CONTEXT_CARD with their exact numbers (e.g. commits in the window, bug-fix commits, cyclomatic complexity, fan-in/fan-out, upward back-edge imports, cycle membership) and their consequence for anyone changing this file, joined with "so" (e.g. "..., so every change ripples into other modules."). (2) The most important cause from a check whose verdict is "true", phrased as a hedged hypothesis starting with "It appears to" and ending with that check's cited line range in parentheses (e.g. "It appears to mix save orchestration and validation (lines 947-1000)."). If no structural check is "true", sentence (2) says that no structural cause was confirmed in the shown code. Write for a CTO in plain words: name the file by its name in backticks, and never use card field names such as churn_90d, fix_commits, fan_in, fan_out or cyclomatic_complexity (say "42 commits in the analysis window, 3 of them bug fixes", "imports from 14 other modules", "cyclomatic complexity 456"). No refactoring advice here (that is `first_cut_refactor`). Use ONLY exact numbers from STRUCTURAL_CONTEXT_CARD / `allowed_ranges` and ONLY backticked identifiers that appear verbatim in CODE_SLICE or STRUCTURAL_CONTEXT_CARD.
7. `first_cut_refactor`: concrete first refactoring step chosen from the closed tactic list (`extract_api_facade`, `invert_dependency`, `replace_call_with_event`, `split_class`, `move_class`, `accept_as_intentional`):
   - `tactic`: must match the verified facts/checks (`accept_as_intentional` ONLY if H3_JUSTIFIED_HUB is "true" and all structural checks are "false"/"abstain"; `extract_api_facade` requires layer violations or C3_LAYER_LEAKAGE; `invert_dependency` requires cycle/back-edge facts or C2_AVOIDABLE_CYCLE_LINK; `split_class` requires C1_MIXED_RESPONSIBILITY / H1_MONOLITHIC_METHOD or high complexity/fan-out; `move_class` requires a `target_module` from KNOWN_MODULES different from the current module).
   - `action`: 1-2 concrete sentences naming exact methods/dependencies from CODE_SLICE and exact line ranges from `allowed_ranges` (same specificity as: "Extract the per-exercise count aggregation in `getStatsForChecklist` (lines 1418-1453) into a dedicated exam statistics component, and route the assessment repository dependencies on lines 56-59 through the assessment module's service API.").
   - `citations`: at least one verified `{{"file": "{file_path}", "start_line": <int>, "end_line": <int>}}` inside `allowed_ranges` (may be empty only for `accept_as_intentional` when no lines apply).
   - `target_module`: empty string `""` unless `tactic` is `move_class`.

CHECKS:
- H3_JUSTIFIED_HUB: Is this file's high coupling architecturally justified (pure façade, central router, DI registry, or stateless utility)?
- C1_MIXED_RESPONSIBILITY: Does this file combine two or more distinct architectural concerns (e.g., request orchestration AND direct DB queries/external I/O)?
- C2_AVOIDABLE_CYCLE_LINK: Using the Structural Context Card and slice, does this file directly invoke a peer service where an interface, event, or shared helper would break the SCC?
- C3_LAYER_LEAKAGE: Does this file bypass an architectural boundary (e.g., Controller calling Repository directly, or bypassing a module's api/domain/dto packages)?
- H1_MONOLITHIC_METHOD: Does the slice contain a single method with deeply nested branching or multiple sequential sub-workflows that must change together?
- H2_HIGH_BLAST_RADIUS_STATE: Given its high fan_in and callers, does this file expose mutable shared state or wide, tightly coupled signatures that force caller edits?

KNOWN_MODULES:
{known_modules}

ALLOWED_RANGES (1-based inclusive):
{allowed_ranges}

STRUCTURAL_CONTEXT_CARD:
{context_json}

CODE_SLICE ({file_path}):
{slice_text}
{retry_note}"""


SUMMARY_PROMPT = """You are writing a concise, jury-facing architectural executive summary ("At a glance: what is the main architectural problem?") for {repo}.

STRICT RULES:
1. `repo_summary.headline`: 1 crisp sentence naming the primary architectural tension.
2. `repo_summary.bullets`: 3 to 4 concise bullets (~60-80 words total) covering structural coupling & change risk.
3. `module_summaries`: 1-2 sentences for EACH module listed in `judged_modules`, summarizing its architectural tension and top verified finding(s).
4. Grounding is mechanically verified: ONLY use numbers that appear verbatim in REPO_FACTS below, ONLY reference declared module names from `declared_modules`, and ONLY backtick identifiers present in REPO_FACTS. Never invent metrics, percentages, or symbol names.

REPO_FACTS:
{facts_json}"""


def _in_allowed(start: int, end: int, allowed_ranges: list[list[int]]) -> bool:
    return any(a <= start and end <= b for a, b in allowed_ranges)


def verify_rubric_output(raw: dict, file_path: str, allowed_ranges: list[list[int]]) -> tuple[dict, dict]:
    """Mechanically verify citations for every check (ADR 0017 §3).

    Returns (cleaned_checks_by_id, stats) where stats contains:
      - verified_citations: int
      - stripped_citations: int
      - failed_citation_checks: list[str]  (checks with verdict=="true" that ended up with 0 valid citations)
    """
    cleaned: dict[str, dict] = {}
    verified = 0
    stripped = 0
    needs_retry: list[str] = []

    for cid in CHECK_IDS:
        item = raw.get(cid) or {}
        verdict = item.get("verdict", "abstain")
        if verdict not in ("true", "false", "abstain"):
            verdict = "abstain"
        reasoning = str(item.get("reasoning") or "").strip()
        raw_cites = item.get("citations") or []
        valid_cites = []
        for c in raw_cites:
            if not isinstance(c, dict):
                stripped += 1
                continue
            cf = c.get("file")
            s = c.get("start_line")
            e = c.get("end_line")
            if (
                cf == file_path
                and isinstance(s, int) and not isinstance(s, bool)
                and isinstance(e, int) and not isinstance(e, bool)
                and s <= e
                and _in_allowed(s, e, allowed_ranges)
            ):
                valid_cites.append({"file": cf, "start_line": s, "end_line": e})
            else:
                stripped += 1
        if verdict == "true":
            if valid_cites:
                verified += len(valid_cites)
            else:
                needs_retry.append(cid)
        cleaned[cid] = {
            "check_id": cid,
            "dimension": CHECK_META[cid]["dimension"],
            "title": CHECK_META[cid]["title"],
            "citations": valid_cites,
            "reasoning": reasoning,
            "verdict": verdict,
        }

    return cleaned, {
        "verified_citations": verified,
        "stripped_citations": stripped,
        "failed_citation_checks": needs_retry,
    }


def compute_severity(checks: dict[str, dict]) -> tuple[bool, int, str]:
    """Deterministic hub filter + severity annotation (ADR 0017 §1 & Handoff §5)."""
    failed_structural = [cid for cid in STRUCTURAL_CHECKS if checks[cid]["verdict"] == "true"]
    justified_hub = (
        checks["H3_JUSTIFIED_HUB"]["verdict"] == "true"
        and len(failed_structural) == 0
    )
    count = len(failed_structural)
    high_impact = any(cid in failed_structural for cid in ("C2_AVOIDABLE_CYCLE_LINK", "C3_LAYER_LEAKAGE", "H2_HIGH_BLAST_RADIUS_STATE"))
    if count >= 3 or (count >= 2 and high_impact):
        severity = "HIGH"
    elif count >= 1:
        severity = "MEDIUM"
    else:
        severity = "LOW"
    return justified_hub, count, severity


def _candidate_grounding_sets(candidate: dict, checks: dict[str, dict], known_modules: list[str] | None = None) -> tuple[set[str], set[str]]:
    """Build (known_words, allowed_numbers) strictly from sent slice, context card, and verified checks."""
    ctx = candidate.get("structural_context") or {}
    m = ctx.get("metrics") or {}
    slice_text = candidate.get("slice_text") or ""
    allowed_ranges = candidate.get("allowed_ranges") or []
    entity = candidate.get("entity") or {}

    known_words: set[str] = set(re.findall(r"[A-Za-z_$][\w$]*", slice_text))
    known_words |= set(CHECK_IDS) | set(TACTICS)
    if known_modules:
        known_words |= set(known_modules)
    for val in (entity.get("name"), entity.get("module"), candidate.get("file_path"), ctx.get("module")):
        if isinstance(val, str):
            known_words |= set(re.findall(r"[A-Za-z_$][\w$]*", val))
    scc = ctx.get("scc_context") or {}
    for mod in scc.get("cycle_path") or []:
        known_words.add(str(mod))
    for imp in scc.get("cycle_imports") or []:
        if isinstance(imp, dict) and imp.get("symbol"):
            known_words |= set(re.findall(r"[A-Za-z_$][\w$]*", str(imp["symbol"])))
    for v in ctx.get("layer_violations") or []:
        if isinstance(v, dict):
            for k in ("target", "kind", "detail"):
                if v.get(k):
                    known_words |= set(re.findall(r"[A-Za-z_$][\w$]*", str(v[k])))
    for c in ctx.get("top_callers") or []:
        if isinstance(c, dict):
            for k in ("entity", "module", "file"):
                if c.get(k):
                    known_words |= set(re.findall(r"[A-Za-z_$][\w$]*", str(c[k])))
    wf = ctx.get("worst_fn")
    if isinstance(wf, dict) and wf.get("name"):
        known_words |= set(re.findall(r"[A-Za-z_$][\w$]*", str(wf["name"])))

    allowed_numbers: set[str] = set()
    if candidate.get("stage5_rank") is not None:
        allowed_numbers.add(_norm(candidate["stage5_rank"]))
    for v in m.values():
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            allowed_numbers.add(_norm(v))
            if isinstance(v, float):
                allowed_numbers.add(_norm(round(v, 2)))
    if isinstance(ctx.get("module_instability"), (int, float)):
        inst = ctx["module_instability"]
        allowed_numbers.add(_norm(inst))
        allowed_numbers.add(f"{inst:.2f}")
        allowed_numbers.add(_norm(round(inst * 100)))
    if isinstance(wf, dict):
        for k in ("ccn", "start", "end"):
            if isinstance(wf.get(k), (int, float)):
                allowed_numbers.add(_norm(wf[k]))
    for a, b in allowed_ranges:
        for ln in range(a, b + 1):
            allowed_numbers.add(str(ln))
    failed_count = sum(1 for cid in STRUCTURAL_CHECKS if checks.get(cid, {}).get("verdict") == "true")
    allowed_numbers.add(str(failed_count))
    allowed_numbers.add(str(len(STRUCTURAL_CHECKS)))
    allowed_numbers.add(str(len(CHECK_IDS)))
    if scc.get("cycle_path"):
        allowed_numbers.add(str(len(scc["cycle_path"])))
    if ctx.get("layer_violations"):
        allowed_numbers.add(str(len(ctx["layer_violations"])))
    if ctx.get("top_callers"):
        allowed_numbers.add(str(len(ctx["top_callers"])))
    return known_words, allowed_numbers


def verify_grounded_text(text: str, known_words: set[str], allowed_numbers: set[str], label: str = "text") -> list[str]:
    """Deterministically check that all backticked identifiers and standalone numbers are grounded."""
    errs: list[str] = []
    if not text or not text.strip():
        return [f"{label} is empty"]
    for ident in TICK_RE.findall(text):
        for part in re.findall(r"[A-Za-z_$][\w$]*", ident):
            if part not in known_words and not part.endswith((".ts", ".java", ".php", ".rb", ".js")):
                errs.append(f"{label}: unknown identifier `{part}`")
    for n in _numbers(text):
        if n not in allowed_numbers:
            errs.append(f"{label}: number {n} not in facts")
    return errs


LINES_RE = re.compile(r"\blines?\s+(\d+)(?:\s*[-\u2013\u2014]\s*(\d+))?", re.IGNORECASE)


def verify_judgment_lines(text: str, checks: dict[str, dict]) -> list[str]:
    """Every line range the judgment cites must lie inside a verified citation of a confirmed ("true") check,
    so the sentence points at code a reviewer can open and that a check actually confirmed."""
    spans = [(c["start_line"], c["end_line"]) for cid, chk in checks.items() if cid != "H3_JUSTIFIED_HUB"
             and chk.get("verdict") == "true" for c in chk.get("citations") or []]
    errs = []
    for m in LINES_RE.finditer(text):
        a = int(m.group(1))
        b = int(m.group(2) or a)
        if not any(s <= a and b <= e for s, e in spans):
            errs.append(f"rank_rationale: lines {a}-{b} are not inside a verified citation of a confirmed check")
    return errs


def verify_rank_rationale(raw_text: object, known_words: set[str], allowed_numbers: set[str],
                          checks: dict[str, dict] | None = None) -> tuple[str | None, list[str]]:
    """Validate Stage 7 rank_rationale against candidate facts and slice identifiers, and (when `checks` is
    given) its cited line ranges against the verified citations of confirmed checks."""
    text = str(raw_text or "").strip()
    errs = verify_grounded_text(text, known_words, allowed_numbers, label="rank_rationale")
    if checks is not None and text:
        errs += verify_judgment_lines(text, checks)
    return (None, errs) if errs else (text, [])


def verify_first_cut_refactor(
    raw_fc: object,
    file_path: str,
    allowed_ranges: list[list[int]],
    ctx: dict,
    checks: dict[str, dict],
    justified_hub: bool,
    known_modules: list[str] | None,
    known_words: set[str],
    allowed_numbers: set[str],
) -> tuple[dict | None, list[str], dict]:
    """Mechanically verify Stage 7 first_cut_refactor: closed tactic, preconditions, citations, and text grounding."""
    cite_stats = {"verified_citations": 0, "stripped_citations": 0}
    if not isinstance(raw_fc, dict):
        return None, ["first_cut_refactor missing or not an object"], cite_stats

    errs: list[str] = []
    tactic = str(raw_fc.get("tactic") or "").strip()
    action = str(raw_fc.get("action") or "").strip()
    target_module = str(raw_fc.get("target_module") or "").strip()
    raw_cites = raw_fc.get("citations") or []

    if tactic not in TACTICS:
        errs.append(f"invalid tactic '{tactic}' (must be one of {TACTICS})")

    valid_cites: list[dict] = []
    for c in raw_cites:
        if not isinstance(c, dict):
            cite_stats["stripped_citations"] += 1
            continue
        cf, s, e = c.get("file"), c.get("start_line"), c.get("end_line")
        if (
            cf == file_path
            and isinstance(s, int) and not isinstance(s, bool)
            and isinstance(e, int) and not isinstance(e, bool)
            and s <= e
            and _in_allowed(s, e, allowed_ranges)
        ):
            valid_cites.append({"file": cf, "start_line": s, "end_line": e})
            cite_stats["verified_citations"] += 1
        else:
            cite_stats["stripped_citations"] += 1

    m = ctx.get("metrics") or {}
    scc = ctx.get("scc_context") or {}
    current_mod = str(ctx.get("module") or "")
    modules_set = set(known_modules or [])

    # Deterministic tactic preconditions
    if tactic == "accept_as_intentional" and not justified_hub:
        errs.append("accept_as_intentional requires H3_JUSTIFIED_HUB == true and 0 failed structural checks")
    elif tactic == "extract_api_facade":
        has_leak = (
            checks.get("C3_LAYER_LEAKAGE", {}).get("verdict") == "true"
            or bool(ctx.get("layer_violations"))
        )
        if not has_leak:
            errs.append("extract_api_facade requires layer violations or C3_LAYER_LEAKAGE == true")
    elif tactic == "invert_dependency":
        has_cycle = (
            m.get("back_edge_imports", 0) > 0
            or bool(scc.get("in_cycle"))
            or checks.get("C2_AVOIDABLE_CYCLE_LINK", {}).get("verdict") == "true"
        )
        if not has_cycle:
            errs.append("invert_dependency requires cycle/back-edge facts or C2_AVOIDABLE_CYCLE_LINK == true")
    elif tactic == "replace_call_with_event":
        has_coupling = (
            m.get("back_edge_imports", 0) > 0
            or bool(scc.get("in_cycle"))
            or checks.get("C2_AVOIDABLE_CYCLE_LINK", {}).get("verdict") == "true"
            or checks.get("C3_LAYER_LEAKAGE", {}).get("verdict") == "true"
        )
        if not has_coupling:
            errs.append("replace_call_with_event requires cycle, back-edge, or layer-leakage evidence")
    elif tactic == "split_class":
        has_bloat = (
            checks.get("C1_MIXED_RESPONSIBILITY", {}).get("verdict") == "true"
            or checks.get("H1_MONOLITHIC_METHOD", {}).get("verdict") == "true"
            or m.get("cyclomatic_complexity", 0) >= 30
            or m.get("fan_out", 0) >= 5
        )
        if not has_bloat:
            errs.append("split_class requires C1_MIXED_RESPONSIBILITY, H1_MONOLITHIC_METHOD, CCN >= 30, or fan_out >= 5")
    elif tactic == "move_class":
        if not target_module or target_module == current_mod or (modules_set and target_module not in modules_set):
            errs.append(f"move_class requires an existing target_module != '{current_mod}'")

    if tactic != "accept_as_intentional" and allowed_ranges and not valid_cites:
        errs.append("first_cut_refactor requires at least 1 verified citation inside allowed_ranges")

    errs.extend(verify_grounded_text(action, known_words, allowed_numbers, label="first_cut_refactor.action"))

    if errs:
        return None, errs, cite_stats

    return {
        "tactic": tactic,
        "tactic_label": TACTIC_LABELS.get(tactic, tactic),
        "action": action,
        "citations": valid_cites,
        "target_module": target_module if tactic == "move_class" else "",
    }, [], cite_stats


_CAUSE = {
    "C1_MIXED_RESPONSIBILITY": "mix several responsibilities",
    "C2_AVOIDABLE_CYCLE_LINK": "call a peer module directly where an interface would break the cycle",
    "C3_LAYER_LEAKAGE": "reach past another module's API",
    "H1_MONOLITHIC_METHOD": "hold a long method with several sub-workflows",
    "H2_HIGH_BLAST_RADIUS_STATE": "expose state that many callers depend on",
}


def stub_judgment(name: str, m: dict, scc: dict, failed_ids: list[str], line_span: str) -> str:
    """Deterministic judgment in the reference shape: measured facts, so a consequence; a hedged cause with lines."""
    facts = []
    if m.get("churn_90d"):
        fixes = f" ({m['fix_commits']} bug fixes)" if m.get("fix_commits") else ""
        facts.append(f"{m['churn_90d']} commits in the window{fixes}")
    if m.get("fan_in"):
        facts.append(f"imports from {m['fan_in']} other modules point at it")
    if m.get("back_edge_imports"):
        facts.append(f"{m['back_edge_imports']} of its imports run upward against the layering")
    elif scc.get("in_cycle"):
        facts.append("its module sits in a dependency cycle")
    if m.get("cyclomatic_complexity"):
        facts.append(f"cyclomatic complexity {m['cyclomatic_complexity']}")
    facts = facts[:3] or [f"fan-out {m.get('fan_out', 0)}"]
    consequence = (
        "so every change ripples into other modules"
        if m.get("fan_in") or m.get("back_edge_imports") or scc.get("in_cycle")
        else "so changing it safely takes care"
    )
    first = f"`{name}` has " + (", ".join(facts[:-1]) + " and " + facts[-1] if len(facts) > 1 else facts[0])
    if failed_ids:
        second = f"It appears to {_CAUSE.get(failed_ids[0], 'have a structural problem')} ({line_span})."
    else:
        second = "No structural cause was confirmed in the shown code."
    return f"{first}, {consequence}. {second}"


def stub_rubric(payload: dict) -> dict:
    """Deterministic schema-valid fallback for offline/test runs (FAULTLINE_LLM=stub)."""
    ctx = payload["structural_context"]
    file_path = payload["file_path"]
    ranges = payload["allowed_ranges"]
    m = ctx.get("metrics") or {}
    scc = ctx.get("scc_context") or {}
    entity_name = payload.get("entity_name") or Path(file_path).stem
    cite = [{"file": file_path, "start_line": ranges[0][0], "end_line": min(ranges[0][1], ranges[0][0] + 5)}] if ranges else []

    def chk(cond: bool, reason: str) -> dict:
        if cond and cite:
            return {"citations": cite, "reasoning": reason, "verdict": "true"}
        return {"citations": [], "reasoning": reason, "verdict": "false" if cite else "abstain"}

    is_hub = bool(ctx.get("data_class")) and m.get("back_edge_imports", 0) == 0
    checks_out = {
        "H3_JUSTIFIED_HUB": chk(is_hub, "Data-only hub with no outgoing violations." if is_hub else "Contains active service/behavioural dependencies."),
        "C1_MIXED_RESPONSIBILITY": chk(m.get("fan_out", 0) >= 6 and not is_hub, f"Imports from {m.get('fan_out', 0)} other modules."),
        "C2_AVOIDABLE_CYCLE_LINK": chk(m.get("back_edge_imports", 0) > 0, f"Has {m.get('back_edge_imports', 0)} upward back-edge imports."),
        "C3_LAYER_LEAKAGE": chk(False, "No deterministic layer-leakage fact; only the LLM judges this check."),
        "H1_MONOLITHIC_METHOD": chk(m.get("cyclomatic_complexity", 0) >= 50, f"Total cyclomatic complexity is {m.get('cyclomatic_complexity', 0)}."),
        "H2_HIGH_BLAST_RADIUS_STATE": chk(m.get("fan_in", 0) >= 5 and m.get("churn_90d", 0) >= 5, f"High fan-in ({m.get('fan_in', 0)}) combined with {m.get('churn_90d', 0)} commits."),
    }
    failed_ids = [cid for cid in STRUCTURAL_CHECKS if checks_out[cid]["verdict"] == "true"]
    line_span = f"lines {cite[0]['start_line']}-{cite[0]['end_line']}" if cite else "the shown slice"

    if is_hub and not failed_ids:
        tactic = "accept_as_intentional"
        action = f"Keep `{entity_name}` as an intentional shared hub; no structural refactor is needed."
        fc_cites = cite
    elif m.get("back_edge_imports", 0) > 0 or scc.get("in_cycle"):
        tactic = "invert_dependency"
        action = f"Break the cycle edge in `{entity_name}` ({line_span}) by introducing an interface or inverting the peer dependency."
        fc_cites = cite
    elif m.get("cyclomatic_complexity", 0) >= 30 or m.get("fan_out", 0) >= 5 or failed_ids:
        tactic = "split_class"
        action = f"Split `{entity_name}` ({line_span}) by extracting cohesive sub-workflows into a dedicated collaborator."
        fc_cites = cite
    else:
        tactic = "split_class"
        action = f"Review `{entity_name}` ({line_span}) for responsibility boundaries before further growth."
        fc_cites = cite

    rationale = stub_judgment(entity_name, m, scc, failed_ids, line_span)

    return {
        **checks_out,
        "rank_rationale": rationale,
        "first_cut_refactor": {
            "tactic": tactic,
            "action": action,
            "citations": fc_cites,
            "target_module": "",
        },
    }


_REMEDIATION = {
    "C1_MIXED_RESPONSIBILITY": "split the distinct concerns into separate classes (keep orchestration apart from persistence/I-O)",
    "C2_AVOIDABLE_CYCLE_LINK": "break the dependency cycle by introducing an interface, event or shared helper in place of the direct peer call",
    "C3_LAYER_LEAKAGE": "route access through the owning module's api/dto package instead of importing its internals",
    "H1_MONOLITHIC_METHOD": "extract the sequential sub-workflows of the long method into focused private methods or collaborators",
    "H2_HIGH_BLAST_RADIUS_STATE": "narrow the exposed state and signatures (immutable value objects, smaller interfaces) so callers need fewer edits",
}
_REMEDIATION_ORDER = [
    "C2_AVOIDABLE_CYCLE_LINK",
    "C3_LAYER_LEAKAGE",
    "H2_HIGH_BLAST_RADIUS_STATE",
    "C1_MIXED_RESPONSIBILITY",
    "H1_MONOLITHIC_METHOD",
]


def _lines_ref(check: dict) -> str:
    cites = sorted(
        {(c["start_line"], c["end_line"]) for c in check.get("citations", [])}
    )
    if not cites:
        return ""
    return ", ".join(f"L{a}\u2013{b}" if a != b else f"L{a}" for a, b in cites[:2])


def derive_recommended_action(checks: list[dict], justified_hub: bool) -> str:
    """Deterministic recommendation built from the verified rubric checks (no extra LLM call).

    Failed checks are ordered by impact; each contributes its fixed remediation plus the
    verified line ranges it was cited on, so the action is always present whenever checks are.
    """
    if justified_hub:
        return "No refactor needed; keep as a justified shared hub."
    by_id = {c["check_id"]: c for c in checks}
    failed = [by_id[cid] for cid in _REMEDIATION_ORDER if by_id.get(cid, {}).get("verdict") == "true"]
    if not failed:
        return "No structural refactoring required; monitor this file."
    steps = []
    for c in failed[:2]:
        ref = _lines_ref(c)
        step = _REMEDIATION[c["check_id"]]
        steps.append(f"{step} ({ref})" if ref else step)
    text = steps[0][0].upper() + steps[0][1:]
    if len(steps) > 1:
        text += "; then " + steps[1]
    rest = len(failed) - len(steps)
    if rest > 0:
        text += f". {rest} further check{'s' if rest > 1 else ''} also failed"
    return text + "."


def judge_candidate(
    candidate: dict,
    repo_name: str,
    commit_sha: str,
    stats: llm.Stats,
    known_modules: list[str] | None = None,
) -> tuple[dict, dict]:
    """Evaluate one candidate (Stage 6 rubric + Stage 7 rationale & refactor) with at most 1 retry."""
    file_path = candidate["file_path"]
    allowed_ranges = candidate["allowed_ranges"]
    slice_text = candidate["slice_text"]
    ctx = candidate["structural_context"]
    context_json = json.dumps(ctx, indent=2, sort_keys=True)
    modules_sorted = sorted(known_modules or [])

    payload = {
        "commit_sha": commit_sha,
        "file_path": file_path,
        "entity_name": candidate["entity"]["name"],
        "slice_text": slice_text,
        "structural_context": ctx,
        "allowed_ranges": allowed_ranges,
        "known_modules": modules_sorted,
        "schema": RUBRIC_SCHEMA,
    }
    prompt = RUBRIC_PROMPT.format(
        repo=repo_name,
        file_path=file_path,
        stage5_rank=candidate["stage5_rank"],
        known_modules=json.dumps(modules_sorted),
        allowed_ranges=json.dumps(allowed_ranges),
        context_json=context_json,
        slice_text=slice_text,
        retry_note="",
    )

    def _validate_all(raw_out: dict):
        checks_, vstats_ = verify_rubric_output(raw_out, file_path, allowed_ranges)
        jh_, _, _ = compute_severity(checks_)
        kw_, an_ = _candidate_grounding_sets(candidate, checks_, modules_sorted)
        rationale_, rat_errs_ = verify_rank_rationale(raw_out.get("rank_rationale"), kw_, an_, checks_)
        fc_, fc_errs_, fc_cites_ = verify_first_cut_refactor(
            raw_out.get("first_cut_refactor"),
            file_path,
            allowed_ranges,
            ctx,
            checks_,
            jh_,
            modules_sorted,
            kw_,
            an_,
        )
        return checks_, vstats_, rationale_, rat_errs_, fc_, fc_errs_, fc_cites_

    raw, cache_k = llm.cached_complete("judge_rubric", RUBRIC_VERSION, prompt, payload, RUBRIC_SCHEMA, stats, stub_rubric)
    checks, vstats, rationale, rat_errs, first_cut, fc_errs, fc_cites = _validate_all(raw)
    retries = 0
    downgraded = 0

    retry_reasons: list[str] = []
    if vstats["failed_citation_checks"] and allowed_ranges:
        err_checks = ", ".join(vstats["failed_citation_checks"])
        retry_reasons.append(
            f"Check(s) [{err_checks}] had verdict 'true' but 0 valid citations inside allowed_ranges "
            f"{json.dumps(allowed_ranges)} for file '{file_path}'."
        )
    if "rank_rationale" in raw and rat_errs:
        retry_reasons.append("rank_rationale validation failed: " + "; ".join(rat_errs))
    if "first_cut_refactor" in raw and fc_errs:
        retry_reasons.append("first_cut_refactor validation failed: " + "; ".join(fc_errs))

    if retry_reasons:
        retries = 1
        retry_note = (
            "\n\nVALIDATION ERROR ON PREVIOUS ATTEMPT:\n- "
            + "\n- ".join(retry_reasons)
            + "\nFix ONLY using exact line numbers from CODE_SLICE, exact numbers from STRUCTURAL_CONTEXT_CARD, "
            "valid tactic preconditions, and verbatim identifiers — or set unconfirmable checks to 'abstain'."
        )
        retry_payload = {**payload, "retry_reasons": retry_reasons}
        retry_prompt = RUBRIC_PROMPT.format(
            repo=repo_name,
            file_path=file_path,
            stage5_rank=candidate["stage5_rank"],
            known_modules=json.dumps(modules_sorted),
            allowed_ranges=json.dumps(allowed_ranges),
            context_json=context_json,
            slice_text=slice_text,
            retry_note=retry_note,
        )
        raw, cache_k = llm.cached_complete(
            "judge_rubric_retry", RUBRIC_VERSION, retry_prompt, retry_payload, RUBRIC_SCHEMA, stats, stub_rubric
        )
        checks, vstats, rationale, rat_errs, first_cut, fc_errs, fc_cites = _validate_all(raw)

    # Downgrade any remaining true check with 0 valid citations to abstain (never invent/fix up)
    for cid in vstats["failed_citation_checks"]:
        checks[cid]["verdict"] = "abstain"
        note = " [Downgraded to abstain: no valid line citation within allowed_ranges.]"
        checks[cid]["reasoning"] = (checks[cid]["reasoning"] + note).strip()
        downgraded += 1

    justified_hub, failed_count, severity = compute_severity(checks)
    checks_list = [checks[cid] for cid in CHECK_IDS]
    failed_checks = [checks[cid] for cid in STRUCTURAL_CHECKS if checks[cid]["verdict"] == "true"]
    recommended_action = first_cut["action"] if first_cut else derive_recommended_action(checks_list, justified_hub)

    entry = {
        "stage5_rank": candidate["stage5_rank"],
        "finding_id": candidate["finding_id"],
        "file": file_path,
        "node_id": candidate["node_id"],
        "name": candidate["entity"]["name"],
        "module": candidate["entity"]["module"],
        "dimension": candidate["dimension"],
        "severity": severity,
        "justified_hub": justified_hub,
        "failed_check_count": failed_count,
        "checks": checks_list,
        "failed_checks": failed_checks,
        "rank_rationale": rationale,
        "first_cut_refactor": first_cut,
        "recommended_action": recommended_action,
        "structural_context": ctx,
        "allowed_ranges": allowed_ranges,
        "snippets": candidate["snippets"],
        "model": llm.model_id(),
        "rubric_version": RUBRIC_VERSION,
        "cache_key": cache_k,
    }
    meta = {
        "verified_citations": vstats["verified_citations"] + fc_cites["verified_citations"],
        "stripped_citations": vstats["stripped_citations"] + fc_cites["stripped_citations"],
        "retries": retries,
        "downgraded_to_abstain": downgraded,
        "verified_refactor": 1 if first_cut is not None else 0,
        "dropped_refactor": 0 if first_cut is not None else 1,
        "verified_rationale": 1 if rationale is not None else 0,
        "abstained_rationale": 0 if rationale is not None else 1,
    }
    return entry, meta


DRIFT_VERSION = "drift/1"
DRIFT_CHECKS = [
    "D1_NEW_CYCLES_INTRODUCED",
    "D2_CROSS_MODULE_EROSION",
    "D3_CONCENTRATED_HOTSPOT_GROWTH",
]
DRIFT_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": [*DRIFT_CHECKS, "summary"],
    "properties": {
        **{
            cid: {
                "type": "object",
                "additionalProperties": False,
                "required": ["verdict", "explanation"],
                "properties": {
                    "verdict": {"type": "string", "enum": ["true", "false", "abstain"]},
                    "explanation": {"type": "string"},
                },
            }
            for cid in DRIFT_CHECKS
        },
        "summary": {"type": "string"},
    },
}
DRIFT_PROMPT = """You are a grounded software architecture judge interpreting a deterministic pre-/post-March 2025 architectural diff for {repo}.
Answer the 3 drift checks (`D1_NEW_CYCLES_INTRODUCED`, `D2_CROSS_MODULE_EROSION`, `D3_CONCENTRATED_HOTSPOT_GROWTH`) and provide a 1-2 sentence `summary`.
STRICT RULES:
1. Ground every claim strictly in the JSON fact packet below; do not invent modules, files, or numbers.
2. Set verdict to "true" ONLY if the corresponding deterministic fact shows degradation/growth (`triggered: true`); otherwise "false" (or "abstain" if ambiguous).

FACT_PACKET:
{packet_json}"""


def stub_drift(payload: dict) -> dict:
    diff = payload["diff"]
    out = {}
    for cid in DRIFT_CHECKS:
        trig = bool((diff.get(cid) or {}).get("triggered"))
        out[cid] = {
            "verdict": "true" if trig else "false",
            "explanation": f"Deterministic diff {'triggered' if trig else 'did not trigger'} {cid}.",
        }
    k = diff.get("kpis") or {}
    out["summary"] = (
        f"S0→S1 delta: largest SCC {k.get('largest_scc', {}).get('delta', 0):+d}, "
        f"back-edges {k.get('back_edges', {}).get('delta', 0):+d}."
    )
    return out


def judge_drift(diff_packet: dict, repo_name: str, stats: llm.Stats) -> dict:
    """One compact (< 3 KB) cached LLM call interpreting the deterministic S0->S1 diff, validated against facts."""
    packet_json = json.dumps(diff_packet, sort_keys=True)
    if len(packet_json) > 2800:
        # Trim lists to guarantee < 3 KB payload
        trimmed = json.loads(packet_json)
        trimmed["D1_NEW_CYCLES_INTRODUCED"]["new_back_edges"] = trimmed["D1_NEW_CYCLES_INTRODUCED"]["new_back_edges"][:4]
        trimmed["D2_CROSS_MODULE_EROSION"]["top_eroded_modules"] = trimmed["D2_CROSS_MODULE_EROSION"]["top_eroded_modules"][:4]
        trimmed["D3_CONCENTRATED_HOTSPOT_GROWTH"]["top_growing_hotspots"] = trimmed["D3_CONCENTRATED_HOTSPOT_GROWTH"]["top_growing_hotspots"][:4]
        packet_json = json.dumps(trimmed, sort_keys=True)
    payload = {"repo": repo_name, "diff": json.loads(packet_json)}
    prompt = DRIFT_PROMPT.format(repo=repo_name, packet_json=packet_json)
    raw, cache_k = llm.cached_complete("judge_drift", DRIFT_VERSION, prompt, payload, DRIFT_SCHEMA, stats, stub_drift)

    # Validate verdicts against deterministic `triggered` flags (never let LLM contradict deterministic facts)
    checks = {}
    for cid in DRIFT_CHECKS:
        item = raw.get(cid) or {}
        verdict = item.get("verdict", "abstain")
        if verdict not in ("true", "false", "abstain"):
            verdict = "abstain"
        triggered = bool((diff_packet.get(cid) or {}).get("triggered"))
        if verdict == "true" and not triggered:
            verdict = "abstain"
        checks[cid] = {
            "verdict": verdict,
            "explanation": str(item.get("explanation") or "").strip(),
            "triggered": triggered,
        }
    return {
        "s0": diff_packet["s0"],
        "s1": diff_packet["s1"],
        "kpis": diff_packet["kpis"],
        "checks": checks,
        "summary": str(raw.get("summary") or "").strip(),
        "model": llm.model_id(),
        "drift_version": DRIFT_VERSION,
        "cache_key": cache_k,
    }


def _summary_grounding_sets(facts_payload: dict) -> tuple[set[str], set[str], set[str]]:
    """Build (known_words, allowed_numbers, declared_modules) for Stage 7 summary validation."""
    declared = set(facts_payload.get("declared_modules") or [])
    known_words: set[str] = set(declared) | set(CHECK_IDS) | set(TACTICS)
    if facts_payload.get("repo"):
        known_words |= set(re.findall(r"[A-Za-z_$][\w$]*", str(facts_payload["repo"])))

    allowed_numbers: set[str] = set()

    def _add_num(val):
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            allowed_numbers.add(_norm(val))
            if isinstance(val, float):
                allowed_numbers.add(f"{val:.2f}")
                allowed_numbers.add(_norm(round(val, 2)))
                allowed_numbers.add(_norm(round(val * 100)))

    for v in (facts_payload.get("counts") or {}).values():
        _add_num(v)
    for mod in facts_payload.get("judged_modules") or []:
        if isinstance(mod, dict):
            if mod.get("name"):
                known_words.add(str(mod["name"]))
            for k in ("instability", "fan_in_modules", "fan_out_modules", "classes", "loc"):
                _add_num(mod.get(k))
    for f in facts_payload.get("top_findings") or []:
        if isinstance(f, dict):
            for k in ("name", "module", "tactic"):
                if f.get(k):
                    known_words |= set(re.findall(r"[A-Za-z_$][\w$]*", str(f[k])))
            for txt in (f.get("action") or "", f.get("rank_rationale") or ""):
                known_words |= set(re.findall(r"[A-Za-z_$][\w$]*", txt))
            for k in ("stage5_rank", "failed_check_count"):
                _add_num(f.get(k))
            for mv in (f.get("metrics") or {}).values():
                _add_num(mv)
            for cid in f.get("failed_checks") or []:
                known_words.add(str(cid))
    allowed_numbers.add(str(len(STRUCTURAL_CHECKS)))
    return known_words, allowed_numbers, declared


def verify_summaries(raw: object, facts_payload: dict) -> tuple[dict | None, dict[str, str], dict]:
    """Mechanically validate Stage 7 repo_summary and module_summaries; drop any ungrounded items."""
    known_words, allowed_numbers, declared = _summary_grounding_sets(facts_payload)
    dropped = 0
    if not isinstance(raw, dict):
        return None, {}, {"summary_verified": False, "dropped_summary_items": 1}

    raw_repo = raw.get("repo_summary") or {}
    headline = str(raw_repo.get("headline") or "").strip()
    if verify_grounded_text(headline, known_words, allowed_numbers, label="repo_summary.headline"):
        headline = ""
        dropped += 1

    valid_bullets: list[str] = []
    for b in (raw_repo.get("bullets") or [])[:4]:
        bt = str(b or "").strip()
        if bt and not verify_grounded_text(bt, known_words, allowed_numbers, label="repo_summary.bullet"):
            valid_bullets.append(bt)
        else:
            dropped += 1

    repo_summary = (
        {"headline": headline, "bullets": valid_bullets, "verified": True}
        if (headline or valid_bullets)
        else None
    )

    valid_mod_summaries: dict[str, str] = {}
    for item in raw.get("module_summaries") or []:
        if not isinstance(item, dict):
            dropped += 1
            continue
        mname = str(item.get("module") or "").strip()
        stext = str(item.get("summary") or "").strip()
        if mname not in declared or verify_grounded_text(stext, known_words, allowed_numbers, label=f"module_summary:{mname}"):
            dropped += 1
            continue
        valid_mod_summaries[mname] = stext

    return repo_summary, valid_mod_summaries, {
        "summary_verified": repo_summary is not None and dropped == 0,
        "dropped_summary_items": dropped,
    }


def stub_summary(payload: dict) -> dict:
    """Deterministic schema-valid Stage 7 executive summary for offline/test runs."""
    c = payload.get("counts") or {}
    findings = payload.get("top_findings") or []
    judged_mods = payload.get("judged_modules") or []

    scc = c.get("largest_scc", 0)
    mods = c.get("modules", 0)
    cross = c.get("cross_module_imports", 0)

    headline = (
        f"Structural coupling spans {scc} of {mods} modules in the largest dependency cycle."
        if scc > 1
        else f"Analyzed {mods} declared modules with {cross} cross-module imports."
    )
    bullets = [
        f"Largest dependency cycle involves {scc} modules across {cross} cross-module imports.",
    ]
    if findings:
        top = findings[0]
        bullets.append(
            f"`{top['name']}` in `{top['module']}` (#{top['stage5_rank']}) failed {top['failed_check_count']} of 5 structural rubric checks."
        )

    mod_summaries = []
    by_mod: dict[str, list[dict]] = {}
    for f in findings:
        by_mod.setdefault(f["module"], []).append(f)
    for jm in judged_mods:
        mname = jm["name"]
        mf = by_mod.get(mname) or []
        inst = jm.get("instability")
        inst_part = f" (I = {inst:.2f})" if isinstance(inst, (int, float)) else ""
        cycle_part = "in the largest dependency cycle" if jm.get("in_largest_scc") else "outside the largest cycle"
        if mf:
            lead = mf[0]
            text = (
                f"`{mname}`{inst_part} sits {cycle_part}; `{lead['name']}` (#{lead['stage5_rank']}) "
                f"confirmed {lead['failed_check_count']} structural check(s)."
            )
        else:
            text = f"`{mname}`{inst_part} sits {cycle_part}."
        mod_summaries.append({"module": mname, "summary": text})

    return {"repo_summary": {"headline": headline, "bullets": bullets}, "module_summaries": mod_summaries}


def build_summaries(analysis: dict, rep: dict, fix_first: list[dict], stats: llm.Stats) -> tuple[dict | None, dict[str, str], dict]:
    """Generate and mechanically verify Stage 7 repo_summary and module_summaries in 1 cached call."""
    if not fix_first:
        return None, {}, {"summary_verified": False, "dropped_summary_items": 0}

    declared_modules = sorted(m["name"] for m in rep.get("modules") or [])
    judged_mod_names = sorted({x["module"] for x in fix_first if x.get("module")})
    mod_by_name = {m["name"]: m for m in rep.get("modules") or []}
    judged_modules = []
    for mname in judged_mod_names:
        m = mod_by_name.get(mname) or {}
        judged_modules.append({
            "name": mname,
            "instability": m.get("instability"),
            "in_largest_scc": bool(m.get("in_largest_scc")),
            "fan_in_modules": m.get("fan_in_modules", 0),
            "fan_out_modules": m.get("fan_out_modules", 0),
        })

    top_findings = []
    for x in fix_first[:6]:
        if x.get("justified_hub"):
            continue
        top_findings.append({
            "stage5_rank": x["stage5_rank"],
            "name": x["name"],
            "module": x["module"],
            "severity": x["severity"],
            "failed_check_count": x["failed_check_count"],
            "failed_checks": [c["check_id"] for c in x.get("failed_checks") or []],
            "tactic": (x.get("first_cut_refactor") or {}).get("tactic", ""),
            "action": (x.get("first_cut_refactor") or {}).get("action", ""),
            "rank_rationale": x.get("rank_rationale") or "",
            "metrics": (x.get("structural_context") or {}).get("metrics") or {},
        })

    facts_payload = {
        "repo": analysis["repo"]["name"],
        "commit_sha": analysis["repo"]["sha"],
        "counts": rep.get("counts") or {},
        "declared_modules": declared_modules,
        "judged_modules": judged_modules,
        "top_findings": top_findings,
        "schema": SUMMARY_SCHEMA,
    }
    prompt = SUMMARY_PROMPT.format(
        repo=analysis["repo"]["name"],
        facts_json=json.dumps({k: v for k, v in facts_payload.items() if k != "schema"}, indent=2, sort_keys=True),
    )
    raw, _ = llm.cached_complete("explain_summary", SUMMARY_VERSION, prompt, facts_payload, SUMMARY_SCHEMA, stats, stub_summary)
    return verify_summaries(raw, facts_payload)


def build_explained_report(analysis: dict, analysis_sha256: str, run_meta: dict, worktree: Path | None,
                           top_n: int = 12, weights: dict | None = None,
                           s0_analysis: dict | None = None) -> dict:
    """Build report.json with deterministic facts + ADR 0017 Stage 6-7 grounded judgments & summaries."""
    snip = (weights or {}).get("snippets", {})
    rep = report.build_report(analysis, analysis_sha256, run_meta, worktree,
                              snip.get("top_findings", 10), snip.get("max_lines", 150), s0_analysis=s0_analysis)
    candidates = report.build_candidates(analysis, worktree, top_n=top_n, max_lines=280)
    stats = llm.Stats()
    repo_name = analysis["repo"]["name"]
    commit_sha = analysis["repo"]["sha"]
    known_modules = sorted(m["name"] for m in rep.get("modules") or [])

    results: list[tuple[dict, dict]] = []
    if candidates:
        print(f"Judging {len(candidates)} candidates via {llm.backend()}/{llm.model_id()}...", file=sys.stderr, flush=True)
        def _run_one(idx_cand):
            idx, cand = idx_cand
            entry, meta = judge_candidate(cand, repo_name, commit_sha, stats, known_modules=known_modules)
            tag = "HUB" if entry["justified_hub"] else f"{entry['severity']} ({entry['failed_check_count']}/5)"
            print(f"  [{idx}/{len(candidates)}] {entry['name']} -> {tag}, "
                  f"{meta['verified_citations']} citations verified", file=sys.stderr, flush=True)
            return entry, meta

        with ThreadPoolExecutor(max_workers=min(4, len(candidates))) as pool:
            futs = [pool.submit(_run_one, (i, c)) for i, c in enumerate(candidates, 1)]
            results = [f.result() for f in futs]

    fix_first = [entry for entry, _ in results]
    fix_first.sort(key=lambda x: x["stage5_rank"])

    repo_summary, module_summaries, sum_meta = build_summaries(analysis, rep, fix_first, stats)

    total_verified = sum(m["verified_citations"] for _, m in results)
    total_stripped = sum(m["stripped_citations"] for _, m in results)
    total_retries = sum(m["retries"] for _, m in results)
    total_downgraded = sum(m["downgraded_to_abstain"] for _, m in results)
    verified_refactors = sum(m["verified_refactor"] for _, m in results)
    dropped_refactors = sum(m["dropped_refactor"] for _, m in results)
    verified_rationales = sum(m["verified_rationale"] for _, m in results)
    abstained_rationales = sum(m["abstained_rationale"] for _, m in results)
    dismissed_hubs = sum(1 for x in fix_first if x["justified_hub"])

    # Attach rubric judgment + multi-chunk snippets onto matching findings and dimension rankings
    # (without mutating deterministic stage5 ranks or facts)
    by_fid = {x["finding_id"]: x for x in fix_first}
    by_file = {x["file"]: x for x in fix_first if x.get("file")}

    def _attach_rubric(items: list[dict]) -> None:
        for f in items:
            entry = by_fid.get(f["id"]) or by_file.get((f.get("entity") or {}).get("file"))
            if entry is not None:
                f["rubric"] = {
                    "severity": entry["severity"],
                    "justified_hub": entry["justified_hub"],
                    "failed_check_count": entry["failed_check_count"],
                    "checks": entry["checks"],
                    "failed_checks": entry["failed_checks"],
                    "rank_rationale": entry["rank_rationale"],
                    "first_cut_refactor": entry["first_cut_refactor"],
                    "recommended_action": entry["recommended_action"],
                    "structural_context": entry["structural_context"],
                    "allowed_ranges": entry["allowed_ranges"],
                    "model": entry["model"],
                    "rubric_version": entry["rubric_version"],
                }
                if entry["snippets"]:
                    f["snippets"] = entry["snippets"]

    _attach_rubric(rep["findings"])
    for dim_list in (rep.get("dimension_rankings") or {}).values():
        _attach_rubric(dim_list)

    rep["fix_first"] = fix_first
    rep["repo_summary"] = repo_summary
    rep["module_summaries"] = module_summaries
    if rep.get("drift_diff"):
        rep["drift_report"] = judge_drift(rep["drift_diff"], repo_name, stats)
    else:
        rep["drift_report"] = None
    rep["receipt"].update({
        "llm_backend": llm.backend(),
        "model": llm.model_id(),
        "llm_calls": stats.calls,
        "calls": stats.calls,
        "cache_hits": stats.cache_hits,
        "cost_eur": round(stats.cost_usd * llm.USD_TO_EUR, 4),
        "verified_citations": total_verified,
        "citations_verified": f"{total_verified}/{total_verified + total_stripped}",
        "retries": total_retries,
        "downgraded_to_abstain": total_downgraded,
        "dismissed_hubs": dismissed_hubs,
        "verified_refactors": verified_refactors,
        "dropped_refactors": dropped_refactors,
        "verified_rationales": verified_rationales,
        "abstained_rationales": abstained_rationales,
        "summary_verified": sum_meta["summary_verified"],
        "dropped_summary_items": sum_meta["dropped_summary_items"],
        "judged": len(fix_first),
        "abstained": total_downgraded,
        "dropped": dropped_refactors,
    })
    return rep


def write_explained_report(out_dir: Path, worktree: Path | None, top_n: int = 12,
                           weights: dict | None = None) -> Path:
    path = out_dir / "analysis.json"
    if not path.exists():
        raise SystemExit(f"{path} missing; run `faultline analyze` first")
    analysis = json.loads(path.read_text())
    if "entities" not in analysis:
        raise SystemExit(f"{path} predates the facts-only schema; re-run `faultline analyze`")
    run_path = out_dir / "run.json"
    run_meta = json.loads(run_path.read_text()) if run_path.exists() else {}
    s0 = report.find_s0_analysis(out_dir, analysis)
    rep = build_explained_report(analysis, jsonio.sha256_file(path), run_meta, worktree,
                                 top_n=top_n, weights=weights, s0_analysis=s0)
    jsonio.write(out_dir / "report.json", rep)
    return out_dir / "report.json"


# ---- legacy judge/1 validator (kept for test_validators.py) --------------------------------------------
INTENTIONAL = ["core_domain_entity", "shared_kernel", "framework_entry_point", "generated_code"]
NUM_RE = re.compile(r"(?<![\w.`])(\d[\d,]*(?:\.\d+)?)(?![\w`])")
TICK_RE = re.compile(r"`([^`]+)`")


def _numbers(text: str) -> set[str]:
    return {n.replace(",", "").rstrip(".") for n in NUM_RE.findall(TICK_RE.sub("", text))}


def _norm(n) -> str:
    s = f"{n}"
    return s[:-2] if s.endswith(".0") else s


def stub_judge(payload: dict) -> dict:
    facts = {x["id"]: x for x in payload["facts"]}
    snips = payload["snippets"]
    name = payload["finding"]["entity"]["name"]
    if not snips:
        return {"abstain": True, "abstain_reason": "no code snippet available", "symptom_summary": "",
                "root_cause_diagnosis": {"text": "", "citations": []},
                "first_cut_refactor": {"tactic": "accept_as_intentional", "text": "", "target_module": "",
                                       "intentional_reason": "none", "method_groups": [], "citations": []}}
    s = snips[0]
    cite = {"snippet": s["id"], "start": s["start"], "end": min(s["end"], s["start"] + 4)}
    if "exposure" in facts:
        tactic = "extract_api_facade"
    elif any(k in facts for k in ("back_edge_imports", "back_edge_weight")):
        tactic = "invert_dependency"
    else:
        tactic = None
    conv = [x["label"] for x in payload["facts"] if x["converging"]]
    return {
        "abstain": tactic is None, "abstain_reason": "" if tactic else "stub backend: no tactic rule applies",
        "symptom_summary": f"[stub] `{name}`: " + "; ".join(conv) + ".",
        "root_cause_diagnosis": {"text": f"[stub] Placeholder diagnosis for `{name}`; see the cited lines.",
                                 "citations": [cite]},
        "first_cut_refactor": {"tactic": tactic or "accept_as_intentional",
                               "text": f"[stub] Placeholder first cut ({tactic}).", "target_module": "",
                               "intentional_reason": "none", "method_groups": [], "citations": [cite]},
    }


def validate_judgment(j: dict, payload: dict, modules: list[str]) -> tuple[list[str], dict]:
    """Return (errors, citation stats) for legacy judge/1 payloads."""
    errs: list[str] = []
    stats = {"total": 0, "verified": 0}
    if j.get("abstain"):
        return ([] if j.get("abstain_reason") else ["abstain without reason"]), stats
    snips = {s["id"]: s for s in payload["snippets"]}
    code = "\n".join(s["code"] for s in payload["snippets"])
    cites = j["root_cause_diagnosis"]["citations"] + j["first_cut_refactor"]["citations"]
    for c in cites:
        stats["total"] += 1
        s = snips.get(c["snippet"])
        if s and s["start"] <= c["start"] <= c["end"] <= s["end"]:
            stats["verified"] += 1
            c["verified"] = True
        else:
            c["verified"] = False
            errs.append(f"citation outside sent snippets: {c}")
    if not j["root_cause_diagnosis"]["citations"]:
        errs.append("root cause without citation")
    texts = [j["symptom_summary"], j["root_cause_diagnosis"]["text"], j["first_cut_refactor"]["text"]]
    known_words = set(re.findall(r"[A-Za-z_$][\w$]*", code)) | set(modules) | {payload["finding"]["entity"]["name"]} | set(snips)
    for t in texts:
        for ident in TICK_RE.findall(t):
            for part in re.findall(r"[A-Za-z_$][\w$]*", ident):
                if part not in known_words and not part.endswith(".ts"):
                    errs.append(f"unknown identifier `{part}`")
    allowed = set()
    for x in payload["facts"]:
        allowed |= {_norm(x["value"])} | _numbers(x["label"])
    for s in payload["snippets"]:
        allowed |= {str(n) for n in range(s["start"], s["end"] + 1)}
    allowed |= {str(payload["finding"]["rank"])}
    for t in texts:
        for n in _numbers(t):
            if n not in allowed:
                errs.append(f"number {n} not in facts")
    fc = j["first_cut_refactor"]
    facts = {x["id"] for x in payload["facts"]}
    tactic = fc["tactic"]
    if tactic == "move_class" and (fc["target_module"] not in modules or fc["target_module"] == payload["finding"]["entity"]["module"]):
        errs.append("move_class needs an existing other target module")
    if tactic == "extract_api_facade" and "exposure" not in facts:
        errs.append("extract_api_facade without exposure fact")
    if tactic == "invert_dependency" and not facts & {"back_edge_imports", "back_edge_weight"}:
        errs.append("invert_dependency without back-edge fact")
    if tactic == "replace_call_with_event":
        lines = [ln.split(": ", 1)[-1] for c in fc["citations"] if c.get("verified")
                 for ln in snips[c["snippet"]]["code"].split("\n")
                 if c["start"] <= int(ln.split(":", 1)[0]) <= c["end"]]
        if not any(re.match(r"^\s*[\w.<>]+\(.*\);\s*$", ln) for ln in lines):
            errs.append("replace_call_with_event: cited call's return value looks used")
    if tactic == "split_class":
        groups = [g for g in fc["method_groups"] if g]
        if len(groups) < 2 or any(m not in known_words for g in groups for m in g):
            errs.append("split_class needs >= 2 method groups present in the snippets")
    if tactic == "accept_as_intentional" and (fc["intentional_reason"] not in INTENTIONAL or not fc["citations"]):
        errs.append("accept_as_intentional needs a listed reason and a citation")
    return errs, stats
