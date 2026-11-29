"""history.churn on the example repository: churn, co-change and ownership per snapshot."""

from __future__ import annotations

import os
import subprocess

from checky.config import RepoConfig, SnapshotConfig
from checky.thinkers import history_churn
from tests.thinkers.stage2_support import (
    FEED,
    ORDER,
    ORDER_EXPORT,
    ORDER_SERVICE,
    STOCK_AUDIT,
    STOCK_REPORT,
    clone_with_commit,
    config,
    metric,
    one,
    run_stage2,
)

HISTORY = FEED | {"history.churn"}


def test_three_notes_per_snapshot_with_the_window(shop_board):
    board, runner = shop_board
    for label, commits in (("t0", 8), ("head", 21)):
        churn = one(board, runner, "history.churn", label)
        frame = next(f for f in runner.frames if f.label == label)
        assert churn.level == 1 and churn.subject == [{"type": "repo", "ref": "shop"}]
        assert churn.payload["window_from"] == "2024-01-01T00:00:00Z" and churn.payload["window_to"] == frame.date
        assert churn.payload["commits"] == commits and churn.payload["commit"] == frame.commit
        assert f"{commits} commits" in churn.summary and label in churn.summary
        for kind in ("history.cochange", "history.ownership"):
            other = one(board, runner, kind, label)
            assert other.payload["window_to"] == frame.date
            assert [r.dst for r in board.outgoing(other.id, "derived_from")] == [churn.id]
        # the churn note names every commit of its window as a source
        assert len(board.outgoing(churn.id, "derived_from")) == commits


def test_churn_counts_the_window_and_the_last_twelve_months(shop_board):
    board, runner = shop_board
    at_t0 = board.attachment(one(board, runner, "history.churn", "t0"))["files"]
    at_head = board.attachment(one(board, runner, "history.churn", "head"))["files"]
    assert at_t0[ORDER_SERVICE] | {"added": 0, "deleted": 0} == {
        "commits": 8, "commits_12m": 8, "added": 0, "deleted": 0, "authors": 2, "last_change": "2025-02-10T10:00:00Z"}
    row = at_head[ORDER_SERVICE]
    assert (row["commits"], row["commits_12m"], row["authors"]) == (16, 5, 3)
    assert row["last_change"] == "2026-06-01T10:00:00Z" and row["added"] > 100 and row["deleted"] == 0
    assert STOCK_REPORT not in at_t0 and at_head[STOCK_REPORT]["commits"] == 1
    assert list(at_head) == sorted(at_head)


def test_modules_count_each_commit_once(shop_board):
    board, runner = shop_board
    modules = board.attachment(one(board, runner, "history.churn", "head"))["modules"]
    # the first commit, 15 changes of OrderService and one change of OrderResource
    assert modules["orders"] == {"commits": 17, "commits_12m": 6}
    assert modules["notifications"] == {"commits": 2, "commits_12m": 1}


def test_cochange_pairs_and_share(shop_board):
    board, runner = shop_board
    for label, shared in (("t0", 5), ("head", 13)):
        note = one(board, runner, "history.cochange", label)
        pairs = board.attachment(note)["pairs"]
        assert [STOCK_AUDIT, ORDER_EXPORT, shared, 1.0] in pairs
        assert pairs == sorted(pairs) and all(a < b and count >= 4 for a, b, count, _share in pairs)
        assert note.payload["pairs"] == len(pairs) and note.payload["min_shared"] == 4 and not note.payload["capped"]
    # OrderService changed more often than the export: the share is taken from the smaller side
    head = {(a, b): (count, share) for a, b, count, share in pairs}
    assert head[(ORDER_EXPORT, ORDER_SERVICE)] == (13, 1.0)


def test_large_commits_do_not_count_for_cochange(shop, tmp_path):
    board, runner = run_stage2(config(shop, limits={"cochange_max_files": 10}), tmp_path / "b.sqlite", only=HISTORY)
    note = one(board, runner, "history.cochange", "head")
    pairs = {(a, b): (count, share) for a, b, count, share in board.attachment(note)["pairs"]}
    # the first commit holds every file of the repo and is left out
    assert pairs[(STOCK_AUDIT, ORDER_EXPORT)] == (12, 1.0) and note.payload["max_files"] == 10
    assert "more than 10 files" in note.summary
    board.close()


