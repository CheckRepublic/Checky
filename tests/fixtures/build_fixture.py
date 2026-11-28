"""Builds the example repository "shop" with a fixed history, so every commit hash is stable.

What is planted, on purpose:
- module cycle orders <-> billing: orders uses billing from the start, billing uses orders only after
  the cutoff 2025-03-01, so the cycle is also drift
- rule violations: billing uses orders.service (only api, domain, dto are allowed),
  notifications depends on billing (forbidden)
- hotspot and knowledge island: orders/service/OrderService.java (complex, changed often, mostly by Ada)
- hidden coupling: OrderExport.java and StockAudit.java change together, no import between them
- duplicates: StockReport.java and InvoiceReport.java share a long method
- same-package access without import (InvoiceService -> TaxCalculator), wildcard import (StockService)
- TypeScript alias "app/*", an index file with a re-export, a relative import
- a test that refers to OrderService, none for InvoiceService
- HTTP endpoints (Spring annotations), one added after the cutoff, plus docs/openapi.yaml
- a documented decision in docs/adr/, commits with an AI co-author trailer, PR numbers in subjects
- in the cache: every pull request, one issue, six CI runs, two releases and one deployment to a test environment
- a saved question in the repo configuration
- a scanner result file (sample.sarif next to this module) with a vulnerable package and two rule hits. Only
  ``complete_config_dict`` names it: without it the example is the case "no scanner result was imported"
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

PKG = "com.example.shop"
JAVA = "server/src/main/java/com/example/shop"
TEST = "server/src/test/java/com/example/shop"
AUTHORS = {"ada": ("Ada Arslan", "ada@example.org"), "ben": ("Ben Berger", "ben@example.org"),
           "cem": ("Cem Celik", "cem@example.org")}
AI_TRAILER = "Co-authored-by: Claude <noreply@anthropic.com>"
SARIF = Path(__file__).parent / "sample.sarif"


def java(module_pkg: str, name: str, imports: list[str], body: str, annotations: str = "") -> str:
    lines = [f"package {PKG}.{module_pkg};", ""]
    lines += [f"import {i};" for i in imports]
    lines += ["", f"{annotations}public class {name} {{", body.rstrip(), "}", ""]
    return "\n".join(lines)


def branchy(name: str, branches: int) -> str:
    out = [f"    public int {name}(int value, boolean flag) {{", "        int result = 0;"]
    for i in range(branches):
        out += [f"        if (value > {i} && flag) {{", f"            result += value * {i + 1};",
                "        } else {", f"            result -= {i};", "        }"]
    out += ["        for (int i = 0; i < value; i++) {", "            if (i % 2 == 0) { result++; }", "        }",
            "        return result;", "    }", ""]
    return "\n".join(out)


def report_body(label: str) -> str:
    """A long method that is the same in two classes except for one string."""
    out = ["    public String render(java.util.List<String> rows) {", "        StringBuilder sb = new StringBuilder();",
           f'        sb.append("{label}");']
    for i in range(18):
        out += [f"        if (rows.size() > {i}) {{", f"            sb.append(rows.get({i})).append(';');",
                "        } else {", "            sb.append('-');", "        }"]
    out += ["        for (String row : rows) {", "            sb.append(row.trim().toUpperCase());", "        }",
            "        return sb.toString();", "    }"]
    return "\n".join(out)


def order_service(version: int, uses_invoice_service: bool) -> str:
    imports = [f"{PKG}.orders.domain.Order", f"{PKG}.billing.api.BillingApi", f"{PKG}.shared.util.Strings"]
    if uses_invoice_service:
        imports.append(f"{PKG}.billing.service.InvoiceService")
    body = "    private final BillingApi billing = new BillingApi();\n\n"
    if uses_invoice_service:
        body += "    private final InvoiceService invoices = new InvoiceService();\n\n"
    for i in range(2 + version):
        body += branchy(f"price{i}", 3 + (i % 4))
    body += "    public Order place(String id) {\n        return new Order(Strings.clean(id));\n    }\n"
    return java("orders.service", "OrderService", imports, body)


def simple(module_pkg: str, name: str, imports: list[str], extra: str = "", revision: int = 0) -> str:
    body = f"    public String name() {{\n        return \"{name}{revision}\";\n    }}\n{extra}"
    return java(module_pkg, name, imports, body)


def resource(endpoints: list[tuple[str, str, str]]) -> str:
    body = ""
    for verb, path, method in endpoints:
        body += f'    @{verb}Mapping("{path}")\n    public String {method}() {{\n        return "{method}";\n    }}\n\n'
    imports = ["org.springframework.web.bind.annotation.*", f"{PKG}.orders.api.OrderApi"]
    return java("orders.web", "OrderResource", imports, body,
                annotations='@RestController\n@RequestMapping("/api/orders")\n')


def base_files() -> dict[str, str]:
    return {
        f"{JAVA}/orders/api/OrderApi.java": simple("orders.api", "OrderApi", [f"{PKG}.orders.domain.Order"]),
        f"{JAVA}/orders/domain/Order.java": java("orders.domain", "Order", [],
                                                 "    private final String id;\n    public Order(String id) { this.id = id; }\n    public String id() { return id; }"),
        f"{JAVA}/orders/service/OrderService.java": order_service(0, False),
        f"{JAVA}/orders/service/OrderExport.java": simple("orders.service", "OrderExport", [f"{PKG}.orders.domain.Order"]),
        f"{JAVA}/orders/web/OrderResource.java": resource([("Get", "/{id}", "getOrder"), ("Post", "", "createOrder")]),
        f"{JAVA}/billing/api/BillingApi.java": simple("billing.api", "BillingApi", []),
        f"{JAVA}/billing/service/InvoiceService.java": java(
            "billing.service", "InvoiceService", [f"{PKG}.shared.util.Strings"],
            "    public int total(String orderId) {\n        return new TaxCalculator().tax(orderId.length());\n    }\n" + branchy("discount", 5)),
        f"{JAVA}/billing/service/TaxCalculator.java": java("billing.service", "TaxCalculator", [],
                                                           "    public int tax(int amount) {\n        return amount * 19 / 100;\n    }"),
        f"{JAVA}/inventory/service/StockService.java": simple("inventory.service", "StockService",
                                                             [f"{PKG}.orders.domain.*", f"{PKG}.shared.util.Strings"],
                                                             "    public Order reserve(String id) {\n        return new Order(id);\n    }\n"),
        f"{JAVA}/inventory/service/StockAudit.java": simple("inventory.service", "StockAudit", [f"{PKG}.shared.util.Strings"]),
        f"{JAVA}/notifications/service/Notifier.java": simple("notifications.service", "Notifier", [f"{PKG}.shared.util.Strings"]),
        f"{JAVA}/shared/util/Strings.java": java("shared.util", "Strings", [],
                                                 "    public static String clean(String s) {\n        return s == null ? \"\" : s.trim();\n    }"),
        f"{TEST}/orders/OrderServiceTest.java": java("orders", "OrderServiceTest",
                                                     [f"{PKG}.orders.service.OrderService", "org.junit.jupiter.api.Test"],
                                                     "    @Test\n    void places() {\n        new OrderService().place(\"a\");\n    }"),
        "client/app/shared/api.service.ts": "export class ApiService {\n  get(path: string): string {\n    return path;\n  }\n}\n",
        "client/app/shared/index.ts": "export * from './api.service';\n",
        "client/app/orders/order.model.ts": "export interface Order {\n  id: string;\n}\n",
        "client/app/orders/order.component.ts": (
            "import { ApiService } from 'app/shared';\nimport { Order } from './order.model';\n\n"
            "export class OrderComponent {\n  constructor(private api: ApiService) {}\n"
            "  load(id: string): Order {\n    if (id.length > 3) {\n      return { id: this.api.get(id) };\n    }\n    return { id };\n  }\n}\n"),
        "client/app/billing/invoice.component.ts": (
            "import { Order } from '../orders/order.model';\nimport { ApiService } from 'app/shared/api.service';\n\n"
            "export class InvoiceComponent {\n  constructor(private api: ApiService) {}\n"
            "  total(order: Order): number {\n    return order.id.length;\n  }\n}\n"),
        "client/app/orders/order.component.spec.ts": "import { OrderComponent } from './order.component';\n\ndescribe('OrderComponent', () => {\n  it('loads', () => expect(OrderComponent).toBeTruthy());\n});\n",
        "tsconfig.json": json.dumps({"compilerOptions": {"baseUrl": "./", "paths": {"app/*": ["./client/app/*"]}}}, indent=2) + "\n",
        "docs/adr/0001-modules-talk-through-api.md": (
            "# 1. Modules talk through their api package\n\nDate: 2024-06-03\n\n## Status\n\nAccepted\n\n## Context\n\n"
            "The shop has several modules. Direct access to services of another module made changes risky.\n\n"
            "## Decision\n\nA module may use another module only through its packages api, domain and dto.\n\n"
            "## Consequences\n\nServices stay private to their module.\n"),
        "docs/openapi.yaml": "openapi: 3.0.0\ninfo:\n  title: Shop\n  version: '1'\npaths:\n  /api/orders/{id}:\n    get:\n      operationId: getOrder\n  /api/orders:\n    post:\n      operationId: createOrder\n",
        "README.md": "# shop\n\nExample repository for the Checky tests.\n",
    }


def history() -> list[dict]:
    """The commits, oldest first. Each entry changes or adds files."""
    commits: list[dict] = [
        {"date": "2024-06-03T09:00:00", "author": "ada", "msg": "Initial structure of the shop (#1)", "files": base_files()},
    ]
    version = 0
    # before the cutoff: OrderService grows, export and audit change together
    for i, (date, author) in enumerate([
        ("2024-07-01T10:00:00", "ada"), ("2024-08-12T10:00:00", "ada"), ("2024-09-02T10:00:00", "ben"),
        ("2024-10-14T10:00:00", "ada"), ("2024-11-04T10:00:00", "ada"), ("2025-01-13T10:00:00", "ada"),
        ("2025-02-10T10:00:00", "ada"),
    ]):
        version += 1
        files = {f"{JAVA}/orders/service/OrderService.java": order_service(version, False)}
        if i % 2 == 0:
            files[f"{JAVA}/orders/service/OrderExport.java"] = simple("orders.service", "OrderExport", [f"{PKG}.orders.domain.Order"], revision=i + 1)
            files[f"{JAVA}/inventory/service/StockAudit.java"] = simple("inventory.service", "StockAudit", [f"{PKG}.shared.util.Strings"], revision=i + 1)
        commits.append({"date": date, "author": author, "msg": f"Extend order pricing, step {version} (#{i + 2})", "files": files})
    # after the cutoff
    commits.append({"date": "2025-04-07T10:00:00", "author": "ben",
                    "msg": "Let billing read open orders from the order service (#10)\n\nInvoices need the current order state.",
                    "files": {f"{JAVA}/billing/service/InvoiceService.java": java(
                        "billing.service", "InvoiceService",
                        [f"{PKG}.orders.domain.Order", f"{PKG}.orders.service.OrderService", f"{PKG}.shared.util.Strings"],
                        "    private final OrderService orders = new OrderService();\n\n"
                        "    public int total(Order order) {\n        return new TaxCalculator().tax(order.id().length());\n    }\n" + branchy("discount", 5))}})
    for i, (date, author, ai) in enumerate([
        ("2025-05-05T10:00:00", "ada", False), ("2025-06-16T10:00:00", "ada", True), ("2025-08-04T10:00:00", "ada", False),
        ("2025-10-06T10:00:00", "cem", True), ("2025-12-01T10:00:00", "ada", False), ("2026-02-02T10:00:00", "ada", False),
        ("2026-04-06T10:00:00", "ada", True), ("2026-06-01T10:00:00", "ada", False),
    ]):
        version += 1
        files = {f"{JAVA}/orders/service/OrderService.java": order_service(version, version >= 10)}
        files[f"{JAVA}/orders/service/OrderExport.java"] = simple("orders.service", "OrderExport", [f"{PKG}.orders.domain.Order"], revision=20 + i)
        files[f"{JAVA}/inventory/service/StockAudit.java"] = simple("inventory.service", "StockAudit", [f"{PKG}.shared.util.Strings"], revision=20 + i)
        msg = f"Rework order pricing, step {version} (#{i + 11})"
        if ai:
            msg += f"\n\n{AI_TRAILER}"
        commits.append({"date": date, "author": author, "msg": msg, "files": files})
    commits.append({"date": "2026-07-06T10:00:00", "author": "cem",
                    "msg": f"Add stock and invoice reports (#19)\n\n{AI_TRAILER}",
                    "files": {f"{JAVA}/inventory/service/StockReport.java": java("inventory.service", "StockReport", [], report_body("stock")),
                              f"{JAVA}/billing/service/InvoiceReport.java": java("billing.service", "InvoiceReport", [], report_body("invoice"))}})
    commits.append({"date": "2026-08-03T10:00:00", "author": "ben",
                    "msg": "Notify customers about invoices (#20)\n\nThe notifier asks billing for the invoice state.",
                    "files": {f"{JAVA}/notifications/service/Notifier.java": simple(
                        "notifications.service", "Notifier", [f"{PKG}.billing.api.BillingApi", f"{PKG}.shared.util.Strings"],
                        "    private final BillingApi billing = new BillingApi();\n")}})
    commits.append({"date": "2026-09-07T10:00:00", "author": "ben", "msg": "Add endpoint to cancel an order (#21)",
                    "files": {f"{JAVA}/orders/web/OrderResource.java": resource(
                        [("Get", "/{id}", "getOrder"), ("Post", "", "createOrder"), ("Delete", "/{id}", "cancelOrder")])}})
    commits.append({"date": "2026-10-05T10:00:00", "author": "ada", "msg": "Stock service no longer needs the string helper (#22)",
                    "files": {f"{JAVA}/inventory/service/StockService.java": simple(
                        "inventory.service", "StockService", [f"{PKG}.orders.domain.*"],
                        "    public Order reserve(String id) {\n        return new Order(id);\n    }\n")}})
    return commits


def github_cache() -> dict[str, list[dict]]:
    pulls = []
    for position, commit in enumerate(history()):
        subject = commit["msg"].splitlines()[0]
        number = int(subject.rsplit("(#", 1)[1].rstrip(")"))
        body = "\n".join(line for line in commit["msg"].splitlines()[2:] if not line.startswith("Co-authored-by"))
        pulls.append({"number": number, "position": position, "title": subject.rsplit(" (#", 1)[0], "body": body,
                      "author": AUTHORS[commit["author"]][0].split()[0].lower(), "author_type": "User", "labels": [],
                      "state": "closed", "created_at": commit["date"] + "Z", "closed_at": commit["date"] + "Z",
                      "merged_at": commit["date"] + "Z", "url": f"https://github.com/example/shop/pull/{number}"})
    issues = [{"number": 100, "title": "Invoices show stale order state", "body": "Billing needs the current order state. See #10.",
               "author": "ben", "author_type": "User", "labels": ["bug"], "state": "closed",
               "created_at": "2025-03-20T08:00:00Z", "closed_at": "2025-04-07T10:00:00Z", "merged_at": None,
               "url": "https://github.com/example/shop/issues/100"}]
    return {"pulls": pulls, "issues": issues}


def build_fixture(target: Path) -> Path:
    """Create the repository under ``target/shop`` and the GitHub cache under ``target/github-cache``."""
    repo = target / "shop"
    repo.mkdir(parents=True, exist_ok=True)

    def git(*args: str, env: dict | None = None) -> str:
        return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True,
                              env={**os.environ, **(env or {})}).stdout

    git("init", "-q", "-b", "main")
    git("config", "user.name", "fixture")
    git("config", "user.email", "fixture@example.org")
    git("config", "commit.gpgsign", "false")
    shas: list[str] = []
    for commit in history():
        for path, content in commit["files"].items():
            file = repo / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(content, encoding="utf-8")
            git("add", "--", path)
        name, email = AUTHORS[commit["author"]]
        date = commit["date"] + "+0000"
        env = {"GIT_AUTHOR_NAME": name, "GIT_AUTHOR_EMAIL": email, "GIT_AUTHOR_DATE": date,
               "GIT_COMMITTER_NAME": name, "GIT_COMMITTER_EMAIL": email, "GIT_COMMITTER_DATE": date}
        git("commit", "-q", "-m", commit["msg"], env=env)
        shas.append(git("rev-parse", "HEAD").strip())
    cache = target / "github-cache"
    cache.mkdir(parents=True, exist_ok=True)
    data = github_cache()
    for pull in data["pulls"]:
        pull["merge_commit_sha"] = shas[pull.pop("position")]
    for name, rows in data.items():
        (cache / f"{name}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    (cache / "runs.jsonl").write_text("".join(
        json.dumps({"run_id": 1000 + i, "workflow": "build", "conclusion": "failure" if i == 3 else "success",
                    "head_sha": sha, "created_at": history()[len(shas) - 6 + i]["date"] + "Z", "event": "push",
                    "url": f"https://github.com/example/shop/actions/runs/{1000 + i}"}) + "\n"
        for i, sha in enumerate(shas[-6:])), encoding="utf-8")
    (cache / "releases.jsonl").write_text("".join(
        json.dumps({"type": "release", "name": tag, "sha": shas[idx], "created_at": history()[idx]["date"] + "Z",
                    "url": f"https://github.com/example/shop/releases/tag/{tag}"}) + "\n"
        for tag, idx in (("1.0.0", 7), ("2.0.0", len(shas) - 2))), encoding="utf-8")
    (cache / "deployments.jsonl").write_text(
        json.dumps({"type": "deployment", "name": "staging", "sha": shas[-2], "environment": "staging",
                    "created_at": history()[-2]["date"] + "Z",
                    "url": "https://api.github.com/repos/example/shop/deployments/1"}) + "\n", encoding="utf-8")
    return repo


def fixture_config_dict(repo: Path, cache: Path) -> dict:
    return {
        "name": "shop", "display_name": "Shop (example)", "path": str(repo), "github": "example/shop",
        "default_ref": "main", "history_since": "2024-01-01", "cutoff": "2025-03-01",
        "snapshots": [{"label": "t0", "before": "2025-03-01"}, {"label": "head", "ref": "main"}],
        "languages": ["java", "typescript"],
        "source_roots": [{"path": "server/src/main/java", "language": "java", "role": "production"},
                         {"path": "server/src/test/java", "language": "java", "role": "test"},
                         {"path": "client/app", "language": "typescript", "role": "production"}],
        "test_patterns": ["**/*.spec.ts", "server/src/test/**"],
        "modules": [{"pattern": "server/src/main/java/com/example/shop/{module}/**", "group": "server"},
                    {"pattern": "client/app/{module}/**", "name": "client-{module}", "group": "client"}],
        "typescript": {"tsconfig": "tsconfig.json"},
        "rules": [
            {"rule_id": "module-api-access", "title": "Modules are used only through api, domain and dto",
             "type": "allowed_access", "origin": "documented", "source_path": "docs/adr/0001-modules-talk-through-api.md",
             "approximation": "checked on imports, not on bytecode",
             "params": {"modules_under": "server/src/main/java/com/example/shop", "allowed_subpackages": ["api", "domain", "dto"],
                        "exempt_modules": ["shared"], "ignored": {}}},
            {"rule_id": "notifications-not-billing", "title": "notifications must not depend on billing",
             "type": "forbidden_dependency", "origin": "documented", "params": {"from": "notifications", "to": "billing"}},
        ],
        "questions": [{"text": "Which modules depend on each other in a cycle?", "persona": "architect", "saved": True}],
        "github_cache": str(cache),
        "ranking": {"thresholds": {"cochange_min_shared": 4, "hub_percentile": 0.8, "hotspot_percentile": 0.9,
                                   "oversized_percentile": 0.9, "duplicate_min_tokens": 60}},
        "limits": {"judge_top_n": 5, "triage_top_n": 10},
    }


def complete_config_dict(repo: Path, cache: Path) -> dict:
    """The example with every source switched on: the scanner results, and a light snapshot at every quarter
    start, so every kind of note and every sort of frame occurs. The plain configuration stays without them,
    because "no scanner result" and "two snapshots, one pair" are cases the other tests rely on."""
    return {**fixture_config_dict(repo, cache), "sarif": [str(SARIF)], "quarterly_since": "2025-01-01"}


# ---- a second repository that uses the shop: the case of links between the repos of an org ----

STOREFRONT_JAVA = "src/main/java/com/example/storefront"
STOREFRONT_TEST = "src/test/java/com/example/storefront"
# The shop has no pom.xml, so the declared dependency on its coordinate matches no repo. Storefront links to
# the shop only through the Java imports. The placeholder dependency and the missing project groupId
# (inherited from <parent>) are planted for boundary.scan.
STOREFRONT_POM = """<?xml version="1.0" encoding="UTF-8"?>
<project xmlns="http://maven.apache.org/POM/4.0.0">
  <modelVersion>4.0.0</modelVersion>
  <parent>
    <groupId>com.example</groupId>
    <artifactId>parent</artifactId>
    <version>1</version>
  </parent>
  <artifactId>storefront</artifactId>
  <dependencies>
    <dependency>
      <groupId>com.example</groupId>
      <artifactId>shop</artifactId>
      <version>1</version>
    </dependency>
    <dependency>
      <groupId>${project.groupId}</groupId>
      <artifactId>storefront-api</artifactId>
    </dependency>
    <dependency>
      <groupId>org.junit.jupiter</groupId>
      <artifactId>junit-jupiter</artifactId>
      <scope>test</scope>
    </dependency>
  </dependencies>
