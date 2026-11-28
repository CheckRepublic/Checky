"""link.change on the example repository, and on hand-built commits for the cases the example lacks."""

from __future__ import annotations

import json
import subprocess

import pytest

from checky.board.model import subject
from checky.board.store import Board
from checky.config import RepoConfig
from checky.llm.gateway import FakeGateway
from checky.runner.manifest import Thinker
from checky.runner.runner import Runner
from checky.thinkers.feed_ci import FeedCi
from checky.thinkers.feed_git import FeedGit
from checky.thinkers.feed_github import FeedGithub
from checky.thinkers.link_change import INTENT_BODY, LinkChange, external_refs, intent_of, iso_utc
from fixtures.build_fixture import JAVA, build_fixture, fixture_config_dict
from tests.conftest import run_pipeline


@pytest.fixture(scope="module")
def changes(shop, tmp_path_factory) -> Board:
    cfg = RepoConfig.model_validate(fixture_config_dict(shop["repo"], shop["cache"]))
    board, runner = run_pipeline(cfg, tmp_path_factory.mktemp("changes") / "board.sqlite",
                                 thinkers=[FeedGit(), FeedGithub(), FeedCi(), LinkChange()])
    assert [r for r in runner.report if r["status"] != "done" or r["rejected"]] == []
    return board


def by_id(board: Board) -> dict[str, object]:
    return {n.payload["change_id"]: n for n in board.notes("change")}


def test_pull_request_10_with_its_issue_commit_and_release(changes):
    notes = by_id(changes)
    assert len(notes) == 21 and all(key.startswith("pr:") for key in notes)  # every commit of the example names a pull request
    change = notes["pr:10"]
    commit = next(n for n in changes.notes("git.commit") if n.payload["pr_number"] == 10)
    assert change.payload == {
        "change_id": "pr:10", "title": "Let billing read open orders from the order service", "pr_number": 10,
        "issue_numbers": [100], "external_refs": [], "commits": [commit.payload["sha"]], "authors": ["Ben Berger"],
        "merged_at": "2025-04-07T10:00:00Z", "labels": [],
        "intent": "Let billing read open orders from the order service. Invoices need the current order state.",
        "files": 1, "modules": ["billing"], "ci": {"runs": 0, "failed": 0}, "release": "2.0.0",
    }
    assert change.subject == [subject("pr", "10"), subject("module", "billing")]
    assert (change.level, change.frame, change.valid_from, change.thinker) == (1, "repo", "2025-04-07T10:00:00Z", "link.change")
    assert change.summary == ("Pull request #10 \"Let billing read open orders from the order service\" by Ben Berger "
                              "was merged on 2025-04-07: 1 commit, 1 file in billing.")
    # the cache of the example holds every pull request: title and intent of 10 come from the pull request,
    # and the issue is linked because its text names the pull request
    related = {changes.get(r.dst).kind: changes.get(r.dst) for r in changes.outgoing(change.id, "relates_to")}
    assert set(related) == {"github.pull_request", "github.issue", "git.commit"}
    assert related["github.pull_request"].payload["number"] == 10
    assert related["github.issue"].payload["number"] == 100 and related["git.commit"].id == commit.id
    assert [r.dst for r in changes.outgoing(change.id, "derived_from")] == [commit.id]

    with_pull = notes["pr:8"]
    related = {changes.get(r.dst).kind: changes.get(r.dst) for r in changes.outgoing(with_pull.id, "relates_to")}
    assert set(related) == {"github.pull_request", "git.commit"} and related["github.pull_request"].payload["number"] == 8
    assert with_pull.payload["title"] == "Extend order pricing, step 7" and with_pull.payload["issue_numbers"] == []


def test_ci_runs_and_the_first_release_after_the_merge(changes):
    notes = by_id(changes)
    assert notes["pr:20"].payload["ci"] == {"runs": 1, "failed": 1}  # the one failed run of the example
    assert notes["pr:21"].payload["ci"] == {"runs": 1, "failed": 0}
    assert notes["pr:8"].payload["release"] == "1.0.0"  # published at the time of the merge
    assert notes["pr:21"].payload["release"] == "2.0.0"
    assert notes["pr:22"].payload["release"] is None  # merged after the last release
    first = notes["pr:1"]
    assert first.payload["files"] == 23 and len(first.payload["modules"]) == 8
    # the subject names the five modules with the most changed files
    assert first.subject == [subject("pr", "1"), subject("module", "orders"), subject("module", "billing"),
                             subject("module", "client-orders"), subject("module", "client-shared"),
                             subject("module", "inventory")]
    assert "and 3 more modules" in first.summary


