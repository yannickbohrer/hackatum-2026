"""Stages 6-7: Grounded LLM-as-a-Judge rubric & mechanical interval citation verifier (ADR 0017).

Reads deterministic `analysis.json`, builds Stage 5->6 candidate payloads (Structural Context Card
+ AST-guided multi-chunk slices with `allowed_ranges`), evaluates each candidate in 1 structured
JSON call with anti-halo ordering, mechanically verifies every citation against `allowed_ranges`
(strip -> max 1 retry -> abstain downgrade), and writes `report.json` without ever modifying
`analysis.json` or mutating `stage5_rank`.
"""

from __future__ import annotations

import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import jsonio, llm, report

RUBRIC_VERSION = "rubric/2"
ACTION_VERSION = "action/1"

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

# Anti-halo ordering across checks: H3_JUSTIFIED_HUB FIRST, then C1-C3, H1-H2.
# Recommended action is generated lazily on demand when a user opens a finding.
RUBRIC_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": [*CHECK_IDS],
    "properties": {
        **{cid: _CHECK_SCHEMA for cid in CHECK_IDS},
    },
}

ACTION_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["recommended_action"],
    "properties": {
        "recommended_action": {"type": "string"},
    },
}

RUBRIC_PROMPT = """You are a grounded software architecture judge evaluating ONE candidate file from {repo}.
Deterministic static analysis produced the Structural Context Card and the line-numbered code slice below.
Your job is to answer 6 orthogonal atomic binary checks ("true", "false", or "abstain").

STRICT RULES:
1. Evaluate H3_JUSTIFIED_HUB FIRST before judging failure modes.
2. Inside every check, provide `citations` and `reasoning` BEFORE `verdict`.
3. Every check with verdict "true" MUST include at least one citation `{{"file": "{file_path}", "start_line": <int>, "end_line": <int>}}` whose `[start_line, end_line]` falls strictly inside one of the `allowed_ranges` shown below. Never cite omitted lines or other files.
4. If the slice does not show enough code to decide a check confidently, set its verdict to "abstain".
5. Keep reasoning concise (1-2 sentences) and grounded ONLY in the Structural Context Card and the shown lines.

CHECKS:
- H3_JUSTIFIED_HUB: Is this file's high coupling architecturally justified (pure façade, central router, DI registry, or stateless utility)?
- C1_MIXED_RESPONSIBILITY: Does this file combine two or more distinct architectural concerns (e.g., request orchestration AND direct DB queries/external I/O)?
- C2_AVOIDABLE_CYCLE_LINK: Using the Structural Context Card and slice, does this file directly invoke a peer service where an interface, event, or shared helper would break the SCC?
- C3_LAYER_LEAKAGE: Does this file bypass an architectural boundary (e.g., Controller calling Repository directly, or bypassing a module's api/domain/dto packages)?
- H1_MONOLITHIC_METHOD: Does the slice contain a single method with deeply nested branching or multiple sequential sub-workflows that must change together?
- H2_HIGH_BLAST_RADIUS_STATE: Given its high fan_in and callers, does this file expose mutable shared state or wide, tightly coupled signatures that force caller edits?

ALLOWED_RANGES (1-based inclusive):
{allowed_ranges}

STRUCTURAL_CONTEXT_CARD:
{context_json}

CODE_SLICE ({file_path}):
{slice_text}
{retry_note}"""

ACTION_PROMPT = """You are a senior software architect writing ONE concrete, actionable refactoring recommendation for `{file_path}` in {repo}.
Ground your recommendation strictly in the verified rubric findings and code slice below, referencing exact line numbers from `allowed_ranges`.
Keep it to 1-2 clear, specific sentences.

VERIFIED_FINDINGS:
{findings_json}

ALLOWED_RANGES (1-based inclusive):
{allowed_ranges}

CODE_SLICE ({file_path}):
{slice_text}"""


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


