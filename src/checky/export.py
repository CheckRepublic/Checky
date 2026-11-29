"""Export of a board to JSON files. The dashboard and the submission read only these.

Layout under ``results/<repo>/``: manifest.json, notes/<kind>.json, relations.json,
attachments/<note_id>.json.gz. ``results/index.json`` lists the repos.

The export is smaller than the board. What it leaves out is stated in one block of rules below,
counted in the manifest under ``not_exported`` and marked on the notes: ``payload_omitted`` (an
envelope without payload), ``payload_fields_omitted``, ``omitted_sources`` and ``omitted_evidence``.
"""

from __future__ import annotations

import fcntl
import gzip
import json
import shutil
from collections import Counter
from pathlib import Path
from typing import Any

from checky import kinds
from checky.board.caps import finding_caps
from checky.board.lock import export_lock
from checky.board.model import Frame, Note, content_hash
from checky.board.store import Board
from checky.config import RepoConfig, project_root
from checky.llm.usage import budget_state
from checky.reviews import waiting
from checky.runner.manifest import LEVELS, Thinker
from checky.runner.runner import EXTERNAL_SOURCES, EXTERNAL_WRITERS, check_catalog, discover, now_iso

# ---- What the export leaves out -------------------------------------------------------------------
# The export goes into a Git repository, so it holds what a view reads and not the whole board.
# Every rule is in this block, one per kind. docs/adr/0137 gives the reasons and the measured sizes.
# The manifest counts what each rule left out ("not_exported"). Nothing on the board changes.
#
# Three sorts of frames: the last key snapshot is exported in full. An earlier key snapshot keeps its
# map, its metrics, its briefing and its whole ranking, and the detail of the findings a reader is led to.
# A light frame (a quarterly snapshot, or the step between two snapshots) keeps what a chart over time reads.

# Any kind: a note with more ``derived_from`` sources than this keeps a count instead of the links to
# sources of kinds that are not exported on their own (``omitted_sources`` on the note).
DERIVED_EXPORT_LIMIT = 50
# Light frames: only these kinds are exported, and no attachments. A note of another kind that a chain
# leads through is exported as an envelope without payload (``payload_omitted``).
LIGHT_FRAME_KINDS = {"repo.snapshot", "metric.value", "drift.item", "api.surface"}
# metric.value of a light snapshot: every value of the repo, and of the module values the two a trend chart
# reads. The instability note holds fan-in and fan-out in its details. File tables are not exported.
LIGHT_MODULE_METRICS = {"module.instability", "module.loc"}
# drift.item of a light step: module edge and cycle events, plus unresolved API coverage. The other items
# of a step come along when a changepoint names them.
LIGHT_DRIFT_TYPES = {"new_usage", "edge_removed", "cycle_added", "cycle_removed",
                     "cycle_merged", "cycle_split", "api_path_unresolved"}
# drift.item of a key pair: per type the largest DRIFT_ITEMS_PER_TYPE items (magnitude, then title). On Artemis
# 840 endpoints that were added, removed or got another path stand behind this limit. An item with a verdict or in
# a changepoint comes along.
DRIFT_ITEMS_PER_TYPE = 100
# finding.candidate and code.span, the detail of a finding (measures, locations, lines of code): for every
# finding of the last key snapshot. At an earlier key snapshot for the first FINDINGS_IN_DETAIL findings of the
# ranking and for the findings a briefing names. Every other finding there keeps its place in the ranking
# (finding.ranked: title, detector, score, factors), and its candidate is an envelope without payload.
FINDINGS_IN_DETAIL = 20
# code.span of a drift item: not exported. The item keeps its locations (path, lines), and the note says how
# many spans are missing (``omitted_evidence``).
# code.dependency_graph: the attachment with the edges between files is exported for the last key snapshot only.
# The module graph with its sample references is in the payload of every key snapshot.
ATTACHMENT_LAST_KEY_SNAPSHOT_ONLY = {"code.dependency_graph"}
# Payload fields that are left out of every note of a kind. The note names them in ``payload_fields_omitted``.
# git.commit: the list of changed files (up to 300 entries per commit). ``n_files`` stays.
PAYLOAD_FIELDS_LEFT_OUT = {"git.commit": ("files",)}
# Never exported, not even as an envelope, whatever relation leads to them: comment text and who wrote what stay on
# the board (docs/adr/0315). A note that points to one counts it in ``omitted_sources`` or ``omitted_evidence``.
NEVER_EXPORTED = frozenset({"github.comment", "github.discussion", "comment.tone"})
# team.harmony is a team figure; its sources are review records with logins, so none of its links is followed.
# flow.facts holds points without identity; a link to a review record or a change would give each one a name.
NO_SOURCES_EXPORTED = frozenset({"team.harmony", "flow.facts"})


