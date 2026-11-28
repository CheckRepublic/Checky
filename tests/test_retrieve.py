"""Retrieval without a model: exact subject keys, full text, graph steps, and a fixed order."""

from __future__ import annotations

from checky.retrieve import find, parse_scope
from reading_stubs import run_stubs

T0, HEAD = "2025-02-10T10:00:00Z", "2026-10-05T10:00:00Z"


def about(note, type_, ref):
    return {"type": type_, "ref": ref} in note.subject


def test_finds_by_module_name_first(shop_config, board):
    run_stubs(shop_config, board)
    found = find(board, "What is wrong in Billing?")
    exact = [n for n in found if about(n, "module", "billing")]
    assert len(exact) == 8 and found[:8] == exact  # per snapshot: two metrics, the cycle and its rank
    assert [n.kind for n in exact[:2]] == ["finding.ranked"] * 2
    assert [n.valid_from for n in exact] == [HEAD, T0, *([HEAD] * 3), *([T0] * 3)]
    rest = found[8:]
    assert rest and not any(about(n, "module", "billing") for n in rest)  # reached over relations
    assert [n.level for n in rest] == sorted((n.level for n in rest), reverse=True)  # E2 before E0


def test_finds_by_full_text_and_ignores_stop_words(shop_config, board):
    run_stubs(shop_config, board)
    found = find(board, "Which code is complex?", limit=2)
    assert [n.summary for n in found] == ["OrderService.java is complex and changes often."] * 2
    assert [n.valid_from for n in found] == [HEAD, T0]
    assert find(board, "is the of what") == [] and find(board, "zzz") == []


def test_finds_by_graph_step(shop_config, board):
    run_stubs(shop_config, board)
    found = find(board, "Hotspot", as_of="2025-06-01")
    kinds = [n.kind for n in found]
    assert kinds[0] == "finding.ranked"  # the only summary with the word
    # one step down along derived_from lies the candidate, two steps down what it was derived from
    assert sorted(kinds[1:]) == ["finding.candidate"] + ["metric.value"] * 4
    # the steps are no order of their own: these are all E2 states of one snapshot, so the id decides
    assert [n.id for n in found[1:]] == sorted(n.id for n in found[1:])
    assert all(n.valid_from == T0 for n in found)  # nothing of the later snapshot at this time

    span_side = find(board, "cycle", scope="module:billing", limit=40)
    assert {n.kind for n in span_side} >= {"finding.ranked", "finding.candidate", "code.span"}
    assert span_side[-1].level == 0 and span_side[0].level == 2


def test_finds_a_decision_by_its_id_and_a_file_by_its_path(shop_config, board):
    run_stubs(shop_config, board)
    assert [n.kind for n in find(board, "Tell me about the decision ADR-0001")] == ["adr"]
    path = "server/src/main/java/com/example/shop/orders/service/OrderService.java"
    by_path = find(board, f"What about {path}?", limit=4)
    assert all(about(n, "file", path) for n in by_path) and len(by_path) == 4


def test_scope_as_of_and_what_is_left_out(shop_config, board):
    run_stubs(shop_config, board, questions=[("What about the cycle in billing?", "2026-11-01T00:00:00Z", "cto")])
    assert parse_scope("module:exam") == ("module", "exam")
    assert parse_scope("repo:shop") is None and parse_scope("") is None and parse_scope(None) is None
    found = find(board, "cycle", scope="module:orders")
    first_tiers = [n for n in found if about(n, "module", "orders")]
    assert found[: len(first_tiers)] == first_tiers and len(first_tiers) == 12
    everything = find(board, "cto newcomer cycle billing")
    assert everything and not {n.kind for n in everything} & {"question", "answer", "persona"}
    assert find(board, "billing", as_of="2024-01-01") == []  # nothing was valid yet


def test_the_order_is_stable(shop_config, board, tmp_path):
    from checky.board.store import Board

    run_stubs(shop_config, board)
    other = Board(tmp_path / "second.sqlite")
    run_stubs(shop_config, other)
    for text in ("What is wrong in billing?", "Which code is complex?", "cycle"):
        first = [n.id for n in find(board, text)]
        assert first == [n.id for n in find(board, text)] == [n.id for n in find(other, text)]
        assert len(first) == len(set(first))
    assert len(find(board, "billing", limit=5)) == 5
    assert find(board, "billing", limit=5) == find(board, "billing")[:5]
    other.close()

def test_named_module_keeps_its_top_ranked_findings_when_direct_hits_fill_the_limit(shop_config, board):
    run_stubs(shop_config, board)
    for scope in (None, "module:orders"):
        found = find(board, "What does the orders module depend on?", scope=scope, limit=2)
        assert [(n.kind, n.valid_from, n.payload.get("rank")) for n in found] == [
            ("finding.ranked", HEAD, 1), ("finding.ranked", HEAD, 2),
        ]
        assert all(about(n, "module", "orders") for n in found)


def test_date_cutoff_includes_notes_from_later_that_day(shop_config, board):
    run_stubs(shop_config, board)
    found = find(board, "billing", as_of="2026-10-05")
    assert any(n.valid_from == HEAD for n in found)
    morning = find(board, "billing", as_of="2026-10-05T09:00:00Z")
    assert any(n.valid_from == T0 for n in morning)
    assert all(n.valid_from < HEAD for n in morning)
