from __future__ import annotations

import json
from types import SimpleNamespace

from checky.board.model import ALWAYS, Note, subject
from checky.board.store import Board
from checky.llm.gateway import ModelGateway
from checky.runner.manifest import Thinker
from checky.thinkers.briefing_today import (
    ENTRY_TEXT_MAX_CHARS,
    TEAM_WHY,
    BriefingToday,
    _fake,
    as_sent,
    cause_problem,
    entry_text,
    known,
    label_problem,
    lead_first,
    lead_problem,
    mood_of,
    number_problem,
    profile_text,
    snapshot_labels,
    team_tile,
    with_team_tile,
)
from checky.thinkers.model_support import gate_problem

from .model_stubs import Gateway, frame_key, root_note, run_record, run_thinkers, sources_of

BOTH = ["cto", "engineer"]
PERSONAS = [
    {"persona_id": "cto", "title": "CTO", "implicit_question": "Is the project better than before? Did we break anything?"},
    {"persona_id": "engineer", "title": "Engineer",
     "implicit_question": "What changed in my area? Where does the code deviate from the rules and decisions?"},
    {"persona_id": "operator", "title": "Operator", "implicit_question": "Is the platform up?"},  # not built yet
]
BREAK_TITLE = "1 new import breaks the rule module-api-access."
COMPARED = "I compared 10 Feb 2025 with 27 Nov 2026."


class Personas(Thinker):
    """Once per repo: the two roles, and one more that briefing.today must leave alone."""

    id, type, level, stage, frame = "t.personas", "feeder", 0, 1, "repo"
    produces = ("persona",)

    def run(self, ctx):
        for persona in PERSONAS:
            ctx.emit(Note(kind="persona", summary=f"Persona {persona['persona_id']}: {persona['title']}.",
                          subject=[subject("persona", persona["persona_id"])], payload=persona, valid_from=ALWAYS))


def candidate(type_, tier, roles, title, facts, entries=(), unusual=True, direction="neutral"):
    return {"type": type_, "tier": tier, "unusual": unusual, "direction": direction, "roles": roles, "title": title,
            "value": 1, "of": None, "unit": "", "usual": None, "facts": facts, "modules": [],
            "entries": [{"ref": ref, "note": note, "title": name, "date": "", "labels": [], "modules": [],
                         "files": None, "url": "", "detail": ""} for ref, note, name in entries], "more": 0}


class Facts(Thinker):
    """Per pair: one news.facts note as news.facts would write it, and the notes its entries name.

    ``quiet`` leaves out every candidate. ``revision`` changes one measured sentence. ``structure`` adds a
    second candidate of tier 1 that got worse.
    """

    id, type, level, stage, frame = "t.facts", "feeder", 3, 5, "pair"
    produces = ("module.map", "github.issue", "github.pull_request", "change", "adr", "news.facts")

    def __init__(self, quiet: bool = False, revision: int = 0, structure: bool = False):
        self.quiet, self.revision, self.structure = quiet, revision, structure

    def fingerprint(self, ctx):
        return [self.quiet, self.revision, self.structure]

    def run(self, ctx):
        root = ctx.emit(root_note())
        url = "https://github.com/example/shop"
        issue = ctx.emit(ctx.note(
            "github.issue", "Issue #100: Invoices show the wrong total.", [subject("issue", "100")],
            {"number": 100, "title": "Invoices show the wrong total", "body": "The total is wrong. " * 200,
             "labels": ["bug"], "created_at": "2026-11-27T09:00:00Z", "url": f"{url}/issues/100"},
            locator={"url": f"{url}/issues/100"}))
        pull = ctx.emit(ctx.note(
            "github.pull_request", "Pull request #21: Add a stock report.", [subject("pr", "21")],
            {"number": 21, "title": "Add a stock report", "body": "Adds the report.\n\nGenerated with Claude Code",
             "created_at": "2026-11-27T10:00:00Z", "url": f"{url}/pull/21"}, locator={"url": f"{url}/pull/21"}))
        change = ctx.emit(ctx.note(
            "change", "Change pr:10: Let billing read open orders.", [subject("pr", "10")],
            {"change_id": "pr:10", "title": "Let billing read open orders", "pr_number": 10, "issue_numbers": [100],
             "merged_at": "2026-11-27T11:00:00Z", "files": 42, "modules": ["billing", "inventory", "orders"],
             "intent": "Let billing read open orders. Invoices need the current order state."}), sources=[root])
        decision = ctx.emit(ctx.note(
            "adr", "Decision derived-1a2b3c4d: Keep billing and orders apart.", [subject("adr", "derived-1a2b3c4d")],
            {"adr_id": "derived-1a2b3c4d", "title": "Keep billing and orders apart", "origin": "derived",
             "adr_status": "proposed", "date": "2026-11-20", "context": "Billing started to read orders.",
             "decision": "Billing reads orders only through the api package of orders.", "consequences": ""}),
            sources=[root])
        candidates = [
            candidate("rule-break", 1, BOTH, BREAK_TITLE,
                      ["The module billing uses the module orders outside its api package.", "2 rules checked."],
                      [("rule:module-api-access", None, "billing uses orders")], direction="worse"),
            *([candidate("structure", 1, BOTH, "Since 10 Feb 2025: 1 new dependency between modules.",
                         ["billing uses orders now; it did not on 10 Feb 2025."], direction="worse")]
              if self.structure else []),
            candidate("large-change", 2, BOTH, "1 merged change is larger than 99 of 100 changes of the last 90 days.",
                      [f"Pull request #10 changed 42 files in 3 modules{'!' if self.revision else '.'}"],
                      [("pr:10", change.id, "Let billing read open orders")]),
            candidate("ai-marker", 3, ["cto"], "1 of 4 pull requests was opened with an AI marker.",
                      ["1 of 4 pull requests opened in the window has an AI marker."],
                      [("pr:21", pull.id, "Add a stock report")], unusual=False),
            candidate("bug-reports", 3, BOTH, "1 new bug report.", ["1 issue with the label bug was opened."],
                      [("issue:100", issue.id, "Invoices show the wrong total")], direction="worse"),
            candidate("findings", 3, ["engineer"], "2 findings are new and 1 finding is gone.",
                      ["2 findings are new at head.", "1 finding of 10 Feb 2025 is gone."]),
            candidate("decision", 4, BOTH, "1 decision was derived from the changes and is not confirmed.",
                      ["The draft is not confirmed."], [("adr:derived-1a2b3c4d", decision.id, "Keep billing and orders apart")],
                      unusual=False),
        ]
        frame = ctx.frame
        ctx.emit(ctx.note(
            "news.facts", f"Facts between {frame.label_from} and {frame.label_to}: 4 merged changes.",
            [subject("repo", ctx.repo.name)],
            {"compare": frame.label_from,
             "window": {"from_label": frame.label_from, "to_label": frame.label_to, "from_day": "10 Feb 2025",
                        "to_day": "27 Nov 2026", "from_commit": frame.commit_from,
                        "to_commit": frame.commit, "from_date": frame.date_from, "to_date": frame.date,
                        "events_from": frame.date_from, "events_to": "2026-11-27T11:00:00Z", "days": 635, "changes": 4},
             "figures": [{"id": "rule_breaks", "label": "New rule breaks", "value": 1, "of": None, "unit": "",
                          "usual": None, "state": "watch", "series": [], "hint": "2 rules checked"}],
             "candidates": [] if self.quiet else candidates,
             "coverage": {"compared": ["4 merged changes", "2 rules"], "not_covered": ["production", "CI results"]},
             "known": ["2 of 5 modules sit in a dependency cycle."],
             # data for the charts and the lines: no request holds it
             "lines": {"repo.files": [{"date": "2026-11-27", "label": "head", "value": 6598}]},
             "landed": [{"module": "billing", "loc": 7777, "changes": 3, "news": []}],
             "files": [{"path": "server/src/main/java/com/example/shop/chart/OnlyInTheChart.java", "module": None,
                        "commits": 8888, "complexity": 5, "hotspot": None, "touched": False}]}), sources=[root])


