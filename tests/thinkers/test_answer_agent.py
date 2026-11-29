"""answer.agent behind the stubs, with the fake gateway. No test calls a model."""

from __future__ import annotations

import json

from checky.llm.gateway import FakeGateway, ModelRefused, ModelResult
from checky.runner.runner import Runner, check_catalog
from checky.thinkers.answer_agent import ANSWER_SCHEMA, INTENT_KINDS, NO_ANSWER, AnswerAgent, system_prompt
from checky.views import COMPONENTS, bounds_errors, named_notes, run_query, validate_view
from reading_stubs import StubFeed, StubSnapshot, run_stubs

CYCLE = ("Which modules depend on each other in a cycle?", "2026-11-01T09:00:00Z", "engineer")
HOTSPOT = ("Where is the hotspot in orders?", "2026-11-02T09:00:00Z", "")
SAVED_CYCLE = (*CYCLE, {"saved": True})
SAVED_HOTSPOT = (*HOTSPOT, {"saved": True})


class Counting(FakeGateway):
    """The fake gateway, counting calls. ``reuse`` overrides what Jev says about existing answers,
    ``view`` replaces the view the model returns."""

    def __init__(self, reuse: float | None = None, view: str | None = None):
        self.reuse, self.view = reuse, view
        self.claude_calls, self.jev_calls, self.prompts, self.jev_questions = 0, 0, [], []

    def claude(self, *, purpose, system, user, schema, fake, model=None, max_tokens=2000, effort=None):
        self.claude_calls += 1
        self.prompts.append(user)
        assert purpose == "answer.agent" and system == system_prompt() and schema == ANSWER_SCHEMA
        view = self.view.pop(0) if isinstance(self.view, list) and len(self.view) > 1 else (
            self.view[0] if isinstance(self.view, list) else self.view)
        data = fake() if view is None else {"view": view}
        return ModelResult(data, model="fake-claude", input_tokens=100, output_tokens=20, provider="fake")

    def jev(self, *, purpose, state, questions, fake):
        self.jev_calls += 1
        self.jev_questions.append(questions)
        data = fake()
        if self.reuse is not None:
            data.update({name: {"noul": self.reuse} for name in questions if name.startswith("reuse_")})
        return ModelResult(data, model="fake-jev", input_tokens=10, provider="fake")


def ask(cfg, board, questions, gateway=None, score=0.42, bump=0.0):
    gateway = gateway or Counting()
    runner = run_stubs(cfg, board, AnswerAgent(), questions=questions, score=score, bump=bump, gateway=gateway)
    return [line for line in runner.report if line["thinker"] == "answer.agent"], gateway, runner


def answers_by_question(board):
    out = {}
    for answer in board.notes("answer"):
        question = board.get(answer.payload["question"])
        out[question.payload["text"]] = answer
    return out


def test_manifest_matches_the_catalogue():
    agent = AnswerAgent()
    assert (agent.id, agent.type, agent.level, agent.stage, agent.frame) == ("answer.agent", "llm", 4, 4, "repo")
    assert [c.kind for c in agent.consumes if not c.optional] == ["question"] and agent.produces == ("answer",)
    assert agent.trigger == "on_question" and agent.budget_tokens == 200000
    # the optional inputs place the agent behind the thinkers whose notes it shows
    assert [t.id for t in check_catalog([agent, StubFeed(), StubSnapshot()])] == ["s.feed", "s.snapshot", "answer.agent"]
    for name in COMPONENTS:
        assert name in system_prompt()
    assert "module.instability" in system_prompt() and '"frame"?' in system_prompt()


