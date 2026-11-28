"""Plain-text views of analysis.json › units, for humans to inspect (no UI work, ADR 0008)."""

from __future__ import annotations


def _table(rows: list[list[str]], head: list[str]) -> str:
    rows = [head] + rows
    w = [max(len(str(r[i])) for r in rows) for i in range(len(head))]
    line = lambda r: "  ".join(str(c).ljust(w[i]) for i, c in enumerate(r)).rstrip()
    return "\n".join([line(rows[0]), line(["-" * x for x in w])] + [line(r) for r in rows[1:]])


def artifacts(u: dict) -> str:
    rows = [[a["id"], a["type"], a["runtime"], a["files"], a["loc"],
             ", ".join(f"{k} {v}" for k, v in a["languages"][:3]),
             ", ".join(a["uses_in_repo"] + [f"bundles {b}" for b in a["bundles"]]) or "-",
             f"{len(a['external_deps'])} ({sum(1 for d in a['external_deps'] if d['dev_tool'])} dev tools)"]
            for a in u["artifacts"]]
    out = ["ARTIFACTS (what the build produces)",
           _table(rows, ["artifact", "type", "runs in", "files", "loc", "languages", "in-repo links", "external deps"])]
    svc = [[s["name"], s["image"] or s["build"] or "-",
            f"{s['dev_tool']['kind']} ({s['dev_tool']['tool']})" if s["dev_tool"] else "-",
            "; ".join(s["dev_tool"]["depends_on_evidence"][:2]) if s["dev_tool"] else "",
            "; ".join(s["dev_tool"]["exposes_to"][:1]) if s["dev_tool"] else ""]
           for s in u["external_services"]]
    out += ["", "SERVICES IN DEPLOYMENT FILES (external = black boxes)",
            _table(svc, ["service", "image / build", "dev tool", "product depends on it via", "product only exposes to it"])]
    st = u["data_only_stats"]
    out += ["", f"data-only types (Signal C contract types): Java {st['java_data_only']} of {st['java_types']}, "
                f"TS files {st['ts_data_only']} of {st['ts_files']}; stateless Java utilities (shared code): "
                f"{st['java_static_utilities']}; shared code (data types / utilities used by >= 2 other units): "
                f"{st['shared_entities']}"]
    out += ["", "RUNTIME ROLES FROM PRODUCTION DEPLOYMENT (workloads running an artifact; config that tells them apart)"]
    for r in u.get("deployment_roles", []):
        rows = [[w["workload"], w["kind"], w["file"],
                 "; ".join(f"{k}={v}" for k, v in w["distinguishing_config"].items()) or "-"] for w in r["workloads"]]
        out += [f"{r['artifact']} runs as {len(r['workloads'])} workloads:",
                _table(rows, ["workload", "kind", "file", "distinguishing config"])]
    if not u.get("deployment_roles"):
        out.append("(no production workload launches an artifact)")
    out += ["", "product files outside any artifact: " +
            ", ".join(f"{k} ({v})" for k, v in u["unassigned_product_files"][:8]) + " …"]
    return "\n".join(out)


def roles(u: dict) -> str:
    rows = []
    for c in u["candidates"]:
        s = c["signals"]
        if c["level"] == "module":
            cinfo = (f"in: {s['C']['inbound_behaviour_edges']} behaviour / {s['C']['inbound_data_only_edges']} data"
                     f" / {s['C']['inbound_utility_edges']} utility")
            sc = s["C"].get("shared_code_provided")
            if sc:
                cinfo += f" · shares {sc['data_types']}+{sc['utilities']}"
        else:
            cinfo = "; ".join(s["C"]["in_process_users"]) or "not used in-process"
        fw = c.get("framework", {})
        rows.append([c["id"], c["level"], c["size"]["loc"], "A" if s["A"]["pass"] else ".",
                     "B" if s["B"]["pass"] else ".", "C" if s["C"]["pass"] else ".", c["passes"], cinfo,
                     ", ".join(f"{k}:{v}" for k, v in sorted(fw.items())) or "-",
                     (s["A"]["evidence"] + s["B"]["evidence"])[:1][0] if (s["A"]["evidence"] + s["B"]["evidence"]) else ""])
    rows.sort(key=lambda r: (-r[6], r[0]))
    return "RUNTIME-ROLE CANDIDATES (signals A deployment · B entry point · C message-only inbound)\n" + _table(
        rows, ["candidate", "level", "loc", "A", "B", "C", "#", "signal C detail", "framework check", "first evidence"])


def variants(u: dict, reference: list[str]) -> str:
    out = ["VARIANTS (which candidates count as system components)"]
    if reference:
        out.append(f"evaluation reference (display only, never evidence): {', '.join(reference)}")
    for name, v in u["variants"].items():
        sel = set(v["components"])
        out += ["", f"{name}: {v['count']} components · {len(v['nested_pairs'])} nested pairs · "
                    f"{v['files_counted_more_than_once']} files counted more than once",
                "  " + ", ".join(v["components"])]
        if reference:
            found = [r for r in reference if r in sel]
            out.append(f"  reference: found {len(found)} of {len(reference)}   "
                       f"missed: {', '.join(r for r in reference if r not in sel) or '-'}   "
                       f"not in reference: {len(sel - set(reference))}")
        fc = v["framework_check"]
        out.append(f"  framework: confirmed as process: {', '.join(fc['confirmed_process']) or '-'}   "
                   f"only switches: {', '.join(fc['contradicted_switch_only']) or '-'}   "
                   f"process roles not selected: {', '.join(fc['process_not_selected']) or '-'}")
    return "\n".join(out)


def render(u: dict, view: str, reference: list[str] | None = None) -> str:
    parts = {"artifacts": artifacts, "roles": roles, "variants": lambda x: variants(x, reference or [])}
    names = list(parts) if view == "all" else [view]
    return "\n\n".join(parts[n](u) for n in names)