def thinkers(**kw):
    return [Personas(), Facts(**kw), BriefingToday()]


def briefings(board):
    return {n.payload["role"]: n for n in board.notes("briefing.today")}


def role_of(text):
    return json.loads(text.split("\n\nYour previous answer was refused")[0])["role"]["id"]


def rejections(board, runner):
    return [r["reason"] for r in run_record(board, "briefing.today", frame_key(runner, "t0..head"))["rejected"]]


def for_cto(change):
    """An answer callback that changes every answer for the CTO, and none for the Engineer."""
    def answer(purpose, text, data):
        if role_of(text) == "cto":
            change(data)
        return data
    return answer


def test_manifest():
    t = BriefingToday()
    assert (t.id, t.version, t.type, t.level, t.stage, t.frame) == ("briefing.today", "1.4.0", "llm", 4, 5, "pair")
    assert {(c.kind, c.optional) for c in t.consumes} == {("news.facts", False), ("persona", False)}
    assert t.produces == ("briefing.today",) and t.budget_tokens > 0


def test_one_call_and_one_note_per_role(shop_config, board):
    gateway = Gateway()
    runner = run_thinkers(shop_config, board, thinkers(), gateway)
    pair = frame_key(runner, "t0..head")
    facts = board.notes("news.facts")[0]
    assert gateway.count("briefing.today") == 2  # cto and engineer, none for the operator
    assert [role_of(c["text"]) for c in gateway.calls] == ["cto", "engineer"]
    notes = briefings(board)
    assert set(notes) == {"cto", "engineer"}
    record = run_record(board, "briefing.today", pair)
    assert record["status"] == "done" and record["rejected"] == []

    cto = notes["cto"]
    persona = next(n for n in board.notes("persona") if n.payload["persona_id"] == "cto")
    assert cto.level == 4 and cto.frame == pair
    assert cto.summary == f"Briefing of the day for CTO against t0: {BREAK_TITLE}"
    assert cto.subject == [{"type": "persona", "ref": "cto"}, {"type": "repo", "ref": "shop"}]
    assert sources_of(board, cto) == {facts.id, persona.id}
    p = cto.payload
    assert (p["role"], p["compare"], p["facts"], p["model"]) == ("cto", "t0", facts.id, "fake-claude")
    assert p["headline"] == BREAK_TITLE and p["detail"] == COMPARED and p["input_key"]
    assert [t["type"] for t in p["tiles"]] == ["rule-break", "large-change", "ai-marker"]
    assert [t["candidates"] for t in p["tiles"]] == [["rule-break"], ["large-change"], ["ai-marker"]]
    assert p["tiles"][0]["rows"] == [
        {"text": "The module billing uses the module orders outside its api package.", "note": None, "tag": "watch"},
        {"text": "2 rules checked.", "note": None, "tag": "watch"}]
    # in no tile: the decision draft is inside the usual range, the bug report is not, so it is not called usual
    assert (p["usual"], p["left_out"]) == (["decision"], ["bug-reports"])
    assert (p["mood"], p["mood_reason"]) == ("alarmed", BREAK_TITLE)
    # the engineer gets its own candidates, in the order of the facts
    assert [t["type"] for t in notes["engineer"].payload["tiles"]] == ["rule-break", "large-change", "bug-reports"]
    assert (notes["engineer"].payload["usual"], notes["engineer"].payload["left_out"]) == (["decision"], ["findings"])