def stub_rubric(payload: dict) -> dict:
    """Deterministic schema-valid fallback for offline/test runs (FAULTLINE_LLM=stub)."""
    ctx = payload["structural_context"]
    file_path = payload["file_path"]
    ranges = payload["allowed_ranges"]
    m = ctx["metrics"]
    cite = [{"file": file_path, "start_line": ranges[0][0], "end_line": min(ranges[0][1], ranges[0][0] + 5)}] if ranges else []

    def chk(cond: bool, reason: str) -> dict:
        if cond and cite:
            return {"citations": cite, "reasoning": reason, "verdict": "true"}
        return {"citations": [], "reasoning": reason, "verdict": "false" if cite else "abstain"}

    is_hub = bool(ctx.get("data_class")) and m.get("boundary_breaks_out", 0) == 0 and m.get("back_edge_imports", 0) == 0
    out = {
        "H3_JUSTIFIED_HUB": chk(is_hub, "Data-only hub with no outgoing violations." if is_hub else "Contains active service/behavioural dependencies."),
        "C1_MIXED_RESPONSIBILITY": chk(m.get("fan_out", 0) >= 6 and not is_hub, f"Imports from {m.get('fan_out', 0)} other modules."),
        "C2_AVOIDABLE_CYCLE_LINK": chk(m.get("back_edge_imports", 0) > 0, f"Has {m.get('back_edge_imports', 0)} upward back-edge imports."),
        "C3_LAYER_LEAKAGE": chk(m.get("boundary_breaks_out", 0) > 0, f"Has {m.get('boundary_breaks_out', 0)} boundary-breaking imports."),
        "H1_MONOLITHIC_METHOD": chk(m.get("cyclomatic_complexity", 0) >= 50, f"Total cyclomatic complexity is {m.get('cyclomatic_complexity', 0)}."),
        "H2_HIGH_BLAST_RADIUS_STATE": chk(m.get("fan_in", 0) >= 5 and m.get("churn_90d", 0) >= 5, f"High fan-in ({m.get('fan_in', 0)}) combined with {m.get('churn_90d', 0)} commits."),
        "recommended_action": "No refactor needed; keep as a justified shared hub." if is_hub else "Split outgoing boundary-breaking imports behind explicit module API interfaces.",
    }
    return out


def stub_action(payload: dict) -> dict:
    if payload.get("justified_hub"):
        return {"recommended_action": "No refactor needed; keep as a justified shared hub."}
    failed = payload.get("failed_checks") or []
    if failed:
        titles = ", ".join(c.get("title", c.get("check_id", "")) for c in failed[:2])
        return {"recommended_action": f"Refactor to address {titles} by isolating outgoing dependencies behind explicit module API interfaces."}
    return {"recommended_action": "Monitor this file; no immediate structural refactoring is required."}


def generate_recommended_action(candidate: dict, checks: list[dict], justified_hub: bool,
                                repo_name: str, commit_sha: str, stats: llm.Stats) -> str:
    """Lazily generate ONE grounded recommended_action when a user opens a finding (cached)."""
    file_path = candidate["file_path"]
    allowed_ranges = candidate["allowed_ranges"]
    slice_text = candidate["slice_text"]
    failed = [c for c in checks if c.get("check_id") != "H3_JUSTIFIED_HUB" and c.get("verdict") == "true"]
    findings_summary = [
        {"check_id": c["check_id"], "title": c.get("title", ""), "reasoning": c.get("reasoning", ""), "citations": c.get("citations", [])}
        for c in failed
    ]
    payload = {
        "commit_sha": commit_sha,
        "file_path": file_path,
        "justified_hub": justified_hub,
        "failed_checks": findings_summary,
        "allowed_ranges": allowed_ranges,
        "slice_text": slice_text,
    }
    prompt = ACTION_PROMPT.format(
        repo=repo_name,
        file_path=file_path,
        findings_json=json.dumps(findings_summary, indent=2, sort_keys=True),
        allowed_ranges=json.dumps(allowed_ranges),
        slice_text=slice_text,
    )
    raw, _cache_k = llm.cached_complete("judge_action", ACTION_VERSION, prompt, payload, ACTION_SCHEMA, stats, stub_action)
    return str(raw.get("recommended_action") or "").strip()


