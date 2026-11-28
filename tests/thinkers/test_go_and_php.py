"""Go and PHP: what the parser reads and which file an import resolves to."""

from __future__ import annotations

from checky.thinkers.parse_treesitter import parse_source
from checky.thinkers.resolve_imports import Counts, GoResolver, Graph, PhpResolver
from checky.thinkers.test_map import _name_matches

GO = """package orders

import (
    "fmt"
    billing "example.com/shop/billing"
    _ "example.com/shop/side"
)

const Limit = 3

type Order struct{ invoice billing.Invoice }

func (o *Order) Total(a int) error {
    if a > 1 && a < Limit {
        return nil
    }
    for i := range a {
        switch i {
        case 1:
        }
    }
    return billing.Charge(helper(a))
}
"""

PHP = r"""<?php
namespace Shop\Orders;

use Shop\Billing\Invoice;
use Shop\Util\{Strings, Clock as C};
use function Shop\helper;

final class Order extends Base implements Countable {
    use Logs;
    public function total(int $a): ?Money {
        if ($a > 1 && $a < 3) { return new Money(); }
        foreach ($this->lines as $line) { }
        return \Shop\Tax\Rate::of(Strings::trim($a)) ?? Sibling::ONE;
    }
    abstract public function open();
}
"""


def test_go_file():
    s = parse_source("go", GO.encode())
    assert s["package"] == "orders" and not s["syntax_error"]
    assert [(i["name"], i["alias"]) for i in s["imports"]] == [
        ("fmt", None), ("example.com/shop/billing", "billing"), ("example.com/shop/side", "_")]
    assert s["names"] == ["Limit", "Order"]  # a method is no name of the package
    # Total: 1 + if + && + for + case
    assert [(f["name"], f["complexity"]) for f in s["functions"]] == [("Total", 5)]
    refs = {r["name"] for r in s["refs"]}
    assert {"billing.Invoice", "billing.Charge", "helper", "Order"} <= refs
    assert "Invoice" not in refs  # the type of "billing.Invoice" is no name of this package


def test_php_file():
    s = parse_source("php", PHP.encode())
    assert s["package"] == "Shop.Orders" and not s["syntax_error"]
    # a group, an alias and a name written in full are imports. `use function` is left out
    assert [i["name"] for i in s["imports"]] == ["Shop.Billing.Invoice", "Shop.Util.Clock", "Shop.Util.Strings", "Shop.Tax.Rate"]
    assert [t["name"] for t in s["types"]] == ["Order"]
    # total: 1 + if + && + foreach + ??
    assert [(f["name"], f["complexity"]) for f in s["functions"]] == [("total", 5), ("open", 1)]
    assert {"Base", "Countable", "Logs", "Money", "Sibling", "Strings"} <= {r["name"] for r in s["refs"]}


def go_files(sources: dict[str, str]) -> dict:
    return {path: {"language": "go", **parse_source("go", text.encode())} for path, text in sources.items()}


def test_go_import_resolves_to_the_file_that_declares_the_used_name():
    files = go_files({
        "orders/order.go": GO,
        "orders/helper.go": "package orders\nfunc helper(a int) int { return a }\n",
        "orders/order_test.go": "package orders\nfunc helper(a int) int { return 0 }\nfunc TestTotal() { var o Order; _ = o }\n",
        "billing/invoice.go": "package billing\ntype Invoice struct{}\n",
        "billing/charge.go": "package billing\nfunc Charge(a int) error { return nil }\n",
        "billing/unused.go": "package billing\nfunc Refund() {}\n",
        "side/side.go": "package side\nfunc init() {}\n",
        "side/other.go": "package side\nfunc Unused() {}\n",
    })
    role = {p: "test" if p.endswith("_test.go") else "production" for p in files}
    graph, counts = Graph(), Counts()
    GoResolver(files, role, {"example.com/shop": ""}).resolve(graph, counts)
    assert graph.edges == {
        ("orders/order.go", "billing/charge.go"): (0, 22),
        ("orders/order.go", "billing/invoice.go"): (0, 11),
        ("orders/order.go", "orders/helper.go"): (1, 22),  # a name of the own package, no import: heuristic
        ("orders/order.go", "side/side.go"): (0, 6),  # a blank import runs the init functions of the package
        ("orders/order_test.go", "orders/order.go"): (1, 3),
    }
    stats = counts.result()["by_language"]["go"]
    assert (stats["resolved"], stats["external"], stats["unresolved"], stats["heuristic"]) == (2, 1, 0, 2)  # fmt is a library


def test_go_module_in_a_folder():
    files = go_files({
        "tools/cmd/main.go": 'package main\nimport "example.com/tools/lib"\nfunc main() { lib.Run() }\n',
        "tools/lib/run.go": "package lib\nfunc Run() {}\n",
    })
    graph = Graph()
    GoResolver(files, dict.fromkeys(files, "production"), {"example.com/tools": "tools"}).resolve(graph, Counts())
    assert graph.edges == {("tools/cmd/main.go", "tools/lib/run.go"): (0, 3)}


def test_php_use_and_namespace_resolve_like_java():
    sources = {
        "src/Orders/Order.php": PHP,
        "src/Orders/Money.php": "<?php\nnamespace Shop\\Orders;\nclass Money {}\n",
        "src/Billing/Invoice.php": "<?php\nnamespace Shop\\Billing;\nclass Invoice {}\n",
        "src/Util/Strings.php": "<?php\nnamespace Shop\\Util;\nclass Strings {}\n",
        "src/Tax/Rate.php": "<?php\nnamespace Shop\\Tax;\nclass Rate {}\n",
        "src/Shop.php": "<?php\nnamespace Shop;\nuse Shop\\Pcre\\Preg;\nclass Shop { function f() { throw new \\RuntimeException(); } }\n",
        "src/legacy.php": "<?php\nclass Legacy {}\n",
    }
    files = {path: {"language": "php", **parse_source("php", text.encode())} for path, text in sources.items()}
    graph, counts = Graph(), Counts()
    PhpResolver(files, dict.fromkeys(files, "production"), dict.fromkeys(files, "shop")).resolve(graph, counts)
    assert graph.edges == {
        ("src/Orders/Order.php", "src/Billing/Invoice.php"): (0, 4),
        ("src/Orders/Order.php", "src/Util/Strings.php"): (0, 5),
        ("src/Orders/Order.php", "src/Tax/Rate.php"): (0, 13),  # a name written in full
        ("src/Orders/Order.php", "src/Orders/Money.php"): (1, 10),  # the same namespace, no use: heuristic
    }
    stats = counts.result()["by_language"]["php"]
    # Shop\Util\Clock points into a namespace of the repo and has no file: open
    assert (stats["resolved"], stats["heuristic"], stats["unresolved"]) == (3, 1, 1)
    # Shop\Pcre is a library that shares the first segment with the repo, \RuntimeException is built in
    assert stats["external"] == 2


def test_test_names_of_go_and_php():
    production = ["orders/order.go", "src/Orders/Order.php"]
    tests = ["orders/order_test.go", "tests/Orders/OrderTest.php"]
    assert _name_matches(production, tests) == {"orders/order.go": ["orders/order_test.go"],
                                                "src/Orders/Order.php": ["tests/Orders/OrderTest.php"]}
