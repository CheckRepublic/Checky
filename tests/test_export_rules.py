"""What the export leaves out: one full run on the example repo with quarterly snapshots, exported with small limits."""

from __future__ import annotations

import gzip
import json
from collections import Counter
from dataclasses import replace
from types import SimpleNamespace

import pytest

from checky import export
from checky.board.model import ALWAYS, Frame, Note, subject
from checky.board.store import Board
from checky.config import RepoConfig, config_dir, load_yaml
from checky.runner.manifest import Thinker
from conftest import run_pipeline
from fixtures.build_fixture import fixture_config_dict
from tests.thinkers.test_test_map import JAVA, shop_with_files


@pytest.fixture(scope="module")
def analysed(shop, tmp_path_factory):
    data = fixture_config_dict(shop["repo"], shop["cache"])
    data["quarterly_since"] = "2025-01-01"
    data["limits"]["classify_top_n"] = 2  # most drift items have no verdict that would bring them along
    data["questions"] = []  # answers can keep drift items through their sources
    # one finding per briefing, so the briefings do not name every finding of the small example
    data["personas"] = [{**p, "top_n": 1} for p in load_yaml(config_dir() / "personas.yaml")["personas"]]
    folder = tmp_path_factory.mktemp("rules")
    cfg = shop_with_files(RepoConfig.model_validate(data), folder / "shop", {
        f"{JAVA}/orders/web/DynamicRoute.java": "class DynamicRoute { @GetMapping(PREFIX) void list() {} }\n",
    })
    board, runner = run_pipeline(cfg, folder / "shop.sqlite")
    assert [r for r in runner.report if r["status"] != "done" or r["rejected"]] == []
    return cfg, board, runner


def exported(analysed, folder, monkeypatch, **limits):
    cfg, board, _runner = analysed
    for name, value in limits.items():
        monkeypatch.setattr(export, name, value)
    out = export.export_board(cfg, board, None, folder)

    def notes(kind):
        path = out / "notes" / f"{kind}.json"
        return json.loads(path.read_text())["notes"] if path.exists() else []

    return out, notes, json.loads((out / "manifest.json").read_text()), json.loads((out / "relations.json").read_text())


def frames(analysed, key: bool, type_: str = "snapshot") -> dict[str, str]:
    return {f.key: f.label for f in analysed[2].frames if f.type == type_ and f.key_frame == key}


def test_the_export_changes_nothing_on_the_board(analysed, tmp_path, monkeypatch):
    board = analysed[1]
    before = (board.counts_by_kind(), len(board.relations()))
    exported(analysed, tmp_path, monkeypatch)
    assert (board.counts_by_kind(), len(board.relations())) == before


def test_a_commit_is_exported_without_its_file_list(analysed, tmp_path, monkeypatch):
    _out, notes, manifest, _ = exported(analysed, tmp_path, monkeypatch)
    commits = notes("git.commit")
    assert commits and all("files" not in n["payload"] and n["payload_fields_omitted"] == ["files"] for n in commits)
    assert all(n["payload"]["n_files"] >= 1 and n["payload"]["subject"] for n in commits)
    assert manifest["not_exported"]["git.commit"] == {"payload_fields": ["files"], "notes_without_these_fields": len(commits)}
    assert analysed[1].notes("git.commit")[0].payload["files"]  # still on the board


def test_light_snapshots_keep_the_values_a_trend_chart_reads(analysed, tmp_path, monkeypatch):
    _out, notes, manifest, _ = exported(analysed, tmp_path, monkeypatch)
    light, key = frames(analysed, False), frames(analysed, True)
    assert len(light) >= 6
    metrics = [n for n in notes("metric.value") if not n.get("payload_omitted")]
    in_light = [n for n in metrics if n["frame"] in light]
    assert {n["payload"]["scope"] for n in in_light} == {"repo", "module"}
    assert {n["payload"]["metric"] for n in in_light if n["payload"]["scope"] == "module"} == {"module.instability", "module.loc"}
    assert {n["payload"]["metric"] for n in in_light if n["payload"]["scope"] == "repo"} >= {"repo.cycle_count", "repo.loc"}
    in_key = [n for n in metrics if n["frame"] in key]
    assert {"module.fan_in", "module.complexity", "file.hotspot"} <= {n["payload"]["metric"] for n in in_key}
    on_board = [n for n in analysed[1].notes("metric.value") if n.frame in light]
    left_out = manifest["not_exported"]["metric.value"]
    assert left_out["notes"] == len(on_board) - len(in_light) > 0 and set(left_out["by_frame"]) <= set(light.values())


