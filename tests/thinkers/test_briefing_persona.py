"""briefing.persona: one start view per persona and snapshot, from templates and fixed functions."""

from __future__ import annotations

from checky.board.model import Frame, Note, subject
from checky.config import load_ranking
from checky.thinkers.briefing_persona import BriefingPersona
from checky.views import validate_view
from conftest import requires
from tests.thinkers.stage2_support import config, frame_key, metric, ranking, run_stage2

PERSONAS = ("architect", "cto", "developer", "newcomer")
SETTINGS = load_ranking()["briefing"]


def briefings(board, runner, label) -> dict[str, Note]:
    return {n.payload["persona"]: n for n in board.notes("briefing", frames=[frame_key(runner, label)])}


def ranked_note(rank: int, detector: str, key: str, modules: tuple[str, ...] = ()) -> Note:
    note = Note(kind="finding.ranked", summary=f"Rank {rank}", subject=[subject("module", m) for m in modules],
                payload={"rank": rank, "detector": detector, "finding_key": key, "title": key}, valid_from="2026-01-01")
    note.id = f"n_{rank}_{key}"
    return note


def test_one_briefing_per_persona_and_snapshot(shop_board):
    board, runner = shop_board
    for label in ("t0", "head"):
        found = briefings(board, runner, label)
        assert tuple(sorted(found)) == PERSONAS
        for persona, note in found.items():
            assert note.level == 4 and note.subject == [subject("persona", persona), subject("repo", "shop")]
            assert note.payload["snapshot"] == label and note.payload["headline"].endswith(".")
            assert note.summary == f"Briefing for the persona {persona} at {label}: {note.payload['headline']}"


@requires("detector.rules", "import.scan")
def test_fix_first_follows_the_ranking_and_the_persona(shop_board):
    board, runner = shop_board
    ranked = [n for n in ranking(board, runner, "head") if n.payload["analysis_status"] == "analysed"]
    found = briefings(board, runner, "head")

    def fix_first(persona):
        return found[persona].payload["fix_first"]

    assert [(f["rank"], f["ranked"], f["finding"], f["title"]) for f in fix_first("cto")] == [
        (n.payload["rank"], n.id, n.payload["finding"], n.payload["title"]) for n in ranked[:5]]
    assert [f["ranked"] for f in fix_first("developer")] == [n.id for n in ranked[:10]]
    # the newcomer gets the three top hotspots
    hotspots = [n for n in ranked if n.payload["detector"] == "hotspot"]
    assert [f["ranked"] for f in fix_first("newcomer")] == [n.id for n in hotspots[:3]] and len(hotspots) >= 3
    # the architect gets cycles, rule violations and unstable dependencies first, then the rest, each in rank order
    first = ("rule_violation", "cycle.module", "cycle.file", "unstable_dependency")
    focus = [n for n in ranked if n.payload["detector"] in first]
    rest = [n for n in ranked if n.payload["detector"] not in first]
    assert [f["ranked"] for f in fix_first("architect")] == [n.id for n in (focus + rest)[:10]]
    assert [f["rank"] for f in fix_first("architect")][:len(focus)] == sorted(n.payload["rank"] for n in focus)
    assert len(focus) >= 2 and fix_first("architect")[len(focus)]["rank"] < fix_first("architect")[len(focus) - 1]["rank"]
    # a finding that only says a source is missing is never something to fix first
    not_analysed = {n.id for n in ranking(board, runner, "head") if n.payload["analysis_status"] != "analysed"}
    assert not_analysed and not any(f["ranked"] in not_analysed for p in PERSONAS for f in fix_first(p))