def test_the_request_holds_the_role_its_candidates_and_the_cut_texts(shop_config, board):
    gateway = Gateway()
    run_thinkers(shop_config, board, thinkers(), gateway)
    facts = board.notes("news.facts")[0]
    call = gateway.calls[0]
    sent = json.loads(call["text"])
    assert sent["role"] == {"id": "cto", "title": "CTO", "questions": PERSONAS[0]["implicit_question"]}
    assert "Your reader is: CTO." in call["system"] and PERSONAS[0]["implicit_question"] in call["system"]
    assert "You are Checky" in call["system"] and "a pull request with an AI marker" in call["system"]
    # the model gets the two ends as a reader names them, and is told that the labels are internal names
    assert (sent["window"]["from_day"], sent["window"]["to_day"]) == ("10 Feb 2025", "27 Nov 2026")
    assert '"from_label", "to_label" and "compare" are internal\n  names: never write them' in call["system"]
    # numbers with a thousands comma, days as the window names them, and nobody named as the reporter of an issue
    assert all(words in call["system"] for words in ('"1,092"', '"since Thursday 26 Nov"', "who reported an issue"))
    assert set(sent) == {"role", "compare", "window", "figures", "candidates", "known", "coverage"}
    assert (sent["compare"], sent["window"], sent["known"]) == ("t0", facts.payload["window"], facts.payload["known"])
    types = ["rule-break", "large-change", "ai-marker", "bug-reports", "decision"]
    assert [c["type"] for c in sent["candidates"]] == types
    entries = {c["type"]: c["entries"][0] for c in sent["candidates"]}
    assert "text" not in entries["rule-break"]  # no note behind this entry
    assert entries["large-change"]["text"] == "Let billing read open orders. Invoices need the current order state."
    assert entries["large-change"]["linked_issues"] == [100]
    issue_text = entries["bug-reports"]["text"]
    assert issue_text.startswith("Invoices show the wrong total\nThe total is wrong.")
    assert len(issue_text) == ENTRY_TEXT_MAX_CHARS
    assert entries["ai-marker"]["text"] == "Add a stock report\nAdds the report.\n\nGenerated with Claude Code"
    assert entries["decision"]["text"] == ("Billing started to read orders.\n"
                                           "Billing reads orders only through the api package of orders.")
    # the schema allows the candidate types of this role and the notes of this pack, and nothing else
    schema = call["schema"]
    tile = schema["properties"]["tiles"]["items"]["properties"]
    pack = [facts.id, *(entries[t]["note"] for t in ("large-change", "ai-marker", "bug-reports", "decision"))]
    assert schema["additionalProperties"] is False and schema["properties"]["tiles"]["maxItems"] == 3
    assert tile["candidates"]["items"]["enum"] == types == schema["properties"]["usual"]["items"]["enum"]
    assert tile["rows"]["items"]["properties"]["note"]["anyOf"][0]["enum"] == pack
    assert (tile["rows"]["minItems"], tile["rows"]["maxItems"]) == (1, 4)
    assert schema["properties"]["headline"]["maxLength"] == 140 and schema["properties"]["detail"]["maxLength"] == 320
    # the engineer does not get the candidate that is for the CTO alone
    engineer = json.loads(gateway.calls[1]["text"])
    assert [c["type"] for c in engineer["candidates"]] == ["rule-break", "large-change", "bug-reports", "findings",
                                                           "decision"]


def test_a_second_run_asks_nothing(shop_config, board):
    gateway = Gateway()
    run_thinkers(shop_config, board, thinkers(), gateway)
    first = {role: note.id for role, note in briefings(board).items()}
    again = run_thinkers(shop_config, board, thinkers(), gateway)
    assert again.report == [] and gateway.count("briefing.today") == 2
    # other facts: both roles are asked again
    run_thinkers(shop_config, board, thinkers(revision=1), gateway)
    assert gateway.count("briefing.today") == 4
    assert set(first.values()).isdisjoint(n.id for n in board.notes("briefing.today"))


def test_a_second_board_gives_the_same_notes(shop_config, board, tmp_path):
    run_thinkers(shop_config, board, thinkers())
    other = Board(tmp_path / "other.sqlite")
    run_thinkers(shop_config, other, thinkers())
    assert sorted(n.id for n in other.notes("briefing.today")) == sorted(n.id for n in board.notes("briefing.today"))
    other.close()