SHAS = {name: (name * 40)[:40] for name in "abcdef"}


def commit(name, subject_line, date, body="", files=(), author="Ada Arslan", pr=None):
    return {"sha": SHAS[name], "author_name": author, "author_key": "k", "author_date": date, "subject": subject_line,
            "body": body, "pr_number": pr, "files": [{"path": p, "added": 1, "deleted": 0} for p in files],
            "n_files": len(files)}


def pull(number, title, body="", merged_at=None, merge_commit=None, labels=()):
    return {"number": number, "title": title, "body": body, "labels": list(labels), "created_at": "2025-01-01T00:00:00Z",
            "merged_at": merged_at, "merge_commit_sha": SHAS[merge_commit] if merge_commit else None}


class Source(Thinker):
    """Hand-built commits, pull requests and issues, as the feeders would write them."""

    id, type, level, frame = "stub.source", "feeder", 0, "repo"
    produces = ("git.commit", "github.pull_request", "github.issue")

    def __init__(self, commits, pulls=(), issues=()):
        self.commits, self.pulls, self.issues = list(commits), list(pulls), list(issues)

    def fingerprint(self, ctx):
        return [self.commits, self.pulls, self.issues]

    def run(self, ctx):
        for c in self.commits:
            ctx.emit(ctx.note("git.commit", f"Commit {c['sha'][:10]}.", [subject("commit", c["sha"])], c,
                              valid_from=c["author_date"], locator={"commit": c["sha"]}))
        for kind, ref, rows in (("github.pull_request", "pr", self.pulls), ("github.issue", "issue", self.issues)):
            for row in rows:
                ctx.emit(ctx.note(kind, f"Item {row['number']}.", [subject(ref, str(row["number"]))], row,
                                  valid_from=row["created_at"], locator={"url": f"https://example.org/{row['number']}"}))


BODY_80 = """<!-- Thanks for the pull request. Describe it below. -->
### Checklist
- [x] I tested the change
- [ ] I updated the docs

### Motivation
The fetcher lost records. Fixes #5 and closes #81, see #6 and #7.
<!-- a second
comment -->
"""


def run_source(shop_config, board, commits, pulls=(), issues=()):
    runner = Runner(shop_config, board, gateway=FakeGateway(), thinkers=[Source(commits, pulls, issues), LinkChange()],
                    log=lambda _m: None)
    assert all(r["status"] == "done" and not r["rejected"] for r in runner.run())
    return by_id(board)


def test_commits_group_by_merge_commit_and_by_the_number_in_the_subject(shop_config, board):
    commits = [
        commit("a", "Part one of the fetcher fix (#80)", "2025-03-01T08:00:00Z", files=[f"{JAVA}/orders/api/A.java"], pr=80),
        commit("b", "Merge the fetcher work", "2025-03-02T09:00:00Z", author="Ben Berger",
               files=[f"{JAVA}/orders/api/A.java", f"{JAVA}/orders/api/B.java", f"{JAVA}/billing/api/C.java", "README.md"]),
        commit("c", "Tidy the build", "2025-03-03T10:00:00Z", body="No change in behaviour.\n\nSigned-off-by: Ada", files=["pom.xml"]),
    ]
    pulls = [pull(80, "Fix the fetcher", BODY_80, merged_at="2025-03-02T11:30:00+02:00", merge_commit="b",
                  labels=["server", "bugfix"]),
             pull(81, "Another pull request", merged_at=None)]
    issues = [{"number": 6, "title": "Fetcher loses records", "body": "", "created_at": "2025-02-01T00:00:00Z"},
              {"number": 9, "title": "Follow-up", "body": "Left over from #80.", "created_at": "2025-03-05T00:00:00Z"}]
    notes = run_source(shop_config, board, commits, pulls, issues)
    assert set(notes) == {"pr:80", "commit:cccccccccccc"}

    change = notes["pr:80"].payload
    assert change["commits"] == [SHAS["a"], SHAS["b"]] and change["authors"] == ["Ada Arslan", "Ben Berger"]
    assert change["title"] == "Fix the fetcher" and change["labels"] == ["bugfix", "server"]
    assert change["merged_at"] == "2025-03-02T09:30:00Z"  # the merge date of the pull request, in UTC
    # 5 follows a closing keyword, 6 is an issue on the board, 9 is an issue that names the pull request.
    # 7 is no issue on the board, 81 is a pull request, 80 is the change itself.
    assert change["issue_numbers"] == [5, 6, 9]
    assert change["intent"] == ("Fix the fetcher. Motivation: The fetcher lost records. Fixes #5 and closes #81, "
                                "see #6 and #7.")
    assert change["files"] == 4 and change["modules"] == ["billing", "orders"]
    assert notes["pr:80"].subject == [subject("pr", "80"), subject("module", "orders"), subject("module", "billing")]
    kinds = sorted(board.get(r.dst).kind for r in board.outgoing(notes["pr:80"].id, "relates_to"))
    assert kinds == ["git.commit", "git.commit", "github.issue", "github.issue", "github.pull_request"]

    lone = notes["commit:cccccccccccc"]
    assert lone.payload["pr_number"] is None and lone.payload["merged_at"] == "2025-03-03T10:00:00Z"
    assert lone.payload["intent"] == "Tidy the build. No change in behaviour. Signed-off-by: Ada"
    assert lone.payload["modules"] == [] and lone.subject == [subject("commit", SHAS["c"])]
    assert lone.summary == "Commit cccccccccc \"Tidy the build\" by Ada Arslan on 2025-03-03: 1 file."
    assert lone.payload["ci"] == {"runs": 0, "failed": 0} and lone.payload["release"] is None


