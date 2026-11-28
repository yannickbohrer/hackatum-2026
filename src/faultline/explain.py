"""Stage 2: the LLM explains the top findings and briefs each module. It never changes a fact or rank.

Every judgment goes through validators; a judgment that fails any check is dropped (kept out of
report.json, counted in the receipt).
"""

from __future__ import annotations

import copy
import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import jsonio, llm

JUDGE_VERSION = "judge/1"
BRIEF_VERSION = "brief/1"
TACTICS = ["move_class", "extract_api_facade", "invert_dependency", "replace_call_with_event",
           "split_class", "accept_as_intentional"]
INTENTIONAL = ["core_domain_entity", "shared_kernel", "framework_entry_point", "generated_code"]

CITATION = {"type": "object", "additionalProperties": False, "required": ["snippet", "start", "end"],
            "properties": {"snippet": {"type": "string"}, "start": {"type": "integer"}, "end": {"type": "integer"}}}
JUDGE_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["abstain", "abstain_reason", "symptom_summary", "root_cause_diagnosis", "first_cut_refactor"],
    "properties": {
        "abstain": {"type": "boolean"},
        "abstain_reason": {"type": "string"},
        "symptom_summary": {"type": "string"},
        "root_cause_diagnosis": {
            "type": "object", "additionalProperties": False, "required": ["text", "citations"],
            "properties": {"text": {"type": "string"}, "citations": {"type": "array", "items": CITATION}}},
        "first_cut_refactor": {
            "type": "object", "additionalProperties": False,
            "required": ["tactic", "text", "target_module", "intentional_reason", "method_groups", "citations"],
            "properties": {
                "tactic": {"type": "string", "enum": TACTICS},
                "text": {"type": "string"},
                "target_module": {"type": "string"},
                "intentional_reason": {"type": "string", "enum": INTENTIONAL + ["none"]},
                "method_groups": {"type": "array", "items": {"type": "array", "items": {"type": "string"}}},
                "citations": {"type": "array", "items": CITATION}}},
    },
}
BRIEF_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["role", "named_classes"],
    "properties": {"role": {"type": "string"}, "named_classes": {"type": "array", "items": {"type": "string"}}},
}

JUDGE_PROMPT = """You are reviewing one finding from a deterministic static analysis of the codebase {repo}.
The facts below were measured by tools; they are correct and final. Your job is to explain them, not to re-rank them.

Rules:
- Use ONLY the facts and code snippets in INPUT. Do not assume code you cannot see.
- Every claim about code must cite lines: a citation is {{"snippet": "<snippet id>", "start": <line>, "end": <line>}}, using the absolute file line numbers shown in the snippet, inside that snippet's range.
- Wrap every code identifier (class, method, field) in backticks, and only name identifiers that appear in the snippets.
- Any number you write must be one of the numbers in the facts or a cited line number.
- symptom_summary: one or two sentences restating what the facts show.
- root_cause_diagnosis.text: which responsibilities or dependencies are mixed and why that produces the facts, with at least one citation.
- first_cut_refactor: pick exactly one tactic from this closed list and obey its rule:
  move_class: most of the class's dependencies and dependents live in another module; set target_module to that existing module.
  extract_api_facade: many outside classes reach into this module's internals (needs a boundary-break or exposure fact).
  invert_dependency: a lower-layer module imports a higher one (needs a back-edge fact); put an interface in the lower layer, implement it above.
  replace_call_with_event: only for fire-and-forget side effects whose return value is unused; cite the call.
  split_class: the cited lines show at least two unrelated responsibilities; list them in method_groups (>= 2 groups of method names from the snippets).
  accept_as_intentional: give intentional_reason (core_domain_entity, shared_kernel, framework_entry_point, generated_code) and a citation.
  Set target_module to "" and intentional_reason to "none" and method_groups to [] when they do not apply.
- If the snippets do not show enough to diagnose a root cause, set abstain to true, explain why in abstain_reason, and leave the other texts empty. Abstaining is better than a vague answer.

INPUT:
{payload}
"""