def test_the_briefing_of_one_role_is_kept_while_the_other_is_asked_again(shop_config, board):
    def refuse_engineer(purpose, text, data):
        if role_of(text) == "engineer":
            data["headline"] = "Pull request #999 is new."
        return data

    gateway = Gateway(answer=refuse_engineer)
    runner = run_thinkers(shop_config, board, thinkers(), gateway)
    first = briefings(board)
    assert set(first) == {"cto"} and gateway.count("briefing.today") == 3  # the engineer was asked twice
    assert run_record(board, "briefing.today", frame_key(runner, "t0..head"))["status"] == "partial"
    again = Gateway()
    run_thinkers(shop_config, board, thinkers(), again)
    assert [role_of(c["text"]) for c in again.calls] == ["engineer"]
    assert briefings(board)["cto"].id == first["cto"].id and set(briefings(board)) == {"cto", "engineer"}


def test_check_1_a_pull_request_outside_the_pack_is_refused(shop_config, board):
    def change(data):
        data["tiles"][0]["rows"][0]["text"] = "Pull request #999 broke the rule."

    gateway = Gateway(answer=for_cto(change))
    runner = run_thinkers(shop_config, board, thinkers(), gateway)
    assert set(briefings(board)) == {"engineer"} and gateway.count("briefing.today") == 3
    assert rejections(board, runner) == [
        "refused after one more request: cites pull request #999, which is not a pull request of the evidence pack"]
    assert "Your previous answer was refused: cites pull request #999" in gateway.calls[1]["text"]


def test_the_profile_of_a_role_is_in_the_prompt_as_sentences(shop_config, board):
    persona = {"persona_id": "cto", "title": "CTO", "implicit_question": "Did we break anything?",
               "reads_for": "Whether to step in.", "level": "The whole project.", "opens_with": "A verdict.",
               "wants": ["Counts."], "skips": ["Files.", "Endpoints."]}
    assert profile_text(persona) == (
        "This reader reads to decide: Whether to step in.\nThis reader thinks at this level: The whole project.\n"
        "This reader wants the headline to open with: A verdict.\n"
        "This reader wants:\n- Counts.\nThis reader leaves out:\n- Files.\n- Endpoints.")
    assert profile_text(PERSONAS[0]) == ""  # a note written before the profile
    gateway = Gateway()
    run_thinkers(shop_config, board, thinkers(), gateway)
    # the model is told that the other role gets another briefing, and a tile states its topic for the role
    assert "You write for this reader alone." in gateway.calls[0]["system"]
    assert '"statement": one sentence that states the whole topic for this reader' in gateway.calls[0]["system"]


def test_check_1_covers_the_statement_of_a_tile(shop_config, board):
    def change(data):
        data["tiles"][1]["statement"] = "The file src/ghost/Ghost.java changed."

    runner = run_thinkers(shop_config, board, thinkers(), Gateway(answer=for_cto(change)))
    assert rejections(board, runner) == [
        "refused after one more request: names the file src/ghost/Ghost.java, which is not in the evidence pack"]


def test_check_1_covers_the_reason_of_a_tile(shop_config, board):
    def change(data):
        data["tiles"][1]["why"] = "The file src/ghost/Ghost.java changed."

    runner = run_thinkers(shop_config, board, thinkers(), Gateway(answer=for_cto(change)))
    assert rejections(board, runner) == [
        "refused after one more request: names the file src/ghost/Ghost.java, which is not in the evidence pack"]


def test_check_2_a_number_that_is_not_in_the_facts_is_refused(shop_config, board):
    def change(data):
        data["headline"] = "4,321 files changed since 10 Feb 2025."

    runner = run_thinkers(shop_config, board, thinkers(), Gateway(answer=for_cto(change)))
    assert set(briefings(board)) == {"engineer"}
    assert rejections(board, runner) == [
        "refused after one more request: states the number 4321, which is not in the request"]


def test_check_2_takes_numbers_of_the_facts_and_of_pack_notes_by_value():
    known = {42.0, 99.0, 100.0, -12.0}
    assert number_problem(["42% of 100 files, #99, and 7 more."], known) is None  # one digit is not checked
    assert number_problem(["It changed 43 files."], known) == "states the number 43, which is not in the request"
    assert number_problem(["A change of -12 and of 12."], known) is None
    assert number_problem(["A change of +12."], known) == "states the number +12, which is not in the request"


def test_check_2_takes_a_date_of_the_request_as_a_date(shop_config, board):
    def change(data):
        data["detail"] = f"{COMPARED} The newest event is of 27 November, and a draft is of 2026-11-20."

    runner = run_thinkers(shop_config, board, thinkers(), Gateway(answer=for_cto(change)))
    assert rejections(board, runner) == [] and set(briefings(board)) == {"cto", "engineer"}


def test_check_2_the_day_and_the_hour_of_a_stored_time_vouch_for_no_count(shop_config, board, tmp_path):
    # the notes hold 2026-11-27T11:00:00Z and 2026-11-20: 27, 11 and 20 are parts of dates, no counts
    for name, text, reason in (
            ("a", "27 new bug reports came in.", "states the number 27, which is not in the request"),
            ("b", "11% of the pull requests carry an AI marker.", "states the number 11%, which is not in the request"),
            ("c", "The large change was merged on 19 Nov 2026.", "states the date 19 Nov 2026, which is not in the request")):
        other = Board(tmp_path / f"{name}.sqlite")
        runner = run_thinkers(shop_config, other, thinkers(),
                              Gateway(answer=for_cto(lambda data, text=text: data.update(headline=text))))
        assert rejections(other, runner) == [f"refused after one more request: {reason}"]
        assert set(briefings(other)) == {"engineer"}
        other.close()