def test_light_steps_keep_the_events_on_the_module_graph(analysed, tmp_path, monkeypatch):
    _out, notes, manifest, _ = exported(analysed, tmp_path, monkeypatch)
    steps = frames(analysed, False, "pair")
    board = analysed[1]
    named = {i for c in board.notes("drift.changepoint") for i in c.payload["items"]}
    on_board = [n for n in board.notes("drift.item") if n.frame in steps]
    kept = {n["id"] for n in notes("drift.item") if n["frame"] in steps}
    types = {"new_usage", "edge_removed", "cycle_added", "cycle_removed", "cycle_merged", "cycle_split",
             "api_path_unresolved"}
    events = {n.id for n in on_board if n.payload["type"] in types}
    assert events and kept == events | (named & {n.id for n in on_board})
    # The shop history need not exhibit every retained type in a light step.
    rules = export.Rules(board, analysed[2].frames)
    for kind in types:
        assert rules.starts(replace(on_board[0], payload={**on_board[0].payload, "type": kind}))
    assert {n.payload["type"] for n in on_board if n.id not in kept} >= {"metric_delta"}
    left_out = manifest["not_exported"]["drift.item"]
    assert left_out["notes"] >= len(on_board) - len(kept) > 0 and "metric_delta" in left_out["by_type"]


def test_a_key_pair_keeps_the_largest_items_per_type_and_what_a_verdict_names(analysed, tmp_path, monkeypatch):
    _out, notes, manifest, _ = exported(analysed, tmp_path, monkeypatch, DRIFT_ITEMS_PER_TYPE=1)
    board = analysed[1]
    (pair,) = frames(analysed, True, "pair")
    on_board = [n for n in board.notes("drift.item") if n.frame == pair]
    kept = {n["id"] for n in notes("drift.item") if n["frame"] == pair}
    judged = {v.payload["drift_item"] for v in board.notes("drift.verdict")}
    named = {i for c in board.notes("drift.changepoint") for i in c.payload["items"]}
    # the facts of a briefing name the changes of structure and the endpoints of their pair as sources
    in_facts = {r.dst for facts in board.notes("news.facts") for r in board.outgoing(facts.id, "derived_from")}
    # drift.cause names the drift items it asked about as sources, so every key of its items is exported
    in_facts |= {r.dst for cause in board.notes("drift.cause") for r in board.outgoing(cause.id, "derived_from")}
    largest = {}
    for item in sorted(on_board, key=lambda n: (-n.payload["magnitude"], n.payload["title"], n.id)):
        largest.setdefault(item.payload["type"], item.id)
    assert in_facts & {n.id for n in on_board} - set(largest.values()) - judged - named
    assert len(judged) == 2 and kept == set(largest.values()) | (judged | named | in_facts) & {n.id for n in on_board}
    assert len(kept) < len(on_board)
    assert manifest["not_exported"]["drift.item"]["by_frame"]["t0..head"] == len(on_board) - len(kept)
    coverage = {item.id for item in on_board if item.payload["type"] == "api_path_unresolved"}
    assert coverage and coverage <= kept
    all_pairs = {**frames(analysed, False, "pair"), **frames(analysed, True, "pair")}
    differences = [item for item in board.notes("drift.item") if item.payload["type"] != "api_path_unresolved"]
    for field, payload_key in (("drift_totals", "type"), ("drift_directions", "direction")):
        expected = {frame: Counter() for frame in all_pairs}
        for item in differences:
            expected[item.frame][item.payload[payload_key]] += 1
        assert manifest[field] == expected
        assert sum(manifest[field][pair].values()) > len(kept - coverage)


