"""The view spec check and the board query, on a board filled by the stubs."""

from __future__ import annotations

from pathlib import Path

from checky.board.model import Frame, Note, subject
from checky.views import (
    COMPONENTS,
    bind_view,
    bounds_errors,
    catalogue_text,
    check_text,
    field_value,
    named_notes,
    queryable_kinds_text,
    run_query,
    validate_view,
)
from reading_stubs import ORDER_SERVICE, question_note, run_stubs


def ids(board, kind, frame=None):
    return [n.id for n in board.notes(kind, frames=[frame] if frame else None)]


def errors_of(board, *blocks, frames=None):
    return validate_view({"title": "A view", "blocks": list(blocks)}, board, frames)


def test_the_example_spec_of_the_concept_is_valid(shop_config, board):
    runner = run_stubs(shop_config, board)
    ranked = ids(board, "finding.ranked")
    spec = {
        "title": "Coupling between the modules",
        "blocks": [
            {"component": "FindingList", "notes": ranked[:3]},
            {"component": "Chart", "mark": "line",
             "query": {"kind": "metric.value", "where": {"metric": "module.instability"},
                       "from": "2025-03-01", "to": "2026-11-28"},
             "x": "valid_from", "y": "value", "color": "subject.ref"},
            {"component": "Table", "query": {"kind": "drift.item", "where": {"subject": "module:exam"}},
             "columns": ["summary", "valid_from"]},
            {"component": "MascotCallout", "note": ranked[0]},
        ],
    }
    assert validate_view(spec, board) == []
    assert validate_view(spec, board, runner.frames) == []
    assert named_notes(spec) == ranked[:3]


def test_every_component_with_all_its_props_is_valid(shop_config, board):
    runner = run_stubs(shop_config, board)
    ranked, span, adr = ids(board, "finding.ranked"), ids(board, "code.span")[0], ids(board, "adr")
    query = {"kind": "metric.value", "where": {"metric": "module.instability", "level": 2}, "frame": "head", "limit": 5}
    blocks = [
        {"component": "ModuleMap", "snapshot": "head", "highlight": ["billing"]},
        {"component": "GraphFocus", "module": "orders", "snapshot": "t0"},
        {"component": "DiffGraph", "pair": "t0..head"},
        {"component": "AdrTimeline", "notes": adr},
        {"component": "CodeExcerpt", "note": span},
        {"component": "Stack", "blocks": [
            {"component": "Tabs", "tabs": [
                {"title": "Table", "blocks": [{"component": "Table", "query": query, "columns": ["subject.ref", "value"]}]},
                {"title": "Graph", "blocks": [{"component": "Graph", "query": {"kind": "adr"}}]},
            ]},
            {"component": "Timeline", "query": {"kind": "adr"}, "at": "date"},
            {"component": "Text", "text": "The first finding is a cycle.", "notes": ranked[:1]},
        ]},
    ]
    assert errors_of(board, *blocks, frames=runner.frames) == []
    assert set(named_notes({"blocks": blocks})) == {*adr, span, ranked[0]}


def test_refuses_what_is_not_in_the_catalogue_or_on_the_board(shop_config, board):
    runner = run_stubs(shop_config, board)
    ranked, metric = ids(board, "finding.ranked")[0], ids(board, "metric.value")[0]

    def one(block, frames=None):
        errors = errors_of(board, block, frames=frames)
        assert len(errors) == 1, errors
        return errors[0]

    assert "unknown component Sparkline" in one({"component": "Sparkline"})
    assert "n_0000000000000000 is not a current note" in one({"component": "FindingList", "notes": ["n_0000000000000000"]})
    assert "takes finding.ranked" in one({"component": "FindingList", "notes": [metric]})
    assert "needs the prop notes" in one({"component": "FindingList"})
    assert "has no prop where" in one({"component": "FindingList", "notes": [ranked], "where": {}})
    assert "kind metric.nope is not registered" in one({"component": "Graph", "query": {"kind": "metric.nope"}})
    assert "kind git.commit is not exported" in one({"component": "Graph", "query": {"kind": "git.commit"}})
    table = {"component": "Table", "query": {"kind": "metric.value"}, "columns": ["value"]}
    assert "colour is not a field of metric.value" in one({**table, "columns": ["colour"]})
    assert "nope is not a field" in one({**table, "query": {"kind": "metric.value", "where": {"nope": 1}}})
    assert "nope is not a field" in one({"component": "Chart", "query": {"kind": "metric.value"}, "mark": "bar",
                                         "x": "valid_from", "y": "nope"})
    assert "must be one of line, bar" in one({"component": "Chart", "query": {"kind": "metric.value"}, "mark": "pie",
                                              "x": "valid_from", "y": "value"})
    assert "YYYY-MM-DD" in one({**table, "query": {"kind": "metric.value", "from": "March 2025"}})
    assert "limit" in one({**table, "query": {"kind": "metric.value", "limit": 0}})
    assert "no key order" in one({**table, "query": {"kind": "metric.value", "order": "value"}})
    assert "about a module payments" in one({"component": "GraphFocus", "module": "payments"})
    assert "t9 is not a snapshot" in one({"component": "ModuleMap", "snapshot": "t9"}, runner.frames)
    assert "t9 is not a frame" in one({**table, "query": {"kind": "metric.value", "frame": "t9"}}, runner.frames)
    assert validate_view({"blocks": []}, board) == ["title: must be a text"]
    assert validate_view([], board) == ["the view spec must be an object with title and blocks"]