def results_dir() -> Path:
    import os

    return Path(os.environ.get("CHECKY_RESULTS_DIR", project_root() / "results"))


def export_code() -> str:
    """A fingerprint of what writes the export: this module and the catalogue of the thinkers. A board that did not
    change still needs a new export when this changed, for example after a deploy that adds a field to the
    manifest (docs/adr/0294)."""
    order = check_catalog(discover(), strict=False)
    return content_hash([Path(__file__).read_text(encoding="utf-8"), catalogue(order)], 16)


def exported_with_other_code(manifest: Path) -> bool:
    """True when the manifest is missing, cannot be read, or was written by other code than this one."""
    try:
        return json.loads(manifest.read_text(encoding="utf-8")).get("export_code") != export_code()
    except (OSError, ValueError, AttributeError):
        return True


def board_backups(repo_name: str) -> list[dict[str, Any]]:
    from checky.commands.rebuild import backups  # the command module imports this one

    return backups(repo_name)


def status_path(repo_name: str, results: Path | None = None) -> Path:
    """The status file of a repo. It is beside the folder of the export, because an export swaps that folder."""
    return (results or results_dir()) / f"{repo_name}.status.json"


def _dump(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=1) + "\n", encoding="utf-8")


def _dump_lines(path: Path, head: str, items: list[dict[str, Any]], tail: str) -> None:
    """A JSON file with one item per line: small, and a diff shows which item changed."""
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ",\n".join(json.dumps(i, ensure_ascii=False, sort_keys=True, separators=(",", ":")) for i in items)
    path.write_text(f"{head}\n{lines}\n{tail}\n", encoding="utf-8")