def test_writes_an_answer_with_relations(shop_config, board):
    lines, gateway, runner = ask(shop_config, board, [CYCLE])
    assert [(line["status"], line["notes"], line["rejected"]) for line in lines] == [("done", 1, 0)]
    assert (gateway.jev_calls, gateway.claude_calls) == (1, 1)
    assert lines[0]["input_tokens"] == 110 and lines[0]["output_tokens"] == 20
    question = board.notes("question")[0]
    [answer] = board.notes("answer")
    payload = answer.payload
    assert (answer.level, answer.thinker, answer.frame) == (4, "answer.agent", "repo")
    assert answer.subject == question.subject and answer.valid_from == question.valid_from
    assert payload["question"] == question.id and payload["persona"] == "engineer" and payload["intent"] == "findings"
    assert payload["model"] == "fake-claude" and payload["title"] == "Which modules depend on each other in a cycle?"
    assert "Which modules depend" in answer.summary
    spec = {"title": payload["title"], "blocks": payload["blocks"]}
    assert validate_view(spec, board, runner.frames) == []
    assert [b["component"] for b in payload["blocks"]] == ["FindingList", "Table", "Text"]
    listed = board.get_many(payload["blocks"][0]["notes"])
    assert [n.payload["rank"] for n in listed] != [] and {n.kind for n in listed} == {"finding.ranked"}
    assert len(listed) == 2 and {n.frame for n in listed} == {runner.frames[2].key}  # the later snapshot only
    assert payload["blocks"][1]["query"] == {"kind": "metric.value", "where": {"metric": "module.instability"}}

    relations = board.outgoing(answer.id)
    shown = set(named_notes(spec))
    assert {r.dst for r in relations if r.type == "answers"} == {question.id}
    assert {r.dst for r in relations if r.type == "relates_to"} == shown
    assert {r.dst for r in relations if r.type == "derived_from"} == shown | {question.id}
    assert json.loads(gateway.prompts[0])["question"] == CYCLE[0]
    candidates = json.loads(gateway.prompts[0])["candidates"]
    assert shown <= {c["id"] for c in candidates} and set(candidates[0]) - {"data"} == {"id", "kind", "level", "frame", "summary", "subject"}
    assert json.loads(gateway.prompts[0])["snapshots"] == ["t0", "head"]


def test_routes_the_persona_when_the_question_has_none(shop_config, board):
    _, gateway, _ = ask(shop_config, board, [CYCLE, HOTSPOT])
    by_text = answers_by_question(board)
    assert by_text[HOTSPOT[0]].payload["persona"] == "cto" and by_text[HOTSPOT[0]].payload["intent"] == "findings"
    assert by_text[HOTSPOT[0]].subject == [{"type": "repo", "ref": "shop"}]
    asked = {tuple(sorted(q)) for q in gateway.jev_questions}
    assert ("intent", "persona") in asked and ("intent",) in asked  # the persona only when it is missing
    assert gateway.jev_calls == 2 and gateway.claude_calls == 2


def test_keeps_the_answer_on_the_second_run(shop_config, board):
    ask(shop_config, board, [CYCLE])
    [first] = board.notes("answer")
    lines, gateway, _ = ask(shop_config, board, [CYCLE])
    assert lines == [] and gateway.claude_calls == 0  # same questions, nothing stale: no run at all

    lines, gateway, _ = ask(shop_config, board, [CYCLE, HOTSPOT])  # a new question makes the agent run
    assert [(line["status"], line["notes"]) for line in lines] == [("done", 2)]
    assert (gateway.jev_calls, gateway.claude_calls) == (1, 1)  # only the new question reaches a model
    assert json.loads(gateway.prompts[0])["question"] == HOTSPOT[0]
    by_text = answers_by_question(board)
    assert by_text[CYCLE[0]].id == first.id and len(by_text) == 2


def test_a_kept_answer_keeps_its_relations_current(shop_config, board):
    ask(shop_config, board, [CYCLE])
    [first] = board.notes("answer")
    question = board.get(first.payload["question"])
    before = board.outgoing(first.id)
    assert {r.type for r in before} == {"answers", "relates_to", "derived_from"}

    for questions in ([CYCLE, HOTSPOT], [CYCLE, HOTSPOT, ("Who changed billing?", "2026-11-03T09:00:00Z", "cto")]):
        _, gateway, _ = ask(shop_config, board, questions)  # a new run of the agent, the first answer is kept
        assert gateway.claude_calls == 1 and first.id in {n.id for n in board.notes("answer")}
        # a relation belongs to the last run that stated it. A kept note carries its relations into the new run
        assert board.outgoing(first.id) == before
        assert [r.src for r in board.incoming(question.id, "answers")] == [first.id]
        shown = {r.dst for r in before if r.type == "relates_to"}
        assert shown and all(first.id in {r.src for r in board.incoming(i, "relates_to")} for i in shown)