def test_a_malformed_spec_gives_errors_and_never_an_exception(shop_config, board):
    run_stubs(shop_config, board)
    query = {"kind": "metric.value"}
    for block in (
        None, 7, "Text", {}, {"component": ["Text"]}, {"component": 7},
        {"component": "FindingList", "notes": "n_1"}, {"component": "FindingList", "notes": [1, None, {}]},
        {"component": "FindingList", "notes": []}, {"component": "CodeExcerpt", "note": ["n_1"]},
        {"component": "Text", "text": 5, "notes": [1]},
        {"component": "Text", "text": "Look here.", "notes": 5}, {"component": "MascotCallout", "note": 5, "text": "Look at 12."},
        {"component": "Table", "query": "metric.value", "columns": "value"},
        {"component": "Table", "query": {**query, "where": [], "frame": 5, "limit": "5", "from": 5}, "columns": [1]},
        {"component": "Table", "query": {**query, "where": {"value": {"gt": 1}}}, "columns": []},
        {"component": "Chart", "query": query, "mark": ["line"], "x": None, "y": {}},
        {"component": "GraphFocus", "module": 5, "snapshot": []}, {"component": "ModuleMap", "highlight": "billing"},
        {"component": "Stack", "blocks": {"component": "Text"}}, {"component": "Tabs", "tabs": []},
        {"component": "Tabs", "tabs": [{"title": 1, "blocks": []}, "x", {"title": "T"}]},
    ):
        assert errors_of(board, block), block
        assert named_notes({"blocks": [block]}) is not None
    for spec in (None, 5, "view", [], {"title": 5, "blocks": "x"}, {"title": "T", "blocks": [], "note": "x"}):
        assert validate_view(spec, board) and named_notes(spec) == []


def test_refuses_nesting_deeper_than_three(shop_config, board):
    run_stubs(shop_config, board)
    text = {"component": "Text", "text": "Deep."}

    def stack(inner):
        return {"component": "Stack", "blocks": [inner]}

    assert errors_of(board, stack(stack(text))) == []
    assert errors_of(board, stack(stack(stack(text)))) == ["blocks[0].blocks[0].blocks[0].blocks[0]: nesting deeper than 3"]
    tabs = {"component": "Tabs", "tabs": [{"title": "One", "blocks": [stack(stack(text))]}]}
    assert "nesting deeper than 3" in errors_of(board, tabs)[0]


def test_an_unknown_payload_field_counts_only_when_a_current_note_has_it(shop_config, board):
    run_stubs(shop_config, board)

    def table(*columns):
        return errors_of(board, {"component": "Table", "query": {"kind": "metric.value"}, "columns": list(columns)})

    assert table("trend", "details.ca", "payload.value", "unit") == []  # trend is an extra field of the stub
    assert "trendy is not a field" in table("trendy")[0]
    assert "details.zz is not a field" in table("details.zz")[0]