def test_an_earlier_key_snapshot_keeps_the_ranking_and_the_detail_of_the_findings_shown(analysed, tmp_path, monkeypatch):
    _out, notes, manifest, relations = exported(analysed, tmp_path, monkeypatch, FINDINGS_IN_DETAIL=2)
    board, runner = analysed[1], analysed[2]
    t0, head = (next(f.key for f in runner.frames if f.label == label) for label in ("t0", "head"))
    ranked = {n["payload"]["finding"]: n for n in notes("finding.ranked")}
    candidates = {n["id"]: n for n in notes("finding.candidate")}
    assert len(ranked) == len(board.notes("finding.ranked"))  # the whole ranking of both snapshots
    assert all(not n.get("payload_omitted") for n in ranked.values())
    briefed = {item["finding"] for b in board.notes("briefing") for item in b.payload["fix_first"]}
    at_t0 = [n for n in candidates.values() if n["frame"] == t0]
    in_detail = {n["id"] for n in at_t0 if not n.get("payload_omitted")}
    assert in_detail == {i for i, r in ranked.items() if r["frame"] == t0 and (r["payload"]["rank"] <= 2 or i in briefed)}
    envelopes = [n for n in at_t0 if n.get("payload_omitted")]
    assert envelopes and all(n["payload"] == {} and n["finding_key"] and n["summary"] for n in envelopes)
    assert not [r for r in relations if r["from"] in {n["id"] for n in envelopes}]  # the envelope ends the chain
    # every finding of the last key snapshot has its detail and its lines of code
    spans = {n["id"]: n for n in notes("code.span")}
    at_head = [n for n in candidates.values() if n["frame"] == head]
    assert at_head and all(not n.get("payload_omitted") for n in at_head)
    with_code = {r["from"] for r in relations if r["type"] == "evidence" and r["to"] in spans}
    located = [n["id"] for n in at_head if n["payload"]["locations"]]
    assert located and set(located) <= with_code
    assert with_code & {n["id"] for n in at_t0} <= in_detail
    left_out = manifest["not_exported"]["finding.candidate"]
    assert left_out == {"notes": len(envelopes), "envelopes": len(envelopes), "by_frame": {"t0": len(envelopes)}}


def test_the_code_spans_of_drift_items_are_not_exported_and_the_item_says_so(analysed, tmp_path, monkeypatch):
    _out, notes, manifest, relations = exported(analysed, tmp_path, monkeypatch)
    board = analysed[1]
    spans = {n["id"] for n in notes("code.span")}
    items = {n["id"]: n for n in notes("drift.item")}
    findings = {n["id"] for n in notes("finding.candidate")}
    # a span is in the export because a finding shows it. A drift item that points to the same lines keeps its link
    assert spans == {r["to"] for r in relations if r["type"] == "evidence" and r["from"] in findings and r["to"] in spans}
    with_spans = {}
    for item in board.notes("drift.item"):
        targets = {r.dst for r in board.outgoing(item.id, "evidence") if board.get(r.dst).kind == "code.span"}
        if targets - spans and item.id in items:
            with_spans[item.id] = len(targets - spans)
    assert with_spans
    for item_id, count in with_spans.items():
        assert items[item_id]["omitted_evidence"] == {"code.span": count} and items[item_id]["payload"]["locations"]
    on_board = {n.id for n in board.notes("code.span")}
    assert manifest["not_exported"]["code.span"]["notes"] == len(on_board - spans) > 0
    assert manifest["kinds"]["code.span"] == len(spans)


def test_the_file_edges_of_the_graph_are_exported_for_the_last_key_snapshot_only(analysed, tmp_path, monkeypatch):
    out, notes, manifest, _ = exported(analysed, tmp_path, monkeypatch)
    runner = analysed[2]
    labels = {f.key: f.label for f in runner.frames}
    graphs = {labels[n["frame"]]: n for n in notes("code.dependency_graph") if not n.get("payload_omitted")}
    assert set(graphs) == {"t0", "head"} and all(n["payload"]["module_edges"] for n in graphs.values())
    assert "attachment_file" not in graphs["t0"] and graphs["t0"]["has_attachment"] is True
    with gzip.open(out / graphs["head"]["attachment_file"], "rt", encoding="utf-8") as fh:
        assert json.load(fh)["edges"]
    surfaces = [n for n in notes("api.surface") if labels[n["frame"]] in ("t0", "head")]
    assert len(surfaces) == 2 and all((out / n["attachment_file"]).exists() for n in surfaces)
    assert manifest["not_exported"]["code.dependency_graph"] == {"attachments": 1, "frames": ["t0"]}