def test_fix_first_takes_at_most_three_findings_of_one_detector():
    hotspots = [ranked_note(1 + i, "hotspot", f"hotspot:f{i}") for i in range(7)]
    cycle = ranked_note(8, "cycle.module", "cycle.module:a|b")
    more = [ranked_note(9 + i, "hotspot", f"hotspot:g{i}") for i in range(2)]
    hub = ranked_note(11, "hub", "hub:a")
    ranked = [*hotspots, cycle, *more, hub, ranked_note(12, "hotspot", "hotspot:h")]

    def ranks(persona, top_n, limit):
        chosen, passed = BriefingPersona._choose(persona, ranked, top_n, limit)
        return [n.payload["rank"] for n in chosen], passed

    # three hotspots, then the next findings of other detectors. The six hotspots in between were passed over,
    # the hotspot behind the last finding taken was not
    assert ranks("cto", 5, 3) == ([1, 2, 3, 8, 11], {"hotspot": 6})
    assert ranks("cto", 4, 3) == ([1, 2, 3, 8], {"hotspot": 4})
    assert ranks("cto", 3, 3) == ([1, 2, 3], {})
    # the list does not fill: every finding left out was passed over
    assert ranks("developer", 10, 3) == ([1, 2, 3, 8, 11], {"hotspot": 7})
    assert ranks("developer", 10, 0) == ([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], {})  # 0: no limit
    # the architect: cycles first, then the rest with the limit. The newcomer: hotspots only, no limit
    assert ranks("architect", 5, 2) == ([8, 1, 2, 11], {"hotspot": 8})
    assert ranks("newcomer", 5, 3) == ([1, 2, 3, 4, 5], {})


def test_the_limit_per_detector_comes_from_the_ranking_file_and_leaves_the_ranking_alone(shop, shop_board, tmp_path):
    full, full_runner = shop_board
    board, runner = run_stage2(config(shop, ranking={"briefing": {"max_per_detector": 1}}), tmp_path / "b.sqlite")
    ranked = [n for n in ranking(board, runner, "head") if n.payload["analysis_status"] == "analysed"]
    developer = briefings(board, runner, "head")["developer"].payload
    detectors = [n.payload["detector"] for n in ranked]
    first_of_each = [n.id for i, n in enumerate(ranked) if n.payload["detector"] not in detectors[:i]]
    assert [f["ranked"] for f in developer["fix_first"]] == first_of_each[:10] and developer["max_per_detector"] == 1
    # fewer detectors than places: the list does not fill, so every other finding of a detector was passed over
    assert len(developer["fix_first"]) == len(set(detectors)) < 10
    passed = {d: detectors.count(d) - 1 for d in sorted(set(detectors)) if detectors.count(d) > 1}
    assert developer["passed_over"] == passed and passed["hotspot"] == 2
    assert [f["rank"] for f in developer["fix_first"]] == sorted(f["rank"] for f in developer["fix_first"])
    # the default of three passes nothing over on the example, and says so
    default = briefings(full, full_runner, "head")["cto"].payload
    assert (default["max_per_detector"], default["passed_over"]) == (3, {})
    board.close()


def test_a_judgment_is_linked_when_one_exists(shop_board):
    board, runner = shop_board
    judged = {n.payload["finding"]: n.id for n in board.notes("judgment", frames=[frame_key(runner, "head")])}
    assert judged
    for item in briefings(board, runner, "head")["developer"].payload["fix_first"]:
        assert item["judgment"] == judged.get(item["finding"])
    assert any(item["judgment"] for item in briefings(board, runner, "head")["cto"].payload["fix_first"])
    assert all(item["judgment"] is None for item in briefings(board, runner, "t0")["cto"].payload["fix_first"])


def test_mood_is_alarmed_at_head_and_attentive_at_t0(shop_board):
    board, runner = shop_board
    for persona in PERSONAS:
        assert briefings(board, runner, "head")[persona].payload["mood"] == "alarmed"
        assert briefings(board, runner, "t0")[persona].payload["mood"] == "attentive"
    assert "module cycles" in briefings(board, runner, "head")["cto"].payload["mood_reason"]