def test_a_clone_alone_gives_changes_with_external_tickets(shop_config, board):
    commits = [commit("d", "KAFKA-1234: Fix the fetcher (#77)", "2025-03-01T08:00:00Z",
                      body="Follows HDFS-1 and HADOOP-9. Reads UTF-8 and checks SHA-256.\n\nReviewers: Ben", pr=77)]
    change = run_source(shop_config, board, commits)["pr:77"]
    assert change.payload["title"] == "KAFKA-1234: Fix the fetcher"
    assert change.payload["external_refs"] == ["HADOOP-9", "HDFS-1", "KAFKA-1234"]
    assert change.payload["pr_number"] == 77 and change.payload["issue_numbers"] == []
    assert [board.get(r.dst).kind for r in board.outgoing(change.id, "relates_to")] == ["git.commit"]


def test_cached_issue_and_unmerged_pull_keep_individual_commits(shop_config, board):
    date = "2025-03-01T08:00:00Z"
    commits = [commit("a", "Fix retry (#42)", date, pr=42),
               commit("b", "Try another fix (#43)", date, pr=43),
               commit("c", "Follow-up (#43)", date, pr=43)]
    issues = [{"number": 42, "title": "Retry issue", "created_at": date}]
    closed = {**pull(43, "Rejected fix", merge_commit="b"), "state": "closed"}
    notes = run_source(shop_config, board, commits, [closed], issues)
    assert set(notes) == {"commit:aaaaaaaaaaaa", "commit:bbbbbbbbbbbb", "commit:cccccccccccc"}
    issue_change, *pull_changes = (notes[key] for key in sorted(notes))
    assert issue_change.payload["issue_numbers"] == [42]
    assert {board.get(r.dst).kind for r in board.outgoing(issue_change.id, "relates_to")} == {
        "git.commit", "github.issue"}
    for change in pull_changes:
        assert change.payload["pr_number"] is None
        assert change.summary.startswith("Commit ") and "was merged" not in change.summary
        related = [board.get(r.dst) for r in board.outgoing(change.id, "relates_to")]
        assert any(n.kind == "github.pull_request" and n.payload["number"] == 43 for n in related)


@pytest.fixture
def local_git(tmp_path):
    repo = build_fixture(tmp_path)

    def git(*args):
        return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()

    return fixture_config_dict(repo, tmp_path / "github-cache"), repo, git