def test_a_commit_that_is_a_light_and_a_key_snapshot_is_exported_in_full(board):
    # "prev" on the first day of a quarter: the quarter start and the day before the head are one commit
    day = {"commit": "c" * 40, "date": "2026-10-01T08:00:00Z"}
    frames = [Frame("snapshot", "snap:dddddddddddd", "2026-07", commit="d" * 40, date="2026-07-01T08:00:00Z", key_frame=False),
              Frame("snapshot", "snap:cccccccccccc", "2026-10", key_frame=False, **day),
              Frame("snapshot", "snap:cccccccccccc", "prev", relative=True, **day)]
    rules = export.Rules(board, frames)
    assert rules.light == {"snap:dddddddddddd"}
    graph = SimpleNamespace(id="n_1", kind="code.dependency_graph", frame="snap:cccccccccccc", payload={})
    assert rules.starts(graph) and not rules.envelope(graph) and rules.attachment(graph)
    light = SimpleNamespace(id="n_2", kind="code.dependency_graph", frame="snap:dddddddddddd", payload={})
    assert not rules.starts(light) and rules.envelope(light) and not rules.attachment(light)


def test_the_manifest_states_the_source_at_head_next_to_the_tokens_sent(analysed, tmp_path, monkeypatch):
    _out, notes, manifest, _ = exported(analysed, tmp_path, monkeypatch)
    head = next(f for f in analysed[2].frames if f.type == "snapshot" and f.label == "head")
    snapshot = next(n["payload"] for n in notes("repo.snapshot") if n["payload"]["commit"] == head.commit)
    source = manifest["head_source"]
    assert (source["label"], source["commit"]) == ("head", head.commit)
    assert source["languages"] == {lang: {"files": s["files"], "bytes": s["bytes"]}
                                   for lang, s in snapshot["by_language"].items()}
    assert source["bytes"] == sum(s["bytes"] for s in snapshot["by_language"].values()) > 0
    assert source["files"] == sum(s["files"] for s in snapshot["by_language"].values())
    assert source["tokens_estimate"] == source["bytes"] // 4


def test_the_source_at_head_is_absent_without_its_snapshot_note(analysed):
    frames = analysed[2].frames
    assert export.head_source(frames, []) is None
    assert export.head_source([f for f in frames if f.type != "snapshot"], [{"commit": "x"}]) is None


def test_the_source_at_head_is_the_last_key_snapshot_and_empty_without_languages(analysed):
    frames = analysed[2].frames
    keys = sorted((f for f in frames if f.type == "snapshot" and f.key_frame), key=lambda f: f.date or "")
    assert len(keys) > 1
    payloads = [{"commit": f.commit, "by_language": {"java": {"files": i + 1, "bytes": 400 * (i + 1)}}}
                for i, f in enumerate(keys)]
    source = export.head_source(frames, payloads)
    assert (source["commit"], source["files"], source["tokens_estimate"]) == (keys[-1].commit, len(keys), 100 * len(keys))
    bare = export.head_source(frames, [{"commit": keys[-1].commit}])
    assert (bare["files"], bare["bytes"], bare["tokens_estimate"], bare["languages"]) == (0, 0, 0, {})


def test_the_manifest_lists_every_thinker_and_what_a_model_does_there(analysed, tmp_path, monkeypatch):
    _out, _notes, manifest, _ = exported(analysed, tmp_path, monkeypatch)
    catalog = {t["id"]: t for t in manifest["thinkers"]}
    assert "ask.cli" not in catalog
    assert sorted(i for i, t in catalog.items() if t["model_use"]) == [
        "adr.retro", "answer.agent", "briefing.today", "classify.drift", "judge.finding", "relate.adr",
        "tone.comment", "topic.cluster", "triage.change", "triage.finding"]
    assert {t["type"] for t in catalog.values() if t["model_use"] is None} == {"feeder", "deterministic"}


def exported_text(out) -> str:
    return "\n".join(path.read_text(encoding="utf-8") for path in sorted(out.rglob("*.json")))


def test_comment_text_and_logins_never_reach_the_export(analysed, tmp_path, monkeypatch):
    from fixtures.build_fixture import COMMENTER, DISCUSSION_SENTINEL, QUOTED_PHRASE

    board = analysed[1]
    assert any(DISCUSSION_SENTINEL in n.payload["text"] for n in board.notes("github.comment"))
    assert board.notes("comment.tone") and board.notes("github.discussion")
    out, notes, manifest, _ = exported(analysed, tmp_path, monkeypatch)
    text = exported_text(out)
    assert DISCUSSION_SENTINEL not in text and QUOTED_PHRASE not in text and COMMENTER not in text
    assert not [kind for kind in export.NEVER_EXPORTED if (out / "notes" / f"{kind}.json").exists()]
    assert not set(export.NEVER_EXPORTED) & set(manifest["kinds"])
    harmony, = notes("team.harmony")
    assert harmony["payload"]["signals"] and harmony["omitted_sources"] == {"change.review": len(
        [r for r in board.outgoing(harmony["id"], "derived_from")])}


