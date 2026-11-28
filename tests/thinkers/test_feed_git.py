"""feed.git on the example repository: commits, pull request numbers, trailers and the snapshot file trees."""

from __future__ import annotations

import os
import shutil
import subprocess

import pytest

from checky.config import RepoConfig
from checky.thinkers.feed_git import _PR, trailers
from fixtures.build_fixture import AI_TRAILER, fixture_config_dict
from tests.conftest import run_pipeline

STAGE1 = {"feed.git", "feed.config", "parse.treesitter", "resolve.imports"}


@pytest.fixture(scope="module")
def stage1(shop, tmp_path_factory):
    cfg = RepoConfig.model_validate(fixture_config_dict(shop["repo"], shop["cache"]))
    board, runner = run_pipeline(cfg, tmp_path_factory.mktemp("feed_git") / "shop.sqlite", only=STAGE1)
    yield board, runner
    board.close()


def test_one_note_per_commit_with_pr_number(stage1):
    board, _ = stage1
    commits = board.notes("git.commit")
    assert len(commits) == 21
    assert sorted(c.payload["pr_number"] for c in commits) == [*range(1, 9), *range(10, 23)]
    first = next(c for c in commits if c.payload["pr_number"] == 1)
    assert first.payload["subject"] == "Initial structure of the shop (#1)"
    assert first.payload["author_name"] == "Ada Arslan"
    assert first.payload["author_key"] == "cfe00dde46ef9426"  # sha256 of the lower-cased e-mail, first 16 characters
    assert "example.org" not in str(first.payload)
    assert first.valid_from == first.payload["author_date"] == "2024-06-03T09:00:00Z"
    assert {"type": "pr", "ref": "1"} in first.subject and {"type": "commit", "ref": first.payload["sha"]} in first.subject
    assert first.locator == {"commit": first.payload["sha"],
                             "url": f"https://github.com/example/shop/commit/{first.payload['sha']}"}
    assert first.level == 0 and first.frame == "repo"


def test_changed_files_and_trailers(stage1):
    board, _ = stage1
    commits = {c.payload["pr_number"]: c.payload for c in board.notes("git.commit")}
    assert commits[1]["n_files"] == len(commits[1]["files"]) == 23
    billing = commits[10]
    assert billing["files"] == [{"path": "server/src/main/java/com/example/shop/billing/service/InvoiceService.java",
                                 "added": 6, "deleted": 2}]
    assert billing["body"] == "Invoices need the current order state."
    with_trailer = sorted(n for n, c in commits.items() if c["trailers"])
    assert with_trailer == [12, 14, 17, 19]
    assert commits[19]["trailers"] == [AI_TRAILER]
    assert not any(c["is_merge"] for c in commits.values())


def test_pr_number_is_the_last_one_in_the_subject_and_never_from_a_quoted_revert():
    def number(text):
        found = _PR.search(text)
        return int(found.group(1)) if found else None

    assert number("Initial structure of the shop (#1)") == 1
    # Hadoop: the subject goes on after the number
    assert number("HDFS-18039. Fix misleading reconfigure success log (#9002). Contributed by Zhaohui Wang.") == 9002
    assert number("YARN-1 (#11). Follow-up of HADOOP-2 (#12). Contributed by A B.") == 12
    # a quoted revert names the pull request of the commit it reverts
    assert number('Revert "KAFKA-123: Add the thing (#456)"') is None
    assert number('Revert "KAFKA-123: Add the thing (#456)" (#789)') == 789
    assert number("See #12 and issue (12)") is None


def test_trailers_are_read_from_the_end_and_from_by_lines():
    body = "Fix the thing.\n\nCo-authored-by: A <a@x>\n\nMore text here.\n\nReviewers: B <b@x>, C <c@x>\nSigned-off-by: D <d@x>"
    assert trailers(body) == ["Reviewers: B <b@x>, C <c@x>", "Signed-off-by: D <d@x>", "Co-authored-by: A <a@x>"]
    assert trailers("Just text: with a colon in a sentence.\nSecond line.") == []
    assert trailers("") == []