def test_ownership_names_the_top_author(shop_board):
    board, runner = shop_board
    note = one(board, runner, "history.ownership", "head")
    owner = board.attachment(note)["files"][ORDER_SERVICE]
    assert owner["top_author"] == "Ada Arslan" and owner["authors"] == 3
    assert (owner["top_commits"], owner["commits"], owner["top_share"]) == (14, 16, 0.875)
    assert len(owner["top_author_key"]) == 16 and "@" not in str(owner)
    assert note.payload["authors"] == 3


def test_ownership_summary_counts_only_authors_of_snapshot_files(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    date = "2026-10-20T10:00:00+0000"
    env = {**os.environ, "GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date}

    def git(*args: str, author: str = "Ann") -> None:
        subprocess.run(
            ["git", "-C", str(repo), "-c", f"user.name={author}", "-c", f"user.email={author}@example.org",
             "-c", "commit.gpgsign=false", *args], check=True, env=env,
        )

    git("init", "-q")
    (repo / "Ann.java").write_text("class Ann {}\n")
    git("add", "Ann.java")
    git("commit", "-qm", "Add Ann.java")
    (repo / "Bob.java").write_text("class Bob {}\n")
    git("add", "Bob.java")
    git("commit", "-qm", "Add Bob.java", author="Bob")
    git("update-index", "--force-remove", "Bob.java")
    git("commit", "-qm", "Delete Bob.java", author="Bob")

    cfg = RepoConfig(name="ownership", path=str(repo), snapshots=[SnapshotConfig(label="head")])
    board, runner = run_stage2(cfg, tmp_path / "b.sqlite", only={"feed.git", "history.churn"})
    ownership = one(board, runner, "history.ownership", "head")
    rows = board.attachment(ownership)["files"]
    assert list(rows) == ["Ann.java"] and rows["Ann.java"]["top_author"] == "Ann"
    assert ownership.payload["authors"] == 1
    assert ownership.summary.startswith("At head, 1 authors changed 1 files")
    board.close()


def clone_with_commits(shop, destination, *changes):
    """A clone of the example repo with one more commit per change, a day apart from 2026-10-20 on."""
    subprocess.run(["git", "clone", "-q", str(shop["repo"]), str(destination)], check=True)
    for day, change in enumerate(changes, start=20):
        date = f"2026-10-{day}T10:00:00+0000"

        def git(*args, date=date):
            subprocess.run(["git", "-C", str(destination), "-c", "user.name=Dan Demir", "-c", "user.email=dan@example.org",
                            "-c", "commit.gpgsign=false", *args], check=True,
                           env={**os.environ, "GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date})

        change(git)
        git("commit", "-qm", "Change for a test")
    return destination


def churn_rows(shop, repo, board_file):
    board, runner = run_stage2(config(shop, path=repo), board_file, only=HISTORY)
    files = board.attachment(one(board, runner, "history.churn", "head"))["files"]
    board.close()
    return files


def move_and_edit(repo, old, new):
    """A change that renames a file and adds a line to it."""
    def change(git):
        git("mv", old, new)
        with (repo / new).open("a") as out:
            out.write("// a line more\n")
        git("add", new)
    return change


def edit(repo, path):
    def change(git):
        with (repo / path).open("a") as out:
            out.write("// a line more\n")
        git("add", path)
    return change


def new_file(repo, path):
    def change(git):
        (repo / path).write_text("package com.example.shop.orders.service;\n\nclass OrderExport {}\n")
        git("add", path)
    return change


def test_churn_and_ownership_follow_a_rename_and_cochange_keeps_the_current_path(shop, tmp_path):
    renamed = ORDER_EXPORT.replace("OrderExport", "OrderExporter")
    repo = tmp_path / "repo"
    clone_with_commit(shop, repo, move_and_edit(repo, ORDER_EXPORT, renamed))
    board, runner = run_stage2(config(shop, path=repo), tmp_path / "b.sqlite", only=HISTORY)
    churn = one(board, runner, "history.churn", "head")
    files = board.attachment(churn)["files"]
    before = board.attachment(one(board, runner, "history.churn", "t0"))["files"][ORDER_EXPORT]
    # the 13 commits to the earlier path and the rename, which also changed the file, by Ada, Ben, Cem and Dan
    assert ORDER_EXPORT not in files and files[renamed]["commits"] == 14 and files[renamed]["authors"] == 4
    # four of them and the rename in the twelve months before the new head
    assert files[renamed]["commits_12m"] == 5 and files[renamed]["last_change"] == "2026-10-20T10:00:00Z"
    assert files[renamed]["earlier_paths"] == [ORDER_EXPORT] and files[renamed]["commits_12m_earlier"] == 4
    assert "earlier_paths" not in before and "earlier_paths" not in files[ORDER_SERVICE]
    assert "commits_12m_earlier" not in files[ORDER_SERVICE]
    assert churn.payload["files_with_earlier_paths"] == 1
    assert "(renames are followed: the commits of 1 file include commits at an earlier path)" in churn.summary
    pairs = board.attachment(one(board, runner, "history.cochange", "head"))["pairs"]
    assert not any(ORDER_EXPORT in pair[:2] or renamed in pair[:2] for pair in pairs)
    # ownership counts the same commits as churn: Ada made 11 of the 13 at the earlier path, Dan the rename
    ownership = one(board, runner, "history.ownership", "head")
    owners = board.attachment(ownership)["files"]
    assert ORDER_EXPORT not in owners and ownership.payload["follows_renames"] is True
    assert "in the recorded history (renames are followed); " in ownership.summary
    owner = owners[renamed]
    assert (owner["top_author"], owner["top_commits"], owner["commits"], owner["authors"]) == ("Ada Arslan", 11, 14, 4)
    assert owner["first_change"] == "2024-06-03T09:00:00Z"
    board.close()


def test_ownership_after_a_rename_is_independent_of_merge_parent_order(shop, tmp_path):
    renamed = ORDER_EXPORT.replace("OrderExport", "OrderExporter")
    repo = clone_with_commit(shop, tmp_path / "repo", lambda git: git("mv", ORDER_EXPORT, renamed))
    date = "2026-10-21T10:00:00+0000"
    env = {**os.environ, "GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date}

    def git(*args):
        return subprocess.check_output(
            ["git", "-C", str(repo), "-c", "user.name=Else Engel", "-c", "user.email=else@example.org",
             "-c", "commit.gpgsign=false", *args], env=env, text=True,
        ).strip()

    rename = git("rev-parse", "HEAD")
    git("checkout", "--quiet", "--detach", f"{rename}^")
    with (repo / ORDER_EXPORT).open("a") as out:
        out.write("// change on the other branch\n")
    git("add", ORDER_EXPORT)
    git("commit", "--quiet", "-m", "Edit the old path")
    edit = git("rev-parse", "HEAD")
    walks, rows, churn = [], [], []
    for i, (first, second) in enumerate(((rename, edit), (edit, rename))):
        merge = git("commit-tree", f"{rename}^{{tree}}", "-p", first, "-p", second, "-m", "Merge the branches")
        git("update-ref", "refs/heads/main", merge)
        log = git("log", "--topo-order", "--no-merges", "--format=%H", merge).splitlines()
        walks.append([sha for sha in log if sha in {rename, edit}])
        board, runner = run_stage2(config(shop, path=repo), tmp_path / f"b{i}.sqlite", only=HISTORY)
        rows.append(board.attachment(one(board, runner, "history.ownership", "head"))["files"][renamed])
        churn.append(board.attachment(one(board, runner, "history.churn", "head"))["files"][renamed])
        assert git("log", "--no-renames", "--no-merges", "--format=%H", merge, "--", renamed) == rename
        board.close()

    assert walks[0] == walks[1][::-1]
    # Churn and ownership follow the rename by the dates of the commits, not by the order of the walk: the 13
    # commits before the rename, which moved the file unchanged. The edit of the earlier path on the other
    # branch is dated after the rename and does not count.
    assert rows[0] == rows[1]
    assert rows[0]["commits"] == 13 and rows[0]["authors"] == 3
    assert rows[0]["top_share"] == 0.8462 and rows[0]["first_change"] == "2024-06-03T09:00:00Z"
    assert churn[0] == churn[1] and churn[0]["commits"] == 13 and churn[0]["earlier_paths"] == [ORDER_EXPORT]


def test_a_rename_and_a_change_of_the_same_second_stay_in_order(shop, tmp_path):
    renamed = ORDER_EXPORT.replace("OrderExport", "OrderExporter")
    date = "2026-10-20T10:00:00+0000"
    for variant in range(4):  # the hashes differ with the message, the order of the two commits must not
        repo = tmp_path / f"repo{variant}"
        subprocess.run(["git", "clone", "-q", str(shop["repo"]), str(repo)], check=True)

        def git(*args, repo=repo):
            subprocess.run(["git", "-C", str(repo), "-c", "user.name=Dan Demir", "-c", "user.email=dan@example.org",
                            "-c", "commit.gpgsign=false", *args], check=True,
                           env={**os.environ, "GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date})

        git("mv", ORDER_EXPORT, renamed)
        git("commit", "-qm", f"Rename, variant {variant}")
        edit(repo, renamed)(git)
        git("commit", "-qm", f"Change, variant {variant}")
        files = churn_rows(shop, repo, tmp_path / f"b{variant}.sqlite")
        # the 13 commits at the earlier path and the change after the rename
        assert files[renamed]["commits"] == 14 and files[renamed]["last_change"] == "2026-10-20T10:00:00Z"


def test_a_renamed_file_is_one_file_of_a_commit(shop, tmp_path):
    repo = tmp_path / "repo"
    moved = {path: path.replace(".java", "Moved.java") for path in (ORDER, STOCK_AUDIT)}

    def change(git):
        for old, new in moved.items():
            move_and_edit(repo, old, new)(git)
        edit(repo, ORDER_SERVICE)(git)

    # two renamed files and one more: five entries in the commit note, three files as git show lists them
    clone_with_commit(shop, repo, change)
    cfg = config(shop, path=repo, limits={"cochange_max_files": 3}, ranking={"thresholds": {"cochange_min_shared": 1}})
    board, runner = run_stage2(cfg, tmp_path / "b.sqlite", only=HISTORY)
    pairs = board.attachment(one(board, runner, "history.cochange", "head"))["pairs"]
    # so the commit is within the limit of three files, and the two moved files changed together once
    assert [*sorted(moved.values()), 1, 1.0] in pairs
    board.close()


def test_a_rename_without_a_change_is_no_commit_of_the_file(shop, tmp_path):
    renamed = ORDER_EXPORT.replace("OrderExport", "OrderExporter")
    repo = clone_with_commit(shop, tmp_path / "repo", lambda git: git("mv", ORDER_EXPORT, renamed))
    files = churn_rows(shop, repo, tmp_path / "b.sqlite")
    # the 13 commits at the earlier path by Ada, Ben and Cem: Dan moved the file and changed nothing in it
    assert files[renamed]["commits"] == 13 and files[renamed]["authors"] == 3
    assert files[renamed]["last_change"] == "2026-06-01T10:00:00Z" and files[renamed]["earlier_paths"] == [ORDER_EXPORT]


def test_churn_follows_a_chain_of_renames(shop, tmp_path):
    second, third = (ORDER_EXPORT.replace("OrderExport", name) for name in ("OrderExporter", "OrderWriter"))
    repo = tmp_path / "repo"
    clone_with_commits(shop, repo, lambda git: git("mv", ORDER_EXPORT, second), edit(repo, second),
                       lambda git: git("mv", second, third))
    files = churn_rows(shop, repo, tmp_path / "b.sqlite")
    assert ORDER_EXPORT not in files and second not in files
    # 13 commits at the first path and one at the second
    assert files[third]["commits"] == 14 and files[third]["earlier_paths"] == [ORDER_EXPORT, second]


def test_churn_follows_a_rename_that_was_undone(shop, tmp_path):
    other = ORDER_EXPORT.replace("OrderExport", "OrderExporter")
    repo = tmp_path / "repo"
    clone_with_commits(shop, repo, lambda git: git("mv", ORDER_EXPORT, other), edit(repo, other),
                       lambda git: git("mv", other, ORDER_EXPORT))
    files = churn_rows(shop, repo, tmp_path / "b.sqlite")
    # every commit once: 13 before the rename and one while the file had the other name
    assert other not in files and files[ORDER_EXPORT]["commits"] == 14
    assert files[ORDER_EXPORT]["earlier_paths"] == [other]


def test_a_new_file_at_the_earlier_path_starts_its_own_history(shop, tmp_path):
    renamed = ORDER_EXPORT.replace("OrderExport", "OrderExporter")
    repo = tmp_path / "repo"
    clone_with_commits(shop, repo, lambda git: git("mv", ORDER_EXPORT, renamed), new_file(repo, ORDER_EXPORT))
    files = churn_rows(shop, repo, tmp_path / "b.sqlite")
    # the file that moved away keeps what happened at the path before the rename
    assert files[renamed]["commits"] == 13 and files[renamed]["earlier_paths"] == [ORDER_EXPORT]
    # the new file has its own commit only: not the 13 before, and not the rename that freed the path
    assert files[ORDER_EXPORT]["commits"] == 1 and "earlier_paths" not in files[ORDER_EXPORT]
    assert files[ORDER_EXPORT]["last_change"] == "2026-10-21T10:00:00Z"


def test_a_new_file_at_the_earlier_path_gets_no_history_of_a_moved_file_that_is_gone(shop, tmp_path):
    renamed = ORDER_EXPORT.replace("OrderExport", "OrderExporter")
    repo = tmp_path / "repo"
    clone_with_commits(shop, repo, lambda git: git("mv", ORDER_EXPORT, renamed), new_file(repo, ORDER_EXPORT),
                       lambda git: git("rm", "-q", renamed))
    files = churn_rows(shop, repo, tmp_path / "b.sqlite")
    # the moved file was deleted later, and its 13 commits at the path are still not those of the new file
    assert renamed not in files and files[ORDER_EXPORT]["commits"] == 1


def test_a_rename_dated_after_the_snapshot_is_followed(shop, tmp_path):
    renamed = ORDER_EXPORT.replace("OrderExport", "OrderExporter")
    repo = tmp_path / "repo"

    def change(git):
        git("mv", ORDER_EXPORT, renamed)
        git("commit", "-qm", "Rename", "--date", "2026-10-25T10:00:00+0000")  # the clock of the author ran ahead
        edit(repo, ORDER_SERVICE)(git)

    files = churn_rows(shop, clone_with_commit(shop, repo, change), tmp_path / "b.sqlite")
    # the rename is an ancestor of head and outside the window: the 13 commits at the earlier path stay with the file
    assert files[renamed]["commits"] == 13 and files[renamed]["earlier_paths"] == [ORDER_EXPORT]


def test_the_commits_of_a_module_follow_its_renamed_files(shop, tmp_path):
    resource = ORDER_SERVICE.replace("service/OrderService", "web/OrderResource")
    renamed = resource.replace("OrderResource", "OrderEndpoint")
    repo = clone_with_commit(shop, tmp_path / "repo", lambda git: git("mv", resource, renamed))
    board, runner = run_stage2(config(shop, path=repo), tmp_path / "b.sqlite", only=HISTORY)
    modules = board.attachment(one(board, runner, "history.churn", "head"))["modules"]
    # The 17 commits from before the rename. One of them changed nothing of the module but the resource at its
    # earlier path, on 2026-09-07: without it the numbers would be 16 and 4.
    assert modules["orders"] == {"commits": 17, "commits_12m": 5}
    board.close()


def test_commit_notes_are_prepared_once_for_all_snapshots(shop, tmp_path, monkeypatch):
    built = []
    original = history_churn.Prepared.__init__

    def counting(self, ctx, notes):
        built.append(len(notes))
        original(self, ctx, notes)

    monkeypatch.setattr(history_churn.Prepared, "__init__", counting)
    history_churn._PREPARED.clear()
    board, runner = run_stage2(config(shop), tmp_path / "b.sqlite", only=HISTORY)
    # t0 sees the commits of its own history and comes first, head adds the later ones to the same list
    assert built == [8] and len(board.notes("history.churn")) == 2
    prepared, = history_churn._PREPARED.values()
    assert len(prepared.commits) == 21
    board.close()


def test_snapshot_before_window_gets_metrics_and_empty_history(shop, tmp_path):
    cfg = config(shop)
    cfg.history_since = "2026-01-01"
    board, runner = run_stage2(cfg, tmp_path / "b.sqlite", only=HISTORY | {"metric.change"})
    churn = one(board, runner, "history.churn", "t0")
    assert churn.payload["commits"] == churn.payload["files"] == 0
    source, = board.outgoing(churn.id, "derived_from")
    assert board.get(source.dst).kind == "repo.snapshot"
    assert board.get(source.dst).payload["commit"] == churn.payload["commit"]
    assert board.attachment(metric(board, runner, "t0", "file.loc"))["rows"][ORDER_SERVICE] > 0
    assert board.attachment(metric(board, runner, "t0", "file.complexity"))["rows"][ORDER_SERVICE] > 0
    assert board.attachment(metric(board, runner, "t0", "file.churn_12m"))["rows"][ORDER_SERVICE] == 0
    board.close()


def test_no_commit_notes_still_give_empty_history_and_code_metrics(shop, tmp_path):
    cfg = config(shop)
    cfg.history_since = "2027-01-01"
    board, runner = run_stage2(cfg, tmp_path / "b.sqlite", only=HISTORY | {"metric.change"})
    assert not board.notes("git.commit")
    for label in ("t0", "head"):
        churn = one(board, runner, "history.churn", label)
        assert churn.payload["commits"] == 0
        assert board.attachment(churn) == {"files": {}, "modules": {}}
        assert board.attachment(one(board, runner, "history.cochange", label)) == {"pairs": []}
        assert board.attachment(one(board, runner, "history.ownership", label)) == {"files": {}}
        assert board.attachment(metric(board, runner, label, "file.loc"))["rows"][ORDER_SERVICE] > 0
        assert board.attachment(metric(board, runner, label, "file.complexity"))["rows"][ORDER_SERVICE] > 0
        assert board.attachment(metric(board, runner, label, "file.churn_12m"))["rows"][ORDER_SERVICE] == 0
    board.close()


def test_large_commit_recovers_stats_for_paths_after_the_first_300(shop, tmp_path):
    paths = [f"first-{i:03}.txt" for i in range(305)]
    repo = tmp_path / "repo"

    def change(git):
        for path in paths:
            (repo / path).write_text("one line\n")
        with (repo / ORDER_SERVICE).open("a") as out:
            out.write("// one more line\n")
        git("add", *paths, ORDER_SERVICE)

    clone_with_commit(shop, repo, change)
    board, runner = run_stage2(config(shop, path=repo), tmp_path / "b.sqlite", only=HISTORY)
    commit = next(note for note in board.notes("git.commit") if note.payload["sha"] == runner.git.rev_parse("HEAD"))
    assert commit.payload["n_files"] == 306 and len(commit.payload["files"]) == 300
    assert all(entry["path"] != ORDER_SERVICE for entry in commit.payload["files"])
    churn = one(board, runner, "history.churn", "head")
    assert churn.payload["cut_commits"] == 1
    rows = board.attachment(churn)["files"]
    assert rows[ORDER_SERVICE]["commits"] == 17 and rows[ORDER_SERVICE]["last_change"] == churn.payload["window_to"]
    assert rows[paths[-1]]["added"] == 1
    board.close()


def test_mailmap_unifies_two_emails_for_ownership(shop, tmp_path):
    repo = tmp_path / "repo"

    def change(git):
        (repo / ".mailmap").write_text("Ada Arslan <ada@example.org> <dan@example.org>\n")
        with (repo / ORDER_SERVICE).open("a") as out:
            out.write("// commit under an alias\n")
        git("add", ".mailmap", ORDER_SERVICE)

    clone_with_commit(shop, repo, change)
    board, runner = run_stage2(config(shop, path=repo), tmp_path / "b.sqlite", only=HISTORY)
    owner = board.attachment(one(board, runner, "history.ownership", "head"))["files"][ORDER_SERVICE]
    assert owner["top_author"] == "Ada Arslan" and owner["top_commits"] == 15 and owner["authors"] == 3
    board.close()


def test_same_name_with_a_different_email_counts_as_one_author(shop, tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    monkeypatch.setenv("GIT_AUTHOR_NAME", "Ada Arslan")
    monkeypatch.setenv("GIT_AUTHOR_EMAIL", "ada-alias@example.org")

    def change(git):
        with (repo / ORDER_SERVICE).open("a") as out:
            out.write("// commit from another address\n")
        git("add", ORDER_SERVICE)

    clone_with_commit(shop, repo, change)
    board, runner = run_stage2(config(shop, path=repo), tmp_path / "b.sqlite", only=HISTORY)
    original_keys = {n.payload["author_key"] for n in board.notes("git.commit") if n.payload["author_name"] == "Ada Arslan"}
    assert len(original_keys) == 2
    churn = board.attachment(one(board, runner, "history.churn", "head"))["files"][ORDER_SERVICE]
    ownership = one(board, runner, "history.ownership", "head")
    owner = board.attachment(ownership)["files"][ORDER_SERVICE]
    assert churn["authors"] == owner["authors"] == ownership.payload["authors"] == 3
    assert owner["top_author"] == "Ada Arslan" and owner["top_commits"] == 15 and owner["commits"] == 17
    assert owner["top_author_key"] == min(original_keys) and "@" not in str(owner)
    board.close()