def test_mood_is_a_fixed_function():
    previous = Frame("snapshot", "snap:a", "t0")
    cycle = ranked_note(1, "cycle.module", "cycle.module:a|b")
    rule = ranked_note(2, "rule_violation", "rule_violation:x")
    hotspots = [ranked_note(3 + i, "hotspot", f"hotspot:f{i}") for i in range(6)]

    def mood(now, before=None):
        return BriefingPersona._mood(now, before, previous if before is not None else None, SETTINGS)[0]

    assert mood([]) == "calm"
    assert mood(hotspots) == "attentive"
    assert mood([cycle, *hotspots]) == "alarmed"
    # an alarm finding outside the first five does not alarm
    assert mood([*hotspots, ranked_note(9, "rule_violation", "rule_violation:x")]) == "attentive"
    # fewer rule and cycle findings than at the previous key snapshot, and no new cycle
    assert mood([cycle, *hotspots], before=[cycle, rule]) == "happy"
    assert mood(hotspots, before=[cycle]) == "happy"
    # as many as before: not happy. A new cycle: not happy, even with fewer findings in total
    assert mood([cycle, *hotspots], before=[cycle]) == "alarmed"
    other = ranked_note(1, "cycle.module", "cycle.module:c|d")
    assert mood([other, *hotspots], before=[cycle, rule]) == "alarmed"


@requires("detector.rules")
def test_module_lights(shop_board):
    board, runner = shop_board
    lights = {item["module"]: item for item in briefings(board, runner, "head")["cto"].payload["module_lights"]}
    assert len(lights) == 8 and all(set(item) >= {"module", "light", "findings"} for item in lights.values())
    assert lights["orders"]["light"] == lights["billing"]["light"] == "red"  # the module cycle
    # the module cycle and the two violations of the access rule between billing and orders
    assert lights["orders"]["alarm_findings"] == 3 and lights["orders"]["findings"] >= 5
    # billing has these three and the forbidden dependency of notifications on it, which also turns notifications red
    assert lights["billing"]["alarm_findings"] == 4
    assert (lights["notifications"]["light"], lights["notifications"]["alarm_findings"]) == ("red", 1)
    assert lights["inventory"]["light"] == "amber" and lights["inventory"]["findings"] >= 1
    assert lights["shared"] == {"module": "shared", "light": "green", "findings": 0, "in_top": 0, "alarm_findings": 0}
    assert {m: item["light"] for m, item in lights.items() if m.startswith("client-")} == {
        "client-billing": "green", "client-orders": "green", "client-shared": "green"}
    at_t0 = {item["module"]: item["light"] for item in briefings(board, runner, "t0")["cto"].payload["module_lights"]}
    assert at_t0["billing"] == "amber" and at_t0["orders"] == "red"  # the first finding of t0 is about orders


def test_a_finding_that_names_most_modules_turns_none_of_them_red():
    modules = {f"m{i}" for i in range(8)}
    wide = ranked_note(1, "cycle.module", "cycle.module:all", tuple(sorted(modules))[:6])
    local = ranked_note(2, "cycle.module", "cycle.module:m0|m7", ("m0", "m7"))
    other = [ranked_note(3 + i, "hotspot", f"hotspot:f{i}", ("m1",)) for i in range(20)]
    lights = {item["module"]: item["light"] for item in BriefingPersona._lights(modules, [wide, local, *other], SETTINGS)}
    assert lights == {"m0": "red", "m7": "red", "m1": "red", "m2": "amber", "m3": "amber", "m4": "amber",
                      "m5": "amber", "m6": "green"}  # m1 holds rank 3, which is in the top tenth of 22 findings


def test_trend_holds_the_series_and_a_verdict_against_the_previous_key_snapshot(shop_board):
    board, runner = shop_board
    trend = briefings(board, runner, "head")["cto"].payload["trend"]
    assert set(trend) == {"repo.cross_module_refs", "repo.cycle_count", "repo.module_edges"}
    dates = {f.label: f.date for f in runner.frames if f.type == "snapshot"}
    for name, entry in trend.items():
        assert [(point["label"], point["date"]) for point in entry["series"]] == [("t0", dates["t0"]), ("head", dates["head"])]
        assert [point["value"] for point in entry["series"]] == [
            metric(board, runner, label, name).payload["value"] for label in ("t0", "head")]
        assert entry["against"] == "t0" and (entry["before"], entry["after"]) == tuple(
            point["value"] for point in entry["series"])
    assert trend["repo.cycle_count"]["verdict"] == "worse" and trend["repo.cycle_count"]["relative_to"] is None
    assert trend["repo.cross_module_refs"]["relative_to"] == "repo.files"
    assert trend["repo.cross_module_refs"]["verdict"] == "worse"  # 10 references in 13 files, then 13 in 15
    first = briefings(board, runner, "t0")["cto"].payload["trend"]["repo.cycle_count"]
    assert [point["label"] for point in first["series"]] == ["t0"] and "verdict" not in first