BRIEF_PROMPT = """Write the domain role of one module of the codebase {repo} in ONE sentence for a newcomer.
Use only INPUT (package names, most-used classes, REST endpoints). Wrap class names in backticks and only name classes listed in INPUT.top_classes; list them in named_classes.

INPUT:
{payload}
"""


# ---- inputs -------------------------------------------------------------------
def judge_input(f: dict, modules: list[str]) -> dict:
    return {
        "finding": {"rank": f["rank"], "dimension": f["dimension"], "score": f["score"],
                    "entity": {k: f["entity"].get(k) for k in ("id", "kind", "name", "module", "file")}},
        "facts": [{"id": x["id"], "value": x["value"], "percentile": x["pct"], "converging": x["converging"],
                   "label": x["label"]} for x in f["facts"]],
        "snippets": [{"id": s["id"], "file": s["file"], "start": s["start"], "end": s["end"],
                      "code": "\n".join(f"{s['start'] + i}: {line}" for i, line in enumerate(s["code"].split("\n")))}
                     for s in f.get("snippets", [])],
        "modules": modules,
    }


def brief_input(m: dict) -> dict:
    return {"module": m["name"], "layer": m["layer"], "classes": m["classes"], "packages": m["packages"],
            "top_classes": m["top_classes"], "rest_endpoints": m["rest_endpoints"]}


# ---- stubs (deterministic placeholders that satisfy the schema) ------------------------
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
    out = {
        "abstain": tactic is None, "abstain_reason": "" if tactic else "stub backend: no tactic rule applies",
        "symptom_summary": f"[stub] `{name}`: " + "; ".join(conv) + ".",
        "root_cause_diagnosis": {"text": f"[stub] Placeholder diagnosis for `{name}`; see the cited lines.",
                                 "citations": [cite]},
        "first_cut_refactor": {"tactic": tactic or "accept_as_intentional",
                               "text": f"[stub] Placeholder first cut ({tactic}).", "target_module": "",
                               "intentional_reason": "none", "method_groups": [], "citations": [cite]},
    }
    return out


def stub_brief(payload: dict) -> dict:
    top = payload["top_classes"][:2]
    named = ", ".join(f"`{c}`" for c in top)
    return {"role": f"[stub] Module {payload['module']} ({payload['classes']} classes); most used: {named}.",
            "named_classes": top}


# ---- validators -----------------------------------------------------------------
NUM_RE = re.compile(r"(?<![\w.`])(\d[\d,]*(?:\.\d+)?)(?![\w`])")
TICK_RE = re.compile(r"`([^`]+)`")


def _numbers(text: str) -> set[str]:
    return {n.replace(",", "").rstrip(".") for n in NUM_RE.findall(TICK_RE.sub("", text))}


def _norm(n) -> str:
    s = f"{n}"
    return s[:-2] if s.endswith(".0") else s


def validate_judgment(j: dict, payload: dict, modules: list[str]) -> tuple[list[str], dict]:
    """Return (errors, citation stats)."""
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
    # names: every backticked identifier must exist in the snippets, facts or module list
    known_words = set(re.findall(r"[A-Za-z_$][\w$]*", code)) | set(modules) | {payload["finding"]["entity"]["name"]} | set(snips)
    for t in texts:
        for ident in TICK_RE.findall(t):
            for part in re.findall(r"[A-Za-z_$][\w$]*", ident):
                if part not in known_words and not part.endswith(".ts"):
                    errs.append(f"unknown identifier `{part}`")
    # numbers: must come from the facts or the cited/sent line numbers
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
    # tactic rules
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


def validate_brief(b: dict, payload: dict) -> list[str]:
    top = set(payload["top_classes"])
    errs = [f"unknown class {c}" for c in b["named_classes"] if c not in top]
    errs += [f"unknown class `{c}`" for c in TICK_RE.findall(b["role"]) if c not in top and c != payload["module"]]
    return errs


