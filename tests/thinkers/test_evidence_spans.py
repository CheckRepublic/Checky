"""evidence.spans: every span holds the real lines, and bad locations are dropped and counted."""

from __future__ import annotations

from checky.board.model import Note, subject
from checky.runner.manifest import Thinker, needs
from checky.thinkers.evidence_spans import EvidenceSpans
from checky.thinkers.feed_git import FeedGit
from tests.conftest import run_pipeline
from tests.thinkers.stage2_support import (
    INVOICE_REPORT,
    INVOICE_SERVICE,
    ORDER_SERVICE,
    DriftStub,
    findings,
    frame_key,
    lines_at,
)


def spans_of(board, note) -> list[Note]:
    found = board.get_many(r.dst for r in board.outgoing(note.id, "evidence"))
    return [n for n in found if n.kind == "code.span"]


def test_every_span_text_equals_the_lines_of_the_file_at_that_commit(shop, shop_board):
    board, runner = shop_board
    spans = board.notes("code.span")
    assert len(spans) > 30
    snapshots = {n.payload["commit"]: n for n in board.notes("repo.snapshot")}
    commits = {f.key: f.commit for f in runner.frames if f.type == "snapshot"}
    for span in spans:
        p = span.payload
        assert p["commit"] == commits[span.frame]
        assert p["text"] == "\n".join(lines_at(shop, p["commit"], p["path"])[p["start"] - 1:p["end"]])
        assert p["text"].strip() and p["language"] == "java"
        url = f"https://github.com/example/shop/blob/{p['commit']}/{p['path']}#L{p['start']}-L{p['end']}"
        assert p["url"] == url
        assert span.locator == {"commit": p["commit"], "path": p["path"], "start": p["start"], "end": p["end"], "url": url}
        assert span.level == 0 and span.subject == [subject("file", p["path"])]
        assert [r.dst for r in board.outgoing(span.id, "derived_from")] == [snapshots[p["commit"]].id]
        assert p["path"] in span.summary and ("at head" in span.summary or "at t0" in span.summary)


def test_every_location_of_every_candidate_has_its_span(shop_board):
    board, runner = shop_board
    for label in ("t0", "head"):
        candidates = findings(board, runner, label)
        assert candidates
        for note in candidates.values():
            wanted = {(loc["path"], loc["start"], loc.get("role", "")) for loc in note.payload["locations"]}
            found = {(s.payload["path"], s.payload["start"], s.payload["role"]) for s in spans_of(board, note)}
            assert found == wanted, note.finding_key
            assert all(s.frame == frame_key(runner, label) for s in spans_of(board, note))


def test_a_long_place_is_cut_and_says_so(shop, shop_board):
    board, runner = shop_board
    hotspot = findings(board, runner, "head", "hotspot")[f"hotspot:{INVOICE_REPORT}"]
    place, = hotspot.payload["locations"]
    span, = spans_of(board, hotspot)
    assert place["end"] - place["start"] + 1 > 60
    assert span.payload["end"] == place["start"] + 59 and span.payload["cut"] and span.payload["full_end"] == place["end"]
    assert len(span.payload["text"].split("\n")) == 60 and span.payload["url"].endswith(f"-L{place['start'] + 59}")
    short = next(s for s in board.notes("code.span") if s.payload["end"] - s.payload["start"] < 59)
    assert "cut" not in short.payload


def test_the_same_span_for_two_findings_is_one_note_with_two_relations(shop_board):
    board, runner = shop_board
    hotspot = findings(board, runner, "head", "hotspot")[f"hotspot:{ORDER_SERVICE}"]
    island = findings(board, runner, "head", "knowledge_island")[f"knowledge_island:{ORDER_SERVICE}"]
    assert island.payload["locations"][0] == hotspot.payload["locations"][0]
    span, = spans_of(board, island)
    assert span.id in {s.id for s in spans_of(board, hotspot)}
    assert {hotspot.id, island.id} <= {r.src for r in board.incoming(span.id, "evidence")}


class Places(Thinker):
    """One candidate per snapshot with a good location and three that do not exist."""

    id, level, stage, frame = "t.places", 2, 2, "snapshot"
    consumes = needs("repo.snapshot")
    produces = ("finding.candidate",)

    def run(self, ctx):
        locations = [{"path": ORDER_SERVICE, "start": 1, "end": 3, "role": "top of the file"},
                     {"path": "server/Missing.java", "start": 1, "end": 2, "role": "no such file"},
                     {"path": ORDER_SERVICE, "start": 5, "end": 99999, "role": "behind the end"},
                     {"path": ORDER_SERVICE, "start": 0, "end": 2, "role": "before the start"}]
        ctx.emit(ctx.note("finding.candidate", "A finding of a test.", [subject("file", ORDER_SERVICE)],
                          {"detector": "hub", "category": "architecture", "title": "A finding of a test",
                           "locations": locations, "files": [ORDER_SERVICE]}, finding_key=f"hub:{ORDER_SERVICE}"),
                 sources=[ctx.one("repo.snapshot")])


def test_a_location_that_does_not_exist_is_dropped_counted_and_logged(shop, shop_config, tmp_path):
    lines: list[str] = []
    board, runner = run_pipeline(shop_config, tmp_path / "b.sqlite", log=lines.append,
                                 thinkers=[FeedGit(), Places(), DriftStub(), EvidenceSpans()])
    head = frame_key(runner, "head")
    spans = board.notes("code.span", frames=[head])
    by_role = {s.payload["role"]: s for s in spans}
    assert set(by_role) == {"top of the file", "new import"}
    assert by_role["top of the file"].payload["text"].startswith("package com.example.shop.orders.service;")
    record = [r for r in board.runs() if r["thinker"] == "evidence.spans" and r["frame_key"] == head][-1]
    assert record["status"] == "done"
    assert [(r["what"], r["kind"]) for r in record["rejected"]] == [("location", "code.span")] * 3
    assert "server/Missing.java:1-2" in record["rejected"][0]["summary"]
    assert any("evidence.spans: head: 2 spans" in line and "3 locations dropped" in line for line in lines)

    # the drift item of the pair that ends at head points to its span, and t0 has none of it
    item, = board.notes("drift.item")
    span, = spans_of(board, item)
    assert span.id == by_role["new import"].id and span.payload["path"] == INVOICE_SERVICE
    assert span.payload["text"] == "import com.example.shop.orders.service.OrderService;"
    assert {s.payload["role"] for s in board.notes("code.span", frames=[frame_key(runner, "t0")])} == {"top of the file"}
    board.close()
