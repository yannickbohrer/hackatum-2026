"""Tests for Python, Go, C#, Rust, C/C++, Kotlin, Swift, Dart models and Hybrid LLM structural fallback."""

from __future__ import annotations

import subprocess
from pathlib import Path

from faultline import deploy, discover, llm_fallback, model_go, model_polyglot, model_python, repos
from faultline.analyze import analyze_snapshot
from faultline.report import build_report


def _init_git(root: Path, files: dict[str, str]) -> tuple[Path, str]:
    root.mkdir(parents=True, exist_ok=True)
    for rel, content in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content)
    env = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t",
           "GIT_AUTHOR_DATE": "2026-01-01T00:00:00Z", "GIT_COMMITTER_DATE": "2026-01-01T00:00:00Z"}
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subprocess.run(["git", "add", "."], cwd=root, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=root, env=env, check=True)
    sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
    return root / ".git", sha


def test_python_end_to_end_zero_config(tmp_path: Path):
    git_dir, sha = _init_git(tmp_path / "pyapp", {
        "pyproject.toml": '[project]\nname = "shop"\ndependencies = ["fastapi"]\n',
        "orders/__init__.py": "",
        "orders/model.py": "class Order:\n    def id(self):\n        return 1\n",
        "orders/repo.py": "from .model import Order\ndef get_order():\n    return Order()\n",
        "orders/service.py": "from .repo import get_order\nfrom .model import Order\nfrom billing.invoice import Invoice\nclass OrderService:\n    def run(self):\n        return get_order(), Order(), Invoice()\n",
        "billing/__init__.py": "",
        "billing/tax.py": "def rate():\n    return 0.19\n",
        "billing/ledger.py": "from .tax import rate\ndef book():\n    return rate()\n",
        "billing/invoice.py": "from .tax import rate\nfrom .ledger import book\nclass Invoice:\n    def total(self):\n        return rate() + book()\n",
    })
    a = analyze_snapshot({"name": "shop", "window_days": 365}, repos.load_weights(),
                         tmp_path / "pyapp", git_dir, sha, "2026-01-01T00:00:00Z")
    assert a["counts"]["languages"]["python"]["entities"] == 8
    assert a["counts"]["class_edges"] >= 5
    assert a["component_map"]["counts"]["modules"] >= 2
    assert a["component_map"]["counts"]["import_edges"] >= 1
    r = build_report(a, "0" * 64, {"static_runtime_s": 0.2}, tmp_path / "pyapp")
    assert r["foundation"] == "components"


def test_go_end_to_end_zero_config(tmp_path: Path):
    git_dir, sha = _init_git(tmp_path / "goapp", {
        "go.mod": "module github.com/acme/goapp\n\ngo 1.22\n",
        "cmd/server/main.go": 'package main\nimport "github.com/acme/goapp/internal/orders"\nfunc main() { orders.Run() }\n',
        "internal/orders/orders.go": 'package orders\nimport "github.com/acme/goapp/internal/store"\nfunc Run() { store.Save() }\n',
        "internal/store/store.go": "package store\nfunc Save() {}\n",
    })
    a = analyze_snapshot({"name": "goapp", "window_days": 365}, repos.load_weights(),
                         tmp_path / "goapp", git_dir, sha, "2026-01-01T00:00:00Z")
    assert a["counts"]["languages"]["go"]["entities"] == 3
    assert a["counts"]["class_edges"] == 2
    assert a["counts"]["modules"] == 3
    assert a["component_map"]["nodes"]


def test_polyglot_six_languages(tmp_path: Path):
    files = {
        # C#
        "cs/Orders/OrderService.cs": "using Acme.Billing;\nnamespace Acme.Orders { public class OrderService {} }\n",
        "cs/Billing/Invoice.cs": "namespace Acme.Billing { public class Invoice {} }\n",
        # Rust
        "rs/Cargo.toml": '[package]\nname = "demo"\nversion = "0.1.0"\n',
        "rs/src/main.rs": "mod auth;\nuse crate::auth::login;\nfn main() { login(); }\n",
        "rs/src/auth/mod.rs": "pub fn login() {}\n",
        # C++
        "cpp/core/engine.cpp": '#include "net/socket.hpp"\nint run() { return 0; }\n',
        "cpp/net/socket.hpp": "struct Socket {};\n",
        # Kotlin
        "kt/orders/Order.kt": "package acme.orders\nimport acme.billing.Bill\nclass Order\n",
        "kt/billing/Bill.kt": "package acme.billing\nclass Bill\n",
        # Swift
        "sw/Sources/App/Main.swift": "import Core\nclass App {}\n",
        "sw/Sources/Core/Model.swift": "struct Model {}\n",
        # Dart
        "dart/pubspec.yaml": "name: my_app\n",
        "dart/lib/orders/order.dart": "import 'package:my_app/billing/bill.dart';\nclass Order {}\n",
        "dart/lib/billing/bill.dart": "class Bill {}\n",
    }
    for rel, content in files.items():
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content)
    all_files = sorted(files)
    poly = discover.discover_polyglot(all_files)
    assert set(poly) == {"csharp", "rust", "cpp", "kotlin", "swift", "dart"}
    pg = model_polyglot.build({"polyglot": poly}, tmp_path, all_files, deploy.DEFAULT_NON_PRODUCT)
    assert set(pg["counts"]) == {"csharp", "rust", "cpp", "kotlin", "swift", "dart"}
    assert len(pg["class_edges"]) >= 6