def test_an_answer_drops_out_with_its_question(shop_config, board):
    ask(shop_config, board, [CYCLE])
    [first] = board.notes("answer")
    ask(shop_config, board, [CYCLE, HOTSPOT])
    assert len(board.notes("answer")) == 2
    # the second question is taken out of the list, as when a saved question leaves the repo file
    _, gateway, _ = ask(shop_config, board, [CYCLE])
    assert gateway.claude_calls == 0 and [n.id for n in board.notes("answer")] == [first.id]
    assert [n.payload["text"] for n in board.notes("question")] == [CYCLE[0]]


def test_does_not_keep_or_reuse_an_answer_of_other_models(shop_config, board):
    class Other(Counting):
        def identity(self):
            return "live:some-model:low:jev-latest"

    ask(shop_config, board, [SAVED_CYCLE])
    [fake] = board.notes("answer")
    # the same words: an answer of the same models is reused
    again = (CYCLE[0], "2026-11-04T09:00:00Z", "engineer", {"saved": True})
    _, gateway, _ = ask(shop_config, board, [SAVED_CYCLE, again], gateway=Other())
    assert (gateway.claude_calls, gateway.jev_calls) == (2, 2)  # both questions are answered by the other models
    assert not any(name.startswith("reuse_") for asked in gateway.jev_questions for name in asked)
    current = board.notes("answer")
    assert len(current) == 2 and fake.id not in {n.id for n in current}
    assert {n.payload["input_key"] for n in current}.isdisjoint({fake.payload["input_key"]})

    # back to the first models: their answer is found again and kept, with its relations
    _, gateway, _ = ask(shop_config, board, [SAVED_CYCLE, again])
    # both questions have the same text, so the answers are told apart by their ids
    assert gateway.claude_calls == 1 and fake.id in {n.id for n in board.notes("answer")}
    assert {r.type for r in board.outgoing(fake.id)} == {"answers", "relates_to", "derived_from"}


def test_reuses_an_existing_answer_when_jev_says_so(shop_config, board):
    ask(shop_config, board, [CYCLE])
    [first] = board.notes("answer")
    again = ("Which modules are in a cycle with each other?", "2026-11-03T09:00:00Z", "engineer")

    lines, gateway, _ = ask(shop_config, board, [CYCLE, again], gateway=Counting(reuse=0.9))
    assert (gateway.jev_calls, gateway.claude_calls) == (1, 0) and "reuse_0" in gateway.jev_questions[0]
    second = answers_by_question(board)[again[0]]
    assert second.id != first.id and second.payload["model"] == "reused"
    assert (second.payload["title"], second.payload["blocks"]) == (first.payload["title"], first.payload["blocks"])
    assert board.get(second.payload["question"]).payload["text"] == again[0]
    assert {r.dst for r in board.outgoing(second.id, "relates_to")} == {r.dst for r in board.outgoing(first.id, "relates_to")}
    assert [r.dst for r in board.outgoing(second.id, "answers")] == [second.payload["question"]]
    assert len(board.notes("answer")) == 2 and lines[0]["rejected"] == 0


def test_does_not_reuse_below_the_threshold_but_the_fake_reuses_the_same_text(shop_config, board):
    ask(shop_config, board, [CYCLE])
    other = ("Which modules are in a cycle with each other?", "2026-11-03T09:00:00Z", "engineer")
    _, gateway, _ = ask(shop_config, board, [CYCLE, other], gateway=Counting(reuse=0.8))
    assert gateway.claude_calls == 1 and answers_by_question(board)[other[0]].payload["model"] == "fake-claude"

    same = (CYCLE[0], "2026-11-04T09:00:00Z", "engineer")  # the same words, asked later
    _, gateway, _ = ask(shop_config, board, [CYCLE, other, same])
    assert gateway.claude_calls == 0
    reused = [a for a in board.notes("answer") if a.payload["model"] == "reused"]
    assert len(reused) == 1 and board.get(reused[0].payload["question"]).valid_from == same[1]