def test_a_text_names_only_numbers_of_the_notes_it_lists(shop_config, board):
    run_stubs(shop_config, board)
    metric = next(n for n in board.notes("metric.value") if n.payload["value"] == 0.75)
    hotspot = next(n for n in board.notes("finding.candidate") if n.payload["detector"] == "hotspot")

    def text(words, notes=None):
        return errors_of(board, {"component": "Text", "text": words, **({"notes": notes} if notes else {})})

    assert text("The instability of billing is 0.75.", [metric.id]) == []
    assert text("There are 2 modules and 1 cycle.") == []  # single digits are not checked
    assert "states the number 0.8" in text("The instability of billing is about 0.8.", [metric.id])[0]
    assert "states the number 75" in text("The instability is 75 percent.", [metric.id])[0]
    assert "states the number 12" in text("We found 12 problems.")[0]
    # a unit behind the number does not hide it, and the digits of a hash or a name are still no number
    for words, number in (("Latency rose to 42ms.", "42ms"), ("Coupling grew 37x.", "37x"), ("It has 120k lines.", "120k"),
                          ("The build takes 90s.", "90s")):
        assert f"states the number {number}," in text(words, [metric.id])[0]
    # the unit is part of the number: 0.75 in a note vouches for 0.75, not for 0.75x, and 42ms not for 42 seconds
    assert "states the number 0.75x," in text("The instability of billing is 0.75x of the limit.", [metric.id])[0]
    latency = Note(kind="metric.value", summary="Latency was 42ms at 120k requests.", subject=[subject("repo", "shop")],
                   valid_from="2025-01-02T00:00:00Z", payload={})
    assert check_text("Latency was 42ms at 120k requests.", [latency]) is None
    assert check_text("Latency was 42 ms.", [latency]) is None  # the same unit after a blank
    assert check_text("Latency was 42 seconds.", [latency]) == "states the number 42s, which no listed note contains"
    assert check_text("Latency was 42s.", [latency]) == "states the number 42s, which no listed note contains"
    assert check_text("Latency was 42.", [latency]) == "states the number 42, which no listed note contains"
    # the unit counts also when a blank stands before it, in the note and in the text
    spelled = Note(kind="metric.value", summary="Latency was 42 milliseconds, in 15 percent of 23 commits.",
                   subject=[subject("repo", "shop")], valid_from="2025-01-02T00:00:00Z", payload={})
    for words in ("Latency was 42 milliseconds.", "Latency was 42ms.", "In 15% of 23 commits.", "In 15 % of 23 commits."):
        assert check_text(words, [spelled]) is None, words
    for words, number in (("Latency was 42 seconds.", "42s"), ("Latency was 42 minutes.", "42min"), ("In 15 commits.", "15"),
                          ("Latency was 23 ms.", "23ms")):
        assert check_text(words, [spelled]) == f"states the number {number}, which no listed note contains", words
    # sizes: spelled out and short, and bits are not bytes
    sizes = Note(kind="metric.value", summary="The export has 42 megabytes and the link carries 64Mb per second.",
                 subject=[subject("repo", "shop")], valid_from="2025-01-02T00:00:00Z", payload={})
    for words in ("The export has 42MB.", "The export has 42 megabytes.", "The link carries 64 megabits."):
        assert check_text(words, [sizes]) is None, words
    for words, number in (("The export has 42 gigabytes.", "42GB"), ("The export has 42Mb.", "42Mbit"),
                          ("The link carries 64MB.", "64MB"), ("The export costs 42 USD.", "42USD")):
        assert check_text(words, [sizes]) == f"states the number {number}, which no listed note contains", words
    # a long unit behind the digits does not hide the number, and a currency before it is its unit
    for words, number in (("Throughput was 120Mbps.", "120Mbps"), ("It costs EUR 42.", "42EUR"), ("It costs €42.", "42EUR")):
        assert check_text(words, [sizes]) == f"states the number {number}, which no listed note contains", words
    money = Note(kind="metric.value", summary="The run cost USD 42 at 120Mbps, see 1234abc.", subject=[subject("repo", "shop")],
                 valid_from="2025-01-02T00:00:00Z", payload={})
    for words in ("The run cost $42.", "The run cost 42 USD.", "The run cost 42 dollars at 120Mbps."):
        assert check_text(words, [money]) is None, words
    assert check_text("The run cost EUR 42.", [money]) == "states the number 42EUR, which no listed note contains"
    # digits grouped by thousands are one number, and a currency keeps its scale
    grouped = Note(kind="metric.value", summary="The cycle has 11,152 file edges. The budget was $1,200, then $42k.",
                   subject=[subject("repo", "shop")], valid_from="2025-01-02T00:00:00Z", payload={"file_edges": 11152})
    for words in ("It has 11,152 file edges.", "It has 11152 file edges.", "The budget was $1,200.", "Then USD 42k."):
        assert check_text(words, [grouped]) is None, words
    for words, number in (("The budget was $9,200.", "9200USD"), ("The budget was €1,200.", "1200EUR"),
                          ("Then €42k.", "42EUR k"), ("It has 11,153 file edges.", "11153"),
                          ("The bundle size was 500000B.", "500000B")):
        assert check_text(words, [grouped]) == f"states the number {number}, which no listed note contains", words
    # every item of a list is a number, a sign belongs to its quantity, and a blank may follow a currency sign
    signed = Note(kind="metric.value", summary="Java versions [11,17]. The budget changed by -$1,200, then by $ 300.",
                  subject=[subject("repo", "shop")], valid_from="2025-01-02T00:00:00Z", payload={"delta": -0.12})
    for words in ("Java [11,17].", "It changed by -$1,200.", "It fell by $1,200.", "It fell by 0.12.", "Then $300.",
                  "Lines 11-17 of version 17-11."):  # the hyphen of a range is no sign
        assert check_text(words, [signed]) is None, words
    for words, number in (("Java [11,99].", "99"), ("It changed by +$1,200.", "+1200USD"), ("Then € 300.", "300EUR"),
                          ("It rose by +0.12.", "+0.12")):
        assert check_text(words, [signed]) == f"states the number {number}, which no listed note contains", words
    # a text does not turn a recorded change around
    drift = Note(kind="drift.item", summary="Module dependencies went from 32 to 20.", subject=[subject("repo", "shop")],
                 valid_from="2025-01-02T00:00:00Z", payload={"measures": {"before": 32, "after": 20, "delta": -12}})
    growth = Note(kind="drift.item", summary="Files went from 17 to 31.", subject=[subject("repo", "shop")],
                  valid_from="2025-01-02T00:00:00Z", payload={"measures": {"before": 17, "after": 31, "delta": 14}})
    for words in ("Module dependencies fell by 12.", "Module dependencies decreased by about 12, from 32 to 20.",
                  "Files increased by 14.", "Files went up by 14 to 31."):
        assert check_text(words, [drift, growth]) is None, words
    assert check_text("Module dependencies increased by 12.", [drift, growth]) == (
        "states a rise by 12, and the listed notes record a fall by that amount")
    assert check_text("Files dropped by 14.", [drift, growth]) == (
        "states a fall by 14, and the listed notes record a rise by that amount")
    # "by" needs a recorded change of that size: a percentage with its sign, not a value before or after
    edges = Note(kind="drift.item", summary="Module edges fell from 32 to 20 (-38%).", subject=[subject("repo", "shop")],
                 valid_from="2025-01-02T00:00:00Z", payload={"measures": {"before": 32, "after": 20, "delta": -12}})
    assert check_text("Module edges fell by 38%, from 32 to 20.", [edges]) is None
    assert check_text("Module edges increased by 38%.", [edges]) == (
        "states a rise by 38%, and the listed notes record a fall by that amount")
    for words, stated in (("Module edges increased by 20.", "20"), ("Module edges fell by 32.", "32"), ("They fell by 40%.", "40%")):
        problem = check_text(words, [edges])
        assert problem and (f"states a change by {stated}, and no listed note records a change of that size" in problem
                            or "states the number" in problem), words
    # a sign before the number changes nothing: the word states the direction
    for words in ("Module edges increased by +20.", "Module edges increased by +38%.", "Module edges fell by -32."):
        assert check_text(words, [edges]) is not None, words
    assert check_text("Module edges fell by -38%.", [edges]) is None
    # two notes with a rise and a fall of the same size: the sentence could mean either
    files = Note(kind="drift.item", summary="Files rose from 5 to 17.", subject=[subject("repo", "shop")],
                 valid_from="2025-01-02T00:00:00Z", payload={"measures": {"before": 5, "after": 17, "delta": 12}})
    assert "a rise and a fall of that size" in check_text("They increased by 12.", [edges, files])
    assert "a rise and a fall of that size" in check_text("It increased by +12.", [edges, files])
    # a clause that names the measure is bound to it: the files do not vouch for the edges (docs/adr/0245)
    assert check_text("Module dependencies increased by 12.", [edges, files]) == (
        "states a rise by 12, and the listed notes record a fall by that amount")
    assert check_text("Files increased by 12.", [edges, files]) is None
    assert check_text("Module edges went from 32 to 20, and files from 5 to 17.", [edges, files]) is None
    # an ordinal is its number. "x" behind a number stays a unit of its own: "22 times" may count occurrences
    ranked = Note(kind="finding.ranked", summary="Rank 22 at t0: module clients is 44.9 times the median module, churn at "
                  "percentile 99.4.", subject=[subject("repo", "shop")], valid_from="2025-01-02T00:00:00Z", payload={})
    for words in ("It is ranked 22nd at t0.", "Module clients is 44.9 times the median module.",
                  "Its churn is at the 99.4th percentile."):
        assert check_text(words, [ranked]) is None, words
    assert check_text("It is ranked 23rd.", [ranked]) == "states the number 23, which no listed note contains"
    # "N times the median" is the multiplier "x"; "22 times" alone, or "22 times a day", is a count (docs/adr/0245)
    for words in ("It is 44.9x the median.", "It is 44.9 times as large as the median.", "It is 44.9× the median."):
        assert check_text(words, [ranked]) is None, words
    counted = Note(kind="metric.value", summary="Module a refers to module b 22 times, at t0 and at head.",
                   subject=[subject("repo", "shop")], valid_from="2025-01-02T00:00:00Z", payload={})
    for words in ("At head there are 22x as many references as at t0.", "At head there are 22 times as many references."):
        assert check_text(words, [counted]) == "states the number 22x, which no listed note contains", words
    assert check_text("Module a refers to module b 22 times.", [counted]) is None
    daily = Note(kind="metric.value", summary="The job ran 22 times a day and retried 31 times.", subject=[subject("repo", "shop")],
                 valid_from="2025-01-02T00:00:00Z", payload={})
    for words, number in (("The job ran 22x as often as before.", "22x"), ("The job used 31 times normal memory.", "31times")):
        assert check_text(words, [daily]) == f"states the number {number}, which no listed note contains", words
    from checky.views import numbers
    assert numbers("1234abc and 45fabcd are hashes, 120Mbps and £15 are not") == [("120", "Mbps"), ("15", "GBP")]
    assert numbers("1eee080c, v12, n_12ab, 2026-11-28T10:15:30Z, 42ms, 7 days and 23 commits") == [
        ("2026", ""), ("11", ""), ("15", ""), ("30", "Z"), ("42", "ms"), ("7", "d"), ("23", "")]
    assert "`PaymentService`" in text("Look at `PaymentService`.", [metric.id])[0]
    callout = {"component": "MascotCallout", "note": hotspot.id, "text": "Its hotspot value is 0.97."}
    assert errors_of(board, callout) == []
    assert "states the number 0.99" in errors_of(board, {**callout, "text": "Its hotspot value is 0.99."})[0]
    assert check_text("PR #12 touches it.", [metric]) == "states the number 12, which no listed note contains"
    # a pull request whose title names an issue vouches for no pull request of that number
    pull = Note(kind="github.pull_request", summary='PR #13013 "Fix issue #42"', subject=[subject("pr", "13013")],
                valid_from="2025-01-01T00:00:00Z", locator={"url": "u"},
                payload={"number": 13013, "title": "Fix issue #42", "created_at": "2025-01-01", "body": "", "url": "u"})
    assert "pull request #42" in check_text("Introduced in PR #42.", [pull])
    assert check_text("Introduced in PR #13013.", [pull]) is None


