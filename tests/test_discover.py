"""Config-free deterministic discovery and remote URL fetching (no repos.yaml, no boundary breaks)."""

from __future__ import annotations

import subprocess
from pathlib import Path

from faultline import deploy, discover, jsonio, repos
from faultline.analyze import analyze_snapshot
from faultline.report import build_report

from fixture import make_fixture


def test_discover_java_and_ts_from_artifacts(tmp_path: Path):
    files = []
    for mod, cls in (("orders", "OrderService"), ("orders", "OrderRepo"),
                     ("billing", "InvoiceService"), ("billing", "InvoiceRepo")):
        rel = f"src/main/java/com/example/shop/{mod}/{cls}.java"
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(f"package com.example.shop.{mod};\npublic class {cls} {{}}\n")
        files.append(rel)
    for rel in ("src/main/webapp/app/orders/order.ts", "src/main/webapp/app/billing/bill.ts",
                "packages/ui/src/lib/button/btn.ts", "packages/ui/src/index.ts", "tsconfig.json"):
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("export const x = 1;\n")
        files.append(rel)
    arts = [
        {"id": "art:gradle:Shop", "name": "Shop", "kind": "gradle", "type": "executable", "runtime": "server",
         "source_roots": ["src/main/java"]},
        {"id": "art:angular:shop", "name": "shop", "kind": "angular", "type": "executable", "runtime": "browser",
         "source_roots": ["src/main/webapp"]},
        {"id": "art:angular:ui", "name": "ui", "kind": "angular", "type": "library", "runtime": "library",
         "source_roots": ["packages/ui/src"]},
    ]
    cfg = discover.discover_config(tmp_path, sorted(files), arts, deploy.DEFAULT_NON_PRODUCT)
    assert cfg["java"] == {"main_root": "src/main/java", "root_package": "com.example.shop"}
    assert cfg["ts"]["root"] == "src/main/webapp/app"
    assert cfg["ts"]["tsconfig"] == "tsconfig.json"
    assert {"path": "packages/ui/src/lib", "prefix": "ui"} in cfg["ts"]["roots"]
    assert "rules" not in cfg


def test_discover_php_and_ruby(tmp_path: Path):
    php_files = [f"apps/files/lib/A{i}.php" for i in range(4)] + [f"apps/files/src/app{i}.vue" for i in range(2)]
    cfg_php = discover.discover_config(tmp_path, sorted(php_files), [], deploy.DEFAULT_NON_PRODUCT)
    assert cfg_php["php"]["roots"] == ["apps"]
    assert cfg_php["js"]["roots"] == ["apps/*/src"]

    rb_files = ["app/models/user.rb", "app/controllers/users_controller.rb",
                "lib/util.rb", "app/assets/javascripts/application.js"]
    cfg_rb = discover.discover_config(tmp_path, sorted(rb_files), [], deploy.DEFAULT_NON_PRODUCT)
    assert cfg_rb["ruby"] == {"app": "app", "lib": "lib", "js_root": "app/assets/javascripts"}


def test_zero_config_analyze_and_report_are_deterministic(tmp_path: Path):
    fx = make_fixture(tmp_path / "repo", ("boundary_break", "new_cycle"))
    (fx["worktree"] / "build.gradle").write_text("plugins { id 'java' }\n")
    env = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
    subprocess.run(["git", "add", "build.gradle"], cwd=fx["worktree"], check=True)
    subprocess.run(["git", "commit", "-q", "-m", "add gradle"], cwd=fx["worktree"], env=env, check=True)
    sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=fx["worktree"], text=True).strip()

    bare_cfg = {"name": "bare", "window_days": 365}
    a1 = analyze_snapshot(bare_cfg, repos.load_weights(), fx["worktree"], fx["git_dir"], sha, fx["committed_at"])
    a2 = analyze_snapshot(bare_cfg, repos.load_weights(), fx["worktree"], fx["git_dir"], sha, fx["committed_at"])
    assert jsonio.dumps(a1) == jsonio.dumps(a2)
    assert a1["counts"]["java_main_files"] > 0
    assert a1["counts"]["boundary_breaks"] == 0
    assert a1["component_map"]["nodes"]
    assert a1["component_map"]["counts"]["boundary_breaks"] == 0

    r = build_report(a1, "0" * 64, {"static_runtime_s": 1.0}, fx["worktree"])
    assert r["foundation"] == "components"
    assert r["counts"]["boundary_breaks"] == 0
    assert r["findings"]


def test_remote_spec_parsing_and_config_free_load():
    assert repos.is_remote_spec("https://github.com/ls1intum/Artemis.git")
    assert repos.is_remote_spec("ls1intum/Artemis")
    assert not repos.is_remote_spec("artemis")
    assert repos.parse_remote("ls1intum/Artemis") == (
        "artemis", "https://github.com/ls1intum/Artemis.git", "ls1intum/Artemis"
    )
    assert repos.parse_remote("https://github.com/org/my-repo.git") == (
        "my-repo", "https://github.com/org/my-repo.git", "org/my-repo"
    )
    cfg = repos.load_config("artemis")
    assert not any(k in cfg for k in ("java", "ts", "php", "js", "ruby", "rules", "non_product"))
    remote_cfg = repos.load_config("acme/widget")
    assert remote_cfg["name"] == "widget" and remote_cfg["github"] == "acme/widget"