class Rules:
    """The rules above for one board: which note starts the export, and which one is only an envelope."""

    def __init__(self, board: Board, frames: list[Frame]):
        # a light and a key snapshot may name the same commit ("prev" on the first day of a quarter): its notes
        # hold the full analysis, so the frame is not light
        self.light = {f.key for f in frames if not f.key_frame} - {f.key for f in frames if f.key_frame}
        # by date, and in the order of the analysis for snapshots of the same moment (the sort is stable)
        key_snapshots = sorted((f for f in frames if f.type == "snapshot" and f.key_frame), key=lambda f: f.date or "")
        self.last = key_snapshots[-1].key if key_snapshots else None
        # two labels may name the same commit: the last snapshot is never an earlier one
        self.earlier = {f.key for f in key_snapshots[:-1]} - {self.last}
        # the findings a reader is led to: the top of each ranking and what a briefing names
        self.shown = {n.payload["finding"] for n in board.notes("finding.ranked")
                      if n.payload["rank"] <= FINDINGS_IN_DETAIL}
        for briefing in board.notes("briefing"):
            self.shown.update(item["finding"] for item in briefing.payload.get("fix_first", []))
        # the largest drift items per key pair and type
        groups: dict[tuple[str, str], list[Note]] = {}
        for item in board.notes("drift.item"):
            if item.frame not in self.light:
                groups.setdefault((item.frame, item.payload["type"]), []).append(item)
        self.large_drift: set[str] = set()
        for items in groups.values():
            items.sort(key=lambda n: (-float(n.payload.get("magnitude", 0.0)), n.payload["title"], n.id))
            self.large_drift.update(n.id for n in items[:DRIFT_ITEMS_PER_TYPE])

    def starts(self, note: Note) -> bool:
        """True when a current note of an exported kind is exported on its own, not only when a relation leads to it."""
        if note.kind == "code.span":
            return False  # only through the finding or the judgment that shows it
        if note.kind == "finding.candidate":
            return not self.without_detail(note)
        if note.kind == "drift.item":
            return note.payload.get("type") in LIGHT_DRIFT_TYPES if note.frame in self.light else note.id in self.large_drift
        if note.frame not in self.light:
            return True
        if note.kind == "metric.value":
            scope = note.payload.get("scope")
            return scope == "repo" or (scope == "module" and note.payload.get("metric") in LIGHT_MODULE_METRICS)
        return note.kind in LIGHT_FRAME_KINDS

    def without_detail(self, note: Note) -> bool:
        """A finding of an earlier key snapshot that no ranking top and no briefing leads to."""
        return note.kind == "finding.candidate" and note.frame in self.earlier and note.id not in self.shown

    def envelope(self, note: Note) -> bool:
        """A note that is exported without payload when a relation leads to it."""
        if self.without_detail(note):
            return True
        if note.frame not in self.light:
            return False
        if note.kind == "metric.value":
            return not self.starts(note)
        return note.kind not in LIGHT_FRAME_KINDS

    def follows(self, note: Note, type_: str, target: Note) -> bool:
        """False for the code span of a drift item or of a finding without detail, for a kind that is never
        exported, and for the sources of a team figure."""
        if target.kind in NEVER_EXPORTED or (type_ == "derived_from" and note.kind in NO_SOURCES_EXPORTED):
            return False
        return not (type_ == "evidence" and target.kind == "code.span"
                    and (note.kind == "drift.item" or self.without_detail(note)))

    def attachment(self, note: Note) -> bool:
        if note.frame in self.light:
            return False
        return note.kind not in ATTACHMENT_LAST_KEY_SNAPSHOT_ONLY or note.frame not in self.earlier


class Selection:
    """What an export holds: the notes, the ids exported as envelopes, the relations, and what was left out."""

    def __init__(self) -> None:
        self.notes: dict[str, Note] = {}
        self.stubs: set[str] = set()  # exported as an envelope without payload
        self.relations: list[dict[str, Any]] = []
        self.omitted_sources: dict[str, dict[str, int]] = {}  # note id -> kind -> sources not exported
        self.omitted_evidence: dict[str, dict[str, int]] = {}  # note id -> kind -> evidence not exported