def test_answers_again_when_a_shown_note_is_replaced(shop_config, board):
    ask(shop_config, board, [SAVED_CYCLE, SAVED_HOTSPOT])
    before = answers_by_question(board)
    replaced = next(n.id for n in board.notes("finding.ranked") if n.payload["score"] == 0.42 and n.valid_from > "2026")
    assert replaced in named_notes(before[CYCLE[0]].payload)

    lines, gateway, _ = ask(shop_config, board, [SAVED_CYCLE, SAVED_HOTSPOT], score=0.43)
    assert [(line["status"], line["notes"]) for line in lines] == [("done", 2)]
    after = answers_by_question(board)
    assert gateway.claude_calls == 2  # both answers showed the replaced finding
    for text in (CYCLE[0], HOTSPOT[0]):
        assert after[text].id != before[text].id
        shown = named_notes(after[text].payload)
        assert replaced not in shown and len(board.get_many(shown)) == len(shown)
        assert validate_view({"title": after[text].payload["title"], "blocks": after[text].payload["blocks"]}, board) == []
    assert board.get(before[CYCLE[0]].id) is not None  # the old answer stays on the board, it is just not current

    lines, gateway, _ = ask(shop_config, board, [SAVED_CYCLE, SAVED_HOTSPOT], score=0.43)
    assert lines == [] and gateway.claude_calls == 0


def test_answers_again_when_a_note_of_a_kind_that_is_no_input_is_replaced(shop_config, board):
    billing = ("How is billing doing?", "2026-11-02T10:00:00Z", "engineer", {"saved": True})
    ask(shop_config, board, [billing])
    [before] = board.notes("answer")
    shown = board.get_many(named_notes(before.payload))
    assert "metric.value" in {n.kind for n in shown}
    ranked = {n.id for n in board.notes("finding.ranked")}

    lines, gateway, _ = ask(shop_config, board, [billing], bump=0.125)  # new metrics, the same findings
    assert {n.id for n in board.notes("finding.ranked")} == ranked
    assert [(line["status"], line["notes"]) for line in lines] == [("done", 1)] and gateway.claude_calls == 1
    [after] = board.notes("answer")
    assert after.id != before.id
    current = {n.id for n in board.notes("metric.value")}
    assert all(n.id in current for n in board.get_many(named_notes(after.payload)) if n.kind == "metric.value")

    lines, gateway, _ = ask(shop_config, board, [billing], bump=0.125)
    assert lines == [] and gateway.claude_calls == 0

    # the old metrics come back: the first answer shows current notes again. It is kept, no model is asked
    lines, gateway, _ = ask(shop_config, board, [billing])
    assert [(line["status"], line["notes"]) for line in lines] == [("done", 1)] and gateway.claude_calls == 0
    [back] = board.notes("answer")
    assert back.id == before.id and {r.dst for r in board.outgoing(back.id, "relates_to")} == {n.id for n in shown}
    # and forth again: this input set had a run, the runner selects it with its answer and its relations
    lines, gateway, _ = ask(shop_config, board, [billing], bump=0.125)
    assert lines == [] and gateway.claude_calls == 0
    [forth] = board.notes("answer")
    assert forth.id == after.id
    assert {r.dst for r in board.outgoing(forth.id, "relates_to")} == set(named_notes(after.payload))


def test_the_analysis_rebuilds_a_saved_answer_and_keeps_a_stale_typed_one(shop_config, board):
    ask(shop_config, board, [SAVED_CYCLE, HOTSPOT])
    before = answers_by_question(board)

    lines, gateway, _ = ask(shop_config, board, [SAVED_CYCLE, HOTSPOT], score=0.43)
    after = answers_by_question(board)
    assert after[CYCLE[0]].id != before[CYCLE[0]].id  # saved: answered again
    assert after[HOTSPOT[0]].id == before[HOTSPOT[0]].id  # typed: the stale answer stays
    assert gateway.claude_calls == 1


def test_the_analysis_answers_a_typed_question_without_an_answer_once(shop_config, board):
    lines, gateway, _ = ask(shop_config, board, [HOTSPOT])
    assert gateway.claude_calls >= 1 and HOTSPOT[0] in answers_by_question(board)
    lines, gateway, _ = ask(shop_config, board, [HOTSPOT], score=0.43)
    assert gateway.claude_calls == 0