def test_a_change_and_a_count_are_bound_to_what_they_measure():
    """docs/adr/0245: items 8 to 10 of the known limits of docs/adr/0222, with the lookalikes that stay refused."""
    def drift(summary, metric, before, after):
        return Note(kind="drift.item", summary=summary, subject=[subject("repo", "shop")], valid_from="2025-01-02T00:00:00Z",
                    payload={"measures": {"metric": metric, "before": before, "after": after, "delta": after - before}})

    edges = drift("Module edges fell from 32 to 20.", "repo.module_edges", 32, 20)
    files = drift("Files in the module edges report grew from 17 to 31.", "repo.files", 17, 31)
    # 8. the change of the files does not vouch for the edges, also when the files note mentions edges
    assert "no listed note records a change of that size" in check_text("Module edges rose by 14.", [edges, files])
    assert check_text("Module edges fell by 12.", [edges, files]) is None
    assert check_text("Files rose by 14.", [edges, files]) is None
    assert "a measure that no listed note records a change of" in check_text("Latency rose by 14.", [edges, files])
    # 10. the other wordings of a direction
    for words in ("Module edges saw a drop of 12.", "Files saw an increase of 14.", "Module edges went from 32 to 20.",
                  "Files rose from 17 to 31."):
        assert check_text(words, [edges, files]) is None, words
    for words, problem in (("Module edges saw a rise of 12.", "record a fall"),
                           ("Module edges rose from 32 to 20.", "the other direction"),
                           ("Module edges rose from 20 to 31.", "no listed note records these values"),
                           ("Files went from 31 to 17.", "no listed note records these values")):
        assert problem in check_text(words, [edges, files]), words
    pct = Note(kind="drift.item", summary="Module edges fell from 32 to 20 (-38%).", subject=[subject("repo", "shop")],
               valid_from="2025-01-02T00:00:00Z", payload={})
    assert check_text("Module edges fell 38%.", [pct]) is None
    assert "record a fall" in check_text("Module edges rose 38%.", [pct])
    # 9. a number that names a counted thing needs that thing next to it in a note
    commits = Note(kind="metric.value", summary="The commit count was 23 and files were unchanged; 23 commits in all.",
                   subject=[subject("repo", "shop")], valid_from="2025-01-02T00:00:00Z", payload={})
    assert check_text("There were 23 commits.", [commits]) is None
    for words in ("There were 23 files.", "There were 23 changed files."):
        assert check_text(words, [commits]) == "states 23 as file, and the listed notes hold 23 as commit", words
    keyed = Note(kind="metric.value", summary="Module exam at head.", subject=[subject("module", "exam")],
                 valid_from="2025-01-02T00:00:00Z", payload={"metric": "module.files", "value": 41, "unit": "files",
                                                             "details": {"file_edges": 11152}})
    for words in ("Module exam has 41 files.", "It has 11,152 file edges.", "It has 41 production files."):
        assert check_text(words, [keyed]) is None, words
    assert "hold 41 as file" in check_text("Module exam has 41 modules.", [keyed])
    # 10. a payload key that names a unit vouches for it; "min" is no unit of a key, it may mean minimum
    timed = Note(kind="ci.run", summary="Build 7.", subject=[subject("repo", "shop")], valid_from="2025-01-02T00:00:00Z",
                 payload={"duration_seconds": 42, "retries_min": 17})
    assert check_text("The build took 42 seconds.", [timed]) is None
    assert check_text("The build took 17 minutes.", [timed]) == "states the number 17min, which no listed note contains"


def test_a_replaced_note_is_refused(shop_config, board):
    run_stubs(shop_config, board)
    before = next(n.id for n in board.notes("finding.ranked") if n.payload["score"] == 0.42)
    run_stubs(shop_config, board, score=0.43)
    assert board.get(before) is not None
    assert "is not a current note" in errors_of(board, {"component": "FindingList", "notes": [before]})[0]