def select_notes(board: Board, rules: Rules) -> Selection:
    """Current notes of exported kinds, plus every note they point to, plus the relations between them,
    without what the rules leave out."""
    current = board.current_note_ids()
    specs = kinds.all_kinds()
    out = Selection()
    selected = out.notes
    for kind, spec in specs.items():
        if spec.export and kind not in NEVER_EXPORTED:
            for note in board.notes(kind):
                if rules.starts(note):
                    selected[note.id] = note
    left_out: dict[str, list[tuple[str, str, str]]] = {}  # note id -> (relation type, kind, id) not followed
    queue = sorted(selected)
    seen_rel: set[tuple[str, str, str, str]] = set()
    fetched: dict[str, Note | None] = {}
    while queue:
        note_id = queue.pop()
        note = selected[note_id]
        # a replaced note is traced through the relations of the run that wrote it
        outgoing = board.outgoing(note_id) if note_id in current else board.outgoing_of_revision(note)
        derived = [r for r in outgoing if r.type == "derived_from"]
        skip_mass = len(derived) > DERIVED_EXPORT_LIMIT
        for rel in outgoing:
            if rel.dst not in selected:
                if rel.dst not in fetched:
                    fetched[rel.dst] = board.get(rel.dst)
                target = fetched[rel.dst]
                if target is None:
                    continue
                mass = rel.type == "derived_from" and skip_mass and not specs[target.kind].export
                if mass or not rules.follows(note, rel.type, target):
                    left_out.setdefault(note_id, []).append((rel.type, target.kind, target.id))
                    continue
                selected[target.id] = target
                if rules.envelope(target):
                    out.stubs.add(target.id)
                if not rules.without_detail(target):  # the envelope of a finding ends the chain
                    queue.append(target.id)
            key = (rel.src, rel.dst, rel.type, rel.selector)
            if key not in seen_rel:
                seen_rel.add(key)
                out.relations.append(rel.to_json())
    # relations that point at an exported note from another exported note (for example evidence added later)
    for rel in board.relations():
        key = (rel.src, rel.dst, rel.type, rel.selector)
        if (key not in seen_rel and rel.src in selected and rel.dst in selected and rel.src in current
                and not rules.without_detail(selected[rel.src])):
            seen_rel.add(key)
            out.relations.append(rel.to_json())
    out.relations.sort(key=lambda r: (r["from"], r["to"], r["type"], r["selector"]))
    # count as omitted only what really is not in the export (another note may have pulled it in)
    for note_id, targets in left_out.items():
        for type_, kind, target_id in targets:
            if target_id not in selected:
                counts = (out.omitted_sources if type_ == "derived_from" else out.omitted_evidence).setdefault(note_id, {})
                counts[kind] = counts.get(kind, 0) + 1
    return out


def not_exported(board: Board, frames: list[Frame], rules: Rules, selection: Selection) -> dict[str, dict[str, Any]]:
    """Per kind with a rule: how many current notes of the board the export does not hold in full, in all and
    per frame label, so a view can say "n not exported". ``envelopes`` of them are exported without payload.
    Kinds that are never exported on their own are not listed: ``board_kinds`` against ``kinds`` gives their numbers."""
    labels = {f.key: f.label for f in frames}
    out: dict[str, dict[str, Any]] = {}
    for kind in ("code.span", "drift.item", "finding.candidate", "metric.value"):
        missing = [n for n in board.notes(kind) if n.id not in selection.notes or n.id in selection.stubs]
        if not missing:
            continue
        by_frame: dict[str, int] = {}
        for note in missing:
            label = labels.get(note.frame, note.frame)
            by_frame[label] = by_frame.get(label, 0) + 1
        out[kind] = {"notes": len(missing), "envelopes": sum(1 for n in missing if n.id in selection.stubs),
                     "by_frame": dict(sorted(by_frame.items()))}
        if kind == "drift.item":
            by_type: dict[str, int] = {}
            for note in missing:
                by_type[note.payload["type"]] = by_type.get(note.payload["type"], 0) + 1
            out[kind]["by_type"] = dict(sorted(by_type.items()))
    for kind in sorted(ATTACHMENT_LAST_KEY_SNAPSHOT_ONLY):
        without = sorted(labels.get(n.frame, n.frame) for n in board.notes(kind)
                         if n.attachment_hash and n.frame in rules.earlier)
        if without:
            out[kind] = {"attachments": len(without), "frames": without}
    for kind, fields in sorted(PAYLOAD_FIELDS_LEFT_OUT.items()):
        count = sum(1 for n in selection.notes.values() if n.kind == kind and n.id not in selection.stubs)
        if count:
            out[kind] = {"payload_fields": list(fields), "notes_without_these_fields": count}
    return out