def test_remembers_a_question_whose_view_fails_the_check_twice(shop_config, board):
    bad = json.dumps({"title": "A view", "blocks": [{"component": "Sparkline"},
                                                    {"component": "FindingList", "notes": ["n_0000000000000000"]}]})
    lines, gateway, _ = ask(shop_config, board, [CYCLE], gateway=Counting(view=bad))
    assert gateway.claude_calls == 2
    [failed] = board.notes("answer")  # an answer without blocks that says why
    assert failed.payload["blocks"] == [] and "failed the check twice" in failed.payload["error"]
    assert failed.payload["title"] == NO_ANSWER and board.outgoing(failed.id, "relates_to") == []
    # a run with a question it could not answer is not finished (the status of a run that refused something)
    assert [(line["status"], line["notes"], line["rejected"]) for line in lines] == [("partial", 1, 1)]
    assert "unknown component Sparkline" in gateway.prompts[1] and "not in the candidate list" in gateway.prompts[1]
    assert gateway.prompts[1].startswith(gateway.prompts[0]) and bad in gateway.prompts[1]
    [run] = [r for r in board.runs() if r["thinker"] == "answer.agent"]
    assert "failed the check twice" in run["rejected"][0]["reason"]

    # the next ask of another question does not ask the failed one again
    lines, again, _ = ask(shop_config, board, [CYCLE, HOTSPOT], gateway=Counting(view=bad))
    assert (again.jev_calls, again.claude_calls) == (1, 2) and json.loads(again.prompts[0])["question"] == HOTSPOT[0]
    assert failed.id in {n.id for n in board.notes("answer")}

    for view in ("not json", json.dumps({"title": "Too many", "blocks": [{"component": "Text", "text": "One."}] * 7})):
        store_gateway = Counting(view=view)
        ask(shop_config, board, [CYCLE, (f"Another question {len(view)}", "2026-11-05T09:00:00Z", "cto")], gateway=store_gateway)
        assert store_gateway.claude_calls == 2 and all(not a.payload["blocks"] for a in board.notes("answer"))


def test_a_refusal_costs_only_its_own_question(shop_config, board):
    class Refusing(Counting):
        def claude(self, **kwargs):
            if HOTSPOT[0] in kwargs["user"]:
                self.claude_calls += 1
                raise ModelRefused("fake-claude stopped at max_tokens=4000 before the answer was complete")
            return super().claude(**kwargs)

    lines, gateway, _ = ask(shop_config, board, [CYCLE, SAVED_HOTSPOT], gateway=Refusing())
    by_text = answers_by_question(board)
    assert by_text[CYCLE[0]].payload["blocks"] != []  # the good answer stays
    assert by_text[HOTSPOT[0]].payload["blocks"] == [] and "max_tokens" in by_text[HOTSPOT[0]].payload["error"]
    assert [(line["status"], line["notes"], line["rejected"]) for line in lines] == [("partial", 2, 1)]
    # the unfinished run is run again. It keeps both notes: the refused question is not asked again
    lines, again, _ = ask(shop_config, board, [CYCLE, SAVED_HOTSPOT], gateway=Refusing())
    assert [(line["status"], line["notes"], line["rejected"]) for line in lines] == [("done", 2, 0)]
    assert (again.jev_calls, again.claude_calls) == (0, 0)
    lines, again, _ = ask(shop_config, board, [CYCLE, SAVED_HOTSPOT], gateway=Refusing())
    assert lines == [] and again.claude_calls == 0  # finished: nothing runs

    # one of the candidates of the refused question is replaced: it is asked again
    lines, again, _ = ask(shop_config, board, [CYCLE, SAVED_HOTSPOT], gateway=Counting(), bump=0.01)
    assert again.claude_calls >= 1 and answers_by_question(board)[HOTSPOT[0]].payload["blocks"] != []


def test_a_question_without_text_is_the_question_of_its_persona(shop_config, board):
    _, gateway, _ = ask(shop_config, board, [(None, "2026-11-06T09:00:00Z", "engineer")])
    [answer] = board.notes("answer")
    assert json.loads(gateway.prompts[0])["question"] == "How does the system hang together?"
    assert answer.payload["persona"] == "engineer" and "How does the system hang together?" in answer.summary