def test_hybrid_llm_fallback_triggers_and_validates(tmp_path: Path, monkeypatch):
    # Unsupported language (.ex Elixir) with >= 5 code files -> deterministic parsers find nothing -> fallback triggers
    git_dir, sha = _init_git(tmp_path / "elixir_app", {
        "mix.exs": 'defmodule Demo.MixProject do end\n',
        "lib/orders/service.ex": "defmodule Orders.Service do end\n",
        "lib/orders/repo.ex": "defmodule Orders.Repo do end\n",
        "lib/billing/invoice.ex": "defmodule Billing.Invoice do end\n",
        "lib/billing/tax.ex": "defmodule Billing.Tax do end\n",
        "lib/web/router.ex": "defmodule Web.Router do end\n",
    })
    # Mock cached_complete to return a response containing both valid entries AND hallucinated paths/edges
    def fake_complete(task, pv, prompt, payload, schema, stats, stub_fn):
        return {
            "artifacts": [{"name": "demo", "type": "executable", "runtime": "server", "root": "."}],
            "components": [
                {"name": "orders", "artifact": "demo", "paths": ["lib/orders"]},
                {"name": "billing", "artifact": "demo", "paths": ["lib/billing"]},
                {"name": "web", "artifact": "demo", "paths": ["lib/web"]},
                {"name": "ghost", "artifact": "demo", "paths": ["lib/does_not_exist"]},  # hallucinated!
            ],
            "edges": [
                {"source": "web", "target": "orders", "kind": "imports", "weight": 3},
                {"source": "orders", "target": "billing", "kind": "imports", "weight": 2},
                {"source": "orders", "target": "ghost", "kind": "imports", "weight": 5},  # dangling!
            ],
        }, "fakekey"

    monkeypatch.setattr(llm_fallback.llm, "cached_complete", fake_complete)
    a = analyze_snapshot({"name": "demo", "window_days": 365}, repos.load_weights(),
                         tmp_path / "elixir_app", git_dir, sha, "2026-01-01T00:00:00Z")
    cmap = a["component_map"]
    assert cmap["source"] == "llm_fallback"
    assert {n["name"] for n in cmap["nodes"]} == {"orders", "billing", "web"}   # ghost dropped!
    assert cmap["counts"]["import_edges"] == 2                                  # dangling edge dropped!
    r = build_report(a, "0" * 64, {"static_runtime_s": 0.2}, tmp_path / "elixir_app")
    assert r["foundation"] == "components" and len(r["modules"]) == 3

    # Also verify web.py's explain.write_explained_report path works cleanly on fallback & custom repos
    from faultline import explain, jsonio
    out_dir = tmp_path / "out_elixir"
    jsonio.write(out_dir / "analysis.json", a)
    (out_dir / "run.json").write_text('{"static_runtime_s": 0.2}\n')
    monkeypatch.setenv("FAULTLINE_LLM", "stub")
    rpath = explain.write_explained_report(out_dir, tmp_path / "elixir_app", top_n=4, weights=repos.load_weights())
    assert rpath.is_file()


def test_exception_in_units_falls_back_to_llm(tmp_path: Path, monkeypatch):
    from faultline import units
    git_dir, sha = _init_git(tmp_path / "boom_app", {
        "src/orders/a.py": "class A:\n    pass\n",
        "src/orders/b.py": "class B:\n    pass\n",
        "src/billing/c.py": "class C:\n    pass\n",
        "src/billing/d.py": "class D:\n    pass\n",
        "src/web/e.py": "class E:\n    pass\n",
    })
    monkeypatch.setenv("FAULTLINE_LLM", "stub")
    monkeypatch.setattr(units, "build", lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("boom")))
    a = analyze_snapshot({"name": "boom", "window_days": 365}, repos.load_weights(),
                         tmp_path / "boom_app", git_dir, sha, "2026-01-01T00:00:00Z")
    assert a["component_map"]["source"] == "llm_fallback"
    assert "boom" in a["component_map"]["fallback_reason"]
    assert a["component_map"]["nodes"]
