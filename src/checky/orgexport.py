"""The org export: ``results/_orgs/<org>.json``, one file with what the org pages of the dashboard read.

Built from the boards of the members, not from their exports, and precomputed here so an org page reads one
file with one stamp and stays whole while the export of a member is being swapped (docs/adr/0263). Every
member keeps its own board and export. An org has no board (docs/adr/0262).

What a member contributes follows the views of one repo, so the org numbers and the repo pages agree:
- ``findings``: the findings of the head snapshot as ``getFindings`` in dashboard/src/lib/findings.ts joins
  them: current notes only, rejected and superseded ones left out, a candidate without a ranked note counts.
- ``trend``: the repo metrics of ``repoTrend`` in dashboard/src/lib/drift.ts, over every snapshot.
- ``drift``: the totals the manifest states for the pair that ends at head (``pickPair``).
- ``usage``: everything spent on the board, as the manifest's ``usage``.

Scores and ranks hold only inside one repo (percentiles, thresholds and ranking weights are per repo), so
nothing here ranks across repos.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from checky.board.lock import board_lock, org_export_lock
from checky.board.model import Frame, Note
from checky.board.store import Board
from checky.config import OrgConfig, OrgMember, RepoConfig, board_path
from checky.export import (
    _dump,
    detector_limits,
    drift_counts,
    frames_from_board,
    results_dir,
    update_index,
    usage_total,
)
from checky.orglinks import link_repos
from checky.runner.runner import now_iso

ORGS_DIR = "_orgs"  # a repo name starts with a letter or a digit, so no repo folder can be called this
TOP_FINDINGS = 20
# The series of repoTrend, in the order of its page.
TREND_METRICS = ("repo.modules", "repo.module_edges", "repo.cross_module_refs", "repo.cycle_count", "repo.loc")


@dataclass
class MemberOutcome:
    """How one member of an org run ended. ``missing``: no clone, and ``--no-clone`` said not to make one."""

    name: str
    source: str  # file | inline | discovered
    status: Literal["ok", "failed", "missing"]
    error: str | None = None  # the first line of the error of a failed member
    failed_runs: int = 0  # thinker runs that failed in a member that is still ok, as `checky run` counts them


def first_line(err: BaseException) -> str:
    text = str(err).strip()
    return f"{type(err).__name__}: {text.splitlines()[0] if text else ''}".rstrip(": ")


def org_file(out_root: Path, org: str) -> Path:
    return out_root / ORGS_DIR / f"{org}.json"


def head_snapshot(frames: list[Frame]) -> Frame | None:
    """The snapshot a repo page shows by default (``headSnapshot`` of the dashboard): the key snapshot labelled
    head, else the last key snapshot in the order of the analysis."""
    key = [f for f in frames if f.type == "snapshot" and f.key_frame]
    return next((f for f in key if f.label == "head"), key[-1] if key else None)


def _number(value: Any) -> float | int | None:
    return value if isinstance(value, int | float) and not isinstance(value, bool) else None


def _metric(value: Any) -> float | int | None:
    """A metric value, with a count stored as a float (861.0) written as the integer it is."""
    number = _number(value)
    return int(number) if isinstance(number, float) and number.is_integer() else number


def _text(value: Any) -> str:
    return value if isinstance(value, str) else ""


def _strings(value: Any) -> list[str]:
    return [v for v in value if isinstance(v, str)] if isinstance(value, list) else []


def _live(note: Note) -> bool:
    return note.status not in ("rejected", "superseded")


def _finding(ranked: Note | None, candidate: Note | None) -> dict[str, Any]:
    """One finding as ``toFinding`` of the dashboard reads it from its ranked note and its candidate."""
    r = ranked.payload if ranked else {}
    c = candidate.payload if candidate else {}
    anchor = ranked or candidate
    assert anchor is not None
    status = r.get("analysis_status")
    return {
        "id": anchor.id,
        "key": _text(r.get("finding_key")) or (candidate.finding_key if candidate else "") or
               (ranked.finding_key if ranked else "") or "",
        "rank": _number(r.get("rank")),
        "score": _number(r.get("score")),
        "title": _text(r.get("title")) or _text(c.get("title")) or anchor.summary,
        "detector": _text(r.get("detector")) or _text(c.get("detector")),
        "category": _text(r.get("category")) or _text(c.get("category")),
        "modules": _strings(c.get("modules")) or [s["ref"] for s in anchor.subject if s["type"] == "module"],
        "not_analysed": (status if status is not None else c.get("analysis_status")) == "not_analysed",
    }


def _by_rank(finding: dict[str, Any]) -> tuple[float, str, str]:
    rank = finding["rank"]
    return (rank if rank is not None else float("inf"), finding["title"], finding["id"])


def snapshot_findings(board: Board, frame: str) -> list[dict[str, Any]]:
    """Every finding of one snapshot: each live ranked note with its candidate, then each live candidate that
    no ranked note claims. Only current notes, so a finding that was ranked again counts once."""
    current = board.current_note_ids()
    found: list[dict[str, Any]] = []
    claimed: set[str] = set()
    for ranked in board.notes("finding.ranked", frames=[frame]):
        if not _live(ranked):
            continue
        candidate = board.get(_text(ranked.payload.get("finding")))
        if candidate is None or candidate.kind != "finding.candidate":
            candidate = None
        else:
            claimed.add(candidate.id)
        # a replaced candidate still names the finding, but its payload is no longer what a view shows
        found.append(_finding(ranked, candidate if candidate is not None and candidate.id in current else None))
    for candidate in board.notes("finding.candidate", frames=[frame]):
        if _live(candidate) and candidate.id not in claimed:
            found.append(_finding(None, candidate))
    return found


def _cap_group(finding: dict[str, Any]) -> str:
    """What one cap covers: a detector, and for detector.rules one rule (``capGroup`` of the dashboard)."""
    if finding["detector"] == "rule_violation" and finding["key"].startswith("rule_violation:"):
        return "rule_violation:" + finding["key"][len("rule_violation:"):].split("|")[0]
    return finding["detector"]


def at_cap(board: Board, frame: str, findings: list[dict[str, Any]]) -> list[str]:
    """The detectors that wrote as many findings as their cap allows at this snapshot, or whose cap is not
    recorded (a board of an older version): a count of theirs is a lower bound (docs/adr/0224, 0246)."""
    limits = detector_limits(board)
    caps = limits.get("by_frame", {}).get(frame)
    fallback = limits.get("max_candidates_per_detector")
    written = Counter(_cap_group(f) for f in findings)
    out = set()
    for group, count in written.items():
        detector = group.split(":")[0]
        cap = (caps.get(detector) if detector in caps else fallback) if caps else fallback
        if cap is None or count >= cap:
            out.add(detector)
    return sorted(d for d in out if d)


def _empty_repo(member: OrgMember, status: str, error: str | None, source_generated_at: str | None) -> dict[str, Any]:
    cfg = member.cfg
    return {
        "name": cfg.name, "display_name": cfg.display_name, "github": cfg.github, "source": member.source,
        "status": status, "error": error, "source_generated_at": source_generated_at, "head": None,
        "findings": {"ranked": 0, "not_analysed": 0, "by_detector": {}, "by_category": {}, "at_cap": [],
                     "ranking_overridden": _ranking_overridden(cfg)},
        "top_findings": [], "metrics": {}, "trend": [], "drift": None,
        "usage": {"input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0}, "links": {"depends_on": 0, "used_by": 0},
    }


def _ranking_overridden(cfg: RepoConfig) -> bool:
    override = getattr(cfg, "ranking", None)  # ``ranking:`` in the repo file, as load_ranking reads it
    return isinstance(override, dict) and bool(override)


def read_member(member: OrgMember, board: Board, source_generated_at: str | None
                ) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """The entry of one member, and its code.boundary note of the head snapshot for the join (None when the
    board has none yet: a board analysed before boundary.scan existed gets it on its next run)."""
    frames = frames_from_board(board)
    head = head_snapshot(frames)
    repo = _empty_repo(member, "ok", None, source_generated_at)
    repo["usage"] = usage_total(board.runs())
    if head is None:
        return repo, None
    repo["head"] = {"label": head.label, "commit": head.commit, "date": head.date, "frame": head.key}

    findings = snapshot_findings(board, head.key)
    ranked = sorted((f for f in findings if not f["not_analysed"] and f["rank"] is not None), key=_by_rank)
    repo["findings"].update({
        "ranked": len(ranked),
        "not_analysed": sum(1 for f in findings if f["not_analysed"]),
        "by_detector": dict(sorted(Counter(f["detector"] for f in ranked if f["detector"]).items())),
        "by_category": dict(sorted(Counter(f["category"] for f in ranked if f["category"]).items())),
        "at_cap": at_cap(board, head.key, findings),
    })
    repo["top_findings"] = [{k: f[k] for k in ("id", "key", "rank", "score", "title", "detector", "category", "modules")}
                            for f in ranked[:TOP_FINDINGS]]

    snapshots = {f.key: f for f in frames if f.type == "snapshot"}
    metrics: dict[str, Any] = {}
    series: dict[str, list[dict[str, Any]]] = {m: [] for m in TREND_METRICS}
    for note in board.notes("metric.value"):
        value, metric = _metric(note.payload.get("value")), _text(note.payload.get("metric"))
        if note.payload.get("scope") != "repo" or value is None or note.frame not in snapshots:
            continue
        if note.frame == head.key:
            metrics[metric] = value
        if metric in series:
            snap = snapshots[note.frame]
            series[metric].append({"label": snap.label, "date": snap.date or "", "value": value, "key": snap.key_frame})
    repo["metrics"] = dict(sorted(metrics.items()))
    repo["trend"] = [{"metric": m, "points": sorted(points, key=lambda p: (p["date"], p["label"]))}
                     for m, points in series.items() if points]

    pairs = [f for f in frames if f.type == "pair" and f.key_frame]
    pair = next((f for f in pairs if f.label_to == "head"), pairs[-1] if pairs else None)
    if pair is not None:
        totals, directions = drift_counts(board, [pair])
        repo["drift"] = {"pair": pair.label, "from_date": pair.date_from, "to_date": pair.date,
                         "totals": dict(sorted(totals[pair.key].items())),
                         "directions": dict(sorted(directions[pair.key].items()))}

    boundary = None
    notes = board.notes("code.boundary", frames=[head.key])
    if notes:
        note = notes[0]
        boundary = {"note_id": note.id, "commit": note.payload["commit"], "attachment": board.attachment(note)}
    return repo, boundary


def _source_generated_at(out_root: Path, repo: str) -> str | None:
    try:
        value = json.loads((out_root / repo / "manifest.json").read_text(encoding="utf-8")).get("generated_at")
    except (OSError, ValueError, AttributeError):
        return None
    return value if isinstance(value, str) else None


def build_org(org: OrgConfig, members: list[OrgMember], outcomes: list[MemberOutcome] | None, out_root: Path,
              say: Callable[[str], None] = print) -> dict[str, Any]:
    """The body of the org file, without generated_at and content_hash.

    ``outcomes`` (``MemberOutcome`` of ``checky org run``, or what a watch round saw): a member that failed or
    was left out in this run carries no numbers, even when its board holds an earlier analysis (docs/adr/0263).
    Without outcomes every member with a board is read.
    """
    by_name = {o.name: o for o in outcomes or []}
    repos: list[dict[str, Any]] = []
    boundaries: dict[str, dict[str, Any]] = {}
    for member in members:
        name = member.name
        generated = _source_generated_at(out_root, name)
        outcome = by_name.get(name)
        if outcome is not None and outcome.status != "ok":
            repos.append(_empty_repo(member, outcome.status, outcome.error, generated))
            continue
        path = board_path(name)
        if not path.exists():
            repos.append(_empty_repo(member, "missing", None, generated))
            continue
        try:
            # One board at a time, each under its own lock: a member that is being analysed is read once its
            # run is done, and no two board locks are ever held, so this cannot deadlock with a run.
            with board_lock(path, lambda n=name: say(f"Waiting for another command on {n}.")), \
                    closing(Board(path, read_only=True)) as board:
                repo, boundary = read_member(member, board, generated)
        except Exception as err:  # an unreadable board fails its member, not the org
            say(f"{name}: cannot read the board: {first_line(err)}")
            repos.append(_empty_repo(member, "failed", first_line(err), generated))
            continue
        repos.append(repo)
        if boundary is not None:
            boundaries[name] = boundary
    repos.sort(key=lambda r: r["name"])

    links = link_repos(boundaries, org.links.ignore)
    edges = links["edges"]
    for repo in repos:
        repo["links"] = {"depends_on": len({e["dst"] for e in edges if e["src"] == repo["name"]}),
                         "used_by": len({e["src"] for e in edges if e["dst"] == repo["name"]})}
    loc = {r["name"]: _number(r["metrics"].get("repo.loc")) or 0 for r in repos}
    return {
        "org": org.name, "display_name": org.display_name, "github": org.github,
        "repos": repos,
        "totals": {
            "repos": len(repos),
            # failed and missing alike: the members without numbers, as the dashboard counts them
            "failed": sum(1 for r in repos if r["status"] != "ok"),
            "ranked": sum(r["findings"]["ranked"] for r in repos),
            "loc": sum(loc.values()),
            "cost_usd": round(sum(r["usage"]["cost_usd"] for r in repos), 6),
            "edges": len(edges),
        },
        "graph": {
            "nodes": [{"repo": r["name"], "loc": loc[r["name"]], "findings": r["findings"]["ranked"]} for r in repos],
            "edges": edges, "ambiguous": links["ambiguous"], "unmatched_declared": links["unmatched_declared"],
        },
    }


def content_hash(body: dict[str, Any]) -> str:
    text = json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _stored_hash(path: Path) -> str | None:
    try:
        return json.loads(path.read_text(encoding="utf-8")).get("content_hash")
    except (OSError, ValueError, AttributeError):
        return None


def export_org(org: OrgConfig, members: list[OrgMember], outcomes: list[MemberOutcome] | None = None,
               out_root: Path | None = None, say: Callable[[str], None] = print) -> Path:
    """Write ``results/_orgs/<org>.json`` and list the org in ``results/index.json``.

    The file is written to a partial file and renamed, and only when its content changed: an unchanged org
    keeps its file, its ``generated_at`` and the stamp an open org page asks for.
    """
    out_root = (out_root or results_dir()).resolve()
    folder = out_root / ORGS_DIR
    if folder.is_symlink() or (folder.exists() and not folder.is_dir()):
        raise ValueError(f"{folder} is not a folder of this export")
    final = org_file(out_root, org.name)
    if final.parent != folder or final.name.startswith("."):
        raise ValueError(f"org name {org.name!r} is not a plain file name")
    with org_export_lock(out_root, org.name):
        body = build_org(org, members, outcomes, out_root, say)
        digest = content_hash(body)
        if _stored_hash(final) != digest:
            partial = folder / f".{org.name}.json.partial"
            _dump(partial, {**body, "generated_at": now_iso(), "content_hash": digest})
            partial.replace(final)
        update_index(out_root, "orgs", {"name": org.name, "display_name": org.display_name, "github": org.github,
                                        "repos": sorted(m.name for m in members)})
    return final
