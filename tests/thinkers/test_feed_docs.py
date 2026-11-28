"""feed.docs: documented decisions and API description files."""

from __future__ import annotations

import json
import subprocess

import pytest

from checky.config import RepoConfig
from checky.gitrepo import GitRepo
from checky.thinkers.feed_docs import (
    first_commit_date,
    is_decision_path,
    normalise_status,
    parse_decision,
    parse_spec,
)
from conftest import run_pipeline
from fixtures.build_fixture import build_fixture, fixture_config_dict

ADR_PATH = "docs/adr/0001-modules-talk-through-api.md"


def feed(cfg, tmp_path, name="b.sqlite"):
    return run_pipeline(cfg, tmp_path / name, only={"feed.docs"})


def test_documented_decision(shop_config, tmp_path):
    board, runner = feed(shop_config, tmp_path)
    assert runner.report[0]["status"] == "done"
    (adr,) = board.notes("adr")
    assert adr.level == 0 and adr.status == "active" and adr.valid_from == "2024-06-03T00:00:00Z"
    assert {(s["type"], s["ref"]) for s in adr.subject} == {("adr", "0001-modules-talk-through-api"), ("file", ADR_PATH)}
    p = adr.payload
    assert (p["adr_id"], p["origin"], p["adr_status"], p["date"], p["path"]) == (
        "0001-modules-talk-through-api", "documented", "accepted", "2024-06-03", ADR_PATH)
    assert p["title"] == "Modules talk through their api package"
    assert p["context"].startswith("The shop has several modules.")
    assert "api, domain and dto" in p["decision"]
    assert p["consequences"] == "Services stay private to their module."
    head = runner.frames[-1]
    assert adr.locator["commit"] == head.commit and adr.locator["path"] == ADR_PATH
    assert adr.locator["start"] == 1 and adr.locator["end"] > 10
    assert adr.locator["url"] == f"https://github.com/example/shop/blob/{head.commit}/{ADR_PATH}"


def test_documented_decision_preserves_timestamp_in_the_note(tmp_path):
    repo = build_fixture(tmp_path)
    timestamp = "2026-06-28T19:21:06Z"
    path = repo / ADR_PATH
    path.write_text(path.read_text().replace("Date: 2024-06-03", f"Date: {timestamp}"))
    subprocess.run(["git", "-C", str(repo), "commit", "-qam", "Set the decision time"], check=True)
    cfg = RepoConfig.model_validate(fixture_config_dict(repo, tmp_path / "cache"))
    board, _ = feed(cfg, tmp_path)
    adr, = board.notes("adr")
    assert (adr.payload["date"], adr.valid_from) == (timestamp, timestamp)
    board.close()