</project>
"""


def storefront_history() -> list[dict]:
    """What storefront takes from shop: OrderApi by name (twice), billing.api by a wildcard import, and in a
    test the shop's Order. Guava is the external package that no repo provides."""
    def source(package: str, name: str, imports: list[str], body: str) -> str:
        lines = [f"package com.example.storefront.{package};", "", *[f"import {i};" for i in imports]]
        return "\n".join([*lines, "", f"public class {name} {{", body, "}", ""])

    cart = source("cart", "Cart", [f"{PKG}.orders.api.OrderApi", f"{PKG}.billing.api.*",
                                   "com.google.common.collect.ImmutableList"],
                  "    private final OrderApi orders = new OrderApi();\n    private final BillingApi billing = new BillingApi();\n"
                  "    public ImmutableList<String> items() {\n        return ImmutableList.of(orders.name());\n    }")
    test = source("cart", "CartTest", ["org.junit.jupiter.api.Test", f"{PKG}.orders.domain.Order"],
                  "    @Test\n    void holds() {\n        new Order(\"a\");\n    }")
    checkout = source("checkout", "Checkout", [f"{PKG}.orders.api.OrderApi", "com.example.storefront.cart.Cart"],
                      "    private final Cart cart = new Cart();\n    private final OrderApi orders = new OrderApi();\n")
    return [
        {"date": "2025-01-06T10:00:00", "author": "ada", "msg": "Initial storefront (#1)",
         "files": {"pom.xml": STOREFRONT_POM, f"{STOREFRONT_JAVA}/cart/Cart.java": cart,
                   f"{STOREFRONT_TEST}/cart/CartTest.java": test, "README.md": "# storefront\n"}},
        {"date": "2025-05-05T10:00:00", "author": "ben", "msg": "Add the checkout (#2)",
         "files": {f"{STOREFRONT_JAVA}/checkout/Checkout.java": checkout}},
    ]


