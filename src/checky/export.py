"""Export of a board to JSON files. The dashboard and the submission read only these.

Layout under ``results/<repo>/``: manifest.json, notes/<kind>.json, relations.json,
attachments/<note_id>.json. ``results/index.json`` lists the repos.
"""

from __future__ import annotations

import fcntl
import gzip
import json
import shutil
from pathlib import Path
from typing import Any

from checky import kinds
from checky.board.model import Frame, Note
from checky.board.store import Board
from checky.config import RepoConfig, project_root
from checky.runner.runner import now_iso

DERIVED_EXPORT_LIMIT = 50  # a note with more sources than this keeps a count instead of the links
# Light frames (the quarterly snapshots and the steps between them) exist for metrics and drift over time.
# Only these kinds are exported for them, and no attachments, so the export stays small enough for Git.
LIGHT_FRAME_KINDS = {"repo.snapshot", "metric.value", "drift.item", "api.surface"}


def results_dir() -> Path:
    import os

    return Path(os.environ.get("CHECKY_RESULTS_DIR", project_root() / "results"))


def _dump(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=1) + "\n", encoding="utf-8")


def _dump_lines(path: Path, head: str, items: list[dict[str, Any]], tail: str) -> None:
    """A JSON file with one item per line: small, and a diff shows which item changed."""
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ",\n".join(json.dumps(i, ensure_ascii=False, sort_keys=True, separators=(",", ":")) for i in items)
    path.write_text(f"{head}\n{lines}\n{tail}\n", encoding="utf-8")


def _light_detail(note: Note, light_frames: set[str]) -> bool:
    """A note of a light frame whose content is not exported."""
    return note.frame in light_frames and (
        note.kind not in LIGHT_FRAME_KINDS or note.payload.get("scope") == "file_table")


def select_notes(board: Board, light_frames: set[str] | None = None,
                 ) -> tuple[dict[str, Note], set[str], list[dict[str, Any]], dict[str, dict[str, int]]]:
    """Current notes of exported kinds, plus every note they point to, plus the relations between them.

    Returns the notes, the ids among them that are exported as an envelope without payload (detail of
    light frames that a chain still leads through), the relations, and counts of omitted mass sources.
    """
    current = board.current_note_ids()
    specs = kinds.all_kinds()
    light_frames = light_frames or set()
    selected: dict[str, Note] = {}
    for kind, spec in specs.items():
        if spec.export:
            for note in board.notes(kind):
                if not _light_detail(note, light_frames):
                    selected[note.id] = note
    stubs: set[str] = set()
    left_out: dict[str, list[tuple[str, str]]] = {}
    relations: list[dict[str, Any]] = []
    queue = sorted(selected)
    seen_rel: set[tuple[str, str, str, str]] = set()
    while queue:
        note_id = queue.pop()
        note = selected[note_id]
        # a replaced note is traced through the relations of the run that wrote it
        outgoing = board.outgoing(note_id) if note_id in current else board.outgoing_of_revision(note)
        derived = [r for r in outgoing if r.type == "derived_from"]
        skip_mass = len(derived) > DERIVED_EXPORT_LIMIT
        for rel in outgoing:
            if rel.dst not in selected:
                target = board.get(rel.dst)
                if target is None:
                    continue
                if rel.type == "derived_from" and skip_mass and not specs[target.kind].export:
                    left_out.setdefault(note_id, []).append((target.kind, target.id))
                    continue
                selected[target.id] = target
                if _light_detail(target, light_frames):
                    stubs.add(target.id)
                queue.append(target.id)
            key = (rel.src, rel.dst, rel.type, rel.selector)
            if key not in seen_rel:
                seen_rel.add(key)
                relations.append(rel.to_json())
    # relations that point at an exported note from another exported note (for example evidence added later)
    for rel in board.relations():
        key = (rel.src, rel.dst, rel.type, rel.selector)
        if key not in seen_rel and rel.src in selected and rel.dst in selected and rel.src in current:
            seen_rel.add(key)
            relations.append(rel.to_json())
    relations.sort(key=lambda r: (r["from"], r["to"], r["type"], r["selector"]))
    # count as omitted only what really is not in the export (another note may have pulled a source in)
    omitted: dict[str, dict[str, int]] = {}
    for note_id, targets in left_out.items():
        for kind, target_id in targets:
            if target_id not in selected:
                counts = omitted.setdefault(note_id, {})
                counts[kind] = counts.get(kind, 0) + 1
    return selected, stubs, relations, omitted


def build_manifest(repo: RepoConfig, board: Board, frames: list[Frame], notes: dict[str, Note]) -> dict[str, Any]:
    runs = board.runs()
    current = board.current_run_ids()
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
    return {
        "repo": repo.name,
        "display_name": repo.display_name,
        "github": repo.github,
        "default_ref": repo.default_ref,
        "cutoff": repo.cutoff,
        "generated_at": now_iso(),
        "snapshots": [
            # key false: a light snapshot, exported with its metrics only (no graph, no findings)
            {"label": f.label, "commit": f.commit, "date": f.date, "frame": f.key, "key": f.key_frame}
            for f in frames if f.type == "snapshot"
        ],
        "pairs": [
            {"label": f.label, "from": f.commit_from, "to": f.commit, "frame": f.key, "from_label": f.label_from,
             "to_label": f.label_to, "key": f.key_frame}
            for f in frames if f.type == "pair"
        ],
        "kinds": dict(sorted(counts.items())),
        "board_kinds": board.counts_by_kind(),
        "runs": [
            {"thinker": r["thinker"], "version": r["version"], "type": r["type"], "frame": r["frame"].get("label"),
             "frame_key": r["frame_key"], "status": r["status"], "input_tokens": r["input_tokens"],
             "output_tokens": r["output_tokens"], "cost_usd": r["cost_usd"], "model": r["model"],
             "notes": len(r["output_ids"]), "rejected": len(r["rejected"]), "rejections": r["rejected"][:20],
             "error": (r["error"] or "").splitlines()[0] if r["error"] else None, "current": r["id"] in current}
            for r in runs
        ],
        # usage: everything ever spent on this board. usage_analysis: only the runs whose output is shown.
        "usage": {**total, "by_thinker": dict(sorted(by_thinker.items())), "by_model": dict(sorted(by_model.items()))},
        "usage_analysis": analysis,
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
    frames = frames if frames is not None else frames_from_board(board)
    out = out_root / f".{repo.name}.new"
    if out.exists():
        shutil.rmtree(out)
    light = {f.key for f in frames if not f.key_frame}
    notes, stubs, relations, omitted = select_notes(board, light)
    current = board.current_note_ids()
    specs = kinds.all_kinds()
    by_kind: dict[str, list[dict[str, Any]]] = {}
    for note_id in sorted(notes):
        note = notes[note_id]
        item = note.to_json()
        # false: a replaced note that is exported only because an exported note still points to it
        item["current"] = note_id in current
        if note_id in omitted:
            item["omitted_sources"] = dict(sorted(omitted[note_id].items()))
        if note_id in stubs:
            # detail of a light frame: the envelope stays, so a chain that leads through it can be followed
            item["payload"] = {}
            item["payload_omitted"] = True
        by_kind.setdefault(note.kind, []).append(item)
        if note.attachment_hash and specs[note.kind].export_attachment and note.frame not in light:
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
    _dump(out / "manifest.json", build_manifest(repo, board, frames, listed))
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