def commit_at_head(repo, *command, message):
    subprocess.run(["git", "-C", str(repo), *command], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-qam", message], check=True)


def test_a_decision_the_team_removed_is_read_from_the_last_snapshot_that_holds_it(tmp_path):
    repo = build_fixture(tmp_path)
    commit_at_head(repo, "rm", "-q", ADR_PATH, message="Drop the decision record")
    cfg = RepoConfig.model_validate(fixture_config_dict(repo, tmp_path / "cache"))
    board, runner = feed(cfg, tmp_path)
    (adr,) = board.notes("adr")
    t0 = next(f for f in runner.frames if f.label == "t0")
    assert (adr.payload["adr_status"], adr.payload["removed_after"], adr.status) == ("superseded", "t0", "superseded")
    assert adr.locator["commit"] == t0.commit and adr.payload["decision"]
    assert adr.summary.endswith("removed from the repo between t0 and head.")
    board.close()


def test_a_moved_decision_file_is_no_removed_decision(tmp_path):
    repo = build_fixture(tmp_path)
    (repo / "docs/decisions").mkdir()
    moved = "docs/decisions/0001-modules-talk-through-api.md"
    commit_at_head(repo, "mv", ADR_PATH, moved, message="Move the decision records")
    cfg = RepoConfig.model_validate(fixture_config_dict(repo, tmp_path / "cache"))
    board, _ = feed(cfg, tmp_path)
    (adr,) = board.notes("adr")
    assert (adr.payload["path"], adr.payload["adr_status"], adr.payload.get("removed_after")) == (moved, "accepted", None)
    board.close()


def test_a_renamed_decision_file_is_no_removed_decision_and_a_removed_proposal_stays_a_proposal(tmp_path):
    repo = build_fixture(tmp_path)
    renamed = "docs/adr/0007-modules-talk-through-their-api-package.md"  # another number, another name
    commit_at_head(repo, "mv", ADR_PATH, renamed, message="Renumber the decision records")
    cfg = RepoConfig.model_validate(fixture_config_dict(repo, tmp_path / "cache"))
    board, _ = feed(cfg, tmp_path)
    (adr,) = board.notes("adr")
    assert (adr.payload["path"], adr.payload["adr_status"], adr.payload.get("removed_after")) == (renamed, "accepted", None)
    board.close()

    # a proposal that was dropped never held: it stays proposed, with the snapshot that still shows it
    other = build_fixture(tmp_path / "second")
    path = other / ADR_PATH
    path.write_text(path.read_text().replace("Accepted", "Proposed"))
    commit_at_head(other, "add", "-A", message="Only a proposal")
    proposal = subprocess.run(["git", "-C", str(other), "rev-parse", "HEAD"], check=True, capture_output=True,
                              text=True).stdout.strip()
    commit_at_head(other, "rm", "-q", ADR_PATH, message="Drop the proposal")
    config = fixture_config_dict(other, tmp_path / "cache2")
    config["snapshots"] = [{"label": "t0", "commit": proposal}, {"label": "head", "ref": "main"}]
    board, _ = feed(RepoConfig.model_validate(config), tmp_path, "c.sqlite")
    (adr,) = board.notes("adr")
    assert (adr.payload["adr_status"], adr.payload["removed_after"]) == ("proposed", "t0")
    board.close()


@pytest.mark.parametrize("text, expected", [
    ("---\ndate: 2026-06-28T21:21:06+02:00\n---\n", "2026-06-28T19:21:06Z"),
    ("## Date\n\n**2026-06-28T19:21:06.250000Z**\n", "2026-06-28T19:21:06.250000Z"),
])
def test_parse_timestamp_from_front_matter_and_date_heading(text, expected):
    assert parse_decision(text, "decision")["date"] == expected


def test_api_description_at_each_snapshot(shop_config, tmp_path):
    board, runner = feed(shop_config, tmp_path)
    specs = board.notes("api.spec")
    snaps = [f for f in runner.frames if f.type == "snapshot"]
    assert sorted(s.payload["commit"] for s in specs) == sorted(f.commit for f in snaps) and len(specs) == 2
    for spec in specs:
        frame = next(f for f in snaps if f.commit == spec.payload["commit"])
        assert spec.valid_from == frame.date and spec.level == 0
        assert spec.payload["path"] == "docs/openapi.yaml" and spec.payload["endpoints"] == 2
        assert spec.subject == [{"type": "file", "ref": "docs/openapi.yaml"}]
        assert spec.locator["commit"] == frame.commit and spec.locator["path"] == "docs/openapi.yaml"
        assert board.attachment(spec) == {"endpoints": [
            {"method": "POST", "path": "/api/orders", "operation_id": "createOrder", "line": 10},
            {"method": "GET", "path": "/api/orders/{id}", "operation_id": "getOrder", "line": 7}]}
    assert len({s.id for s in specs}) == 2


def test_same_input_same_ids(shop_config, tmp_path):
    a, _ = feed(shop_config, tmp_path, "a.sqlite")
    b, _ = feed(shop_config, tmp_path, "b.sqlite")
    assert [n.id for n in a.notes("adr")] == [n.id for n in b.notes("adr")]
    assert [n.id for n in a.notes("api.spec")] == [n.id for n in b.notes("api.spec")]


def test_first_commit_date_from_history(shop):
    git = GitRepo(shop["repo"])
    assert first_commit_date(git.path, git.rev_parse("main"), ADR_PATH) == "2024-06-03T09:00:00Z"
    assert first_commit_date(git.path, git.rev_parse("main"), "docs/nothing.md") is None
    git.close()


def test_which_files_are_decisions():
    assert is_decision_path("docs/adr/0001-x.md") and is_decision_path("Docs/ADRs/use-kafka.md")
    assert is_decision_path("a/b/Architecture-Decisions/x/0002.md")
    assert not is_decision_path("docs/adr/README.md") and not is_decision_path("docs/adr/template.md")
    assert not is_decision_path("docs/adr/index.md") and not is_decision_path("docs/adr/0001.txt")
    assert not is_decision_path("docs/readme.md") and not is_decision_path("docs/adrenaline/0001.md")


def test_parse_decision_forms():
    nygard = parse_decision("# 7. Use queues\n\nDate: 2023-02-01\n\n## Status\n\nSuperseded by ADR 9\n\n## Context\n\nc\n\n"
                            "## Decision\n\nd\n\n### Detail\n\nmore\n\n## Consequences\n\nq\n", "0007-use-queues")
    assert (nygard["title"], nygard["status"], nygard["date"]) == ("Use queues", "superseded", "2023-02-01")
    assert (nygard["context"], nygard["consequences"]) == ("c", "q") and nygard["decision"].endswith("more")

    madr = parse_decision("---\nstatus: proposed\ndate: 2022-05-06\n---\n# ADR-0003: Pick a database\n\n"
                          "## Context and Problem Statement\n\nWhich one?\n\n## Decision Drivers\n\nspeed\n\n"
                          "## Decision Outcome\n\nPostgres.\n", "0003")
    assert (madr["title"], madr["status"], madr["date"]) == ("Pick a database", "proposed", "2022-05-06")
    assert (madr["context"], madr["decision"], madr["consequences"]) == ("Which one?", "Postgres.", "")

    free = parse_decision("# Why we use a monorepo\n\nStatus: accepted\n\nWe started with several repos.\n\n"
                          "Then we merged them.\n\nThird paragraph.\n", "monorepo")
    assert free["title"] == "Why we use a monorepo" and free["date"] is None and free["status"] == "accepted"
    assert (free["context"], free["decision"]) == ("We started with several repos.", "Then we merged them.")

    bare = parse_decision("no heading at all", "some-file_name")
    assert bare["title"] == "some file name" and bare["context"] == "no heading at all"


def test_status_words():
    assert [normalise_status(t) for t in ("Accepted", "**Proposed**", "Superseded by [0004]", "Deprecated", "Rejected", "")] == [
        "accepted", "proposed", "superseded", "superseded", "rejected", "accepted"]


def test_only_the_leading_word_sets_the_status():
    assert normalise_status("Accepted. Supersedes 0001") == "accepted"
    assert normalise_status("Accepted. Rejected options below") == "accepted"
    assert normalise_status("Accepted. Superseded in part by 0005") == "accepted"
    assert normalise_status("Supersedes 0001") == "accepted"
    assert normalise_status("**Superseded** by 0004") == "superseded"
    assert normalise_status("**Proposed**") == "proposed"
    assert normalise_status("<strong>Rejected</strong>") == "rejected"


@pytest.mark.parametrize("line, status", [("- [x] Rejected", "rejected"), ("* [ ] Proposed", "proposed")])
def test_status_after_a_markdown_task_marker(line, status):
    assert parse_decision(f"# Use queues\n\n## Status\n\n{line}\n", "queues")["status"] == status


def test_the_checked_entry_of_a_status_list_is_the_status():
    choices = "- [ ] Proposed\n- [ ] Accepted\n- [x] Rejected\n- [ ] Superseded"
    assert parse_decision(f"# Use queues\n\n## Status\n\n{choices}\n", "queues")["status"] == "rejected"
    # a checked task that is no status word does not override the status above it
    done = "Rejected\n\n- [x] Review completed"
    assert parse_decision(f"# Use queues\n\n## Status\n\n{done}\n", "queues")["status"] == "rejected"
    accepted = "- [x] Accepted\n- [ ] Rejected"
    assert parse_decision(f"# Use queues\n\n## Status\n\n{accepted}\n", "queues")["status"] == "accepted"
    # the checked word may stand in Markdown emphasis
    for checked in ("- [x] _Rejected_", "- [x] **Rejected**", "- [x] `Rejected`", "* [X] *Rejected*"):
        emphasis = f"- [ ] Accepted\n{checked}"
        assert parse_decision(f"# Use queues\n\n## Status\n\n{emphasis}\n", "queues")["status"] == "rejected", checked
    # a word that only starts like a status word is none
    longer = "Rejected\n\n- [x] Acceptedness reviewed"
    assert parse_decision(f"# Use queues\n\n## Status\n\n{longer}\n", "queues")["status"] == "rejected"


def test_parse_spec():
    swagger = json.dumps({"swagger": "2.0", "paths": {"/b": {"post": {"operationId": "b"}, "parameters": []},
                                                      "/a": {"get": {}, "delete": {"operationId": "d"}}}}).encode()
    spec = parse_spec(swagger, "api/swagger.json")
    assert spec["version"] == "2.0"
    assert spec["endpoints"] == [{"method": "DELETE", "path": "/a", "operation_id": "d", "line": 1},
                                 {"method": "GET", "path": "/a", "operation_id": "", "line": 1},
                                 {"method": "POST", "path": "/b", "operation_id": "b", "line": 1}]
    # found by its top-level key, not by its name
    assert parse_spec(b"openapi: 3.1.0\npaths: {}\n", "api/shop.yaml") == {"version": "3.1.0", "endpoints": [], "lines": 2}
    assert parse_spec(b'{"name": "x", "version": "1"}', "package.json") is None
    assert parse_spec(b"key: [unclosed", "openapi.yaml") is None
    assert parse_spec(b"- a\n- b\n", "openapi.yaml") is None