def test_the_view_is_valid_and_points_at_the_first_finding(shop_board):
    board, runner = shop_board
    for label in ("t0", "head"):
        for persona, note in briefings(board, runner, label).items():
            view = note.payload["view"]
            assert validate_view(view, board, runner.frames) == [], (label, persona)
            components = [block["component"] for block in view["blocks"]]
            ids = [item["ranked"] for item in note.payload["fix_first"]]
            assert components == (["ModuleMap"] if persona == "newcomer" else []) + ["MascotCallout", "FindingList"]
            assert view["blocks"][-2] == {"component": "MascotCallout", "note": ids[0]}
            assert view["blocks"][-1] == {"component": "FindingList", "notes": ids}
            if persona == "newcomer":
                assert view["blocks"][0]["snapshot"] == label and view["blocks"][0]["highlight"]


def test_sources_are_the_persona_and_the_ranked_notes_shown(shop_board):
    board, runner = shop_board
    personas = {n.payload["persona_id"]: n.id for n in board.notes("persona")}
    for persona, note in briefings(board, runner, "head").items():
        sources = {r.dst for r in board.outgoing(note.id, "derived_from")}
        assert sources == {personas[persona]} | {item["ranked"] for item in note.payload["fix_first"]}


def test_the_briefing_exists_without_a_model(shop, tmp_path):
    board, runner = run_stage2(config(shop), tmp_path / "b.sqlite")
    assert not board.notes("judgment") and not board.notes("drift.verdict")
    found = briefings(board, runner, "head")
    assert tuple(sorted(found)) == PERSONAS
    cto = found["cto"].payload
    assert cto["mood"] == "alarmed" and len(cto["fix_first"]) == 5 and cto["fix_first"][0]["judgment"] is None
    assert cto["headline"].startswith(f"{cto['findings']} findings at head, 1 of them rule violations or module cycles; "
                                      "fix first: Module cycle between billing and orders")
    assert validate_view(cto["view"], board, runner.frames) == []
    board.close()


def test_newcomer_with_no_hotspots_has_no_fallback_findings(shop, tmp_path):
    cfg = config(shop, ranking={"thresholds": {"hotspot_percentile": 1}})
    # The earlier snapshot precedes the history window but still has structural findings.
    cfg.history_since = "2026-01-01"
    board, runner = run_stage2(cfg, tmp_path / "b.sqlite")
    newcomer = briefings(board, runner, "t0")["newcomer"].payload
    assert newcomer["findings"] > 0 and newcomer["fix_first"] == []
    assert newcomer["headline"] == "No hotspots at t0."
    assert newcomer["view"]["blocks"][-1] == {"component": "Text", "text": "No hotspots at this snapshot."}
    board.close()


def test_rule_and_two_module_cycle_are_red_in_a_six_module_repo():
    rule = ranked_note(1, "rule_violation", "rule_violation:r|m0|m1", ("m0", "m1"))
    cycle = ranked_note(2, "cycle.module", "cycle.module:m0|m1", ("m0", "m1"))
    modules = {f"m{i}" for i in range(6)}
    lights = BriefingPersona._lights(modules, [rule, cycle], SETTINGS)
    assert [item["light"] for item in lights] == ["red", "red", "green", "green", "green", "green"]
    assert [item["alarm_findings"] for item in lights[:2]] == [2, 2]