def test_check_2_reads_numbers_and_dates_apart():
    note = Note(kind="github.issue", summary="Issue #100: 3 invoices are wrong since 27 Nov 2026.", subject=[],
                payload={"number": 100, "created_at": "2026-11-27T09:41:13Z", "body": "Seen in Feb 2025 too."},
                valid_from="")
    numbers, dates = known([note])
    assert numbers == {100.0, 3.0} and dates == {(2026, 11, 27), (2025, 2, None)}
    assert number_problem(["On 27 Nov 2026, in February 2025 and in 2026: #100."], numbers, dates) is None
    assert number_problem(["The 27th of it."], numbers, dates) == "states the number 27, which is not in the request"
    assert number_problem(["It was 28 Nov."], numbers, dates) == "states the date 28 Nov, which is not in the request"
    assert number_problem(["It was in Mar 2025."], numbers, dates) == (
        "states the date Mar 2025, which is not in the request")
    assert number_problem(["It may change 41 files."], numbers, dates) == (
        "states the number 41, which is not in the request")


def test_checks_1_and_2_do_not_know_what_the_request_leaves_out(shop_config, board):
    run_thinkers(shop_config, board, thinkers())
    facts = board.notes("news.facts")[0]
    chart_file = facts.payload["files"][0]["path"]
    assert gate_problem([facts], [f"I looked at {chart_file} too."]) is None  # the whole note names the file
    assert gate_problem(as_sent([facts]), [f"I looked at {chart_file} too."]) == (
        f"names the file {chart_file}, which is not in the evidence pack")
    numbers, _dates = known(as_sent([facts]))
    assert not numbers & {6598.0, 7777.0, 8888.0} and 635.0 in numbers  # lines, landed, files; the window

    def change(data):
        data["headline"] = "The repository has 6598 files."

    other_runner = run_thinkers(shop_config, board, thinkers(revision=1), Gateway(answer=for_cto(change)))
    assert rejections(board, other_runner) == [
        "refused after one more request: states the number 6598, which is not in the request"]


def test_check_3_a_stated_cause_is_refused(shop_config, board):
    def change(data):
        data["detail"] = "The rule broke because of the large change."

    runner = run_thinkers(shop_config, board, thinkers(), Gateway(answer=for_cto(change)))
    assert set(briefings(board)) == {"engineer"}
    assert rejections(board, runner) == [
        "refused after one more request: states a cause (\"because\") that no change of the request names: "
        "say that both things happened"]


def test_check_3_allows_a_link_that_a_change_note_states(shop_config, board):
    def change(data):
        data["tiles"][1]["rows"][0]["text"] = "Pull request #10 names issue #100 because it fixes it."

    gateway = Gateway(answer=for_cto(change))
    runner = run_thinkers(shop_config, board, thinkers(), gateway)
    assert rejections(board, runner) == [] and gateway.count("briefing.today") == 2
    assert briefings(board)["cto"].payload["tiles"][1]["rows"][0]["text"].endswith("because it fixes it.")


def test_check_3_knows_the_cause_words():
    link = Note(kind="change", summary="c", subject=[], payload={"pr_number": 10, "issue_numbers": [100]}, valid_from="")
    for text in ("It rose due to one change.", "The cycle is a result of the merge.", "It broke after #10.",
                 "Bugs came after pull request #10.", "It grew after the merge.", "That led to 3 bugs.",
                 "Thanks to the split it fell.", "The change triggered it.", "AI caused 2 breaks.",
                 "Pull request #10 is the cause of the new rule break.", "The large change is causing the bug report.",
                 "The rule break stems from the large change.", "The large change resulted in 1 new bug report.",
                 "It results in 2 breaks.", "The bug is a consequence of the change.",
                 "The rule break was introduced by pull request #10.", "The rule broke, therefore 1 bug came in.",
                 "It broke, hence the bug.", "It broke, which is why 1 bug came in.",
                 "Following the merge of #10, 1 bug was reported.", "Since #10 was merged, 1 bug was reported.",
                 "1 bug was reported after pull request 10 was merged.", "1 bug was reported after merging #10.",
                 "Once #10 was merged, 1 bug came in.", "1 bug came in since the change."):
        assert cause_problem([text], [link]), text
    assert cause_problem(["Both happened: #10 was merged and 3 bugs were opened.", "Look after the module.",
                          "1 new rule break since 10 Feb 2025.", "3 issues opened since 26 Nov 2026."], [link]) is None
    assert cause_problem(["#10 was merged because of #100."], [link]) is None
    assert cause_problem(["#10 was merged because of #101."], [link])


def test_check_3_the_exception_holds_for_the_sentence_that_names_the_linked_pair():
    link = Note(kind="change", summary="c", subject=[], payload={"pr_number": 10, "issue_numbers": [100]}, valid_from="")
    assert cause_problem(["I compared two days. #10 names #100 because it fixes it. 1 bug is new."], [link]) is None
    # the pair in one sentence does not open the next one
    assert cause_problem(["AI caused the rule break. See #10 and #100."], [link]) == (
        "states a cause (\"caused\") that no change of the request names: say that both things happened")
    assert cause_problem(["See #10 and #100; the bug came because of the 42 files."], [link])


LABEL_REASON = ("names the snapshot label t0, an internal name: name the day as \"from_day\" or \"to_day\" of the "
                "window names it")