def detector_limits(board: Board) -> dict[str, Any]:
    """The cap a view needs to read a count: a detector at its cap may have found more.

    The runner records the cap of every run that can write findings, under the id of the run. ``by_frame`` states
    the cap per snapshot and detector, from the runs that wrote the current findings (docs/adr/0246). The smallest
    of them stays as ``max_candidates_per_detector`` for older readers. When one of these runs has no recorded
    cap, as on a board of an older version, that entry is null and the smallest is not stated: a view then takes
    no detector for complete (docs/adr/0224)."""
    by_frame = finding_caps(board)
    caps = [cap for detectors in by_frame.values() for cap in detectors.values()]
    if not caps:
        return {}
    if any(cap is None for cap in caps):
        return {"by_frame": by_frame}
    return {"max_candidates_per_detector": min(caps), "by_frame": by_frame}


def idle_thinkers(board: Board, kinds_on_board: dict[str, int]) -> list[dict[str, Any]]:
    """The thinkers of the catalogue that never ran on this board, each with the needed kinds no note has and the
    thinkers that write them (and whether those ran). So a view can say why a thinker has nothing: "no rule is
    stated for this repository", not only that it is missing (docs/adr/0246). A thinker that ran once and then
    lost its input has a run with that error, and the Runs page shows it."""
    recorded = set(board.get_meta("thinkers") or [])
    ran = {run["thinker"] for run in board.runs()}
    catalog = {thinker.id: thinker for thinker in discover()}
    idle = []
    for thinker_id in sorted(recorded - ran - EXTERNAL_WRITERS):
        thinker = catalog.get(thinker_id)
        if thinker is None:
            continue
        missing = [
            {"kind": need.kind, "writers": [{"thinker": other.id, "ran": other.id in ran}
                                             for other in catalog.values() if need.kind in other.produces]}
            for need in thinker.consumes if not need.optional and not kinds_on_board.get(need.kind)
        ]
        idle.append({"thinker": thinker_id, "type": thinker.type, "frame": thinker.frame, "missing": missing})
    return idle


BYTES_PER_TOKEN = 4  # a rough mean for source code, see docs/adr/0264