class _Private(Thinker):
    """A comment with the sentinel, its tone and its discussion, a review record with a login, and two exported
    notes that point to them: what the export must cut, whichever relation leads there."""

    id, type, level, stage, frame = "stub.private", "feeder", 2, 1, "repo"
    sources = ("test",)
    produces = ("module.map", "github.comment", "github.discussion", "comment.tone", "change.review", "team.harmony",
                "cohort.report")

    def run(self, ctx):
        from fixtures.build_fixture import DISCUSSION_SENTINEL

        on = [subject("pr", "1")]
        url = {"url": "https://github.com/example/shop/pull/1"}
        root = ctx.emit(Note(kind="module.map", summary="Map.", subject=[subject("repo", "shop")],
                             payload={"patterns": []}, valid_from=ALWAYS))
        comment = ctx.emit(ctx.note("github.comment", "A sampled comment on pull request #1.", on,
                                    {"comment_id": "c1", "number": 1, "type": "conversation",
                                     "merged_at": "2025-01-01T00:00:00Z", "text": DISCUSSION_SENTINEL}, locator=url))
        talk = ctx.emit(ctx.note("github.discussion", "Discussion of #1.", on,
                                 {"number": 1, "merged_at": "2025-01-01T00:00:00Z", "secret": DISCUSSION_SENTINEL},
                                 locator=url))
        tone = ctx.emit(ctx.note("comment.tone", "Tone of #1.", on,
                                 {"comment": comment.id, "number": 1, "merged_at": "2025-01-01T00:00:00Z",
                                  "tone": "warm", "echo": DISCUSSION_SENTINEL}), sources=[comment])
        record = ctx.emit(ctx.note("change.review", "Change #1.", on,
                                   {"change_id": "pr:1", "pr_number": 1, "merged_at": "2025-01-01T00:00:00Z",
                                    "author": "secret-login-ann"}), sources=[root])
        ctx.emit(ctx.note("team.harmony", "Team harmony.", [subject("repo", "shop")],
                          {"window_from": "2025-01-01", "window_to": "2025-01-01T00:00:00Z", "coverage": {}}),
                 sources=[record, tone])
        report = ctx.emit(ctx.note("cohort.report", "Report.", [subject("repo", "shop")],
                                   {"cutoff": "2025-01-01", "window_from": "2024-01-01", "window_to": "2025-01-01"}),
                          sources=[comment, talk, tone])
        ctx.relate(report, comment, "evidence")


def test_no_relation_leads_the_export_to_comment_text_or_a_login(shop_config, tmp_path, monkeypatch):
    from fixtures.build_fixture import DISCUSSION_SENTINEL
    from tests.thinkers.model_stubs import run_thinkers

    board = Board(tmp_path / "b.sqlite")
    runner = run_thinkers(shop_config, board, [_Private()])
    assert [r for r in runner.report if r["rejected"]] == []

    def publish(name):
        out = export.export_board(shop_config, board, runner.frames, tmp_path / name)
        return out, exported_text(out)

    out, text = publish("guarded")
    assert DISCUSSION_SENTINEL not in text and "secret-login-ann" not in text
    notes = {kind: json.loads((out / "notes" / f"{kind}.json").read_text())["notes"]
             for kind in ("team.harmony", "cohort.report")}
    assert notes["team.harmony"][0]["omitted_sources"] == {"change.review": 1, "comment.tone": 1}
    assert notes["cohort.report"][0]["omitted_sources"] == {"comment.tone": 1, "github.comment": 1,
                                                             "github.discussion": 1}
    assert notes["cohort.report"][0]["omitted_evidence"] == {"github.comment": 1}
    # the rules are what keeps them out: without them the export follows the links and writes the payloads
    monkeypatch.setattr(export, "NEVER_EXPORTED", frozenset())
    monkeypatch.setattr(export, "NO_SOURCES_EXPORTED", frozenset())
    _, text = publish("open")
    assert DISCUSSION_SENTINEL in text and "secret-login-ann" in text
    board.close()
