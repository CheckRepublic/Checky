"""link.change: one note per change as the team saw it, a pull request with its commits or a lone commit.

A commit belongs to a pull request when its merge first brings it to the default branch, or when its subject
names a merged or uncached pull request. A reference to an issue or an unmerged pull request
keeps the commit as its own change. Pull requests, issues, CI
runs and releases are optional: a clone alone gives changes from the commit messages.

What the fields mean:
- title, labels and intent come from the pull request when it is on the board, else from the
  first commit. intent is the title plus the start of the text, without HTML comments and
  checklist lines.
- issue_numbers: numbers after a closing keyword ("Fixes #12") in the text, plain "#12" when 12 is
  an issue on the board, and issues on the board whose text names the pull request.
- external_refs: ticket keys of another tracker in title and text, for example "KAFKA-1234".
- merged_at: the merge date of the pull request, else the date of the last commit.
- ci: runs whose head commit is one of the commits. failed counts the conclusion "failure".
- release: the first release published at or after merged_at. This is a comparison of dates.
  It does not check that the tag contains the commit.

See docs/adr/0060.
"""

from __future__ import annotations

import re
import subprocess
from bisect import bisect_left
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from checky.board.model import Note, subject
from checky.runner.manifest import RunContext, Thinker, needs, optional
from checky.sources import short

INTENT_BODY = 600  # characters of the text that follow the title
MAX_SUBJECT_MODULES = 5
_PR_SUFFIX = re.compile(r"\s*\(#\d+\)\s*$")
_CLOSES = re.compile(r"\b(?:fix(?:e[sd])?|close[sd]?|resolve[sd]?)\s*:?\s+#(\d+)\b", re.IGNORECASE)
_NUMBER = re.compile(r"(?<![\w/&])#(\d+)\b")
_EXTERNAL = re.compile(r"(?<![\w-])([A-Z][A-Z0-9]+-\d+)(?![\w-])")
_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
_CHECKLIST = re.compile(r"^\s*[-*]\s*\[[ xX]\].*$", re.MULTILINE)
_HEADING = re.compile(r"^#{1,6}\s+(.*)$")
# Upper-case names with a number that are no tickets. These are the frequent ones in the three repos.
NOT_A_TICKET = frozenset({"UTF", "SHA", "ISO", "JDK", "GPT", "CWE", "PR"})


def iso_utc(value: str) -> str:
    """An ISO date as UTC with "Z". A value that cannot be read comes back unchanged."""
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return value
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def intent_of(title: str, body: str) -> str:
    """The title and the first INTENT_BODY characters of the text, on one line.

    HTML comments and checklist lines are dropped, and so is a heading with no text under it
    (pull request templates leave many of those). A heading with text becomes "Heading: text".
    """
    kept: list[str] = []
    heading = ""
    for line in _CHECKLIST.sub("", _COMMENT.sub("", body)).splitlines():
        line = line.strip()
        found = _HEADING.match(line)
        if found:
            heading = found.group(1).strip().rstrip(":")
        elif line:
            if heading:
                kept.append(f"{heading}:")
                heading = ""
            kept.append(line)
    text = " ".join(" ".join(kept).split())[:INTENT_BODY].rstrip()
    title = " ".join(title.split())
    if not text:
        return title
    return f"{title.rstrip('.')}. {text}"


def external_refs(text: str) -> list[str]:
    found = {ref for ref in _EXTERNAL.findall(text) if ref.rsplit("-", 1)[0] not in NOT_A_TICKET}
    return sorted(found, key=lambda ref: (ref.rsplit("-", 1)[0], int(ref.rsplit("-", 1)[1])))


def changed_paths(clone: Path, sha: str) -> list[str]:
    """Full paths for a commit whose note stores only the first page."""
    out = subprocess.run(
        ["git", "-C", str(clone), "show", "--name-only", "--no-renames", "--format=", "-z", sha, "--"],
        check=True, capture_output=True, timeout=300,
    ).stdout.decode("utf-8", errors="replace")
    return out.rstrip("\0").split("\0") if out else []