def judge_candidate(candidate: dict, repo_name: str, commit_sha: str, stats: llm.Stats,
                    include_action: bool = False) -> tuple[dict, dict]:
    """Evaluate one candidate with 1 structured call + at most 1 retry on citation failure."""
    file_path = candidate["file_path"]
    allowed_ranges = candidate["allowed_ranges"]
    slice_text = candidate["slice_text"]
    ctx = candidate["structural_context"]
    context_json = json.dumps(ctx, indent=2, sort_keys=True)

    payload = {
        "commit_sha": commit_sha,
        "file_path": file_path,
        "slice_text": slice_text,
        "structural_context": ctx,
        "allowed_ranges": allowed_ranges,
    }
    prompt = RUBRIC_PROMPT.format(
        repo=repo_name,
        file_path=file_path,
        allowed_ranges=json.dumps(allowed_ranges),
        context_json=context_json,
        slice_text=slice_text,
        retry_note="",
    )

    raw, cache_k = llm.cached_complete("judge_rubric", RUBRIC_VERSION, prompt, payload, RUBRIC_SCHEMA, stats, stub_rubric)
    checks, vstats = verify_rubric_output(raw, file_path, allowed_ranges)
    retries = 0
    downgraded = 0

    if vstats["failed_citation_checks"] and allowed_ranges:
        retries = 1
        err_checks = ", ".join(vstats["failed_citation_checks"])
        retry_note = (
            f"\n\nVALIDATION ERROR ON PREVIOUS ATTEMPT: Check(s) [{err_checks}] had verdict 'true' "
            f"but 0 valid citations inside allowed_ranges {json.dumps(allowed_ranges)} for file '{file_path}'. "
            "Fix those citations using ONLY exact line numbers from CODE_SLICE, or set verdict to 'abstain'."
        )
        retry_payload = {**payload, "retry_for": vstats["failed_citation_checks"]}
        retry_prompt = RUBRIC_PROMPT.format(
            repo=repo_name,
            file_path=file_path,
            allowed_ranges=json.dumps(allowed_ranges),
            context_json=context_json,
            slice_text=slice_text,
            retry_note=retry_note,
        )
        raw, cache_k = llm.cached_complete(
            "judge_rubric_retry", RUBRIC_VERSION, retry_prompt, retry_payload, RUBRIC_SCHEMA, stats, stub_rubric
        )
        checks, vstats = verify_rubric_output(raw, file_path, allowed_ranges)

    # Downgrade any remaining true check with 0 valid citations to abstain (never invent/fix up)
    for cid in vstats["failed_citation_checks"]:
        checks[cid]["verdict"] = "abstain"
        note = " [Downgraded to abstain: no valid line citation within allowed_ranges.]"
        checks[cid]["reasoning"] = (checks[cid]["reasoning"] + note).strip()
        downgraded += 1

    justified_hub, failed_count, severity = compute_severity(checks)
    checks_list = [checks[cid] for cid in CHECK_IDS]
    failed_checks = [checks[cid] for cid in STRUCTURAL_CHECKS if checks[cid]["verdict"] == "true"]
    rec_action = (
        generate_recommended_action(candidate, checks_list, justified_hub, repo_name, commit_sha, stats)
        if include_action
        else ""
    )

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
        "recommended_action": rec_action,
        "structural_context": ctx,
        "allowed_ranges": allowed_ranges,
        "snippets": candidate["snippets"],
        "model": llm.model_id(),
        "rubric_version": RUBRIC_VERSION,
        "cache_key": cache_k,
    }
    meta = {
        "verified_citations": vstats["verified_citations"],
        "stripped_citations": vstats["stripped_citations"],
        "retries": retries,
        "downgraded_to_abstain": downgraded,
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
        f"back-edges {k.get('back_edges', {}).get('delta', 0):+d}, "
        f"boundary breaks {k.get('boundary_breaks', {}).get('delta', 0):+d}."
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


def build_explained_report(analysis: dict, analysis_sha256: str, run_meta: dict, worktree: Path | None,
                           top_n: int = 12, weights: dict | None = None,
                           s0_analysis: dict | None = None) -> dict:
    """Build report.json with deterministic facts + ADR 0017 grounded LLM rubric judgments."""
    snip = (weights or {}).get("snippets", {})
    rep = report.build_report(analysis, analysis_sha256, run_meta, worktree,
                              snip.get("top_findings", 10), snip.get("max_lines", 150), s0_analysis=s0_analysis)
    candidates = report.build_candidates(analysis, worktree, top_n=top_n, max_lines=280)
    stats = llm.Stats()
    repo_name = analysis["repo"]["name"]
    commit_sha = analysis["repo"]["sha"]

    results: list[tuple[dict, dict]] = []
    if candidates:
        print(f"Judging {len(candidates)} candidates via {llm.backend()}/{llm.model_id()}...", file=sys.stderr, flush=True)
        def _run_one(idx_cand):
            idx, cand = idx_cand
            entry, meta = judge_candidate(cand, repo_name, commit_sha, stats)
            tag = "HUB" if entry["justified_hub"] else f"{entry['severity']} ({entry['failed_check_count']}/5)"
            print(f"  [{idx}/{len(candidates)}] {entry['name']} -> {tag}, "
                  f"{meta['verified_citations']} citations verified", file=sys.stderr, flush=True)
            return entry, meta

        with ThreadPoolExecutor(max_workers=min(4, len(candidates))) as pool:
            futs = [pool.submit(_run_one, (i, c)) for i, c in enumerate(candidates, 1)]
            results = [f.result() for f in futs]

    fix_first = [entry for entry, _ in results]
    fix_first.sort(key=lambda x: x["stage5_rank"])

    total_verified = sum(m["verified_citations"] for _, m in results)
    total_stripped = sum(m["stripped_citations"] for _, m in results)
    total_retries = sum(m["retries"] for _, m in results)
    total_downgraded = sum(m["downgraded_to_abstain"] for _, m in results)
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
        "judged": len(fix_first),
        "abstained": total_downgraded,
        "dropped": 0,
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
    if any(k in facts for k in ("boundary_breaks_in", "boundary_breaks_out", "exposure")):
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
    if tactic == "extract_api_facade" and not facts & {"boundary_breaks_in", "boundary_breaks_out", "exposure"}:
        errs.append("extract_api_facade without boundary-break or exposure fact")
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
