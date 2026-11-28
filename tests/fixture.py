"""Generate a small Java fixture repo (< 30 files) with optional flaw mutants and noise decoys.

Layering of the clean baseline (each module only uses lower modules' api/domain/dto packages):

    billing   shipping        (top)
         \\     /
          orders
            |
         catalog
            |
          core                (bottom)
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

ROOT_PKG = "com.acme.shop"
SRC = "src/main/java/com/acme/shop"

CONFIG = {
    "name": "fixture",
    "github": None,
    "java": {"main_root": "src/main/java", "test_root": "src/test/java", "root_package": ROOT_PKG},
    "rules": {"kind": "allowed_subpackages", "allowed": ["api", "domain", "dto"]},
    "window_days": 365,
}

# class path (module/subpackage/Name) -> (imports, body kind)
BASE: dict[str, list[str]] = {
    "core/domain/BaseEntity": [],
    "core/api/Clock": [],
    "core/api/CoreApi": ["core.api.Clock", "core.service.IdGenerator"],
    "core/service/IdGenerator": ["core.domain.BaseEntity"],
    "core/service/AuditService": ["core.domain.BaseEntity", "core.api.Clock"],
    "core/api/AuditApi": ["core.service.AuditService"],
    "catalog/domain/Product": ["core.domain.BaseEntity"],
    "catalog/api/CatalogApi": ["catalog.service.CatalogService", "catalog.domain.Product"],
    "catalog/service/CatalogService": ["catalog.domain.Product", "catalog.repo.ProductRepository", "core.api.Clock",
                                       "core.api.AuditApi"],
    "catalog/service/PriceCalculator": ["catalog.domain.Product"],
    "catalog/repo/ProductRepository": ["catalog.domain.Product"],
    "orders/domain/Order": ["core.domain.BaseEntity", "orders.domain.OrderLine", "core.api.AuditApi"],
    "orders/domain/OrderLine": ["catalog.domain.Product"],
    "orders/api/OrdersApi": ["orders.service.OrderService", "orders.domain.Order"],
    "orders/service/OrderService": ["orders.domain.Order", "orders.service.OrderValidator", "catalog.api.CatalogApi"],
    "orders/service/OrderValidator": ["orders.domain.Order"],
    "orders/web/OrderResource": ["orders.service.OrderService", "orders.domain.Order"],
    "billing/domain/Invoice": ["orders.domain.Order"],
    "billing/api/BillingApi": ["billing.service.InvoiceService"],
    "billing/service/InvoiceService": ["billing.domain.Invoice", "orders.api.OrdersApi"],
    "billing/web/BillingResource": ["billing.service.InvoiceService"],
    "shipping/domain/Shipment": ["orders.domain.Order", "core.api.AuditApi"],
    "shipping/api/ShippingApi": ["shipping.service.ShippingService"],
    "shipping/service/ShippingService": ["shipping.domain.Shipment", "orders.api.OrdersApi"],
    "shipping/web/ShippingResource": ["shipping.service.ShippingService"],
}

# Files that are complex and change often in the baseline (realistic background noise).
COMPLEX = {"orders/service/OrderService": 9, "catalog/service/CatalogService": 5, "billing/service/InvoiceService": 4}
HISTORY = [  # (subject, files touched)
    ("Orders: add discount handling", ["orders/service/OrderService", "orders/domain/Order"]),
    ("Orders: fix rounding of totals", ["orders/service/OrderService"]),
    ("Catalog: support product variants", ["catalog/service/CatalogService", "catalog/domain/Product"]),
    ("Billing: fix invoice numbering", ["billing/service/InvoiceService"]),
    ("Orders: validate empty orders", ["orders/service/OrderValidator", "orders/service/OrderService"]),
    ("Development: bump versions", ["core/api/Clock"]),
]

MUTANTS = {
    # a widely used class in the lowest layer (core) imports a higher layer (billing) through its api
    "upward_import": {"core/api/AuditApi": ["billing.api.BillingApi"]},
    # billing and shipping did not know each other; now they use each other's api
    "new_cycle": {"billing/service/InvoiceService": ["shipping.api.ShippingApi"],
                  "shipping/service/ShippingService": ["billing.api.BillingApi"]},
    # orders reaches into catalog's internal service package
    "boundary_break": {"orders/web/OrderResource": ["catalog.service.PriceCalculator"],
                       "billing/service/InvoiceService": ["catalog.service.PriceCalculator"]},
}
MUTANT_EDGES = {
    "upward_import": [("core/api/AuditApi", "billing/api/BillingApi")],
    "new_cycle": [("billing/service/InvoiceService", "shipping/api/ShippingApi"),
                  ("shipping/service/ShippingService", "billing/api/BillingApi")],
    "boundary_break": [("orders/web/OrderResource", "catalog/service/PriceCalculator"),
                       ("billing/service/InvoiceService", "catalog/service/PriceCalculator")],
}
DTO = "core/dto/MoneyDTO"


def class_id(path: str) -> str:
    return f"c:{ROOT_PKG}.{path.replace('/', '.')}"


def render(path: str, imports: list[str], version: int, indent: str = "    ") -> str:
    module_pkg = ".".join(path.split("/")[:-1])
    name = path.split("/")[-1]
    lines = [f"package {ROOT_PKG}.{module_pkg};", ""]
    lines += [f"import {ROOT_PKG}.{i};" for i in sorted(set(imports))]
    lines += ["", f"public class {name} {{", ""]
    lines += [f"{indent}private int version = {version};", ""]
    branches = COMPLEX.get(path, 1)
    lines.append(f"{indent}public int handle(int input) {{")
    for b in range(branches):
        lines.append(f"{indent}{indent}if (input == {b}) {{")
        lines.append(f"{indent}{indent}{indent}return {b * 10 + version};")
        lines.append(f"{indent}{indent}}}")
    lines.append(f"{indent}{indent}return input;")
    lines.append(f"{indent}}}")
    lines += ["}", ""]
    return "\n".join(lines)


def _git(repo: Path, *args: str, date: str | None = None) -> None:
    env = {**os.environ, "GIT_AUTHOR_NAME": "Fixture", "GIT_AUTHOR_EMAIL": "fixture@example.invalid",
           "GIT_COMMITTER_NAME": "Fixture", "GIT_COMMITTER_EMAIL": "fixture@example.invalid",
           "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null"}
    if date:
        env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = date
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, env=env)


def make_fixture(repo: Path, mutants: tuple[str, ...] = (), decoys: tuple[str, ...] = ()) -> dict:
    """Build the fixture repo; returns {"sha", "committed_at", "git_dir", "worktree"}."""
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-q", "-b", "main")
    imports = {p: list(i) for p, i in BASE.items()}
    versions = {p: 1 for p in BASE}
    day = [1]

    def commit(subject: str, paths, indent="    "):
        for p in paths:
            f = repo / SRC / f"{p}.java"
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(render(p, imports[p], versions[p], indent))
        _git(repo, "add", "-A")
        date = f"2026-03-{day[0]:02d}T10:00:00+00:00"
        _git(repo, "commit", "-q", "-m", subject, date=date)
        day[0] += 1
        return date

    commit("Initial import", sorted(BASE))
    for subject, paths in HISTORY:
        for p in paths:
            versions[p] += 1
        commit(subject, paths)
    if "dto_hub" in decoys:
        imports[DTO] = []
        versions[DTO] = 1
        users = sorted(BASE)[:20]
        for p in users:
            imports[p].append(DTO.replace("/", "."))
        commit("Money: introduce shared MoneyDTO", [DTO] + users)
    for name in mutants:
        for p, extra in MUTANTS[name].items():
            imports[p] += extra
        commit(f"Feature: {name.replace('_', ' ')}", sorted(MUTANTS[name]))
    date = None
    if "whitespace" in decoys:
        date = commit("Style: reformat with two-space indentation", sorted(imports), indent="  ")
    out = subprocess.run(["git", "-C", str(repo), "log", "-1", "--format=%H %cI"], check=True,
                         capture_output=True, text=True).stdout.split()
    return {"sha": out[0], "committed_at": out[1], "git_dir": repo / ".git", "worktree": repo, "date": date}


if __name__ == "__main__":
    import sys

    info = make_fixture(Path(sys.argv[1]), tuple(sys.argv[2:]))
    print(info)