def test_trend_stops_at_current_snapshot_when_timestamps_match(shop_config, tmp_path, monkeypatch):
    from checky.runner import runner as runner_module

    resolve_frames = runner_module.resolve_frames

    def same_time(repo, git):
        frames = resolve_frames(repo, git)
        first, last = [frame for frame in frames if frame.type == "snapshot"]
        last.date = first.date
        return frames

    monkeypatch.setattr(runner_module, "resolve_frames", same_time)
    board, runner = run_stage2(shop_config, tmp_path / "b.sqlite")
    first = briefings(board, runner, "t0")["cto"].payload["trend"]["repo.cycle_count"]
    last = briefings(board, runner, "head")["cto"].payload["trend"]["repo.cycle_count"]
    assert [point["label"] for point in first["series"]] == ["t0"]
    assert first["after"] == first["series"][0]["value"]
    assert [point["label"] for point in last["series"]] == ["t0", "head"]
    board.close()


def test_a_snapshot_whose_detectors_found_nothing_gets_a_calm_briefing(shop_config, board):
    """docs/adr/0246: "the detectors ran and found nothing" gets a calm briefing; "they did not run" gets none."""
    from checky.runner.manifest import Thinker
    from tests.thinkers.model_stubs import frame_key as key_of
    from tests.thinkers.model_stubs import root_note, run_thinkers

    class Feed(Thinker):
        id, type, level, stage, frame = "t.feed", "feeder", 0, 1, "snapshot"
        produces = ("module.map", "persona", "metric.value")

        def run(self, ctx):
            root = ctx.emit(root_note())
            ctx.emit(ctx.note("persona", "The CTO", [subject("persona", "cto")],
                              {"persona_id": "cto", "title": "CTO", "implicit_question": "What needs attention?"},
                              valid_from="2025-01-01T00:00:00Z"), sources=[root])
            ctx.emit(ctx.note("metric.value", "billing has 2 files", [subject("module", "billing")],
                              {"metric": "module.files", "scope": "module", "value": 2, "unit": "files"}), sources=[root])

    class Structure(Thinker):  # the structure detector, finding nothing
        id, type, level, stage, frame = "detector.structure", "deterministic", 1, 2, "snapshot"
        produces = ("finding.candidate",)

        def run(self, ctx):
            pass

    runner = run_thinkers(shop_config, board, [Feed(), BriefingPersona()])
    assert not board.notes("briefing")  # the detectors did not run: no briefing, the start page shows the overview
    runner = run_thinkers(shop_config, board, [Feed(), Structure(), BriefingPersona()])
    head = board.notes("briefing", frames=[key_of(runner, "head")])
    assert len(head) == 1
    payload = head[0].payload
    assert payload["mood"] == "calm" and payload["fix_first"] == [] and payload["findings"] == 0
    assert payload["detectors"]["detector.structure"] is True and payload["detectors"]["detector.rules"] is False
    assert "Not checked here: " in payload["mood_reason"] and "detector.rules" in payload["mood_reason"]
    assert payload["view"]["blocks"][-1] == {"component": "Text", "text": "No findings at this snapshot."}


def test_a_cap_of_detector_rules_holds_per_rule():
    """docs/adr/0246: two rules with one violation each at a cap of 2 dropped nothing."""
    from collections import Counter

    from checky.thinkers.rank_score import Earlier, _below_cap, _cap_group

    def violation(rule):
        return Note(kind="finding.candidate", summary=rule, subject=[subject("repo", "shop")], valid_from="2025-01-01",
                    payload={"detector": "rule_violation", "details": {"rule_id": rule}})

    before = [violation("a"), violation("b")]
    earlier = Earlier(None, set(), set(), Counter(_cap_group(n) for n in before), {"rule_violation": 2}, set())
    assert _below_cap(earlier, violation("c")) and _below_cap(earlier, violation("a"))
    full = Earlier(None, set(), set(), Counter(_cap_group(n) for n in before + [violation("a")]),
                   {"rule_violation": 2}, set())
    assert not _below_cap(full, violation("a")) and _below_cap(full, violation("b"))