def test_two_parent_merge_groups_incoming_git_commit_notes(local_git, tmp_path):
    data, _repo, git = local_git
    git("switch", "-q", "-c", "feature")
    git("commit", "-q", "--allow-empty", "-m", "Fix retry without a pull request suffix")
    incoming = git("rev-parse", "HEAD")
    git("switch", "-q", "main")
    git("commit", "-q", "--allow-empty", "-m", "Keep this main branch change separate")
    base = git("rev-parse", "HEAD")
    git("merge", "-q", "--no-ff", "-m", "Merge pull request #80", "feature")
    merge = git("rev-parse", "HEAD")
    cached = {**pull(80, "Preserve retry details", merged_at=git("show", "-s", "--format=%cI", merge)),
              "merge_commit_sha": merge}
    cfg = RepoConfig.model_validate(data)
    board, runner = run_pipeline(cfg, tmp_path / "merge.sqlite", thinkers=[FeedGit(), Source([], [cached]), LinkChange()])
    assert [r for r in runner.report if r["status"] != "done" or r["rejected"]] == []
    assert merge not in {n.payload["sha"] for n in board.notes("git.commit")}
    notes = by_id(board)
    assert notes["pr:80"].payload["commits"] == [incoming]
    assert notes["pr:80"].payload["intent"] == "Preserve retry details"
    assert notes[f"commit:{base[:12]}"].payload["commits"] == [base]
    assert f"commit:{incoming[:12]}" not in notes
    board.close()


def test_full_commit_paths_used_for_module_coverage_and_union(local_git, tmp_path):
    data, repo, git = local_git
    for module, files in (("billing", 301), ("orders", 1), ("shared", 1)):
        folder = repo / JAVA / module / "extra"
        folder.mkdir(parents=True)
        for index in range(files):
            (folder / f"F{index:03}.java").touch()
        if module != "shared":
            git("add", "--", str(folder))
    git("commit", "-qm", "Move the production files (#81)")
    first = git("rev-parse", "HEAD")
    (repo / JAVA / "orders/extra/F000.java").write_text("class F000 {}\n")
    git("add", "--", f"{JAVA}/orders/extra/F000.java", f"{JAVA}/shared/extra/F000.java")
    git("commit", "-qm", "Finish the move (#81)")
    board, runner = run_pipeline(RepoConfig.model_validate(data), tmp_path / "files.sqlite", thinkers=[FeedGit(), LinkChange()])
    assert [r for r in runner.report if r["status"] != "done" or r["rejected"]] == []
    truncated = next(n for n in board.notes("git.commit") if n.payload["sha"] == first)
    assert truncated.payload["n_files"] == 302 and len(truncated.payload["files"]) == 300
    change = by_id(board)["pr:81"]
    assert change.payload["files"] == 303
    assert change.payload["modules"] == ["billing", "orders", "shared"]
    board.close()


def test_helpers():
    assert external_refs("Fix KIP-12, KAFKA-9 and KAFKA-10 (not utf-8, v1-2 or A-1b)") == ["KAFKA-9", "KAFKA-10", "KIP-12"]
    assert iso_utc("2025-03-01T01:00:00+02:00") == "2025-02-28T23:00:00Z" and iso_utc("2025-03-01T01:00:00Z") == "2025-03-01T01:00:00Z"
    long = intent_of("Title.", "word " * 400)
    assert long.startswith("Title. word word") and len(long) <= len("Title. ") + INTENT_BODY
    assert intent_of("  Only  a title ", "## Empty heading\n- [ ] box\n") == "Only a title"


def test_two_runs_give_the_same_notes(shop, changes, tmp_path):
    cfg = RepoConfig.model_validate(fixture_config_dict(shop["repo"], shop["cache"]))
    again, _ = run_pipeline(cfg, tmp_path / "again.sqlite", thinkers=[LinkChange(), FeedCi(), FeedGithub(), FeedGit()])
    assert [n.id for n in again.notes("change")] == [n.id for n in changes.notes("change")]
    assert again.relations() == changes.relations()
    again.close()


def test_a_merge_into_a_feature_branch_does_not_claim_default_branch_commits(local_git, tmp_path):
    data, _repo, git = local_git
    git("branch", "feature")
    git("commit", "-q", "--allow-empty", "-m", "Keep retry details (#81)")
    default_commit = git("rev-parse", "HEAD")
    git("switch", "-q", "feature")
    git("commit", "-q", "--allow-empty", "-m", "Make a separate feature change")
    git("merge", "-q", "--no-ff", "-m", "Merge main into feature", "main")
    merge = git("rev-parse", "HEAD")
    cached = {**pull(80, "Update feature", merged_at=git("show", "-s", "--format=%cI", merge)),
              "merge_commit_sha": merge}
    board, runner = run_pipeline(RepoConfig.model_validate(data), tmp_path / "feature.sqlite",
                                 thinkers=[FeedGit(), Source([], [cached]), LinkChange()])
    assert all(r["status"] == "done" and not r["rejected"] for r in runner.report)
    notes = by_id(board)
    assert notes["pr:81"].payload["commits"] == [default_commit]
    assert "pr:80" not in notes
    board.close()