def test_check_6_a_snapshot_label_in_a_text_is_refused(shop_config, board):
    def change(data):
        data["headline"] = "1 new rule break since t0."

    gateway = Gateway(answer=for_cto(change))
    runner = run_thinkers(shop_config, board, thinkers(), gateway)
    assert set(briefings(board)) == {"engineer"} and gateway.count("briefing.today") == 3
    assert f"Your previous answer was refused: {LABEL_REASON}." in gateway.calls[1]["text"]
    assert rejections(board, runner) == [f"refused after one more request: {LABEL_REASON}"]


def test_check_6_one_more_request_without_the_label_is_kept(shop_config, board):
    def answer(purpose, text, data):
        if role_of(text) == "cto" and "Your previous answer was refused" not in text:
            data["tiles"][0]["why"] = "A rule broke since T0."
        return data

    gateway = Gateway(answer=answer)
    runner = run_thinkers(shop_config, board, thinkers(), gateway)
    assert gateway.count("briefing.today") == 3 and rejections(board, runner) == []
    assert "A rule broke since T0." not in json.dumps(briefings(board)["cto"].payload)


def test_check_6_knows_the_labels_as_whole_words():
    frames = [SimpleNamespace(label=label) for label in ("t0", "2026-11-13", "prev", "head", "pre-13013", "post-13013")]
    facts = Note(kind="news.facts", summary="f", subject=[], valid_from="",
                 payload={"window": {"from_label": "d30", "to_label": "head"}})
    labels = snapshot_labels(SimpleNamespace(snapshot_frames=lambda: frames), facts)
    assert labels == ["d30", "post-13013", "pre-13013", "prev", "t0"]  # no date, and "head" is an English word
    for text in ("Since prev, 3 bugs came in.", "I compared D30 with now.", "T0 had fewer.", "It broke before pre-13013.",
                 "post-13013 is newer.", "Between t0..head."):
        assert label_problem([text], labels), text
    assert label_problem(["The previous day.", "At the head of the list.", "Since Thursday 26 Nov.",
                          "t00, d300 and prevent are words."], labels) is None


def test_check_4_a_type_of_another_role_a_note_outside_the_pack_and_a_type_in_two_tiles_are_refused(shop_config, board, tmp_path):
    def other_role(data):
        data["tiles"][2]["candidates"] = ["findings"]

    runner = run_thinkers(shop_config, board, thinkers(), Gateway(answer=for_cto(other_role)))
    assert set(briefings(board)) == {"engineer"}
    assert rejections(board, runner)[0].startswith(
        "refused after one more request: the answer does not fit the schema: $.tiles[2].candidates[0] must be one of")

    def twice(data):
        data["tiles"][2]["candidates"] = ["ai-marker", "large-change"]

    def foreign_note(data):
        data["tiles"][0]["rows"][0]["note"] = "n_0000000000000000"

    for name, change, reason in (
            ("b", twice, "the candidate type large-change is named twice in the tiles"),
            ("c", foreign_note, "the answer does not fit the schema: $.tiles[0].rows[0].note matches none of the allowed forms")):
        other = Board(tmp_path / f"{name}.sqlite")
        runner = run_thinkers(shop_config, other, thinkers(), Gateway(answer=for_cto(change)))
        assert rejections(other, runner) == [f"refused after one more request: {reason}"]
        other.close()


def test_check_5_one_more_request_puts_the_rule_break_first(shop_config, board):
    def answer(purpose, text, data):
        if role_of(text) == "cto" and "Your previous answer was refused" not in text:
            data["tiles"].reverse()
        return data

    gateway = Gateway(answer=answer)
    runner = run_thinkers(shop_config, board, thinkers(), gateway)
    assert gateway.count("briefing.today") == 3 and rejections(board, runner) == []
    assert ("Your previous answer was refused: the candidate rule-break has tier 1 and the direction \"worse\", and it "
            "is not in the first tile.") in gateway.calls[1]["text"]
    assert [t["type"] for t in briefings(board)["cto"].payload["tiles"]] == ["rule-break", "large-change", "ai-marker"]


def test_check_5_the_program_moves_the_rule_break_to_the_front_after_the_second_answer(shop_config, board):
    gateway = Gateway(answer=for_cto(lambda data: data["tiles"].reverse()))
    runner = run_thinkers(shop_config, board, thinkers(), gateway)
    record = run_record(board, "briefing.today", frame_key(runner, "t0..head"))
    assert gateway.count("briefing.today") == 3 and record["rejected"] == [] and record["status"] == "done"
    p = briefings(board)["cto"].payload
    assert [t["type"] for t in p["tiles"]] == ["rule-break", "ai-marker", "large-change"]
    assert all("measured" not in t for t in p["tiles"]) and p["mood"] == "alarmed"


def test_check_5_the_program_adds_a_measured_tile_when_no_tile_holds_the_rule_break(shop_config, board):
    def change(data):
        data["tiles"] = [*data["tiles"][1:], {"candidates": ["bug-reports"], "title": "1 new bug report.",
                                              "statement": "1 issue was opened.",
                                              "rows": [{"text": "1 issue was opened.", "note": None, "tag": "watch"}],
                                              "why": "A bug report is new."}]
        data["usual"] = ["decision", "rule-break"]

    runner = run_thinkers(shop_config, board, thinkers(), Gateway(answer=for_cto(change)))
    assert rejections(board, runner) == []
    p = briefings(board)["cto"].payload
    assert [t["type"] for t in p["tiles"]] == ["rule-break", "large-change", "ai-marker"]  # the fourth tile is dropped
    assert p["tiles"][0] == {
        "type": "rule-break", "candidates": ["rule-break"], "title": BREAK_TITLE, "measured": True, "statement": "",
        "why": "A written rule is broken.",
        "rows": [{"text": "The module billing uses the module orders outside its api package.", "note": None, "tag": "watch"},
                 {"text": "2 rules checked.", "note": None, "tag": "watch"}]}
    assert (p["usual"], p["left_out"]) == (["decision"], ["bug-reports"]) and p["mood"] == "alarmed"