def test_run_query_filters_by_where_subject_time_and_frame(shop_config, board):
    runner = run_stubs(shop_config, board)
    frames = runner.frames
    head = next(f for f in frames if f.label == "head")

    def run(**query):
        return run_query(board, {"kind": "metric.value", **query}, frames)

    everything = run()
    assert len(everything) == 8
    assert [(n.valid_from, n.id) for n in everything] == sorted((n.valid_from, n.id) for n in everything)
    instability = run(where={"metric": "module.instability"})
    assert len(instability) == 4 and {n.payload["metric"] for n in instability} == {"module.instability"}
    billing = run(where={"metric": "module.instability", "subject": "module:billing"})
    assert [field_value(n, "value") for n in billing] == [0.5, 0.75]  # t0, then head
    assert run(where={"subject.ref": "billing", "value": 0.75}) == billing[1:]
    assert run(where={"details.ca": 1, "level": 2}) == instability
    assert run(where={"value": True}) == []  # true is not the number 1
    assert run(frame="head") == run(frame=head.key) and len(run(frame="head")) == 4
    assert {n.frame for n in run(frame="t0")} == {next(f.key for f in frames if f.label == "t0")}
    assert len(run(**{"from": "2025-03-01"})) == 4 and run(**{"from": "2025-03-01"}) == run(frame="head")
    assert run(to="2025-02-10") == run(frame="t0")  # a day as upper bound includes that day
    assert run(to="2025-02-09") == [] and run(**{"from": "2025-02-10T10:00:00Z", "to": "2025-02-10T10:00:00Z"}) == run(frame="t0")
    assert run(limit=3) == everything[:3]
    by_list = run_query(board, {"kind": "finding.candidate", "where": {"files": ORDER_SERVICE}}, frames)
    assert len(by_list) == 2 and {n.payload["detector"] for n in by_list} == {"hotspot"}  # a list matches by containment
    assert run_query(board, {"kind": "question"}, frames) == []


def test_field_values(shop_config, board):
    run_stubs(shop_config, board)
    note = next(n for n in board.notes("finding.ranked") if n.payload["rank"] == 1)
    assert field_value(note, "subject") == ["module:billing", "module:orders"]
    assert field_value(note, "subject.ref") == ["billing", "orders"]
    assert field_value(note, "factors.severity") == 0.9 and field_value(note, "level") == 2
    assert field_value(note, "factors.nope") is None and field_value(note, "id") == note.id


def test_the_reference_names_every_component_and_query_key():
    reference = (Path(__file__).parents[1] / "docs" / "views.md").read_text(encoding="utf-8")
    for name in COMPONENTS:
        assert f"`{name}`" in reference and f"- {name} " in catalogue_text()
    for key in ("kind", "where", "from", "to", "frame", "limit"):
        assert f"`{key}`" in reference


def test_headings_follow_the_rule_of_a_text(shop_config, board):
    run_stubs(shop_config, board)
    metric = next(n for n in board.notes("metric.value") if n.payload["metric"] == "module.instability")
    text = {"component": "Text", "text": "The instability of the module.", "notes": [metric.id]}
    stated = str(metric.payload["value"])
    assert validate_view({"title": f"Instability {stated}", "blocks": [text]}, board) == []
    assert validate_view({"title": "Billing has 37 cycles", "blocks": [text]}, board) == [
        "title: states the number 37, which no listed note contains"]
    tabs = {"component": "Tabs", "tabs": [{"title": "Billing has 82 cycles", "blocks": [text]}]}
    assert validate_view({"title": "Overview", "blocks": [tabs]}, board) == [
        "blocks[0].tabs[0].title: states the number 82, which no listed note contains"]
    # a number of the question may stand in the title
    question = question_note("shop", "What happened in 2025?", "2026-11-01T09:00:00Z")
    question.compute_id()
    assert validate_view({"title": "The year 2025", "blocks": [text]}, board) != []
    assert validate_view({"title": "The year 2025", "blocks": [text]}, board, context=[question]) == []


def test_a_query_filter_on_id_names_the_note(shop_config, board):
    run_stubs(shop_config, board)
    metric = board.notes("metric.value")[0]
    block = {"component": "Table", "query": {"kind": "metric.value", "where": {"id": metric.id}}, "columns": ["value"]}
    spec = {"title": "One value", "blocks": [{"component": "Stack", "blocks": [block]}]}
    assert named_notes(spec) == [metric.id] and validate_view(spec, board) == []
    block["query"]["where"]["id"] = "n_0000000000000000"
    assert validate_view(spec, board) == [
        "blocks[0].blocks[0].query.where.id: n_0000000000000000 is not a current note on the board"]


def test_graph_components_take_only_key_snapshots(shop_config, board):
    runner = run_stubs(shop_config, board)
    head = next(f for f in runner.frames if f.label == "head")
    light = Frame(type="snapshot", key="snap:light", label="2025-Q1", commit="c" * 40, date="2025-03-31T00:00:00Z",
                  key_frame=False)
    frames = [*runner.frames, light]
    assert errors_of(board, {"component": "ModuleMap", "snapshot": head.label}, frames=frames) == []
    assert errors_of(board, {"component": "GraphFocus", "module": "orders", "snapshot": "2025-Q1"}, frames=frames) == [
        "blocks[0].snapshot: 2025-Q1 is a light snapshot without a graph, use one of: t0, head"]


def test_bind_view_writes_scope_and_cutoff_into_every_query(shop_config, board):
    runner = run_stubs(shop_config, board)
    t0 = next(f for f in runner.frames if f.label == "t0")
    table = {"component": "Table", "query": {"kind": "metric.value", "where": {"metric": "module.instability"}},
             "columns": ["subject.ref", "value"]}
    later = {"component": "Chart", "mark": "line", "x": "valid_from", "y": "value",
             "query": {"kind": "metric.value", "to": "2099-01-01"}}
    spec = {"title": "Orders", "blocks": [{"component": "Tabs", "tabs": [{"title": "A", "blocks": [table, later]}]}]}
    assert bind_view(spec, "module:orders", t0.date) == []
    for block in (table, later):
        assert block["query"]["where"]["subject"] == "module:orders" and block["query"]["to"] == t0.date
        rows = run_query(board, block["query"], runner.frames)
        assert rows and {n.frame for n in rows} == {t0.key}
        assert all(field_value(n, "subject.ref") == ["orders"] for n in rows)
    other = {"component": "Table", "query": {"kind": "metric.value", "where": {"subject": "module:billing"}},
             "columns": ["value"]}
    assert bind_view({"title": "x", "blocks": [other]}, "module:orders", None) == [
        "blocks[0].query.where: the question is about module:orders, the query reads module:billing"]


