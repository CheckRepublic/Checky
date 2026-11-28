"""Turn imported scanner results into grouped findings for the newest snapshot."""

from collections import defaultdict

from checky.board.model import Note, subject
from checky.runner.manifest import RunContext, Thinker, optional

_SEVERITY = {
    "critical": 5, "high": 4, "error": 4, "medium": 3, "moderate": 3, "warning": 3,
    "low": 2, "note": 2, "info": 1, "informational": 1, "none": 0,
}


def _severity(note: Note) -> tuple[int, str]:
    name = note.payload["severity"].strip().lower()
    return _SEVERITY.get(name, 0), name


def _snapshot(ctx: RunContext) -> Note | None:
    notes = ctx.board.notes("repo.snapshot", frames=["repo", ctx.frame.key])
    return next((n for n in reversed(notes) if n.payload["commit"] == ctx.frame.commit), None)


def _is_newest(ctx: RunContext) -> bool:
    return ctx.frame.key == ctx.snapshot_frames()[-1].key


class ImportScan(Thinker):
    id = "import.scan"
    level = 2
    stage = 4
    consumes = optional("scan.finding")
    produces = ("finding.candidate",)

    def fingerprint(self, ctx: RunContext):
        if not _is_newest(ctx):
            return False
        snapshot = _snapshot(ctx)
        return (True, ctx.repo.limit("max_candidates_per_detector", 40), snapshot.id if snapshot else None)

    def run(self, ctx: RunContext) -> None:
        if not _is_newest(ctx):
            return
        groups: dict[tuple[str, str, str], list[Note]] = defaultdict(list)
        for note in ctx.inputs("scan.finding"):
            commit = (note.locator or {}).get("commit")
            if commit and commit != ctx.frame.commit:
                continue
            scan = note.payload
            groups[scan["tool"], scan["rule_id"] or scan["advisory"] or "unknown rule",
                   scan["package"] or scan["path"] or ctx.repo.name].append(note)
        if not groups:
            snapshot = _snapshot(ctx)
            if snapshot is None:
                ctx.log("No snapshot note is available as a source for the scan status.")
                return
            ctx.emit(ctx.note(
                "finding.candidate", "No scanner result was imported for this snapshot.",
                [subject("repo", ctx.repo.name)],
                {"commit": ctx.frame.commit, "detector": "scanner", "category": "security",
                 "title": "Security scan: not analysed", "analysis_status": "not_analysed"},
                finding_key="scanner:not_analysed",
            ), sources=[snapshot])
            return

        cap = ctx.repo.limit("max_candidates_per_detector", 40)
        severities = {key: max(map(_severity, notes)) for key, notes in groups.items()}
        keys = sorted(groups, key=lambda key: (-severities[key][0], key))
        if len(keys) > cap:
            ctx.log(f"Dropped {len(keys) - cap} candidates beyond the limit of {cap}.")
        if not keys[:cap]:
            return

        tree = {entry.path: entry.blob for entry in ctx.git.ls_tree(ctx.frame.commit)}
        line_counts: dict[str, int] = {}
        for tool, rule, target in keys[:cap]:
            key = tool, rule, target
            scans = groups[key]
            files = sorted({n.payload["path"] for n in scans if n.payload["path"]})
            locations = []
            spots = {(n.payload["path"], n.payload["line"]) for n in scans
                     if n.payload["path"] in tree and (n.payload["line"] or 0) > 0}
            for path, line in sorted(spots):
                if path not in line_counts:
                    line_counts[path] = len(ctx.git.read_blob(tree[path]).splitlines())
                if line <= line_counts[path]:
                    locations.append({"path": path, "start": line, "end": line, "role": "scanner result"})
            modules = sorted({module for path in files if path in tree if (module := ctx.repo.module_of(path)[0])})
            subjects = [subject("file", p) for p in files] + [subject("module", m) for m in modules]
            if not subjects:
                subjects = [subject("repo", ctx.repo.name)]
            title = f"{tool}: {rule} in {target}"
            candidate = ctx.emit(ctx.note(
                "finding.candidate", f"{title}.", subjects,
                {"commit": ctx.frame.commit, "detector": "scanner", "category": "security", "title": title,
                 "measures": {"severity": severities[key][1], "occurrences": len(scans)},
                 "files": files, "modules": modules, "locations": locations},
                finding_key=f"scanner:{tool}|{rule}|{target}",
            ), sources=scans)
            if candidate:
                for scan in scans:
                    ctx.relate(candidate, scan, "evidence")
