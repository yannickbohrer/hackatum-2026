"""Run metadata (`run.json`) next to analysis.json: timings, status and the history of analysis hashes.

`analysis.json` holds facts only and is byte-identical across runs at the same commit (ADR 0001). Wall-clock
data belongs here instead. Every analysis appends its sha256, so the report can show how many runs at this
commit produced identical facts (the Robustness criterion: run it twice, get the same result).
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

MAX_HISTORY = 50
PACKAGE = Path(__file__).resolve().parent


@lru_cache(maxsize=1)
def code_digest() -> str:
    """Fingerprint of the analyzer's own source (and data files): analyses only count as repeats of each other
    when the same code produced them. A changed analyzer may legitimately produce a different analysis.json."""
    h = hashlib.sha256()
    for p in sorted(PACKAGE.rglob("*")):
        if p.is_file() and p.suffix in (".py", ".yaml", ".yml", ".json"):
            h.update(str(p.relative_to(PACKAGE)).encode())
            h.update(p.read_bytes())
    return h.hexdigest()[:16]


def read(out_dir: Path) -> dict:
    p = out_dir / "run.json"
    try:
        return json.loads(p.read_text()) if p.exists() else {}
    except ValueError:
        return {}


def write(out_dir: Path, **fields) -> dict:
    """Merge `fields` into run.json, keeping the analysis history."""
    meta = {**read(out_dir), **fields}
    (out_dir / "run.json").write_text(json.dumps(meta, indent=1) + "\n")
    return meta


def record_analysis(out_dir: Path, digest: str, runtime_s: float, snapshot: str | None) -> dict:
    """Append one analysis run (its sha256 and when it ran) and store the run's timing."""
    history = list(read(out_dir).get("analyses") or [])
    history.append({"sha256": digest, "code": code_digest(),
                    "at": datetime.now(timezone.utc).isoformat(timespec="seconds")})
    return write(out_dir, static_runtime_s=round(runtime_s, 2), snapshot=snapshot, analyses=history[-MAX_HISTORY:])


def reproducibility(meta: dict, current: str) -> dict:
    """Repeat analyses at this commit made with the newest analyzer code, and whether they all produced the same
    analysis.json. `report_current` says whether the report was built from that analysis."""
    history = [h for h in meta.get("analyses") or [] if h.get("sha256")]
    if not history:
        return {"analyses": 1 if current else 0, "distinct": 1 if current else 0, "identical": True,
                "sha256": current, "report_current": True}
    code = history[-1].get("code")
    same_code = [h["sha256"] for h in history if h.get("code") == code]
    return {"analyses": len(same_code), "distinct": len(set(same_code)), "identical": len(set(same_code)) == 1,
            "sha256": same_code[-1], "report_current": not current or current == same_code[-1]}