def test_bounds_errors_refuse_notes_and_graphs_outside_scope_or_cutoff(shop_config, board):
    runner = run_stubs(shop_config, board)
    t0, head = (next(f for f in runner.frames if f.label == label) for label in ("t0", "head"))
    ranked_head = [n.id for n in board.notes("finding.ranked", frames=[head.key])]
    billing = next(n for n in board.notes("metric.value", frames=[t0.key]) if n.subject[0]["ref"] == "billing")
    spec = {"title": "x", "blocks": [
        {"component": "FindingList", "notes": ranked_head[:1]},
        {"component": "MascotCallout", "note": billing.id},
        {"component": "ModuleMap"},
        {"component": "GraphFocus", "module": "billing", "snapshot": t0.label},
        {"component": "DiffGraph", "pair": "t0..head"},
    ]}
    errors = bounds_errors(spec, board, runner.frames, "module:orders", t0.date)
    assert any(ranked_head[0] in e and "after the cutoff" in e for e in errors)
    assert any(billing.id in e and "not about module:orders" in e for e in errors)
    assert "blocks[2]: ModuleMap needs a snapshot that ends at the cutoff" in " ".join(errors)
    assert "blocks[3]: the question is about the module orders, not billing" in errors
    assert any(e.startswith("blocks[4]: t0..head is from") for e in errors)
    assert bounds_errors({"title": "x", "blocks": [{"component": "GraphFocus", "module": "orders", "snapshot": "t0"}]},
                         board, runner.frames, "module:orders", t0.date) == []


def test_visible_code_mentions_need_listed_evidence(shop_config, board):
    run_stubs(shop_config, board)
    span = board.notes("code.span")[0]
    text = "Inspect src/missing.py:7 and MissingSymbol()."
    question = question_note("shop", text, "2026-11-01T09:00:00Z")
    spec = {"title": text, "blocks": [
        {"component": "Text", "text": text},
        {"component": "MascotCallout", "note": span.id, "text": text},
        {"component": "Tabs", "tabs": [{"title": text, "blocks": [{"component": "Text", "text": "Overview"}]}]},
    ]}
    errors = validate_view(spec, board, context=[question])
    assert [e.split(":", 1)[0] for e in errors] == [
        "title", "blocks[0].text", "blocks[1].text", "blocks[2].tabs[0].title",
    ]
    assert all("src/missing.py:7" in e for e in errors)
    assert "MissingSymbol" in check_text("Inspect MissingSymbol().", [span])
    assert "no note of the evidence pack shows that line" in check_text(f"Inspect {span.payload['path']}:7.", [span])
    assert check_text(f"Inspect {span.payload['path']}:3 and InvoiceService.", [span]) is None


def test_bound_decision_timeline_needs_matching_ids(shop_config, board):
    runner = run_stubs(shop_config, board)
    [adr] = board.notes("adr")
    spec = {"title": "Decisions", "blocks": [{"component": "AdrTimeline"}]}
    for scope, cutoff in (("module:billing", None), (None, "2025-01-01")):
        assert bounds_errors(spec, board, runner.frames, scope, cutoff) == [
            "blocks[0]: AdrTimeline needs decision note ids for a scope or cutoff",
        ]
    assert bounds_errors(spec, board, runner.frames, None, None) == []
    spec["blocks"][0]["notes"] = []
    assert bounds_errors(spec, board, runner.frames, None, "2025-01-01")
    spec["blocks"][0]["notes"] = [adr.id]
    assert bounds_errors(spec, board, runner.frames, "module:billing", None) == [
        f"note {adr.id} is not about module:billing",
    ]
    assert "after the cutoff" in bounds_errors(spec, board, runner.frames, None, "2024-02-29")[0]
    assert bounds_errors(spec, board, runner.frames, "adr:ADR-0001", "2024-03-01") == []


def test_binding_uses_the_earlier_instant_on_the_same_day(shop_config, board):
    runner = run_stubs(shop_config, board)
    bounds = ("2026-10-05", "2026-10-05T09:00:00Z")
    for query_to, as_of in (bounds, bounds[::-1]):
        query = {"kind": "metric.value", "to": query_to}
        spec = {"title": "Earlier metrics", "blocks": [{"component": "Table", "query": query, "columns": ["summary"]}]}
        assert bind_view(spec, None, as_of) == []
        assert query["to"] == bounds[1]
        notes = run_query(board, query, runner.frames)
        assert notes and all(n.valid_from == "2025-02-10T10:00:00Z" for n in notes)