def test_snapshot_notes_sit_in_the_repo_frame_with_roles_and_modules(stage1):
    board, runner = stage1
    snapshots = {n.payload["label"]: n for n in board.notes("repo.snapshot")}
    assert set(snapshots) == {"t0", "head"}
    frames = {f.label: f for f in runner.frames if f.type == "snapshot"}
    for label, note in snapshots.items():
        assert note.frame == "repo" and note.subject == [{"type": "repo", "ref": "shop"}]
        assert note.payload["commit"] == frames[label].commit and note.valid_from == frames[label].date
        assert note.locator["url"].endswith(f"/tree/{frames[label].commit}")
    head = snapshots["head"]
    files = {f["path"]: f for f in board.attachment(head)["files"]}
    assert head.payload["files"] == len(files) == 25
    service = files["server/src/main/java/com/example/shop/orders/service/OrderService.java"]
    assert (service["language"], service["role"], service["module"]) == ("java", "production", "orders")
    assert len(service["blob"]) == 40 and service["size"] > 1000
    test = files["server/src/test/java/com/example/shop/orders/OrderServiceTest.java"]
    assert (test["language"], test["role"], test["module"]) == ("java", "test", None)
    spec = files["client/app/orders/order.component.spec.ts"]
    assert (spec["language"], spec["role"], spec["module"]) == ("typescript", "test", "client-orders")
    component = files["client/app/orders/order.component.ts"]
    assert (component["language"], component["role"], component["module"]) == ("typescript", "production", "client-orders")
    readme = files["README.md"]
    assert (readme["language"], readme["role"], readme["module"]) == (None, "other", None)
    assert head.payload["by_role"] == {"other": 4, "production": 19, "test": 2}
    assert head.payload["by_language"]["java"] == {"files": 15, "bytes": sum(
        f["size"] for f in files.values() if f["language"] == "java"), "production": 14, "test": 1}
    assert snapshots["t0"].payload["files"] == 23


def test_a_new_head_causes_a_new_run(shop, tmp_path):
    repo = tmp_path / "shop"
    shutil.copytree(shop["repo"], repo)
    cfg = RepoConfig.model_validate(fixture_config_dict(repo, shop["cache"]))
    board, runner = run_pipeline(cfg, tmp_path / "board.sqlite", only={"feed.git"})
    assert [r["thinker"] for r in runner.report] == ["feed.git"]
    before = {n.payload["label"]: n.id for n in board.notes("repo.snapshot")}
    board.close()

    board, runner = run_pipeline(cfg, tmp_path / "board.sqlite", only={"feed.git"})
    assert runner.report == []  # same head, same configuration: nothing to do
    board.close()

    (repo / "NOTES.md").write_text("one more file\n", encoding="utf-8")
    env = {**os.environ, "GIT_AUTHOR_DATE": "2026-11-02T10:00:00+0000", "GIT_COMMITTER_DATE": "2026-11-02T10:00:00+0000"}
    subprocess.run(["git", "-C", str(repo), "add", "--", "NOTES.md"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-q", "-m", "Add notes (#23)"], check=True, capture_output=True, env=env)
    board, runner = run_pipeline(cfg, tmp_path / "board.sqlite", only={"feed.git"})
    assert [r["thinker"] for r in runner.report] == ["feed.git"]
    after = {n.payload["label"]: n.id for n in board.notes("repo.snapshot")}
    assert after["t0"] == before["t0"] and after["head"] != before["head"]
    assert len(board.notes("git.commit")) == 22
    board.close()


def test_a_long_commit_message_keeps_what_follows_the_body(shop_config):
    from types import SimpleNamespace

    from checky.board.model import Note
    from checky.gitrepo import LogEntry
    from checky.thinkers.feed_git import MAX_BODY, FeedGit

    def note(kind, summary, subjects, payload, **kw):
        return Note(kind=kind, summary=summary, subject=subjects, payload=payload, **kw)

    credit = "Generated with [Claude Code]"
    entry = LogEntry(sha="a" * 40, parents=["b" * 40], author_name="Ann", author_email="ann@example.org",
                     author_ts=1767225600, subject="Explain the change at length", body="x" * 3300 + "\n\n" + credit)
    payload = FeedGit()._commit_note(SimpleNamespace(note=note, repo=shop_config), entry).payload
    # the body stays at its limit, and the credit after it is not lost
    assert len(payload["body"]) == MAX_BODY and payload["body"] + payload["body_rest"] == entry.body
    assert credit in payload["body_rest"] and credit not in payload["body"]