def test_check_5_a_second_candidate_of_tier_1_gets_a_tile_too(shop_config, board):
    def drop_structure(data):  # the model leaves the new dependency out of the tiles
        data["tiles"] = [tile for tile in data["tiles"] if tile["candidates"] != ["structure"]]
        data["usual"] = ["structure", "decision"]

    gateway = Gateway(answer=for_cto(drop_structure))
    runner = run_thinkers(shop_config, board, thinkers(structure=True), gateway)
    assert gateway.count("briefing.today") == 3 and rejections(board, runner) == []
    assert ("Your previous answer was refused: the candidate structure has tier 1 and the direction \"worse\", and it "
            "is in no tile.") in gateway.calls[1]["text"]
    p = briefings(board)["cto"].payload
    assert [t["type"] for t in p["tiles"]] == ["rule-break", "structure", "large-change"]
    assert p["tiles"][1] == {
        "type": "structure", "candidates": ["structure"], "title": "Since 10 Feb 2025: 1 new dependency between modules.",
        "statement": "",
        "rows": [{"text": "billing uses orders now; it did not on 10 Feb 2025.", "note": None, "tag": "watch"}],
        "why": "The structure of the modules got worse.", "measured": True}
    assert "structure" not in p["usual"] + p["left_out"]
    # the engineer got the answer as it was: both candidates of tier 1 lead it
    assert [t["type"] for t in briefings(board)["engineer"].payload["tiles"]] == ["rule-break", "structure", "large-change"]


def test_the_candidates_of_tier_1_get_their_tiles_and_the_first_one_leads():
    lead = {"type": "rule-break", "title": "t", "facts": []}
    second = {"type": "structure", "title": "s", "facts": ["f"]}
    tiles = [{"candidates": ["decision"]}, {"candidates": ["structure", "rule-break"]}]
    assert [t["candidates"] for t in lead_first(tiles, [lead])] == [["rule-break", "structure"], ["decision"]]
    added = lead_first([{"candidates": [c]} for c in ("a", "b", "c")], [lead])
    assert [t["candidates"] for t in added] == [["rule-break"], ["a"], ["b"]]
    assert added[0]["rows"] == [{"text": "t", "note": None, "tag": "watch"}]  # no facts: the title is the row
    # two must have a tile: both are added, and the tile that goes is the last one that holds neither
    both = lead_first([{"candidates": [c]} for c in ("a", "b")], [lead, second])
    assert [t["candidates"] for t in both] == [["rule-break"], ["structure"], ["a"]]
    kept = lead_first([{"candidates": [c]} for c in ("a", "b", "structure")], [lead, second])
    assert [t["candidates"] for t in kept] == [["rule-break"], ["a"], ["structure"]]
    answer = {"tiles": [{"candidates": ["rule-break"]}, {"candidates": ["a"]}]}
    assert lead_problem([lead], answer) is None and lead_problem([], {"tiles": []}) is None
    assert lead_problem([lead, second], answer) == (
        "the candidate structure has tier 1 and the direction \"worse\", and it is in no tile")
    assert lead_problem([second, lead], answer) == (
        "the candidate structure has tier 1 and the direction \"worse\", and it is not in the first tile")


def test_a_row_may_cite_a_note_of_the_pack(shop_config, board):
    def answer(purpose, text, data):
        sent = json.loads(text)
        change = next(c for c in sent["candidates"] if c["type"] == "large-change")["entries"][0]["note"]
        data["tiles"][1]["rows"][0]["note"] = change
        return data

    run_thinkers(shop_config, board, thinkers(), Gateway(answer=answer))
    for note in briefings(board).values():
        cited = note.payload["tiles"][1]["rows"][0]["note"]
        assert board.get(cited).kind == "change"
        assert {r.dst for r in board.outgoing(note.id, "evidence")} == {cited}


def test_the_mood_follows_the_first_tile_by_rule():
    def one(type_, tier, direction="neutral", unusual=True):
        return {"type": type_, "tier": tier, "direction": direction, "unusual": unusual, "title": f"{type_} {tier}."}

    def mood(*candidates):
        return mood_of([{"candidates": [candidates[0]["type"]]}], list(candidates))

    assert mood_of([], [one("decision", 4)]) == ("calm", "No tile leads this briefing.")
    assert mood(one("rule-break", 1, "worse")) == ("alarmed", "rule-break 1.")
    assert mood(one("rule-break", 2, "better"), one("decision", 4))[0] == "happy"
    assert mood(one("structure", 4, "better"))[0] == "happy"
    assert mood(one("structure", 1, "worse"))[0] == "attentive"
    assert mood(one("large-change", 2))[0] == "attentive"
    assert mood(one("bug-reports", 3, "worse"))[0] == "attentive"
    assert mood(one("ai-marker", 3, unusual=False))[0] == "calm"
    assert mood(one("decision", 4))[0] == "calm"
    # the candidate of the first type of the first tile decides, not a later one
    assert mood(one("decision", 4), one("rule-break", 1, "worse"))[0] == "calm"