def test_feature_merge_keeps_default_and_nested_pull_request_commits_separate(local_git, tmp_path):
    data, _repo, git = local_git
    git("branch", "feature")
    git("commit", "-q", "--allow-empty", "-m", "Keep retry details (#81)")
    default_commit = git("rev-parse", "HEAD")
    git("switch", "-q", "feature")
    git("commit", "-q", "--allow-empty", "-m", "Make a separate feature change")
    feature_commit = git("rev-parse", "HEAD")
    git("merge", "-q", "--no-ff", "-m", "Merge main into feature", "main")
    sync = git("rev-parse", "HEAD")
    git("switch", "-q", "-c", "nested")
    git("commit", "-q", "--allow-empty", "-m", "Add a test for the feature")
    nested_commit = git("rev-parse", "HEAD")
    git("switch", "-q", "feature")
    git("merge", "-q", "--no-ff", "-m", "Merge the nested pull request", "nested")
    nested = git("rev-parse", "HEAD")
    git("switch", "-q", "main")
    git("merge", "-q", "--no-ff", "-m", "Merge the feature into main", "feature")
    enclosing = git("rev-parse", "HEAD")
    cached = [{**pull(number, title, merged_at=git("show", "-s", "--format=%cI", merge)), "merge_commit_sha": merge}
              for number, title, merge in [(80, "Sync the feature", sync), (82, "Add a test", nested),
                                           (83, "Merge the feature", enclosing)]]

    board, runner = run_pipeline(RepoConfig.model_validate(data), tmp_path / "sync.sqlite",
                                 thinkers=[FeedGit(), Source([], cached), LinkChange()])
    assert all(r["status"] == "done" and not r["rejected"] for r in runner.report)
    notes = by_id(board)
    assert {key: notes[key].payload["commits"] for key in ("pr:81", "pr:82", "pr:83")} == {
        "pr:81": [default_commit], "pr:82": [nested_commit], "pr:83": [feature_commit],
    }
    assert "pr:80" not in notes
    board.close()


def test_changing_the_first_matching_module_pattern_rewrites_changes(shop_config, board):
    source = [commit("a", "Touch billing", "2025-04-07T10:00:00Z", files=[f"{JAVA}/billing/Invoice.java"])]
    pattern = {"pattern": f"{JAVA}/billing/**", "name": "payments"}
    alternative = shop_config.model_copy(deep=True)
    alternative.modules.insert(0, type(alternative.modules[0]).model_validate(pattern))

    (before,) = run_source(shop_config, board, source).values()
    (after,) = run_source(alternative, board, source).values()

    assert before.payload["modules"] == ["billing"]
    assert after.payload["modules"] == ["payments"]
    assert before.payload["commits"] == after.payload["commits"]


def test_ci_runs_on_the_merge_and_the_constituent_commit(local_git, tmp_path):
    data, _repo, git = local_git
    git("switch", "-q", "-c", "feature")
    git("commit", "-q", "--allow-empty", "-m", "Fix retry")
    incoming = git("rev-parse", "HEAD")
    git("switch", "-q", "main")
    git("merge", "-q", "--no-ff", "-m", "Merge pull request #80", "feature")
    merge = git("rev-parse", "HEAD")
    at = git("show", "-s", "--format=%cI", merge)
    cached = {**pull(80, "Fix retry", merged_at=at), "merge_commit_sha": merge}
    cfg = RepoConfig.model_validate(data)
    folder = cfg.cache_path()
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "runs.jsonl").write_text("\n".join(
        json.dumps({"head_sha": sha, "conclusion": conclusion, "run_id": index, "created_at": at})
        for index, (sha, conclusion) in enumerate([(merge, "failure"), (incoming, "success")], 1)
    ))
    board, runner = run_pipeline(cfg, tmp_path / "ci.sqlite",
                                 thinkers=[FeedGit(), Source([], [cached]), FeedCi(), LinkChange()])
    assert all(r["status"] == "done" and not r["rejected"] for r in runner.report)
    merged = by_id(board)["pr:80"]
    assert merged.payload["commits"] == [incoming]
    assert merged.payload["ci"] == {"runs": 2, "failed": 1}
    board.close()