def test_the_lookalikes_of_the_review_and_the_attack_round():
    """docs/adr/0245: the cases two reviews found in the first version of the rules, each with its true text."""
    def drift(summary, metric, before, after, module=None):
        subj = [subject("module", module)] if module else [subject("repo", "shop")]
        return Note(kind="drift.item", summary=summary, subject=subj, valid_from="2025-01-02T00:00:00Z",
                    payload={"measures": {"metric": metric, "before": before, "after": after, "delta": after - before}})

    def text_note(summary, **payload):
        return Note(kind="metric.value", summary=summary, subject=[subject("repo", "shop")],
                    valid_from="2025-01-02T00:00:00Z", payload=payload)

    # a metric is its own measure: fan-in does not vouch for fan-out, and the measure after "a rise of 14 in"
    fan_in = drift("Fan-in of exam rose from 10 to 24.", "module.fan_in", 10, 24, "exam")
    for words in ("Fan-out of exam rose by 14.", "Fan-out of exam rose from 10 to 24."):
        assert check_text(words, [fan_in]) is not None, words
    assert check_text("Fan-in of exam rose by 14.", [fan_in]) is None
    edges = drift("Module edges fell from 32 to 20.", "repo.module_edges", 32, 20)
    files = drift("Files grew from 17 to 31.", "repo.files", 17, 31)
    assert check_text("There was a rise of 14 in module edges.", [edges, files]) is not None
    assert check_text("There was a rise of 14 in files.", [edges, files]) is None
    for words in ("Latency, however, rose by 14.", "Latency of the module fell by 12."):
        assert "a measure that no listed note records a change of" in check_text(words, [edges, files]), words
    for words in ("Files dropped sharply from 31 to 17.", "Files were cut from 31 to 17."):
        assert check_text(words, [edges, files]) is not None, words
    # values before and after keep their units
    latency = text_note("Build latency rose from 42 ms to 55 ms.")
    queue = text_note("The queue wait was 42 seconds, then 55 seconds.")
    assert check_text("Build latency rose from 42 ms to 55 ms.", [latency]) is None
    assert check_text("Build latency rose from 42 seconds to 55 seconds.", [latency, queue]) is not None
    # a range is no change; a pair under other keys is one
    coverage = text_note("Coverage report: lines from 120 to 134 are not covered; 14 lines in all.")
    assert check_text("Coverage rose by 14.", [coverage]) is not None
    weight = Note(kind="drift.item", summary="References from client-exercise to client-shared: 262 before, 268 now.",
                  subject=[subject("module", "client-exercise")], valid_from="2025-01-02T00:00:00Z",
                  payload={"weight_before": 262, "weight_after": 268})
    assert check_text("The references from client-exercise to client-shared rose from 262 to 268.", [weight]) is None
    code = drift("Lines of code rose from 575472 to 716214 (+24%).", "repo.loc", 575472, 716214)
    assert check_text("Production code grew by 24%.", [code]) is None
    # counted things: the head of a compound, the metric, and a number the notes hold without a thing
    graph = text_note("60 modules, 680 module edges, 25924 file edges.")
    assert check_text("The graph has 680 edges between modules.", [graph]) is None
    assert check_text("The graph has 680 modules.", [graph]) == "states 680 as module, and the listed notes hold 680 as edge"
    fan_out = drift("Between 2026-04 and head fan-out of lecture rose from 6 to 11 (+83%).", "module.fan_out", 6, 11, "lecture")
    assert check_text("Fan-out of lecture rose from 6 to 11 modules.", [fan_out]) is None
    loc = text_note("At 2026-10, the modules of artemis hold 575472 lines of production code.")
    assert check_text("At 2026-10 the modules of artemis hold 575472 lines of production code.", [loc]) is None
    assert check_text("There are 31 files at head.", [files]) is None
    module_edges = text_note("Module edges at head.", metric="repo.module_edges", scope="repo", value=23, unit="edges")
    assert "hold 23 as edge" in check_text("There are 23 modules at head.", [module_edges])
    commits = text_note("23 commits in all.")
    for words in ("There were 23 pull requests.", "There were 23 recently changed files."):
        assert "hold 23 as commit" in check_text(words, [commits]), words
    keyed = text_note("Module exam.", details={"file_edges": 11152})
    assert "hold 11152 as edge" in check_text("It has 11,152 files.", [keyed])
    # "times": a period counts, a comparison multiplies, an adverb counts
    assert check_text("The job ran 22 times the previous day.", [text_note("The job ran 22 times.")]) is None
    assert check_text("The exam module has 22 times a typical module's churn.",
                      [text_note("The job ran 22 times a day.")]) is not None
    assert check_text("Billing changes at 22x the median rate.",
                      [text_note("Billing changed 22 times the week before release.")]) is not None
    assert check_text("The file changed 29 times recently.", [text_note("Hotspot: 29 commits in twelve months.")]) is None
    # a key with a window names no unit
    assert check_text("The branch is 12 days old.", [text_note("Activity.", commits_last_30_days=12)]) is not None


def test_the_lookalikes_of_the_second_review():
    """docs/adr/0245: the more specific metric, whole module names, one pair per measurement, signs, periods."""
    def drift(summary, metric, before, after, module=None):
        subj = [subject("module", module)] if module else [subject("repo", "shop")]
        return Note(kind="drift.item", summary=summary, subject=subj, valid_from="2025-01-02T00:00:00Z",
                    payload={"measures": {"metric": metric, "before": before, "after": after, "delta": after - before}})

    module_cycles = drift("Module cycles rose from 10 to 24.", "repo.cycle_count", 10, 24)
    file_cycles = drift("File cycles fell from 35 to 32.", "repo.file_cycle_count", 35, 32)
    assert check_text("File cycles rose from 10 to 24.", [module_cycles, file_cycles]) is not None
    assert check_text("File cycles fell from 35 to 32.", [module_cycles, file_cycles]) is None
    assert check_text("Module cycles rose from 10 to 24.", [module_cycles, file_cycles]) is None
    fan_in = drift("Fan-in of client-exercise rose from 10 to 24.", "module.fan_in", 10, 24, "client-exercise")
    shared = Note(kind="metric.value", summary="client-shared at head.", subject=[subject("module", "client-shared")],
                  valid_from="2025-01-02T00:00:00Z", payload={"metric": "module.files", "scope": "module", "value": 3})
    assert check_text("Fan-in of client-shared rose by 14.", [fan_in, shared]) is not None
    assert check_text("Fan-in of client-exercise rose by 14.", [fan_in, shared]) is None
    hotspot = Note(kind="drift.item", summary="File A.java became a hotspot.", subject=[subject("repo", "shop")],
                   valid_from="2025-01-02T00:00:00Z",
                   payload={"score_before": 102, "score_after": 140, "commits_before": 10, "commits_after": 24})
    assert check_text("The hotspot value rose from 10 to 24.", [hotspot]) is not None
    assert check_text("Its commits rose from 10 to 24.", [hotspot]) is None
    files = drift("Files grew from 17 to 31.", "repo.files", 17, 31)
    assert check_text("Files fell from 17 to +31.", [files]) is not None
    cost = Note(kind="metric.value", summary="Build cost fell from $42 to $30.", subject=[subject("repo", "shop")],
                valid_from="2025-01-02T00:00:00Z", payload={})
    assert check_text("Build cost rose from $42 to $30.", [cost]) is not None
    runs = Note(kind="metric.value", summary="The job ran 22 times a day.", subject=[subject("repo", "shop")],
                valid_from="2025-01-02T00:00:00Z", payload={})
    assert check_text("Build latency was 22 times the average build duration.", [runs]) is not None
    commits = Note(kind="metric.value", summary="23 commits in all.", subject=[subject("repo", "shop")],
                   valid_from="2025-01-02T00:00:00Z", payload={})
    assert "hold 23 as commit" in check_text("There were 23 PRs.", [commits])
    # the second attack round: "as" of time, an adverb before "by", one sentence per change, a removed dependency
    failed = Note(kind="metric.value", summary="The job failed 22 times as the queue grew.", subject=[subject("repo", "shop")],
                  valid_from="2025-01-02T00:00:00Z", payload={})
    assert check_text("The job failed 22x as often as the median.", [failed]) is not None
    edges = drift("Module edges fell from 32 to 20.", "repo.module_edges", 32, 20)
    assert check_text("Module edges rose sharply by 14.", [edges, files]) is not None
    two = Note(kind="drift.item", summary="Edges went from 3 to 5. Files went from 9 to 2.", subject=[subject("repo", "shop")],
               valid_from="2025-01-02T00:00:00Z", payload={})
    assert check_text("Edges fell by 7.", [two]) is not None and check_text("Edges rose by 2.", [two]) is None
    removed = Note(kind="drift.item", summary="client-a stopped using client-b: 199 references before, none now.",
                   subject=[subject("module", "client-a")], valid_from="2025-01-02T00:00:00Z",
                   payload={"type": "edge_removed", "measures": {"src": "client-a", "dst": "client-b", "weight_before": 199}})
    assert check_text("The references from client-a to client-b fell from 199 to 0.", [removed]) is None
    hot = Note(kind="drift.item", summary="A.java became a hotspot: its hotspot value rose from 0.186 to 0.946.",
               subject=[subject("repo", "shop")], valid_from="2025-01-02T00:00:00Z",
               payload={"measures": {"before": 0.1864, "after": 0.9456, "commits_before": 1, "commits_after": 8}})
    assert check_text("Its commits rose from 1 to 8 and its hotspot value rose from 0.186 to 0.946.", [hot]) is None


