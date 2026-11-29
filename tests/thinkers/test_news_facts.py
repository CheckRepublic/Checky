"""news.facts: the measured facts between a comparison snapshot and the newest one.

The example repo gives the pair t0..head with real rule breaks, a new cycle and a new endpoint. The cases it
does not have come from stub thinkers that write the input notes directly.
"""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from checky.board.model import Frame, subject
from checky.board.store import Board
from checky.config import SnapshotConfig
from checky.gitrepo import GitRepo
from checky.runner.manifest import Thinker, needs
from checky.thinkers import briefing_today, news_facts
from checky.thinkers.news_facts import NewsFacts, Window, reference, series, usual_count, usual_share
from tests.thinkers.test_test_map import run, shop_with_files

T0, HEAD = "2025-02-10T10:00:00Z", "2026-10-05T10:00:00Z"  # the commits of the two snapshots of the example
HOT = "server/src/main/java/com/example/shop/orders/service/OrderService.java"


def at(text: str) -> datetime:
    return datetime.fromisoformat(text).astimezone(UTC)


def days_before(text: str, days: float) -> str:
    return (at(text) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---- stub thinkers ----


def change(number: int, merged: str, files: int = 3, modules=("orders",), paths=(), commit: str | None = None,
           rest=None) -> dict:
    """``commit``: "from" or "to" makes the change the commit of that snapshot, else it gets a commit of its own.
    ``rest``: the files after the first ones. feed.git keeps them in the attachment of the commit note. An empty
    list is a commit that was stored without them."""
    return {"number": number, "merged": merged, "files": files, "modules": list(modules), "paths": list(paths),
            "commit": commit, "rest": rest}


def pull(number: int, created: str, merged: str | None = None, approved: bool | None = None,
         author: str = "ada") -> dict:
    url = f"https://github.com/example/shop/pull/{number}"
    payload = {"number": number, "title": f"Pull request {number}", "author": author, "state": "closed",
               "created_at": created, "merged_at": merged, "url": url}
    return payload if approved is None else {**payload, "approved": approved}


def issue(number: int, created: str, labels=("bug",)) -> dict:
    return {"number": number, "title": f"Issue {number}", "author": "ben", "labels": list(labels), "state": "open",
            "created_at": created, "url": f"https://github.com/example/shop/issues/{number}"}


class Repo(Thinker):
    """The events of a test: one commit per change, the changes, pull requests, issues, AI markers, drafts."""

    id, type, level, frame = "stub.repo", "feeder", 0, "repo"
    produces = ("git.commit", "change", "github.pull_request", "github.issue", "change.ai_signal", "adr")

    def __init__(self, changes=(), pulls=(), issues=(), markers=(), drafts=()):
        self.changes, self.pulls, self.issues, self.markers, self.drafts = changes, pulls, issues, markers, drafts

    def fingerprint(self, ctx):  # other rows are another input: the runner runs the stub again
        return [list(rows) for rows in (self.changes, self.pulls, self.issues, self.markers, self.drafts)]

    def run(self, ctx):
        seed = self._commit(ctx, "f" * 40, [], T0)
        ends = {"from": ctx.snapshot_frames()[0].commit, "to": ctx.snapshot_frames()[-1].commit}
        for item in self.changes:
            number = item["number"]
            commit = self._commit(ctx, ends.get(item["commit"], f"{number:040x}"), item["paths"], item["merged"],
                                  item["rest"])
            ctx.emit(ctx.note("change", f"Change {number}.", [subject("pr", str(number))],
                              {"change_id": f"pr:{number}", "title": f"Change {number}", "pr_number": number,
                               "commits": [commit.payload["sha"]], "merged_at": item["merged"], "files": item["files"],
                               "modules": item["modules"]}, valid_from=item["merged"]), sources=[commit])
        for kind, ref, rows in (("github.pull_request", "pr", self.pulls), ("github.issue", "issue", self.issues)):
            for payload in rows:
                ctx.emit(ctx.note(kind, f"{kind} {payload['number']}.", [subject(ref, str(payload["number"]))],
                                  payload, valid_from=payload["created_at"], locator={"url": payload["url"]}))
        for number, tool, date in self.markers:
            ctx.emit(ctx.note("change.ai_signal", f"Marker on {number}.", [subject("pr", str(number))],
                              {"change_ref": f"pr:{number}", "tool": tool, "source": "pr_body", "marker": tool,
                               "date": date}, valid_from=date), sources=[seed])
        for adr_id, title, date, confidence in self.drafts:
            ctx.emit(ctx.note("adr", f"Draft {adr_id}.", [subject("adr", adr_id)],
                              {"adr_id": adr_id, "title": title, "origin": "derived", "adr_status": "proposed",
                               "date": date}, status="proposed", confidence=confidence))

    @staticmethod
    def _commit(ctx, sha, paths, date, rest=None):
        cut = rest is not None  # the note holds the first files only, and ``n_files`` the real number
        return ctx.emit(ctx.note("git.commit", f"Commit {sha[:8]}.", [subject("commit", sha)],
                                 {"sha": sha, "author_name": "Ada", "author_key": "a", "author_date": date,
                                  "subject": f"Commit {sha[:8]}", "files": [{"path": path} for path in paths],
                                  "n_files": len(paths) + (len(rest) or 1 if cut else 0)},
                                 valid_from=date, locator={"commit": sha},
                                 attachment={"remaining_files": [[path, 1, 0] for path in rest]} if rest else None))


def rule(*found, violations=None, pairs=None, written=None) -> dict:
    """A checked rule: the module pairs that are findings, and the true numbers when the cap cut them."""
    return {"found": found, "violations": len(found) if violations is None else violations,
            "pairs": len(found) if pairs is None else pairs, "written": len(found) if written is None else written}


class Snapshots(Thinker):
    """Per snapshot label: checked rules, ranked findings (detector, key, file, rank) and repo metrics."""

    id, level, stage, frame = "stub.snapshots", 2, 2, "snapshot"
    consumes = needs("git.commit")
    produces = ("rule.check", "finding.candidate", "finding.ranked", "metric.value")

    def __init__(self, rules=None, findings=None, metrics=None):
        self.rules, self.findings, self.metrics = rules or {}, findings or {}, metrics or {}

    def run(self, ctx):
        seed, label = ctx.inputs("git.commit")[:1], ctx.frame.label
        for rule_id, check in sorted(self.rules.get(label, {}).items()):
            ctx.emit(ctx.note("rule.check", f"Rule {rule_id} at {label}.", [subject("rule", rule_id)],
                              {"rule_id": rule_id, "violations": check["violations"], "module_pairs": check["pairs"],
                               "findings_written": check["written"]}), sources=seed)
            for source, target in check["found"]:
                ctx.emit(ctx.note(
                    "finding.candidate", f"{source} uses {target} at {label}.",
                    [subject("module", source), subject("module", target), subject("rule", rule_id)],
                    {"detector": "rule_violation", "category": "architecture", "title": f"{source} uses {target}",
                     "measures": {"edges": 1}, "modules": [source, target]},
                    finding_key=f"rule_violation:{rule_id}|{source}|{target}"), sources=seed)
        for detector, key, path, rank in self.findings.get(label, ()):
            subjects = [subject("file", path), subject("module", "orders")]
            title = f"{detector} in {key}"
            candidate = ctx.emit(ctx.note(
                "finding.candidate", f"{title} at {label}.", subjects,
                {"detector": detector, "category": "change_risk", "title": title, "files": [path]},
                finding_key=f"{detector}:{key}"), sources=seed)
            ctx.emit(ctx.note("finding.ranked", f"Rank {rank} at {label}: {title}.", subjects,
                              {"finding": candidate.id, "finding_key": candidate.finding_key, "detector": detector,
                               "title": title, "rank": rank, "score": 0.5, "factors": {}}), sources=[candidate])
        for metric, (value, details) in sorted(self.metrics.get(label, {}).items()):
            ctx.emit(ctx.note("metric.value", f"{metric} at {label}.", [subject("repo", ctx.repo.name)],
                              {"metric": metric, "scope": "repo", "value": value, "details": details}), sources=seed)


class Drift(Thinker):
    """Drift items of every pair: (type, title, measures, modules)."""

    id, level, stage, frame = "stub.drift", 2, 3, "pair"
    consumes = needs("git.commit")
    produces = ("drift.item",)

    def __init__(self, items):
        self.items = items

    def run(self, ctx):
        for type_, title, measures, modules in self.items:
            ctx.emit(ctx.note("drift.item", f"{title}.", [subject("module", modules[0])],
                              {"type": type_, "title": title, "from_commit": ctx.frame.commit_from,
                               "to_commit": ctx.frame.commit, "measures": measures, "modules": modules}),
                     sources=ctx.inputs("git.commit")[:1])


def facts(cfg, board, *thinkers) -> dict:
    """The payload of the one news.facts note the stubs lead to."""
    run(cfg, board, *thinkers, NewsFacts())
    note, = board.notes("news.facts")
    return note.payload


def figure(payload: dict, name: str) -> dict:
    return next(f for f in payload["figures"] if f["id"] == name)


def candidates(payload: dict, type_: str) -> list[dict]:
    return [c for c in payload["candidates"] if c["type"] == type_]


def one_day(shop_config, tmp_path):
    """A clone with one more commit a day after the last: prev is 2026-10-05 10:00, head 2026-10-06 10:00."""
    cfg = shop_with_files(shop_config, tmp_path / "clone", {"notes.txt": "one more day\n"})
    return cfg.model_copy(update={
        "snapshots": [SnapshotConfig(label="prev", days_before_head=0), SnapshotConfig(label="head", ref="main")],
        "compare": [["prev", "head"]]})


PREV, NEXT = HEAD, "2026-10-06T10:00:00Z"  # the two commits of ``one_day``


# ---- the example repo ----


def test_the_example_gives_one_note_for_the_pair_with_figures_candidates_and_sources(shop_board):
    board, runner = shop_board
    pair = next(f for f in runner.frames if f.type == "pair")
    note, = board.notes("news.facts")
    assert (note.frame, note.thinker, note.level) == (pair.key, "news.facts", 3)
    assert note.subject == [subject("repo", "shop")]
    p = note.payload
    assert p["compare"] == "t0"
    assert p["window"] == {
        "from_label": "t0", "to_label": "head", "from_day": "Monday 10 Feb 2025", "to_day": "Monday 5 Oct 2026",
        "from_commit": pair.commit_from, "to_commit": pair.commit,
        "from_date": T0, "to_date": HEAD, "events_from": T0, "events_to": HEAD, "days": 602, "changes": 13}

    assert [f["id"] for f in p["figures"]] == [
        "rule_breaks", "merged_changes", "bug_reports", "ai_marker_prs", "unapproved_merges"]
    breaks = figure(p, "rule_breaks")
    assert (breaks["value"], breaks["hint"], breaks["state"], breaks["series"]) == (3, "2 rules checked", "watch", [])
    merged = figure(p, "merged_changes")
    # the history before t0 (252 days) is shorter than the window: no "usual"
    assert (merged["value"], merged["usual"], merged["state"]) == (13, None, "none")
    assert [point["date"] for point in merged["series"]][::13] == ["2026-09-22", "2026-10-05"]
    assert merged["series"][-1]["value"] == 1 and sum(point["value"] for point in merged["series"]) == 1
    assert figure(p, "bug_reports")["value"] == 1
    marked = figure(p, "ai_marker_prs")
    assert (marked["value"], marked["of"]) == (0, 13)  # the markers of the example sit on commits
    pulls = [n.payload for n in board.notes("github.pull_request") if n.payload["merged_at"] > T0]
    judged = [pull for pull in pulls if pull.get("approved") is not None]
    reviews = figure(p, "unapproved_merges")
    if judged:
        assert (reviews["value"], reviews["of"]) == (sum(not pull["approved"] for pull in judged), len(judged))
        assert "reviews" not in p["coverage"]["not_covered"]
    else:
        assert (reviews["value"], reviews["hint"]) == (None, "Reviews are not fetched")
        assert "reviews" in p["coverage"]["not_covered"]

    order = [(c["tier"], news_facts.ORDER.index(c["type"])) for c in p["candidates"]]
    assert order == sorted(order)
    broken, = candidates(p, "rule-break")
    assert (broken["tier"], broken["direction"], broken["unusual"], broken["roles"]) == (1, "worse", True, ["cto", "engineer"])
    assert broken["title"] == "3 new rule breaks since 10 Feb 2025" and broken["value"] == 3
    assert [(e["ref"], e["modules"]) for e in broken["entries"]] == [
        ("rule:module-api-access", ["billing", "orders"]), ("rule:module-api-access", ["orders", "billing"]),
        ("rule:notifications-not-billing", ["notifications", "billing"])]
    head = f"snap:{pair.commit[:12]}"
    assert all(board.get(e["note"]).kind == "finding.candidate" and board.get(e["note"]).frame == head
               for e in broken["entries"])
    assert broken["facts"][-1] == "2 rules checked"

    structure, = candidates(p, "structure")
    assert (structure["tier"], structure["direction"]) == (1, "worse")
    assert structure["title"] == "Since 10 Feb 2025: 2 new dependencies between modules and 1 new dependency cycle"
    assert (structure["value"], structure["unit"]) == (None, "")  # the title counts two things: no third number
    assert structure["entries"][0]["detail"] == "New dependency cycle between 2 modules: billing and orders"
    assert {e["detail"] for e in structure["entries"][1:]} == {
        "billing uses orders now; it did not on 10 Feb 2025",
        "notifications uses billing now; it did not on 10 Feb 2025"}
    endpoints, = candidates(p, "endpoints")
    assert endpoints["roles"] == ["engineer"] and endpoints["entries"][0]["ref"] == "endpoint:DELETE /api/orders/{id}"
    bugs, = candidates(p, "bug-reports")
    assert (bugs["tier"], bugs["unusual"], bugs["entries"][0]["ref"]) == (3, False, "issue:100")
    findings, = candidates(p, "findings")
    assert findings["roles"] == ["engineer"] and findings["unusual"]
    assert not any(e["labels"][0].startswith("cycle.") for e in findings["entries"])
    hotspots, = candidates(p, "hotspot-change")
    assert hotspots["title"].endswith("of 13 merged changes touched a hotspot file")

    assert p["known"] == ["2 of 8 modules sit in a dependency cycle (0 of 8 on 10 Feb 2025)"]
    assert p["coverage"]["compared"] == ["13 merged changes", "2 rules", "100% of imports resolved"]
    assert p["coverage"]["not_covered"][:2] == ["production", "CI results"]
    assert {name: [(point["label"], point["date"]) for point in line] for name, line in p["lines"].items()} == dict.fromkeys(
        ("repo.module_edges", "repo.file_cycle_count", "modules_in_cycle", "repo.files"), [("head", "2026-10-05")])
    assert note.summary == f"Facts between t0 and head: 13 merged changes, 3 new rule breaks, {len(p['candidates'])} candidates."

    # the number of references between modules is never news, and every entry points to a note of the board
    texts = [text for c in p["candidates"] for text in [c["title"], *c["facts"], *(e["detail"] for e in c["entries"])]]
    assert not any("reference" in text for text in texts)
    # a sentence names the two ends as a reader does, never by the labels of the repo file
    read = [*texts, *p["known"], *(f["hint"] for f in p["figures"])]
    assert not any(word in text.replace(",", " ").replace(":", " ").split() for text in read for word in ("t0", "head"))
    named = {e["note"] for c in p["candidates"] for e in c["entries"]}
    assert None not in named and len(board.get_many(named)) == len(named)
    sources = {r.dst for r in board.outgoing(note.id, "derived_from")}
    assert len(sources) < 50 and sources <= named | {n.id for n in board.notes("rule.check")}
    assert {n.id for n in board.notes("rule.check")} <= sources


# ---- cases the example does not have ----


def test_a_new_rule_break_is_found_by_its_module_pair_while_the_total_stays_the_same(shop_config, board):
    rules = {"t0": {"api": rule(("billing", "orders"), ("inventory", "shared"))},
             "head": {"api": rule(("inventory", "shared"), ("orders", "billing"))}}
    p = facts(shop_config, board, Repo(changes=[change(1, "2026-01-10T10:00:00Z")]), Snapshots(rules=rules))
    assert figure(p, "rule_breaks") == {
        "id": "rule_breaks", "label": "New rule breaks", "value": 1, "of": None, "unit": "rule break", "usual": None,
        "state": "watch", "series": [], "hint": "1 rule checked"}
    new, gone = candidates(p, "rule-break")
    assert (new["tier"], new["direction"], new["title"]) == (1, "worse", "1 new rule break since 10 Feb 2025")
    assert [(e["ref"], e["modules"], e["detail"]) for e in new["entries"]] == [
        ("rule:api", ["orders", "billing"], "orders uses billing against the rule api with 1 import")]
    assert (gone["tier"], gone["direction"], gone["unusual"]) == (2, "better", True)
    assert gone["title"] == "1 rule break of 10 Feb 2025 is gone"
    assert gone["entries"][0]["modules"] == ["billing", "orders"]
    assert p["known"] == ["1 import breaks the rule api; it is not new"]
    assert p["coverage"]["compared"] == ["1 merged change", "1 rule"]


def test_a_rule_cut_by_the_cap_is_compared_by_its_true_numbers(shop_config, board):
    cut = {"t0": {"big": rule(("a", "b"), violations=1250, pairs=45, written=40)},
           "head": {"big": rule(("c", "d"), violations=1253, pairs=47, written=40)}}
    p = facts(shop_config, board, Repo(changes=[change(1, "2026-01-10T10:00:00Z")]), Snapshots(rules=cut))
    assert figure(p, "rule_breaks")["value"] == 3  # not the pair c, d: the findings of both sides are cut
    new, = candidates(p, "rule-break")
    # the numbers are written as the page writes them, with the thousands grouped
    assert [e["detail"] for e in new["entries"]] == [
        "3 more imports break the rule big: 1,250 on 10 Feb 2025, 1,253 now"]
    assert p["known"] == ["1,253 imports break the rule big (1,250 on 10 Feb 2025)"]


def test_without_rule_checks_the_figure_says_that_no_rules_were_found(shop_config, board):
    p = facts(shop_config, board, Repo(changes=[change(1, "2026-01-10T10:00:00Z")]))
    breaks = figure(p, "rule_breaks")
    assert (breaks["value"], breaks["hint"], breaks["state"]) == (None, "No written rules found", "none")
    assert (figure(p, "bug_reports")["value"], figure(p, "bug_reports")["hint"]) == (None, "No issues on GitHub")
    assert figure(p, "unapproved_merges")["hint"] == "Reviews are not fetched"
    assert p["coverage"] == {"compared": ["1 merged change"], "not_covered": ["production", "CI results", "reviews"]}
    assert p["candidates"] == [] and p["known"] == []
    note, = board.notes("news.facts")
    assert note.summary == "Facts between t0 and head: 1 merged change, no written rules, 0 candidates."
    source, = board.outgoing(note.id, "derived_from")  # a note of E3 names what it rests on: the last change
    assert board.get(source.dst).kind == "change"


def test_an_ai_marker_counts_on_the_day_the_pull_request_was_opened(shop_config, board, tmp_path):
    pulls = [pull(301, "2026-10-05T12:00:00Z"),  # opened in the window, marked
             pull(302, "2026-10-01T09:00:00Z", merged="2026-10-06T09:00:00Z"),  # marked, but opened before it
             pull(303, "2026-10-06T08:00:00Z")]  # opened in the window, no marker
    markers = [(301, "claude", "2026-10-09T00:00:00Z"), (302, "copilot", "2026-10-06T09:00:00Z")]
    p = facts(one_day(shop_config, tmp_path), board,
              Repo(changes=[change(1, "2026-10-05T11:00:00Z")], pulls=pulls, markers=markers))
    assert (p["window"]["events_from"], p["window"]["events_to"], p["window"]["days"]) == (PREV, NEXT, 1)
    marked = figure(p, "ai_marker_prs")
    assert (marked["value"], marked["of"]) == (1, 2)
    assert marked["hint"] == "1 of 2 pull requests opened since 5 Oct 2026 carries an AI marker"
    assert {point["date"]: point["value"] for point in marked["series"] if point["value"]} == {
        "2026-10-01": 1, "2026-10-05": 1}
    assert (marked["usual"], marked["state"]) == (None, "none")  # four days of pull requests are no history
    candidate, = candidates(p, "ai-marker")
    assert (candidate["tier"], candidate["roles"], candidate["unusual"]) == (3, ["cto"], False)
    assert [(e["ref"], e["detail"], e["date"]) for e in candidate["entries"]] == [
        ("pr:301", "AI marker: claude", "2026-10-05T12:00:00Z")]
    assert candidate["facts"][:3] == [marked["hint"], "1 author opened the marked pull request",
                                      "0 of the 1 marked pull request is merged"]


def test_a_count_of_one_takes_the_singular_in_every_unit_and_sentence(shop_config, board, tmp_path):
    rules = {"prev": {"api": rule(("inventory", "shared"))}, "head": {"api": rule(("inventory", "shared"),
                                                                                  ("orders", "billing"))}}
    pulls = [pull(301, "2026-10-05T12:00:00Z", merged="2026-10-05T13:00:00Z", approved=False)]
    p = facts(one_day(shop_config, tmp_path), board,
              Repo(changes=[change(301, "2026-10-05T13:00:00Z")], pulls=pulls, issues=[issue(9, "2026-10-05T14:00:00Z")],
                   markers=[(301, "claude", "2026-10-05T13:00:00Z")], drafts=[("d-1", "Split billing", "2026-10-01", 0.5)]),
              Snapshots(rules=rules))
    assert {f["id"]: (f["value"], f["of"], f["unit"]) for f in p["figures"]} == {
        "rule_breaks": (1, None, "rule break"), "merged_changes": (1, None, "change"), "bug_reports": (1, None, "issue"),
        "ai_marker_prs": (1, 1, "pull request"), "unapproved_merges": (1, 1, "pull request")}
    assert [f["hint"] for f in p["figures"]] == [
        "1 rule checked", "1 change merged since 5 Oct 2026", "1 issue with the label bug opened since 5 Oct 2026",
        "1 of 1 pull request opened since 5 Oct 2026 carries an AI marker",
        "1 of 1 pull request merged since 5 Oct 2026 had no approval before the merge"]
    assert {c["type"]: c["unit"] for c in p["candidates"]} == {
        "rule-break": "rule break", "ai-marker": "pull request", "bug-reports": "issue", "review": "pull request",
        "decision": "draft"}
    broken, = candidates(p, "rule-break")
    assert broken["title"] == "1 new rule break since 5 Oct 2026"
    assert broken["entries"][0]["detail"] == "orders uses billing against the rule api with 1 import"
    assert candidates(p, "ai-marker")[0]["facts"][1:3] == [
        "1 author opened the marked pull request", "1 of the 1 marked pull request is merged"]
    assert candidates(p, "decision")[0]["title"] == "1 decision was derived from the changes and is not confirmed"
    assert p["known"] == ["1 import breaks the rule api; it is not new"]
    assert p["coverage"]["compared"] == ["1 merged change", "1 rule"]


def test_an_unusual_share_of_ai_markers_needs_three_authors(shop_config, board, tmp_path):
    before = [pull(100 + day, days_before(PREV, day)) for day in range(1, 31)]  # one a day, none marked
    inside = [pull(400 + i, "2026-10-05T12:00:00Z", author=author) for i, author in enumerate("aabbccdd")]
    cfg = one_day(shop_config, tmp_path)

    def marked(numbers, store):
        payload = facts(cfg, store, Repo(changes=[change(1, "2026-10-05T11:00:00Z")], pulls=before + inside,
                                         markers=[(number, "claude", NEXT) for number in numbers]))
        return figure(payload, "ai_marker_prs"), candidates(payload, "ai-marker")[0]

    number, candidate = marked([400, 402, 404], board)  # three of eight, by a, b and c
    assert (number["value"], number["of"], number["state"]) == (3, 8, "watch")
    assert number["usual"] == {"value": 0, "of": 30, "basis": "the 30 days before"}
    assert candidate["unusual"] and "In the 30 days before, 0 of 30 pull requests carried a marker" in candidate["facts"]
    other = Board(tmp_path / "two_authors.sqlite")
    try:
        number, candidate = marked([400, 401, 402], other)  # three of eight, by a and b only
        assert (number["value"], number["state"], candidate["unusual"]) == (3, "same", False)
    finally:
        other.close()


def test_an_event_after_the_later_commit_counts_with_the_next_commit(shop_config, board):
    issues = [issue(501, "2026-10-05T09:00:00Z", labels=("Bug", "quiz")),  # an hour before the head commit
              issue(502, "2026-10-04T08:00:00Z", labels=("debugging",)),  # no bug label
              issue(503, "2025-02-01T08:00:00Z"),  # before the earlier commit
              issue(504, "2026-10-07T08:00:00Z")]  # two days after the head commit: not read
    # GitHub stamps the merge of the head commit a second after the date of that commit: it counts at the commit
    changes = [change(1, "2026-01-10T10:00:00Z"), change(2, "2026-10-05T10:00:01Z", commit="to"),
               change(3, "2026-10-06T10:00:00Z")]  # merged after the head commit: not read
    p = facts(shop_config, board, Repo(changes=changes, issues=issues))
    assert (p["window"]["to_date"], p["window"]["events_to"], p["window"]["changes"]) == (HEAD, HEAD, 2)
    bugs = figure(p, "bug_reports")
    assert (bugs["value"], bugs["unit"]) == (1, "issue")
    assert bugs["series"][-1] == {"date": "2026-10-05", "value": 1} and len(bugs["series"]) == 14
    candidate, = candidates(p, "bug-reports")
    assert [(e["ref"], e["labels"], e["date"]) for e in candidate["entries"]] == [
        ("issue:501", ["Bug", "quiz"], "2026-10-05T09:00:00Z")]
    assert candidate["roles"] == ["cto", "engineer"] and candidate["title"] == "1 new bug report since 10 Feb 2025"
    assert candidate["facts"] == [bugs["hint"]] == ["1 issue with the label bug opened since 10 Feb 2025"]
    assert figure(p, "merged_changes")["series"][-1] == {"date": "2026-10-05", "value": 1}

    # the hourly fetch brings one more issue, and no commit follows: the same note, so no briefing asks again
    first, = board.notes("news.facts")
    runner = run(shop_config, board, Repo(changes=changes, issues=[*issues, issue(505, "2026-10-08T08:00:00Z")]),
                 NewsFacts())
    assert 505 in {n.payload["number"] for n in board.notes("github.issue")}
    assert [r["status"] for r in runner.report if r["thinker"] == "news.facts"] == ["done"]  # it ran on the new input
    assert [n.id for n in board.notes("news.facts")] == [first.id]


def test_a_large_change_is_named_with_its_size_and_the_hotspot_files_it_touched(shop_config, board, tmp_path):
    small = [change(600 + i, days_before(HEAD, 2 + i)) for i in range(30)]
    large = change(900, "2026-10-01T10:00:00Z", files=400, modules=("billing", "orders"), paths=(HOT, "README.md"))
    hot = Snapshots(findings={"head": [("hotspot", "OrderService", HOT, 1)]})
    p = facts(shop_config, board, Repo(changes=[*small, large]), hot)
    candidate, = candidates(p, "large-change")
    # one change is the unit of the Engineer: the CTO meets it through the merges without an approval (docs/adr/0333)
    assert (candidate["tier"], candidate["unusual"], candidate["roles"]) == (2, True, ["engineer"])
    # the 99th percentile of 30 changes with 3 files and one with 400 lies between them
    assert candidate["title"] == ("1 merged change touched 281 file paths or more; 99 of 100 changes of the last 90 "
                                  "days touched fewer")
    assert candidate["facts"] == [
        "Pull request #900 changed 400 file paths in 2 modules; touched 1 of the 1 ranked hotspot file",
        "A renamed file counts as two file paths"]
    entry, = candidate["entries"]
    assert (entry["ref"], entry["files"], entry["modules"]) == ("pr:900", 400, ["billing", "orders"])
    assert board.get(entry["note"]).kind == "change"
    touched, = candidates(p, "hotspot-change")
    assert (touched["title"], touched["value"], touched["of"]) == (
        "1 of 31 merged changes touched a hotspot file", 1, 31)
    assert touched["entries"][0]["detail"] == "Touched 1 hotspot file: OrderService.java"
    # the ranking is cut per detector: its size is named as what it is, never as the number of hotspots
    assert touched["facts"] == ["Hotspot files are the 1 file of a ranked hotspot finding",
                                "1 change touched OrderService.java"]
    assert candidates(p, "findings") == []  # t0 has no ranking, so nothing is called new

    few = Board(tmp_path / "few.sqlite")  # 29 changes in the 90 days are no basis for "large"
    try:
        assert candidates(facts(shop_config, few, Repo(changes=[*small[:28], large]), hot), "large-change") == []
    finally:
        few.close()


def test_the_change_that_is_the_earlier_commit_is_not_merged_since_that_commit(shop_config, board, tmp_path):
    stamped = "2026-10-05T10:00:01Z"  # GitHub stamps a squash merge one second after the date of its commit
    changes = [change(1, stamped, modules=("billing",), commit="from"), change(2, "2026-10-05T12:00:00Z")]
    pulls = [pull(1, "2026-10-01T09:00:00Z", merged=stamped, approved=False),
             pull(2, "2026-10-05T11:00:00Z", merged="2026-10-05T12:00:00Z", approved=False)]
    p = facts(one_day(shop_config, tmp_path), board, Repo(changes=changes, pulls=pulls),
              Charts(loc={"billing": 5, "orders": 7}))
    assert (p["window"]["events_from"], p["window"]["changes"]) == (PREV, 1)
    merged = figure(p, "merged_changes")
    assert (merged["value"], merged["hint"]) == (1, "1 change merged since 5 Oct 2026")
    assert p["coverage"]["compared"] == ["1 merged change"]
    assert {m["module"]: m["changes"] for m in p["landed"]} == {"billing": 0, "orders": 1}
    # its pull request was merged with it, before the window
    reviews = figure(p, "unapproved_merges")
    assert (reviews["value"], reviews["of"]) == (1, 1)
    assert [e["ref"] for e in candidates(p, "review")[0]["entries"]] == ["pr:2"]

    # a pull request merged with a merge commit: the change holds the commits of its branch, and the earlier
    # commit is the merge commit the pull request names
    cfg = one_day(shop_config, tmp_path / "merge")
    earlier = GitRepo(cfg.repo_path()).rev_parse("main~1")
    pulls[0] = {**pulls[0], "merge_commit_sha": earlier}
    other = Board(tmp_path / "merge.sqlite")
    try:
        p = facts(cfg, other, Repo(changes=[change(1, stamped), change(2, "2026-10-05T12:00:00Z")], pulls=pulls))
        assert (p["window"]["changes"], figure(p, "unapproved_merges")["of"]) == (1, 1)
    finally:
        other.close()


def test_a_commit_with_more_files_than_its_note_holds_is_read_to_the_end(shop_config, board):
    late = f"{JAVA}/orders/Late.java"
    small = [change(600 + i, days_before(HEAD, 2 + i)) for i in range(30)]
    # the note of the commit holds README.md, its attachment the two hotspot files
    large = change(900, "2026-10-01T10:00:00Z", files=400, paths=("README.md",), rest=[HOT, late])
    hot = Snapshots(findings={"head": [("hotspot", "OrderService", HOT, 1), ("hotspot", "Late", late, 2)]})
    tables = Charts(files={HOT: (0.9, 5, 3), late: (0.8, 4, 2), "README.md": (0.1, 1, 1)})
    p = facts(shop_config, board, Repo(changes=[*small, large]), hot, tables)
    assert candidates(p, "large-change")[0]["facts"][0] == (
        "Pull request #900 changed 400 file paths in 1 module; touched 2 of the 2 ranked hotspot files")
    touched, = candidates(p, "hotspot-change")
    assert touched["entries"][0]["detail"] == "Touched 2 hotspot files: Late.java and OrderService.java"
    assert {f["path"]: f["touched"] for f in p["files"]} == {HOT: True, late: True, "README.md": True}


def test_a_cut_commit_without_the_attached_rest_is_read_from_the_clone(shop_config, board):
    # the commit of the newer snapshot, stored with no file: its files come from git, as in history.churn
    head = GitRepo(shop_config.repo_path()).rev_parse("main")
    changed = [path for path, _added, _deleted in GitRepo(shop_config.repo_path()).commit_stats(head)]
    assert changed
    hot = Snapshots(findings={"head": [("hotspot", "first", changed[0], 1)]})
    p = facts(shop_config, board, Repo(changes=[change(1, HEAD, commit="to", rest=[])]), hot)
    touched, = candidates(p, "hotspot-change")
    assert touched["title"] == "1 of 1 merged change touched a hotspot file"


def test_usual_is_null_with_short_history_and_a_median_per_day_with_enough(shop_config, board, tmp_path):
    cfg = one_day(shop_config, tmp_path)
    inside = [change(700 + i, "2026-10-05T12:00:00Z") for i in range(4)]
    bugs = [issue(800 + i, "2026-10-06T09:00:00Z") for i in range(3)]
    short = Repo(changes=[change(1, days_before(PREV, 10)), *inside], issues=[issue(2, days_before(PREV, 10)), *bugs])
    p = facts(cfg, board, short)
    merged = figure(p, "merged_changes")
    assert (merged["value"], merged["usual"], merged["state"]) == (4, None, "none")
    assert (figure(p, "bug_reports")["usual"], candidates(p, "bug-reports")[0]["unusual"]) == (None, False)

    enough = Board(tmp_path / "enough.sqlite")
    try:
        daily = [change(100 + day, days_before(PREV, day)) for day in range(1, 21)]  # one a day for 20 days
        old = [issue(100 + day, days_before(PREV, day)) for day in range(2, 31, 2)]  # a bug every second day
        p = facts(cfg, enough, Repo(changes=[*daily, *inside], issues=[*old, *bugs]))
        merged = figure(p, "merged_changes")
        assert merged["usual"] == {"value": 1, "of": None, "basis": "median per day, 20 days before"}
        assert merged["state"] == "same"  # four on a usual day of one, and still never marked
        reports = figure(p, "bug_reports")
        assert reports["usual"] == {"value": 0.5, "of": None, "basis": "median per day, 30 days before"}
        assert reports["state"] == "watch"  # three in the window, at most one on each of the 30 days before
        candidate, = candidates(p, "bug-reports")
        assert candidate["unusual"] and candidate["usual"] == reports["usual"]
        assert candidate["facts"][1] == "0.5 issues a day is usual (median per day, 30 days before)"
    finally:
        enough.close()


def test_merges_without_an_approval_are_counted_among_the_judged_ones_largest_change_first(shop_config, board):
    pulls = [pull(41, "2026-01-01T10:00:00Z", merged="2026-01-10T10:00:00Z", approved=False),
             pull(42, "2026-01-01T10:00:00Z", merged="2026-01-11T10:00:00Z", approved=False),
             pull(43, "2026-01-01T10:00:00Z", merged="2026-01-12T10:00:00Z", approved=True),
             pull(44, "2026-01-01T10:00:00Z", merged="2026-01-13T10:00:00Z"),  # reviews not fetched for this one
             pull(45, "2025-01-01T10:00:00Z", merged="2025-01-10T10:00:00Z", approved=False)]  # before the window
    changes = [change(41, "2026-01-10T10:00:00Z", files=2), change(42, "2026-01-11T10:00:00Z", files=9)]
    p = facts(shop_config, board, Repo(changes=changes, pulls=pulls))
    reviews = figure(p, "unapproved_merges")
    assert (reviews["value"], reviews["of"], reviews["label"]) == (2, 3, "Merged without an approval")
    candidate, = candidates(p, "review")
    assert (candidate["tier"], candidate["roles"]) == (3, ["cto"])
    assert [(e["ref"], e["files"], e["detail"]) for e in candidate["entries"]] == [
        ("pr:42", 9, "Merged without an approval; 9 file paths changed"),
        ("pr:41", 2, "Merged without an approval; 2 file paths changed")]
    assert p["coverage"]["not_covered"] == ["production", "CI results"]


def test_the_review_sentence_names_the_days_that_were_judged_not_the_whole_window(shop_config, board):
    # the fetch reads approvals for the pull requests of the last 60 days only: the older ones have none
    old = [pull(50 + i, "2025-06-01T10:00:00Z", merged=f"2025-06-{10 + i}T10:00:00Z") for i in range(5)]
    judged = [pull(71, "2026-09-01T10:00:00Z", merged="2026-09-12T10:00:00Z", approved=False),
              pull(72, "2026-09-01T10:00:00Z", merged="2026-09-20T10:00:00Z", approved=True),
              pull(73, "2026-09-01T10:00:00Z", merged="2026-10-01T10:00:00Z", approved=True)]
    p = facts(shop_config, board, Repo(changes=[change(1, "2026-01-10T10:00:00Z")], pulls=[*old, *judged]))
    reviews = figure(p, "unapproved_merges")
    assert (reviews["value"], reviews["of"]) == (1, 3)
    assert reviews["hint"] == "1 of 3 pull requests merged since 12 Sep 2026 had no approval before the merge"
    assert candidates(p, "review")[0]["facts"] == [reviews["hint"]]


def test_decision_drafts_are_a_standing_candidate_sorted_by_confidence_then_date(shop_config, board):
    drafts = [("d-old", "Split billing", "2025-06-01", 0.4), ("d-new", "Split orders", "2026-06-01", 0.4),
              ("d-sure", "Keep shared small", "2025-01-01", 0.9), ("d-open", "Move the client", "2026-09-01", None)]
    p = facts(shop_config, board, Repo(changes=[change(1, "2026-01-10T10:00:00Z")], drafts=drafts))
    candidate, = candidates(p, "decision")
    assert (candidate["tier"], candidate["unusual"], candidate["roles"]) == (4, False, ["cto", "engineer"])
    assert candidate["title"] == "4 decisions were derived from the changes and are not confirmed"
    assert [e["ref"] for e in candidate["entries"]] == ["adr:d-sure", "adr:d-new", "adr:d-old", "adr:d-open"]
    assert candidate["facts"][0] == "Draft of 2025-01-01: Keep shared small"


def test_findings_are_new_or_gone_by_key_without_capped_detectors_and_cycles(shop_config, board):
    cfg = shop_config.model_copy(update={"limits": {**shop_config.limits, "max_candidates_per_detector": 3}})
    findings = {
        "t0": [("duplicates", "a", "A.java", 1), ("duplicates", "old", "Old.java", 2), ("hotspot", "w", "W.java", 6),
               ("hotspot", "x", "X.java", 3), ("hotspot", "y", "Y.java", 4), ("cycle.module", "m|n", "M.java", 5)],
        "head": [("duplicates", "a", "A.java", 2), ("hub", "new", "New.java", 1),
                 ("hotspot", "z", "Z.java", 3), ("cycle.module", "m|n|o", "M.java", 4)]}

    class HeadOnly(Snapshots):  # a writer without findings at t0, as the scanner import: its finding is not "new"
        id = "stub.head_only"

    p = facts(cfg, board, Repo(changes=[change(1, "2026-01-10T10:00:00Z")]), Snapshots(findings=findings),
              HeadOnly(findings={"head": [("scanner", "cve", "pom.xml", 9)]}))
    candidate, = candidates(p, "findings")
    assert (candidate["tier"], candidate["roles"], candidate["unusual"], candidate["value"]) == (3, ["engineer"], True, 1)
    assert candidate["title"] == "1 finding is new since 10 Feb 2025, 1 is gone"
    assert [(e["ref"], e["labels"], e["detail"], e["modules"]) for e in candidate["entries"]] == [
        ("file:New.java", ["hub"], "New; rank 1 now", ["orders"]),
        ("file:Old.java", ["duplicates"], "Gone; it was rank 2 on 10 Feb 2025", ["orders"])]
    assert candidate["facts"] == ["2 detectors compared: duplicates, hub",
                                  "Not compared, at the limit of 3 findings per detector: hotspot"]


def test_findings_of_detector_rules_are_held_against_the_cap_per_rule(shop_config, board):
    # detector.rules writes up to the cap per rule: three findings of two rules are below the cap of three
    cfg = shop_config.model_copy(update={"limits": {**shop_config.limits, "max_candidates_per_detector": 3}})

    def broken(rule_id, source, target, rank):
        return "rule_violation", f"{rule_id}|{source}|{target}", f"{source}.java", rank

    findings = {"t0": [broken("api", "a", "b", 1), broken("api", "c", "d", 2), broken("core", "e", "f", 3)],
                "head": [broken("api", "a", "b", 1), broken("core", "e", "f", 2), broken("core", "g", "h", 3),
                         *(broken("big", f"x{i}", "y", 4 + i) for i in range(3))]}  # big sits at its cap at head
    p = facts(cfg, board, Repo(changes=[change(1, "2026-01-10T10:00:00Z")]), Snapshots(findings=findings))
    candidate, = candidates(p, "findings")
    assert candidate["title"] == "1 finding is new since 10 Feb 2025, 1 is gone"
    assert [(e["ref"], e["detail"]) for e in candidate["entries"]] == [
        ("file:g.java", "New; rank 3 now"), ("file:c.java", "Gone; it was rank 2 on 10 Feb 2025")]
    assert candidate["facts"] == [
        "1 detector compared: rule_violation",
        "Not compared, at the limit of 3 findings per detector and rule: rule_violation for the rule big"]


def test_structure_names_cycles_and_dependencies_and_never_the_number_of_references(shop_config, board):
    items = [
        ("new_usage", "New usage: a uses b", {"src": "a", "dst": "b", "weight_after": 7}, ["a", "b"]),
        ("cycle_added", "Module cycle grew to 3 modules: c joined", {"modules": ["a", "b", "c"], "joined": ["c"]},
         ["a", "b", "c"]),
        ("cycle_merged", "2 module cycles merged into one of 4 modules",
         {"modules": ["a", "b", "c", "d"], "modules_before": [["a", "b"], ["c", "d"]], "joined": []}, ["a", "b", "c", "d"]),
        ("edge_weight", "a uses b more: 2 to 9 references", {"src": "a", "dst": "b", "weight_before": 2,
                                                             "weight_after": 9}, ["a", "b"]),
        ("edge_removed", "x no longer uses y", {"src": "x", "dst": "y", "weight_before": 3}, ["x", "y"]),
        ("cycle_removed", "Module cycle of 3 modules lost z", {"modules": ["x", "y", "z"], "left": ["z"]},
         ["x", "y", "z"]),
        ("api_removed", "Endpoint removed: GET /api/old", {"method": "GET", "path": "/api/old", "handler": "old",
                                                           "file": "Old.java", "line": 3}, ["orders"]),
        ("api_changed", "Endpoint moved: GET /api/moved", {"method": "GET", "path": "/api/moved", "handler": "",
                                                           "file": "New.java", "line": None}, ["orders"])]
    p = facts(shop_config, board, Repo(changes=[change(1, "2026-01-10T10:00:00Z")]), Drift(items))
    worse, better = candidates(p, "structure")
    assert (worse["tier"], worse["direction"], worse["unusual"], worse["value"]) == (1, "worse", True, None)
    assert worse["title"] == ("Since 10 Feb 2025: 1 new dependency between modules, 1 module joined a dependency "
                              "cycle and 1 merge of dependency cycles")
    assert worse["facts"] == ["2 dependency cycles merged into one of 4 modules",
                              "c joined a dependency cycle that now has 3 modules",
                              "a uses b now; it did not on 10 Feb 2025"]
    assert [e["ref"] for e in worse["entries"]] == ["module:a", "module:c", "module:a"]
    assert (better["tier"], better["direction"], better["unusual"]) == (4, "better", False)
    assert better["title"] == ("Since 10 Feb 2025: 1 dependency between modules is gone and 1 module left a "
                               "dependency cycle")
    assert better["facts"] == ["z left a dependency cycle", "x no longer uses y"]
    endpoints, = candidates(p, "endpoints")
    assert endpoints["title"] == "0 endpoints added, 1 removed and 1 moved since 10 Feb 2025"
    assert [(e["ref"], e["detail"]) for e in endpoints["entries"]] == [
        ("endpoint:GET /api/old", "Handler old in Old.java"), ("endpoint:GET /api/moved", "")]
    texts = [text for c in p["candidates"] for text in [c["title"], *c["facts"]]]
    assert not any("reference" in text for text in texts)
    assert [(c["tier"], c["type"]) for c in p["candidates"]] == [(1, "structure"), (3, "endpoints"), (4, "structure")]


def test_the_lines_hold_the_relative_snapshots_of_the_last_days_and_the_newest(shop_config, board, tmp_path):
    def metrics(edges, sizes, rate):
        return {"repo.module_edges": (edges, {}), "repo.file_cycle_count": (1, {}), "repo.files": (19, {}),
                "repo.cycle_count": (len(sizes), {"sizes": sizes}), "repo.modules": (8, {}),
                "repo.resolution_rate": (rate, {})}

    stub = Snapshots(metrics={"prev": metrics(10, [2], 0.97), "head": metrics(11, [3], 0.987)})
    p = facts(one_day(shop_config, tmp_path), board, Repo(changes=[change(1, "2026-10-05T11:00:00Z")]), stub)
    assert p["lines"] == {
        "repo.module_edges": [{"date": "2026-10-05", "label": "prev", "value": 10},
                              {"date": "2026-10-06", "label": "head", "value": 11}],
        "repo.file_cycle_count": [{"date": "2026-10-05", "label": "prev", "value": 1},
                                  {"date": "2026-10-06", "label": "head", "value": 1}],
        "modules_in_cycle": [{"date": "2026-10-05", "label": "prev", "value": 2},
                             {"date": "2026-10-06", "label": "head", "value": 3}],
        "repo.files": [{"date": "2026-10-05", "label": "prev", "value": 19},
                       {"date": "2026-10-06", "label": "head", "value": 19}]}
    assert p["known"] == ["3 of 8 modules sit in a dependency cycle (2 of 8 on 5 Oct 2026)"]
    assert p["coverage"]["compared"] == ["1 merged change", "98% of imports resolved"]
    # no rule break is new, so the first key figure is the modules in a cycle, with the line of the last days
    assert p["figures"][0] == {
        "id": "modules_in_cycle", "label": "Modules in a dependency cycle", "value": 3, "of": 8, "unit": "modules",
        "usual": None, "state": "watch", "hint": "2 of 8 modules on 5 Oct 2026",
        "series": [{"date": "2026-10-05", "value": 2}, {"date": "2026-10-06", "value": 3}]}


def _cycle_stub(new_break: bool) -> Snapshots:
    def metrics(sizes):
        return {"repo.cycle_count": (len(sizes), {"sizes": sizes}), "repo.modules": (8, {})}

    old = rule(("inventory", "shared"))
    new = rule(("inventory", "shared"), ("orders", "billing")) if new_break else old
    return Snapshots(rules={"prev": {"api": old}, "head": {"api": new}},
                     metrics={"prev": metrics([3]), "head": metrics([2])})


def test_a_new_rule_break_keeps_the_first_key_figure(shop_config, board, tmp_path):
    p = facts(one_day(shop_config, tmp_path), board, Repo(changes=[change(1, "2026-10-05T11:00:00Z")]),
              _cycle_stub(new_break=True))
    assert (p["figures"][0]["id"], p["figures"][0]["value"]) == ("rule_breaks", 1)


def test_without_a_new_rule_break_fewer_modules_in_a_cycle_are_better(shop_config, board, tmp_path):
    p = facts(one_day(shop_config, tmp_path), board, Repo(changes=[change(1, "2026-10-05T11:00:00Z")]),
              _cycle_stub(new_break=False))
    first = p["figures"][0]
    assert (first["id"], first["value"], first["of"], first["state"], first["hint"]) == (
        "modules_in_cycle", 2, 8, "better", "3 of 8 modules on 5 Oct 2026")


def test_line_frames_are_relative_snapshots_at_most_15_days_before_the_newest():
    def snapshot(label, date, relative):
        frame = Frame("snapshot", f"snap:{label}", label, commit=label, date=date)
        frame.relative = relative
        return frame

    frames = [snapshot("d30", "2026-10-20T00:00:00Z", True), snapshot("day", "2026-11-12T12:00:00Z", True),
              snapshot("quarter", "2026-11-20T12:00:00Z", False), snapshot("prev", "2026-11-26T22:00:00Z", True),
              snapshot("head", "2026-11-27T12:00:00Z", False)]
    ctx = SimpleNamespace(snapshot_frames=lambda: frames)
    assert [f.label for f in news_facts._line_frames(ctx)] == ["day", "prev", "head"]


def test_only_a_key_pair_that_ends_at_the_newest_snapshot_gets_a_note(shop_config, board):
    cfg = shop_config.model_copy(update={
        "snapshots": [SnapshotConfig(label="t0", before="2025-03-01"), SnapshotConfig(label="mid", before="2026-01-01"),
                      SnapshotConfig(label="head", ref="main")],
        "compare": [["t0", "head"], ["t0", "mid"], ["mid", "head"]]})
    runner = run(cfg, board, Repo(changes=[change(1, "2026-01-10T10:00:00Z")]), NewsFacts())
    assert {n.payload["compare"]: n.payload["window"]["to_label"] for n in board.notes("news.facts")} == {
        "t0": "head", "mid": "head"}
    lines = {r["frame"]: r["notes"] for r in runner.report if r["thinker"] == "news.facts"}
    assert lines == {"t0..head": 1, "t0..mid": 0, "mid..head": 1}


def test_the_same_input_gives_the_same_note_on_a_second_board_and_a_second_run_does_nothing(shop_config, board, tmp_path):
    def thinkers():
        rules = {"t0": {"api": rule(("billing", "orders"))}, "head": {"api": rule(("orders", "billing"))}}
        return (Repo(changes=[change(1, "2026-01-10T10:00:00Z"), change(2, "2026-02-10T10:00:00Z")],
                     pulls=[pull(2, "2026-02-01T10:00:00Z", merged="2026-02-10T10:00:00Z", approved=False)],
                     issues=[issue(9, "2026-03-01T10:00:00Z")], markers=[(2, "claude", "2026-02-10T10:00:00Z")]),
                Snapshots(rules=rules), NewsFacts())

    run(shop_config, board, *thinkers())
    first, = board.notes("news.facts")
    second = Board(tmp_path / "second.sqlite")
    try:
        run(shop_config, second, *reversed(thinkers()))
        assert [n.id for n in second.notes("news.facts")] == [first.id]
        assert sorted(r.dst for r in second.outgoing(first.id, "derived_from")) == sorted(
            r.dst for r in board.outgoing(first.id, "derived_from"))
    finally:
        second.close()
    from checky.llm.gateway import FakeGateway
    from checky.runner.runner import Runner

    again = Runner(shop_config, board, thinkers=list(thinkers()), gateway=FakeGateway(), log=lambda _: None)
    assert again.run() == [] and [n.id for n in board.notes("news.facts")] == [first.id]


# ---- the rules of "usual" ----


def test_no_reference_without_14_days_of_history_or_with_less_history_than_the_window():
    day = Window(at("2026-11-26T22:00:00Z"), at("2026-11-27T20:00:00Z"))
    assert reference(day, None) is None
    assert reference(day, at("2026-11-13T22:00:01Z")) is None  # one second short of 14 days
    assert len(reference(day, at("2026-11-12T22:00:00Z")).days) == 14
    days = reference(day, at("2025-01-01T00:00:00Z")).days  # the 30 UTC days before the day of the start
    assert (len(days), days[0].isoformat(), days[-1].isoformat()) == (30, "2026-10-27", "2026-11-25")
    month = Window(at("2026-10-28T00:00:00Z"), at("2026-11-27T00:00:00Z"))
    assert reference(month, at("2026-10-01T00:00:00Z")) is None  # 27 days of history for a window of 30
    before = reference(month, at("2026-09-01T00:00:00Z"))
    assert (before.span, before.basis) == (Window(at("2026-09-28T00:00:00Z"), month.start), "the 30 days before")


def test_a_count_of_a_short_window_is_unusual_at_the_95th_percentile_and_three():
    window = Window(at("2026-11-26T22:00:00Z"), at("2026-11-27T20:00:00Z"))
    history = at("2026-01-01T00:00:00Z")
    quiet = [at(f"2026-11-{day:02d}T12:00:00Z") for day in (3, 10, 17)]  # one on three of the 30 days

    def inside(n):
        return [at("2026-11-27T08:00:00Z")] * n

    usual, unusual = usual_count(quiet + inside(3), window, history)
    assert usual == {"value": 0, "of": None, "basis": "median per day, 30 days before"} and unusual
    assert not usual_count(quiet + inside(2), window, history)[1]  # two are never a rate
    busy = [at(f"2026-11-{day:02d}T12:00:00Z") for day in range(1, 26) for _ in range(4)]  # four a day
    usual, unusual = usual_count(busy + inside(3), window, history)
    assert usual["value"] == 4 and not unusual
    assert usual_count(busy + inside(4), window, history)[1]
    assert usual_count(quiet + inside(9), window, None) == (None, False)


def test_a_count_of_a_long_window_is_unusual_at_one_and_a_half_times_and_five_more():
    window = Window(at("2026-10-28T00:00:00Z"), at("2026-11-27T00:00:00Z"))
    history = at("2026-01-01T00:00:00Z")

    def events(before, inside):
        return [at("2026-10-10T00:00:00Z")] * before + [at("2026-11-10T00:00:00Z")] * inside

    assert usual_count(events(10, 15), window, history) == ({"value": 10, "of": None, "basis": "the 30 days before"}, True)
    assert not usual_count(events(10, 14), window, history)[1]  # less than one and a half times
    assert not usual_count(events(2, 6), window, history)[1]  # three times as many, but only four more
    assert usual_count(events(0, 5), window, history)[1]


def test_a_share_is_unusual_with_eight_items_twice_the_usual_share_and_ten_points_more():
    window = Window(at("2026-10-28T00:00:00Z"), at("2026-11-27T00:00:00Z"))
    history = at("2026-01-01T00:00:00Z")

    def shares(part, total, value, of):
        before, inside = at("2026-10-10T00:00:00Z"), at("2026-11-10T00:00:00Z")
        return usual_share([before] * part + [inside] * value, [before] * total + [inside] * of, window, history)

    assert shares(10, 100, 3, 10) == ({"value": 10, "of": 100, "basis": "the 30 days before"}, True)  # 10% to 30%
    assert not shares(10, 100, 3, 7)[1]  # seven items
    assert not shares(20, 100, 3, 10)[1]  # 20% to 30%: ten points, not twice
    assert not shares(4, 100, 13, 100)[1]  # 4% to 13%: three times, nine points
    assert shares(4, 100, 14, 100)[1]
    assert shares(0, 0, 5, 10) == (None, False)  # nothing to compare with


def test_the_series_has_one_point_per_day_for_the_14_days_up_to_the_last_event():
    points = series([at("2026-11-27T23:59:59Z"), at("2026-11-14T00:00:00Z"), at("2026-11-13T23:59:59Z")],
                    at("2026-11-27T20:00:00Z"))
    assert len(points) == 14 and points[0] == {"date": "2026-11-14", "value": 1}
    assert points[-1] == {"date": "2026-11-27", "value": 1} and sum(point["value"] for point in points) == 2


# ---- data for the map of changes and the file chart ----

JAVA = "server/src/main/java/com/example/shop"


class Charts(Thinker):
    """At the newest snapshot: lines of code per module, and the file tables as path -> (hotspot, commits,
    complexity)."""

    id, level, stage, frame = "stub.charts", 2, 2, "snapshot"
    consumes = needs("git.commit")
    produces = ("metric.value",)

    def __init__(self, loc=None, files=None):
        self.loc, self.files = loc or {}, files or {}

    def run(self, ctx):
        if ctx.frame.label != "head":
            return
        seed = ctx.inputs("git.commit")[:1]
        for module, lines in sorted(self.loc.items()):
            ctx.emit(ctx.note("metric.value", f"Lines of {module}.", [subject("module", module)],
                              {"metric": "module.loc", "scope": "module", "value": lines}), sources=seed)
        for position, metric in enumerate(("file.hotspot", "file.churn_12m", "file.complexity")):
            rows = {path: values[position] for path, values in self.files.items()}
            ctx.emit(ctx.note("metric.value", f"{metric} at head.", [subject("repo", ctx.repo.name)],
                              {"metric": metric, "scope": "file_table", "value": len(rows)},
                              attachment={"rows": rows}), sources=seed)


def test_the_example_gives_the_chart_data_from_the_metrics_of_the_newer_snapshot(shop_board):
    board, runner = shop_board
    pair = next(f for f in runner.frames if f.type == "pair")
    head = f"snap:{pair.commit[:12]}"
    note, = board.notes("news.facts")
    p = note.payload
    metrics = board.notes("metric.value", frames=[head])
    inside = [n.payload for n in board.notes("change") if n.payload["merged_at"] > T0]
    assert len(inside) == p["window"]["changes"]

    loc = {n.subject[0]["ref"]: n.payload["value"] for n in metrics if n.payload["metric"] == "module.loc"}
    assert len(loc) == 8 and [(m["module"], m["loc"]) for m in p["landed"]] == sorted(loc.items())
    assert {m["module"]: m["changes"] for m in p["landed"]} == {
        module: sum(module in change["modules"] for change in inside) for module in loc}
    assert sum(m["changes"] for m in p["landed"]) > 0
    # the three modules of the new rule breaks are the three of the new dependencies and the new cycle
    assert {m["module"]: m["news"] for m in p["landed"] if m["news"]} == dict.fromkeys(
        ("billing", "notifications", "orders"), ["rule-break", "structure"])

    tables = {n.payload["metric"]: board.attachment(n)["rows"] for n in metrics if n.payload["scope"] == "file_table"}
    assert [f["path"] for f in p["files"]] == sorted(tables["file.hotspot"])  # fewer than 300 production files
    assert all(set(f) == {"path", "module", "commits", "complexity", "hotspot", "touched"} for f in p["files"])
    assert all((f["commits"], f["complexity"]) == (tables["file.churn_12m"][f["path"]],
                                                   tables["file.complexity"][f["path"]]) for f in p["files"])
    ranks = {n.subject[0]["ref"]: n.payload["rank"] for n in board.notes("finding.ranked", frames=[head])
             if n.payload["detector"] == "hotspot"}
    assert HOT in ranks and {f["path"]: f["hotspot"] for f in p["files"] if f["hotspot"] is not None} == ranks
    commits = {n.payload["sha"]: {f["path"] for f in n.payload["files"]} for n in board.notes("git.commit")}
    touched = {path for change in inside for sha in change["commits"] for path in commits[sha]}
    assert {f["path"] for f in p["files"] if f["touched"]} == touched & set(tables["file.hotspot"])
    assert 0 < sum(f["touched"] for f in p["files"]) < len(p["files"])
    assert {f["path"]: f["module"] for f in p["files"]}[HOT] == "orders"


def test_the_map_of_changes_counts_changes_per_module_and_marks_only_news_that_is_not_better(shop_config, board):
    rules = {"t0": {"api": rule(("billing", "orders"))}, "head": {"api": rule(("inventory", "shared"))}}
    items = [("new_usage", "New usage: orders uses shared", {"src": "orders", "dst": "shared", "weight_after": 2},
              ["orders", "shared"]),
             ("cycle_added", "Module cycle grew to 3 modules: inventory joined",
              {"modules": ["billing", "inventory", "notifications"], "joined": ["inventory"]},
              ["billing", "inventory", "notifications"]),
             ("edge_removed", "notifications no longer uses billing",
              {"src": "notifications", "dst": "billing", "weight_before": 3}, ["notifications", "billing"])]
    changes = [change(1, "2026-01-10T10:00:00Z", modules=("orders", "billing", "removed")),  # "removed" is no module at head
               change(2, "2026-02-10T10:00:00Z", modules=("orders", "orders")),  # one change counts once per module
               change(3, "2025-01-10T10:00:00Z", modules=("shared",))]  # merged before the window
    loc = {"shared": 6, "orders": 545, "notifications": 9, "inventory": 118, "billing": 155}
    p = facts(shop_config, board, Repo(changes=changes), Snapshots(rules=rules), Drift(items), Charts(loc=loc))
    assert [(c["type"], c["direction"]) for c in p["candidates"]] == [
        ("rule-break", "worse"), ("structure", "worse"), ("rule-break", "better"), ("structure", "better")]
    # of the structure the map marks the module that joined the cycle and the module that uses another one newly,
    # not the two modules that were in the cycle before and not the module that is used
    assert p["landed"] == [
        {"module": "billing", "loc": 155, "changes": 1, "news": []},  # its rule break and a dependency are gone
        {"module": "inventory", "loc": 118, "changes": 0, "news": ["rule-break", "structure"]},
        {"module": "notifications", "loc": 9, "changes": 0, "news": []},
        {"module": "orders", "loc": 545, "changes": 2, "news": ["structure"]},
        {"module": "shared", "loc": 6, "changes": 0, "news": ["rule-break"]}]
    # the entries still name every module, so the page of a module finds what is about it
    assert candidates(p, "structure")[0]["modules"] == ["billing", "inventory", "notifications", "orders", "shared"]
    assert p["files"] == []  # no file tables at the newer snapshot


def test_the_file_chart_holds_the_300_files_with_the_highest_hotspot_value_and_every_ranked_hotspot(shop_config, board):
    def path(number: int) -> str:
        return f"{JAVA}/orders/F{number:03d}.java"

    # the hotspot value falls with the number; the last three files share one value
    files = {path(i): (round(1 - min(i, 298) / 1000, 4), 400 - i, 2 * i) for i in range(301)}
    files["build.gradle"] = (0.9995, 12, 1)  # the second highest value, and a file of no module
    hot = Snapshots(findings={"head": [("hotspot", "F000", path(0), 1), ("hotspot", "F300", path(300), 7),
                                       ("duplicates", "F299", path(299), 2)]})
    changes = [change(1, "2026-01-10T10:00:00Z", paths=(path(0), path(299), "build.gradle")),
               change(2, "2025-01-10T10:00:00Z", paths=(path(1),))]  # merged before the window
    p = facts(shop_config, board, Repo(changes=changes), hot, Charts(files=files))
    by_path = {f["path"]: f for f in p["files"]}
    assert list(by_path) == sorted(by_path) and len(by_path) == 301
    # 300 by value: build.gradle, F000 to F297, and of the three equal ones the first by path. F300 is a ranked hotspot
    assert set(files) - set(by_path) == {path(299)}
    assert by_path[path(0)] == {"path": path(0), "module": "orders", "commits": 400, "complexity": 0, "hotspot": 1,
                                "touched": True}
    assert by_path[path(1)] == {"path": path(1), "module": "orders", "commits": 399, "complexity": 2, "hotspot": None,
                                "touched": False}
    assert by_path[path(300)] == {"path": path(300), "module": "orders", "commits": 100, "complexity": 600,
                                  "hotspot": 7, "touched": False}
    assert by_path["build.gradle"] == {"path": "build.gradle", "module": None, "commits": 12, "complexity": 1,
                                       "hotspot": None, "touched": True}
    assert p["landed"] == []  # no module metrics at the newer snapshot


def test_the_chart_data_is_not_sent_to_the_model_and_its_numbers_are_not_known_numbers(shop_board):
    board, _runner = shop_board
    note, = board.notes("news.facts")
    assert note.payload["landed"] and note.payload["files"]
    persona = next(n for n in board.notes("persona") if n.payload["persona_id"] == "cto")
    sent = briefing_today.request(persona, note, briefing_today.role_candidates(note, "cto"), [])
    assert set(sent) == {"role", "compare", "window", "figures", "candidates", "known", "coverage"}
    # a number that only the chart data holds must not pass the number check of the briefing
    note.payload = {**note.payload, "landed": [{"module": "orders", "loc": 987654, "changes": 876543, "news": []}],
                    "files": [{"path": "A.java", "module": None, "commits": 765432, "complexity": 654321,
                               "hotspot": 543210, "touched": False}]}
    known, _dates = briefing_today.known(briefing_today.as_sent([note]))
    assert not known & {987654.0, 876543.0, 765432.0, 654321.0, 543210.0}
    assert float(note.payload["window"]["changes"]) in known


SHALLOWER = {"id": "depth", "label": "Review depth", "reading": "Getting shallower", "flag": "look",
             "sentence": "Merges without an approval rose from 12% to 31%, and review threads fell from 2.4 to 1.1.",
             "question": "Is a review still expected before a merge?", "signals": ["share_without_approval"]}
WARMER = {"id": "tone", "label": "Tone", "reading": "Warmer", "flag": "good",
          "sentence": "The share of warm comments rose from 20% to 34%.", "question": "", "signals": ["share_warm"]}
STEADY = {"id": "spread", "label": "Review spread", "reading": "Steady", "flag": "none",
          "sentence": "The three signals stayed level.", "question": "", "signals": []}


class Harmony(Thinker):
    """One team.harmony note with the given themes. ``pull_requests`` stands for what moves with every merged
    pull request: the counts of the running quarter and the end of the window."""

    id, type, level, frame = "stub.harmony", "feeder", 2, "repo"
    produces = ("persona", "team.harmony")

    def __init__(self, themes, pull_requests=40, quarter="2026-Q3"):
        self.themes, self.pull_requests, self.quarter = themes, pull_requests, quarter

    def fingerprint(self, ctx):
        return [self.themes, self.pull_requests, self.quarter]

    def run(self, ctx):
        root = ctx.emit(ctx.note("persona", "Persona cto.", [subject("persona", "cto")],
                                 {"persona_id": "cto", "title": "CTO", "implicit_question": "What do I raise?"}))
        signal = {"id": "share_without_approval", "label": "Merged without an approval", "group": "collaboration",
                  "unit": "share", "latest": {"quarter": self.quarter, "value": 0.31, "n": 40}, "baseline": 0.12,
                  "movement": "up"}
        ctx.emit(ctx.note("team.harmony", f"Team harmony in {self.quarter or 'no quarter'}.",
                          [subject("repo", ctx.repo.name)],
                          {"window_from": "2023-01-01", "window_to": f"2026-10-0{self.pull_requests % 9 + 1}T10:00:00Z",
                           "coverage": {"pull_requests": self.pull_requests}, "signals": [signal],
                           "themes": self.themes, "headline": "One thing is going well, one to look at."}),
                 sources=[root])


def test_the_flagged_themes_of_team_harmony_are_a_standing_candidate_for_the_cto(shop_config, board):
    p = facts(shop_config, board, Repo(changes=[change(1, "2026-01-10T10:00:00Z")]),
              Harmony([STEADY, SHALLOWER, WARMER]))
    candidate, = candidates(p, "team")
    assert (candidate["tier"], candidate["unusual"], candidate["direction"], candidate["roles"]) == (
        4, False, "neutral", ["cto"])
    assert candidate["title"] == "How the team worked together in 2026-Q3: One thing is going well, one to look at."
    # the words of the note, and no theme without a flag
    assert candidate["facts"] == [SHALLOWER["sentence"], WARMER["sentence"]]
    assert [(e["ref"], e["note"], e["title"], e["flag"], e["question"]) for e in candidate["entries"]] == [
        ("team:depth", None, "Review depth: Getting shallower", "look", SHALLOWER["question"]),
        ("team:tone", None, "Tone: Warmer", "good", "")]
    assert briefing_today.role_candidates(SimpleNamespace(payload=p), "engineer") == [
        c for c in p["candidates"] if c["type"] != "team"]


def test_team_harmony_without_a_flag_or_without_a_full_quarter_is_no_candidate(shop_config, board, tmp_path):
    only = Repo(changes=[change(1, "2026-01-10T10:00:00Z")])
    assert candidates(facts(shop_config, board, only, Harmony([STEADY])), "team") == []
    other = Board(tmp_path / "other.sqlite")
    assert candidates(facts(shop_config, other, only, Harmony([SHALLOWER], quarter=None)), "team") == []
    other.close()


def test_a_harmony_note_that_only_counts_more_pull_requests_leaves_the_facts_as_they_are(shop_config, board):
    only = Repo(changes=[change(1, "2026-01-10T10:00:00Z")])
    run(shop_config, board, only, Harmony([SHALLOWER]), NewsFacts())
    first, = board.notes("news.facts")
    harmony, = board.notes("team.harmony")
    run(shop_config, board, only, Harmony([SHALLOWER], pull_requests=41), NewsFacts())
    again, = board.notes("news.facts")
    assert board.notes("team.harmony")[0].id != harmony.id  # the note of the team is another one
    assert again.id == first.id  # and the facts are not: briefing.today has nothing new to ask about