def test_a_quiet_day_has_no_tile_and_a_calm_checky(shop_config, board):
    gateway = Gateway()
    run_thinkers(shop_config, board, thinkers(quiet=True), gateway)
    assert gateway.count("briefing.today") == 2
    assert gateway.calls[0]["schema"]["properties"]["tiles"]["maxItems"] == 0
    for note in briefings(board).values():
        p = note.payload
        assert (p["headline"], p["tiles"], p["usual"], p["mood"]) == ("Nothing new since 10 Feb 2025.", [], [], "calm")
        assert p["left_out"] == [] and p["detail"] == COMPARED


def test_the_fake_answer_is_built_from_the_request_alone():
    long_title = "word " * 40
    sent = {"compare": "prev", "window": {"from_label": "prev", "to_label": "head", "from_day": "26 Nov 2026",
                                          "to_day": "27 Nov 2026"},
            "candidates": [{"type": "structure", "direction": "better", "title": long_title, "facts": []},
                           {"type": "structure", "direction": "worse", "title": "Second of the type.", "facts": ["x"]},
                           *({"type": f"t{i}", "title": f"Title {i}.", "facts": list("abcde")} for i in range(4))]}
    answer = _fake(sent)
    assert len(answer["headline"]) <= 140 and answer["headline"].endswith("word")
    assert answer["detail"] == "I compared 26 Nov 2026 with 27 Nov 2026."  # never the labels of the repo file
    assert [t["candidates"] for t in answer["tiles"]] == [["structure"], ["t0"], ["t1"]]  # each type once
    assert answer["tiles"][0]["rows"] == [{"text": long_title, "note": None, "tag": "better"}]
    assert [r["text"] for r in answer["tiles"][1]["rows"]] == list("abcd") and answer["usual"] == ["t2", "t3"]


def test_the_cut_text_of_an_entry_note_by_kind():
    def note(kind, payload, summary="The summary."):
        return Note(kind=kind, summary=summary, subject=[], payload=payload, valid_from="")

    assert entry_text(note("github.issue", {"title": "A title", "body": "b" * 5000})) == "A title\n" + "b" * 1192
    assert entry_text(note("github.pull_request", {"title": "A title", "body": ""})) == "A title"
    assert entry_text(note("change", {"title": "T", "intent": "What it was for."})) == "What it was for."
    assert entry_text(note("change", {"title": "T", "intent": ""})) == "T"
    assert entry_text(note("finding.ranked", {"title": "Module cycle between billing and orders"})) == \
        "Module cycle between billing and orders"
    assert entry_text(note("finding.candidate", {"title": "A hub"})) == "A hub"
    assert entry_text(note("adr", {"context": "Why.", "decision": "What."})) == "Why.\nWhat."
    assert entry_text(note("drift.item", {"title": "x"})) == "The summary."


def test_mode_off_writes_no_note(shop_config, board):
    runner = run_thinkers(shop_config, board, thinkers(), ModelGateway())
    assert board.notes("briefing.today") == []
    record = run_record(board, "briefing.today", frame_key(runner, "t0..head"))
    assert record["status"] == "skipped" and "models are switched off" in record["error"]


def test_a_pair_that_does_not_end_at_a_model_snapshot_gets_no_briefing(shop_config, board):
    shop_config.limits["model_snapshots"] = ["t0"]
    gateway = Gateway()
    run_thinkers(shop_config, board, thinkers(), gateway)
    assert gateway.calls == [] and board.notes("briefing.today") == []


def team_candidate():
    entries = [("team:depth", "look", "Merges without an approval rose from 12% to 31%.",
                "Is a review still expected before a merge?"),
               ("team:tone", "good", "The share of warm comments rose from 20% to 34%.", "")]
    made = candidate("team", 4, ["cto"], "How the team worked together in 2026-Q3: One thing is going well, one to look at.",
                     [sentence for _ref, _flag, sentence, _question in entries], unusual=False)
    made["entries"] = [{"ref": ref, "note": None, "title": ref, "detail": sentence, "flag": flag, "question": question}
                       for ref, flag, sentence, question in entries]
    return made


def test_the_program_writes_the_tile_about_the_team_in_the_words_of_the_facts():
    team = team_candidate()
    written = {"candidates": ["review", "team"], "title": "Your reviewers got lazy",
               "rows": [{"text": "Someone merges without asking.", "note": None, "tag": "watch"}],
               "why": "People skip reviews."}
    other = {"candidates": ["decision"], "title": "Drafts", "rows": [{"text": "1 draft.", "note": None, "tag": "same"}],
             "why": "It is open."}
    tiles = with_team_tile([other, written], [team])
    assert tiles[0] is other
    assert tiles[1] == {
        "candidates": ["team"], "title": team["title"], "measured": True, "statement": "",
        "why": "Is a review still expected before a merge?",
        "rows": [{"text": "Merges without an approval rose from 12% to 31%.", "note": None, "tag": "watch"},
                 {"text": "The share of warm comments rose from 20% to 34%.", "note": None, "tag": "better"}]}
    # without a theme that needs a look there is no question to ask
    team["entries"] = team["entries"][1:]
    assert team_tile(team)["why"] == TEAM_WHY and [r["tag"] for r in team_tile(team)["rows"]] == ["better"]
    assert with_team_tile([other], []) == [other]


def test_the_team_sets_no_mood():
    team = team_candidate()
    assert mood_of([team_tile(team)], [team]) == ("calm", team["title"])