def build_storefront(target: Path) -> Path:
    """Create the repository under ``target/storefront`` and an empty GitHub cache under ``target/storefront-cache``."""
    repo = target / "storefront"
    repo.mkdir(parents=True, exist_ok=True)

    def git(*args: str, env: dict | None = None) -> None:
        subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True,
                       env={**os.environ, **(env or {})})

    git("init", "-q", "-b", "main")
    git("config", "user.name", "fixture")
    git("config", "user.email", "fixture@example.org")
    git("config", "commit.gpgsign", "false")
    for commit in storefront_history():
        for path, content in commit["files"].items():
            file = repo / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(content, encoding="utf-8")
            git("add", "--", path)
        name, email = AUTHORS[commit["author"]]
        date = commit["date"] + "+0000"
        git("commit", "-q", "-m", commit["msg"], env={
            "GIT_AUTHOR_NAME": name, "GIT_AUTHOR_EMAIL": email, "GIT_AUTHOR_DATE": date,
            "GIT_COMMITTER_NAME": name, "GIT_COMMITTER_EMAIL": email, "GIT_COMMITTER_DATE": date})
    (target / "storefront-cache").mkdir(parents=True, exist_ok=True)
    return repo


def storefront_config_dict(repo: Path, cache: Path) -> dict:
    return {
        "name": "storefront", "display_name": "Storefront (example)", "path": str(repo), "github": "example/storefront",
        "default_ref": "main", "history_since": "2024-01-01", "cutoff": "2025-03-01",
        "snapshots": [{"label": "t0", "before": "2025-03-01"}, {"label": "head", "ref": "main"}],
        "languages": ["java"],
        "source_roots": [{"path": "src/main/java", "language": "java", "role": "production"},
                         {"path": "src/test/java", "language": "java", "role": "test"}],
        "test_patterns": ["src/test/**"],
        "modules": [{"pattern": "src/main/java/com/example/storefront/{module}/**", "group": "storefront"}],
        "github_cache": str(cache),
    }


if __name__ == "__main__":
    import sys

    out = Path(sys.argv[1])
    print(build_fixture(out))