def test_the_lookalikes_of_the_third_review():
    """docs/adr/0245: the claim names the metric, the modules and the direction of a dependency first."""
    def drift(summary, measures, module=None):
        subj = [subject("module", module)] if module else [subject("repo", "shop")]
        return Note(kind="drift.item", summary=summary, subject=subj, valid_from="2025-01-02T00:00:00Z",
                    payload={"measures": measures, **({"type": "edge_removed"} if "src" in measures else {})})

    removed = drift("client-exercise stopped using client-shared: 199 references before, none now.",
                    {"src": "client-exercise", "dst": "client-shared", "weight_before": 199}, "client-exercise")
    assert check_text("References from client-exercise to client-shared fell from 199 to 0.", [removed]) is None
    assert check_text("References from client-shared to client-exercise fell from 199 to 0.", [removed]) is not None
    assert check_text("References to client-shared from client-exercise fell from 199 to 0.", [removed]) is None
    assert check_text("References to client-exercise from client-shared fell from 199 to 0.", [removed]) is not None
    assert check_text("References from client-exercise to lecture fell from 199 to 0.", [removed]) is not None
    assert check_text("References from `client-shared` to `client-exercise` fell from 199 to 0.", [removed]) is not None
    assert check_text("References from `client-exercise` to `client-shared` fell from 199 to 0.", [removed]) is None
    module_cycles = drift("Module cycles rose from 10 to 24.", {"metric": "repo.cycle_count", "before": 10, "after": 24,
                                                                "delta": 14})
    assert check_text("File cycles rose from 10 to 24.", [module_cycles]) is not None
    fan_in = drift("Fan-in of client-exercise rose from 10 to 24.",
                   {"metric": "module.fan_in", "before": 10, "after": 24, "delta": 14}, "client-exercise")
    assert check_text("Client-exercise's fan-in rose by 14.", [fan_in]) is None
    for words in ("Fan-in of client-shared rose by 14.", "Fan-in of lecture rose by 14.", "Lecture's fan-in rose by 14."):
        assert check_text(words, [fan_in]) is not None, words
    refs = Note(kind="metric.value", summary="References between modules at head.", subject=[subject("repo", "shop")],
                valid_from="2025-01-02T00:00:00Z",
                payload={"metric": "repo.cross_module_refs", "scope": "repo", "value": 23, "unit": "references"})
    assert check_text("There were 23 cross-module imports.", [refs]) is not None
    runs = Note(kind="metric.value", summary="The job ran 22 times a day.", subject=[subject("repo", "shop")],
                valid_from="2025-01-02T00:00:00Z", payload={})
    assert check_text("The module was 22 times as unstable as before.", [runs]) is not None


def test_a_query_value_that_no_note_has_is_refused(shop_config, board):
    run_stubs(shop_config, board)
    table = {"component": "Table", "query": {"kind": "metric.value", "where": {"metric": "module.hotspots"}},
             "columns": ["summary"]}
    problem = errors_of(board, table)[0]
    assert "no metric.value note has metric = 'module.hotspots'; its values are: module.fan_in" in problem
    # a value that exists passes, also when the bounds leave nothing; a number may match nothing
    assert errors_of(board, {**table, "query": {"kind": "metric.value", "where": {"metric": "module.fan_in"},
                                                 "from": "2099-01-01"}}) == []
    assert errors_of(board, {**table, "query": {"kind": "metric.value", "where": {"value": 12345}}}) == []


def test_a_view_cannot_query_who_asked_what(shop_config, board):
    run_stubs(shop_config, board)
    for kind in ("question", "answer", "persona"):
        table = {"component": "Table", "query": {"kind": kind, "where": {"text": "Not a real question"}},
                 "columns": ["summary"]}
        problems = errors_of(board, table)
        assert any(f"kind {kind} holds what readers asked" in p for p in problems), problems
        assert not any("its values are" in p for p in problems), problems
    assert all(f"- {kind}:" not in queryable_kinds_text() for kind in ("question", "answer", "persona"))