class LinkChange(Thinker):
    id = "link.change"
    version = "1.3.0"
    type = "deterministic"
    level = 1
    stage = 3
    frame = "repo"
    consumes = needs("git.commit") + optional("github.pull_request", "github.issue", "ci.run", "deploy.event")
    produces = ("change",)

    def fingerprint(self, ctx: RunContext) -> Any:
        return {"head": ctx.git.rev_parse(ctx.repo.default_ref),
                "modules": [pattern.model_dump() for pattern in ctx.repo.modules]}

    def run(self, ctx: RunContext) -> None:
        pulls = {n.payload["number"]: n for n in ctx.inputs("github.pull_request")}
        issues = {n.payload["number"]: n for n in ctx.inputs("github.issue")}
        merge_commits = {n.payload["merge_commit_sha"]: number for number, n in pulls.items()
                         if n.payload.get("merge_commit_sha") and n.payload.get("merged_at")}
        named_by_issue: dict[int, list[int]] = {}  # pull request number -> issues whose text names it
        for number in sorted(issues):
            p = issues[number].payload
            for named in sorted({int(m) for m in _NUMBER.findall(f"{p.get('title', '')}\n{p.get('body', '')}")}):
                named_by_issue.setdefault(named, []).append(number)
        ci: dict[str, list[int]] = {}  # head sha -> [runs, failed]
        for run in ctx.inputs("ci.run"):
            counts = ci.setdefault(run.payload["head_sha"], [0, 0])
            counts[0] += 1
            counts[1] += run.payload["conclusion"] == "failure"
        releases = sorted((iso_utc(n.payload["created_at"]), n.payload["name"]) for n in ctx.inputs("deploy.event")
                          if n.payload["type"] == "release")
        release_dates = [date for date, _name in releases]

        commits = ctx.inputs("git.commit")
        commit_shas = {c.payload["sha"] for c in commits}
        introduced: dict[str, int] = {}
        # An inner pull request gets its own commits before a roll-up merge can claim them.
        ordered_merges = sorted(merge_commits.items(),
                                key=lambda pair: (iso_utc(pulls[pair[1]].payload["merged_at"]), pair[1]))
        mainline = ctx.git.first_parent_history(ctx.repo.default_ref) if ordered_merges else []
        mainline_shas = set(mainline)
        for sha, number in ordered_merges:
            if sha in commit_shas:
                continue
            exclude = None
            if sha not in mainline_shas:
                if not ctx.git.is_ancestor(sha, mainline[-1]):
                    continue
                # A nested merge can claim only commits new to the default branch at its roll-up.
                enclosing = bisect_left(mainline, True, key=lambda entry: ctx.git.is_ancestor(sha, entry))
                exclude = mainline[enclosing - 1]
            for incoming in ctx.git.merged_commits(sha, exclude=exclude):
                if incoming in commit_shas:
                    introduced.setdefault(incoming, number)

        groups: dict[str, list[Note]] = {}
        for commit in commits:
            p = commit.payload
            number = merge_commits.get(p["sha"]) or introduced.get(p["sha"])
            if number is None and (suffix := p.get("pr_number")) is not None:
                if suffix not in issues and (suffix not in pulls or pulls[suffix].payload.get("merged_at")):
                    number = suffix
            groups.setdefault(f"pr:{number}" if number else f"commit:{p['sha'][:12]}", []).append(commit)

        module_cache: dict[str, str | None] = {}
        with_pr = 0
        changes = []
        for change_id, commits in groups.items():
            commits.sort(key=lambda n: (n.payload["author_date"], n.payload["sha"]))
            number = int(change_id[3:]) if change_id.startswith("pr:") else None
            pull = pulls.get(number) if number else None
            first, last = commits[0].payload, commits[-1].payload
            if pull is not None:
                title, body = pull.payload["title"], pull.payload.get("body", "")
            else:
                title, body = _PR_SUFFIX.sub("", first["subject"]) if number else first["subject"], first.get("body", "")
            merged_at = iso_utc((pull.payload.get("merged_at") if pull is not None else None) or last["author_date"])
            text = f"{title}\n{body}"
            linked = {int(m) for m in _CLOSES.findall(text) if int(m) not in pulls}
            linked.update(int(m) for m in _NUMBER.findall(text) if int(m) in issues)
            linked.update(named_by_issue.get(number, []) if number else [])
            suffix = first.get("pr_number") if number is None else None
            if suffix in issues:
                linked.add(suffix)
            linked.discard(number)
            related_pull = pull or pulls.get(suffix)

            touched: dict[str, int] = {}  # module -> changed files
            paths: set[str] = set()
            for commit in commits:
                p = commit.payload
                stored = p["files"]
                names = (changed_paths(ctx.git.path, p["sha"]) if p.get("n_files", 0) > len(stored)
                         else [file["path"] for file in stored])
                for path in names:
                    if path in paths:
                        continue
                    paths.add(path)
                    if path not in module_cache:
                        module_cache[path] = ctx.repo.module_of(path)[0]
                    if module_cache[path]:
                        touched[module_cache[path]] = touched.get(module_cache[path], 0) + 1
            files = len(paths)
            ci_shas = {c.payload["sha"] for c in commits}
            if pull is not None and (merge_sha := pull.payload.get("merge_commit_sha")):
                ci_shas.add(merge_sha)
            runs = [ci[sha] for sha in ci_shas if sha in ci]
            at = bisect_left(release_dates, merged_at)
            authors = sorted({c.payload["author_name"] for c in commits})
            payload: dict[str, Any] = {
                "change_id": change_id, "title": title, "pr_number": number,
                "issue_numbers": sorted(linked), "external_refs": external_refs(text),
                "commits": [c.payload["sha"] for c in commits], "authors": authors, "merged_at": merged_at,
                "labels": sorted(pull.payload.get("labels", [])) if pull is not None else [],
                "intent": intent_of(title, body), "files": files, "modules": sorted(touched),
                "ci": {"runs": sum(r[0] for r in runs), "failed": sum(r[1] for r in runs)},
                "release": releases[at][1] if at < len(releases) else None,
            }
            main_modules = sorted(touched, key=lambda m: (-touched[m], m))[:MAX_SUBJECT_MODULES]
            ref = subject("pr", str(number)) if number else subject("commit", first["sha"])
            where = f" in {', '.join(main_modules)}" if main_modules else ""
            more = f" and {len(touched) - len(main_modules)} more modules" if len(touched) > len(main_modules) else ""
            by = f"{', '.join(authors[:3])}{' and others' if len(authors) > 3 else ''}"
            size = f"{files} file{'s' if files != 1 else ''}{where}{more}"
            if number:
                summary = (f"Pull request #{number} \"{short(title)}\" by {by} was merged on {merged_at[:10]}: "
                           f"{len(commits)} commit{'s' if len(commits) != 1 else ''}, {size}.")
            else:
                summary = f"Commit {first['sha'][:10]} \"{short(title)}\" by {by} on {merged_at[:10]}: {size}."
            related = ([related_pull] if related_pull is not None else []) + [issues[i] for i in sorted(linked) if i in issues]
            changes.append((merged_at, change_id, summary, [ref, *(subject("module", m) for m in main_modules)],
                            payload, commits, related))
            with_pr += number is not None
        for merged_at, _change_id, summary, subjects, payload, commits, related in sorted(changes, key=lambda c: c[:2]):
            note = ctx.emit(ctx.note("change", summary, subjects, payload, valid_from=merged_at), sources=commits)
            if note is not None:
                for target in [*related, *commits]:
                    ctx.relate(note, target, "relates_to")
        ctx.log(f"{len(changes)} changes: {with_pr} with a pull request number, {len(changes) - with_pr} lone commits")
