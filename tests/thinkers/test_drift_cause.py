"""drift.cause: git blame of the new import lines of a key pair names the change behind each drift item."""

from __future__ import annotations

import json
import subprocess

from checky.board.model import subject
from checky.runner.manifest import Thinker, needs
from checky.thinkers.drift_cause import METHOD, DriftCause
from checky.thinkers.feed_git import FeedGit
from checky.thinkers.feed_github import FeedGithub
from checky.thinkers.link_change import LinkChange
from tests.thinkers.stage2_support import INVOICE_SERVICE, lines_at
from tests.thinkers.test_test_map import run

IMPORT_TYPES = ("new_usage", "edge_targets")


def test_every_key_pair_has_one_note_that_names_the_change_of_every_new_import_line(shop, shop_board):
    board, runner = shop_board
    pairs = [f for f in runner.frames if f.type == "pair" and f.key_frame]
    assert pairs
    for frame in pairs:
        note, = board.notes("drift.cause", frames=[frame.key])
        p = note.payload
        assert (p["from_commit"], p["to_commit"], p["method"]) == (frame.commit_from, frame.commit, METHOD)
        drift = {n.id: n for n in board.notes("drift.item", frames=[frame.key])
                 if n.payload["type"] in IMPORT_TYPES and n.payload["locations"]}
        assert p["asked"] == len(drift) == 3 and p["found"] == len(p["items"]) == 3
        changes = {n.payload["change_id"]: n.payload for n in board.notes("change")}
        for item_id, entries in p["items"].items():
            places = [(loc["path"], loc["start"]) for loc in drift[item_id].payload["locations"]]
            assert sum(e["lines"] for e in entries) <= len(places)
            for entry in entries:
                change = changes[entry["change"]]
                assert entry == {"change": change["change_id"], "lines": entry["lines"], "pr": change["pr_number"],
                                 "title": change["title"], "merged_at": change["merged_at"]}
            # the truth from git itself: the commit of each line is after t0 and belongs to the named change
            for path, line in places:
                out = subprocess.run(["git", "-C", str(shop["repo"]), "blame", "--porcelain", f"-L{line},{line}",
                                      frame.commit, "--", path], check=True, capture_output=True, text=True).stdout
                sha = out.split()[0]
                owner, = [c for c in changes.values() if sha in c["commits"]]
                assert owner["change_id"] in {e["change"] for e in entries}
        # two import lines of one pull request count as two lines of one change
        assert sorted((e["change"], e["lines"]) for entries in p["items"].values() for e in entries) == [
            ("pr:10", 2), ("pr:13", 1), ("pr:20", 1)]
        assert [r.dst for r in board.outgoing(note.id, "derived_from")] == sorted(drift)
        assert note.level == 2 and note.subject == [subject("repo", "shop")]
        # no person: blame prints the author of every line, and the note keeps none of it
        text = json.dumps(note.payload)
        assert "author" not in text and "@" not in text


class Items(Thinker):
    """Per pair: one drift item with import lines of every sort, and an api item with a location."""

    id, level, stage, frame = "t.drift", 2, 3, "pair"
    consumes = needs("repo.snapshot")
    produces = ("drift.item",)

    def __init__(self, locations):
        self.locations = locations

    def run(self, ctx):
        base = {"from_commit": ctx.frame.commit_from, "to_commit": ctx.frame.commit, "direction": "neutral",
                "magnitude": 0.9, "modules": ["billing", "orders"]}
        ctx.emit(ctx.note("drift.item", "New usage: billing uses orders.", [subject("module", "billing")],
                          {**base, "type": "new_usage", "title": "New usage: billing uses orders",
                           "locations": self.locations}), sources=ctx.inputs("repo.snapshot"))
        ctx.emit(ctx.note("drift.item", "New endpoint.", [subject("module", "billing")],
                          {**base, "type": "api_added", "title": "New endpoint",
                           "locations": [{"path": INVOICE_SERVICE, "start": 3, "end": 3, "role": "endpoint"}]}),
                 sources=ctx.inputs("repo.snapshot"))


def cause(cfg, board, *thinkers, locations):
    run(cfg, board, FeedGit(), *thinkers, Items(locations), DriftCause())
    note, = board.notes("drift.cause")
    return note.payload


def place(path, line):
    return {"path": path, "start": line, "end": line, "role": "import"}


def test_a_line_older_than_the_earlier_snapshot_or_outside_the_file_has_no_cause(shop, shop_config, board):
    # line 1 is the package line, written before t0; line 3 imports Order since pull request 10, after t0.
    # The line just past the end of the file is dropped alone, the other lines of the file are still read.
    rows = lines_at(shop, "HEAD", INVOICE_SERVICE)
    length = len(rows) - (rows[-1] == "")
    p = cause(shop_config, board, FeedGithub(), LinkChange(), locations=[
        place(INVOICE_SERVICE, 1), place(INVOICE_SERVICE, 3), place(INVOICE_SERVICE, length + 1),
        place("server/src/main/java/com/example/shop/Gone.java", 2)])
    # the api item is no import line: it is not asked about
    assert (p["asked"], p["found"]) == (1, 1)
    (entries,) = p["items"].values()
    assert [(e["change"], e["lines"]) for e in entries] == [("pr:10", 1)]


def test_an_item_whose_lines_are_all_older_is_asked_and_not_found(shop_config, board):
    p = cause(shop_config, board, FeedGithub(), LinkChange(), locations=[place(INVOICE_SERVICE, 1)])
    assert (p["asked"], p["found"], p["items"]) == (1, 0, {})


def test_without_change_notes_nothing_is_found_and_the_run_does_not_fail(shop_config, board):
    p = cause(shop_config, board, locations=[place(INVOICE_SERVICE, 3)])
    assert (p["asked"], p["found"], p["items"]) == (1, 0, {})


def test_a_pair_without_import_lines_still_has_its_note(shop_config, board):
    p = cause(shop_config, board, locations=[])
    assert (p["asked"], p["found"], p["items"]) == (0, 0, {})
    note, = board.notes("drift.cause")
    assert len(board.outgoing(note.id, "derived_from")) == 2  # both drift items of the pair