def head_source(frames: list[Frame], snapshots: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The size of the source at the last key snapshot, from the payload of its ``repo.snapshot`` note: what
    "put all code into a model" would send, next to what Checky sent (docs/adr/0264). It counts the files of
    the configured languages, tests and generated code included, and estimates tokens as bytes over four. No
    blob is read, so the same tree gives the same numbers. None when that snapshot has no such note."""
    key_snapshots = sorted((f for f in frames if f.type == "snapshot" and f.key_frame), key=lambda f: f.date or "")
    if not key_snapshots:
        return None
    last = key_snapshots[-1]
    payload = next((p for p in snapshots if p.get("commit") == last.commit), None)
    if payload is None:
        return None
    languages = {lang: {"files": stats.get("files", 0), "bytes": stats.get("bytes", 0)}
                 for lang, stats in sorted(payload.get("by_language", {}).items())}
    size = sum(stats["bytes"] for stats in languages.values())
    return {"label": last.label, "commit": last.commit, "files": sum(s["files"] for s in languages.values()),
            "bytes": size, "tokens_estimate": size // BYTES_PER_TOKEN, "languages": languages}


def catalogue(order: list[Thinker]) -> dict[str, Any]:
    """Every thinker of the catalogue in run order, whether it ran or not: its type, what it reads and writes and,
    for a model thinker, what the model does there. Then the names of the levels, and the first inputs of the
    pipeline: what a thinker without input kinds reads, and what a command writes (a question). A view draws the
    pipeline from this alone, so a new thinker needs no change of the view (docs/adr/0294)."""
    sources: dict[str, list[str]] = {}
    for thinker in order:
        for name in thinker.sources:
            sources.setdefault(name, []).append(thinker.id)
    for name, written in EXTERNAL_SOURCES.values():
        readers = [t.id for t in order if any(need.kind in written for need in t.consumes)]
        if readers:
            sources.setdefault(name, []).extend(readers)
    return {
        "thinkers": [
            {"id": t.id, "type": t.type, "level": t.level, "frame": t.frame, "detail": t.detail, "version": t.version,
             "consumes": [{"kind": need.kind, "optional": need.optional} for need in t.consumes],
             "produces": list(t.produces), "model_use": t.model_use or None}
            for t in order
        ],
        "levels": [{"level": level, "name": LEVELS.get(level, "")} for level in sorted({t.level for t in order})],
        "sources": [{"name": name, "thinkers": ids} for name, ids in sorted(sources.items())],
    }


def build_manifest(repo: RepoConfig, board: Board, frames: list[Frame], notes: dict[str, Note],
                   left_out: dict[str, dict[str, Any]] | None = None) -> dict[str, Any]:
    runs = board.runs()
    current = board.current_run_ids()
    rounds = board.get_meta("rounds") or []
    # A round of a question names its runs: it takes no lock and overlaps the other rounds (docs/adr/0290). Those
    # hold the board lock, so they never overlap each other, and the window of time places their runs.
    named = {run_id: r["id"] for r in rounds for run_id in r.get("runs") or ()}

    def round_of(run: dict[str, Any]) -> str | None:
        """The round a run started in. Runs from before rounds were recorded have none."""
        if run["id"] in named:
            return named[run["id"]]
        return next((r["id"] for r in reversed(rounds)
                     if "runs" not in r and r["started_at"] <= run["started_at"] <= r["finished_at"]), None)

    by_thinker: dict[str, dict[str, Any]] = {}
    by_model: dict[str, dict[str, Any]] = {}
    total = {"input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0}
    analysis = {"input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0, "runs": 0}
    for run in runs:
        if run["id"] in current:  # what the analysis that is shown cost, without replaced runs and failed attempts
            analysis["runs"] += 1
            analysis["input_tokens"] += run["input_tokens"]
            analysis["output_tokens"] += run["output_tokens"]
            analysis["cost_usd"] = round(analysis["cost_usd"] + run["cost_usd"], 6)
        for bucket, key in ((by_thinker, run["thinker"]), (by_model, run["model"] or "")):
            if not key or (bucket is by_model and not (run["input_tokens"] or run["output_tokens"])):
                continue
            item = bucket.setdefault(key, {"runs": 0, "input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0})
            item["runs"] += 1
            item["input_tokens"] += run["input_tokens"]
            item["output_tokens"] += run["output_tokens"]
            item["cost_usd"] = round(item["cost_usd"] + run["cost_usd"], 6)
        total["input_tokens"] += run["input_tokens"]
        total["output_tokens"] += run["output_tokens"]
        total["cost_usd"] = round(total["cost_usd"] + run["cost_usd"], 6)
    counts: dict[str, int] = {}
    for note in notes.values():
        counts[note.kind] = counts.get(note.kind, 0) + 1
    resolution: dict[str, Any] = {}
    for note in notes.values():
        if note.kind == "code.dependency_graph":
            resolution[note.frame] = note.payload.get("resolution", {})
    board_kinds = board.counts_by_kind()
    drift_totals = {f.key: Counter() for f in frames if f.type == "pair"}
    drift_directions = {frame: Counter() for frame in drift_totals}
    for note in board.notes("drift.item"):
        if note.frame in drift_totals and note.payload["type"] != "api_path_unresolved":
            drift_totals[note.frame][note.payload["type"]] += 1
            drift_directions[note.frame][note.payload["direction"]] += 1
    return {
        "repo": repo.name,
        "display_name": repo.display_name,
        "github": repo.github,
        "default_ref": repo.default_ref,
        "cutoff": repo.cutoff,
        "limits": detector_limits(board),
        "generated_at": now_iso(),
        # what wrote this export: a round that changed nothing writes it again when this differs
        "export_code": export_code(),
        # verdicts on decisions that the rest of the analysis has not followed yet (docs/adr/0270)
        "reviews": waiting(board),
        "snapshots": [
            # key false: a light snapshot, exported with its metrics only (no graph, no findings)
            # relative true: counted back from the head commit, so it is another commit after the next head
            {"label": f.label, "commit": f.commit, "date": f.date, "frame": f.key, "key": f.key_frame,
             "relative": f.relative}
            for f in frames if f.type == "snapshot"
        ],
        "pairs": [
            {"label": f.label, "from": f.commit_from, "to": f.commit, "frame": f.key, "from_label": f.label_from,
             "to_label": f.label_to, "key": f.key_frame}
            for f in frames if f.type == "pair"
        ],
        "kinds": dict(sorted(counts.items())),
        "board_kinds": board_kinds,
        # thinkers that never ran here, with the inputs they lack
        "idle": idle_thinkers(board, board_kinds),
        # what the export rules left out, per kind: see the top of checky/export.py
        "not_exported": left_out or {},
        # Measured differences before the detail limits, keyed by pair frame.
        "drift_totals": drift_totals,
        "drift_directions": drift_directions,
        "runs": [
            {"thinker": r["thinker"], "version": r["version"], "type": r["type"], "frame": r["frame"].get("label"),
             "frame_key": r["frame_key"], "status": r["status"], "input_tokens": r["input_tokens"],
             "output_tokens": r["output_tokens"], "cost_usd": r["cost_usd"], "model": r["model"],
             "notes": len(r["output_ids"]), "rejected": len(r["rejected"]), "rejections": r["rejected"][:20],
             "error": (r["error"] or "").splitlines()[0] if r["error"] else None, "current": r["id"] in current,
             "started_at": r["started_at"], "finished_at": r["finished_at"], "round": round_of(r)}
            for r in runs
        ],
        # the rounds that ran something: who started each one and when. Its runs name it in "round".
        "rounds": [{key: value for key, value in r.items() if key != "runs"} for r in rounds],
        **catalogue(check_catalog(discover(), strict=False)),
        # the limits of the paid models and what is spent, as of this export. One log for every board of the machine.
        "budget": budget_state(),
        # the repo steps through its history one commit a time: the runs page offers the demo buttons
        "demo": bool(repo.demo_upstream),
        # boards of this repo that a rebuild or a restore set aside: `checky restore <repo> <id>` switches back
        "backups": board_backups(repo.name),
        # usage: everything ever spent on this board. usage_analysis: only the runs whose output is shown.
        "usage": {**total, "by_thinker": dict(sorted(by_thinker.items())), "by_model": dict(sorted(by_model.items()))},
        "usage_analysis": analysis,
        # the yardstick for usage_analysis: the source at the last key snapshot, in estimated tokens
        "head_source": head_source(frames, [n.payload for n in board.notes("repo.snapshot")]),
        "resolution": resolution,
    }


def frames_from_board(board: Board) -> list[Frame]:
    """The frames of the last analysis, as the runner resolved and stored them. An export describes what
    was analysed, not where the clone is now. Boards without that record fall back to the frames of their runs."""
    stored = board.get_meta("frames")
    if stored:
        return [Frame.from_json(f) for f in stored]
    current = board.current_run_ids()
    frames: dict[str, Frame] = {}
    for run in board.runs():
        if run["id"] in current and run["frame"].get("key"):
            frames[run["frame"]["key"]] = Frame.from_json(run["frame"])
    order = {"repo": 0, "snapshot": 1, "pair": 2}
    return sorted(frames.values(), key=lambda f: (order.get(f.type, 3), f.date or "", f.label))


def export_board(repo: RepoConfig, board: Board, frames: list[Frame] | None = None,
                 out_root: Path | None = None) -> Path:
    """Write the export into a new folder and swap it in, so a stopped export leaves the old one whole."""
    out_root = (out_root or results_dir()).resolve()
    final = out_root / repo.name
    if final.parent != out_root:
        raise ValueError(f"repo name {repo.name!r} is not a plain folder name")
    # one state of the board for the whole export, also while a question writes to it (docs/adr/0290)
    with export_lock(out_root, repo.name), board.snapshot():
        return _publish_board(repo, board, frames, out_root, final)


def _publish_board(repo: RepoConfig, board: Board, frames: list[Frame] | None, out_root: Path, final: Path) -> Path:
    frames = frames if frames is not None else frames_from_board(board)
    out = out_root / f".{repo.name}.new"
    if out.exists():
        shutil.rmtree(out)
    rules = Rules(board, frames)
    selection = select_notes(board, rules)
    notes, stubs, relations = selection.notes, selection.stubs, selection.relations
    current = board.current_note_ids()
    specs = kinds.all_kinds()
    by_kind: dict[str, list[dict[str, Any]]] = {}
    for note_id in sorted(notes):
        note = notes[note_id]
        item = note.to_json()
        # false: a replaced note that is exported only because an exported note still points to it
        item["current"] = note_id in current
        for field, counts in (("omitted_sources", selection.omitted_sources), ("omitted_evidence", selection.omitted_evidence)):
            if note_id in counts:
                item[field] = dict(sorted(counts[note_id].items()))
        if note_id in stubs:
            # detail of a light frame or of a finding further down: the envelope stays, so a chain can be followed
            item["payload"] = {}
            item["payload_omitted"] = True
        elif note.kind in PAYLOAD_FIELDS_LEFT_OUT:
            fields = [f for f in PAYLOAD_FIELDS_LEFT_OUT[note.kind] if f in item["payload"]]
            if fields:
                item["payload"] = {k: v for k, v in item["payload"].items() if k not in fields}
                item["payload_fields_omitted"] = fields
        by_kind.setdefault(note.kind, []).append(item)
        if note.attachment_hash and specs[note.kind].export_attachment and rules.attachment(note):
            path = out / "attachments" / f"{note.id}.json.gz"
            path.parent.mkdir(parents=True, exist_ok=True)
            data = json.dumps(board.attachment(note), ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            with open(path, "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as fh:
                fh.write(data)  # mtime 0: the same content gives the same file
            item["attachment_file"] = f"attachments/{note.id}.json.gz"
    for kind, items in by_kind.items():
        _dump_lines(out / "notes" / f"{kind}.json", '{"kind":' + json.dumps(kind) + ',"notes":[', items, "]}")
    _dump_lines(out / "relations.json", "[", relations, "]")
    listed = {i: n for i, n in notes.items() if i not in stubs and i in current}  # the manifest counts current notes
    _dump(out / "manifest.json", build_manifest(repo, board, frames, listed, not_exported(board, frames, rules, selection)))
    old = out_root / f".{repo.name}.old"
    if old.exists():
        shutil.rmtree(old)
    if final.exists():
        final.rename(old)
    out.rename(final)
    if old.exists():
        shutil.rmtree(old)
    out = final
    index_path = out_root / "index.json"
    with open(out_root / ".index.lock", "w") as lock:  # two repos may be exported at the same time
        fcntl.flock(lock, fcntl.LOCK_EX)
        _update_index(index_path, repo)
    return out


def _update_index(index_path: Path, repo: RepoConfig) -> None:
    index = json.loads(index_path.read_text(encoding="utf-8")) if index_path.exists() else {"repos": []}
    entry = {"name": repo.name, "display_name": repo.display_name, "github": repo.github}
    index["repos"] = sorted([r for r in index["repos"] if r["name"] != repo.name] + [entry], key=lambda r: r["name"])
    partial = index_path.with_suffix(".partial")
    _dump(partial, index)
    partial.replace(index_path)


def top_findings(board: Board, frame_key: str, limit: int = 20) -> list[tuple[int, str]]:
    """Rank and finding key of the top findings of one snapshot. The double-run test compares these."""
    ranked = sorted(board.notes("finding.ranked", frames=[frame_key]), key=lambda n: n.payload["rank"])
    return [(n.payload["rank"], n.payload["finding_key"]) for n in ranked[:limit]]