def test_scope_and_cutoff_bind_the_final_view(shop_config, board):
    _, _, runner = ask(shop_config, board, [CYCLE])
    t0, head = (next(f for f in runner.frames if f.label == label) for label in ("t0", "head"))
    ranked_head = next(n for n in board.notes("finding.ranked", frames=[head.key]) if n.payload["rank"] == 1)
    late = json.dumps({"title": "Orders", "blocks": [{"component": "FindingList", "notes": [ranked_head.id]}]})
    table = json.dumps({"title": "Orders", "blocks": [
        {"component": "Table", "query": {"kind": "metric.value", "where": {"metric": "module.instability"}},
         "columns": ["subject.ref", "value"]}]})
    scoped = ("How unstable was orders?", "2026-11-03T09:00:00Z", "engineer",
              {"scope": "module:orders", "as_of": t0.date})
    gateway = Counting(view=[late, table])
    ask(shop_config, board, [CYCLE, scoped], gateway=gateway)
    assert "after the cutoff" in gateway.prompts[1]  # the head finding was refused
    answer = answers_by_question(board)[scoped[0]]
    [block] = answer.payload["blocks"]
    assert block["query"]["where"] == {"metric": "module.instability", "subject": "module:orders"}
    rows = run_query(board, block["query"], runner.frames)
    assert rows and {n.frame for n in rows} == {t0.key} and {n.subject[0]["ref"] for n in rows} == {"orders"}


def test_a_reused_view_is_bound_to_the_new_question(shop_config, board):
    _, _, runner = ask(shop_config, board, [CYCLE])
    t0 = next(f for f in runner.frames if f.label == "t0")
    same_text = (CYCLE[0], "2026-11-04T09:00:00Z", "engineer", {"scope": "module:orders", "as_of": t0.date})
    gateway = Counting(reuse=1.0)
    ask(shop_config, board, [CYCLE, same_text], gateway=gateway)
    answers = [a for a in board.notes("answer") if board.get(a.payload["question"]).payload.get("scope")]
    [answer] = answers
    # the earlier view shows head findings, after the cutoff: it is not reused, a new view is built
    assert answer.payload["model"] == "fake-claude" and gateway.claude_calls == 1
    spec = {"title": answer.payload["title"], "blocks": answer.payload["blocks"]}
    assert bounds_errors(spec, board, runner.frames, "module:orders", t0.date) == []


def test_a_query_filter_on_id_must_name_a_candidate_and_is_shown(shop_config, board):
    ask(shop_config, board, [CYCLE])
    persona = board.notes("persona")[0]  # on the board, but never a candidate for this question
    view = json.dumps({"title": "One note", "blocks": [
        {"component": "Table", "query": {"kind": "persona", "where": {"id": persona.id}}, "columns": ["summary"]}]})
    gateway = Counting(view=view)
    ask(shop_config, board, [CYCLE, HOTSPOT], gateway=gateway)
    assert f"note {persona.id} is not in the candidate list" in gateway.prompts[1]

    class ByCandidate(Counting):
        """Shows the first candidate through a query filter on its id."""

        def claude(self, **kwargs):
            first = json.loads(kwargs["user"].split("\n\nYour last view")[0])["candidates"][0]
            self.view = json.dumps({"title": "One note", "blocks": [
                {"component": "Table", "query": {"kind": first["kind"], "where": {"id": first["id"]}},
                 "columns": ["summary"]}]})
            self.shown = first["id"]
            return super().claude(**kwargs)

    asked = ("What is the instability of billing?", "2026-11-05T09:00:00Z", "engineer")
    gateway = ByCandidate()
    ask(shop_config, board, [CYCLE, HOTSPOT, asked], gateway=gateway)
    answer = answers_by_question(board)[asked[0]]
    assert answer.payload["blocks"] and gateway.claude_calls == 1
    assert {r.dst for r in board.outgoing(answer.id, "relates_to")} == {gateway.shown}


def test_a_module_question_sees_the_ranked_findings(shop_config, board):
    asked = ("Which module uses which?", "2026-11-06T09:00:00Z", "engineer")
    _, gateway, _ = ask(shop_config, board, [asked])
    message = json.loads(gateway.prompts[0])
    assert message["intent"] == "module"
    assert "finding.ranked" in {c["kind"] for c in message["candidates"]}
    assert INTENT_KINDS["module"] == ("finding.ranked",)  # seeded, not left to the full-text search