# ---- orchestration -----------------------------------------------------------------
def explain(out_dir: Path, top: int = 5) -> dict:
    """Retired (ADR 0009): needs ranked findings, which analysis.json no longer carries."""
    analysis_path = out_dir / "analysis.json"
    analysis = json.loads(analysis_path.read_text())
    if "findings" not in analysis:
        raise SystemExit("explain is retired: analysis.json carries facts only (ADR 0009); use `faultline report`")
    run = json.loads((out_dir / "run.json").read_text()) if (out_dir / "run.json").exists() else {}
    repo = analysis["repo"]["name"]
    modules = [m["name"] for m in analysis["modules"]]
    stats = llm.Stats()
    model = llm.model_id()

    def judge(f):
        payload = judge_input(f, modules)
        prompt = JUDGE_PROMPT.format(repo=repo, payload=json.dumps(payload, indent=1, ensure_ascii=False))
        try:
            out, key = llm.cached_complete("judge_finding", JUDGE_VERSION, prompt, payload, JUDGE_SCHEMA, stats, stub_judge)
        except Exception as e:  # LLM unavailable: no judgment, nothing cached, retried next run
            return f["id"], {}, [f"llm error: {e}"], {"total": 0, "verified": 0}
        j = copy.deepcopy(out)
        errs, cstats = validate_judgment(j, payload, modules)
        j.update({"model": model, "prompt_version": JUDGE_VERSION, "cache_key": f"sha256:{key}"})
        return f["id"], j, errs, cstats

    def brief(m):
        payload = brief_input(m)
        prompt = BRIEF_PROMPT.format(repo=repo, payload=json.dumps(payload, indent=1, ensure_ascii=False))
        try:
            out, key = llm.cached_complete("module_brief", BRIEF_VERSION, prompt, payload, BRIEF_SCHEMA, stats, stub_brief)
        except Exception as e:
            return m["id"], {}, [f"llm error: {e}"]
        return m["id"], out, validate_brief(out, payload)

    targets = analysis["findings"][:top]
    with ThreadPoolExecutor(max_workers=6) as pool:
        judged = list(pool.map(judge, targets))
        briefs = list(pool.map(brief, analysis["modules"]))

    report = copy.deepcopy(analysis)
    report["schema"] = "faultline.report/2"
    report["analysis"] = {"sha256": jsonio.sha256_file(analysis_path)}
    by_id = {f["id"]: f for f in report["findings"]}
    cit_total = cit_ok = abstained = dropped = 0
    drops = []
    for fid, j, errs, cs in judged:
        if errs:
            dropped += 1
            drops.append({"finding": fid, "errors": errs[:5]})
            by_id[fid]["judgment"] = None
            continue
        cit_total += cs["total"]
        cit_ok += cs["verified"]
        abstained += bool(j.get("abstain"))
        by_id[fid]["judgment"] = j
    report["module_roles"] = {mid: b["role"] for mid, b, errs in briefs if not errs}
    brief_dropped = [mid for mid, b, errs in briefs if errs]
    report["receipt"] = {
        "loc": analysis["counts"]["java_loc"] + analysis["counts"]["ts_loc"],
        "static_runtime_s": run.get("static_runtime_s"),
        "llm_backend": llm.backend(), "model": model,
        "llm_calls": stats.calls, "cache_hits": stats.cache_hits,
        "tokens": {"input": stats.input_tokens, "output": stats.output_tokens},
        "cost_eur": round(stats.cost_usd * llm.USD_TO_EUR, 4),
        "citations_verified": f"{cit_ok}/{cit_total}",
        "judged": len(targets), "abstained": abstained, "dropped": dropped,
        "briefs": len(briefs) - len(brief_dropped), "briefs_dropped": len(brief_dropped),
        "parse_coverage": analysis["parse_coverage"],
    }
    report["validation"] = {"dropped_judgments": drops, "dropped_briefs": brief_dropped}
    path = out_dir / "report.json"
    jsonio.write(path, report)
    r = report["receipt"]
    print(f"explain {repo}: backend {r['llm_backend']} ({model}), LLM calls {r['llm_calls']}, cache hits {r['cache_hits']}, "
          f"cost €{r['cost_eur']}, citations verified {r['citations_verified']}, abstained {abstained}, dropped {dropped}, "
          f"briefs {r['briefs']}/{len(briefs)}")
    for d in drops:
        print("  dropped", d)
    print(f"  {path}")
    return report