def test_historical_graph_is_rebuilt_when_its_label_moves(shop_config, board):
    asked = ("How did the modules fit together?", "2026-11-03T09:00:00Z", "engineer", {"as_of": "2025-03-01", "saved": True})
    graph = json.dumps({"title": "Module map", "blocks": [{"component": "ModuleMap", "snapshot": "head"}]})
    fallback = json.dumps({"title": "Earlier modules", "blocks": [{"component": "Text", "text": "No matching map."}]})

    def run(snapshot, gateway):
        cfg = shop_config.model_copy(update={"snapshots": [snapshot.model_copy(update={"label": "head"})], "compare": []})
        runner = Runner(cfg, board, thinkers=[StubFeed([asked]), AnswerAgent()], gateway=gateway)
        runner.run()
        return runner

    first = run(shop_config.snapshots[0], Counting(view=graph))
    before, = board.notes("answer")
    assert before.payload["blocks"][0]["component"] == "ModuleMap"
    assert not named_notes(before.payload)
    second = Counting(view=[graph, fallback])
    unchanged = run(shop_config.snapshots[0], Counting(view=fallback))
    assert unchanged.report == []
    moved = run(shop_config.snapshots[-1], second)
    assert moved.frames[-1].key != first.frames[-1].key
    assert [line["thinker"] for line in moved.report] == ["answer.agent"]
    assert (second.jev_calls, second.claude_calls) == (1, 2)
    assert "after the cutoff" in second.prompts[1]
    after, = board.notes("answer")
    assert after.id != before.id and after.payload["blocks"][0]["component"] == "Text"


def test_identical_refusal_after_candidate_replacement_costs_no_calls_on_retry(shop_config, board):
    class Refusing(Counting):
        def claude(self, **kwargs):
            self.claude_calls += 1
            self.prompts.append(kwargs["user"])
            raise ModelRefused("No usable view")

    first, gateway, _ = ask(shop_config, board, [SAVED_HOTSPOT], gateway=Refusing())
    assert (gateway.jev_calls, gateway.claude_calls) == (1, 1)
    old, = board.notes("answer")
    second, gateway, _ = ask(shop_config, board, [SAVED_HOTSPOT], gateway=Refusing(), bump=0.01)
    assert (gateway.jev_calls, gateway.claude_calls) == (1, 1)
    failed, = board.notes("answer")
    current = {n["id"] for n in json.loads(gateway.prompts[0])["candidates"]}
    assert failed.id != old.id and failed.payload["error"] == old.payload["error"]
    assert {r.dst for r in board.outgoing(failed.id, "derived_from", current_only=False)} == {
        failed.payload["question"], *current,
    }
    assert [line["status"] for line in [*first, *second]] == ["partial", "partial"]

    retry, gateway, _ = ask(shop_config, board, [SAVED_HOTSPOT], gateway=Refusing(), bump=0.01)
    assert [line["status"] for line in retry] == ["done"]
    assert (gateway.jev_calls, gateway.claude_calls) == (0, 0)
    assert answers_by_question(board)[HOTSPOT[0]].id == failed.id


def test_malformed_text_notes_cost_only_one_questions_retry(shop_config, board):
    bad = json.dumps({"title": "A view", "blocks": [{"component": "Text", "text": "Overview.", "notes": 7}]})
    lines, gateway, _ = ask(shop_config, board, [CYCLE, HOTSPOT], gateway=Counting(view=[None, bad]))
    assert (gateway.jev_calls, gateway.claude_calls) == (2, 3)
    assert [(line["status"], line["notes"], line["rejected"]) for line in lines] == [("partial", 2, 1)]
    assert [(line["input_tokens"], line["output_tokens"]) for line in lines] == [(320, 60)]
    assert json.loads(gateway.prompts[0])["question"] == HOTSPOT[0]
    assert "blocks[0].notes: must be a list" in gateway.prompts[2]
    by_text = answers_by_question(board)
    assert by_text[HOTSPOT[0]].payload["blocks"]
    assert "blocks[0].notes: must be a list" in by_text[CYCLE[0]].payload["error"]
    retry, gateway, _ = ask(shop_config, board, [CYCLE, HOTSPOT])
    assert [line["status"] for line in retry] == ["done"]
    assert (gateway.jev_calls, gateway.claude_calls) == (0, 0)
