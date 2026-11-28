"""Export of a board to JSON files. The dashboard and the submission read only these.

Layout under ``results/<repo>/``: manifest.json, notes/<kind>.json, relations.json,
attachments/<note_id>.json. ``results/index.json`` lists the repos.
"""

from __future__ import annotations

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


def results_dir() -> Path:
    import os

    return Path(os.environ.get("CHECKY_RESULTS_DIR", project_root() / "results"))


def _dump(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=1) + "\n", encoding="utf-8")


def select_notes(board: Board) -> tuple[dict[str, Note], list[dict[str, Any]], dict[str, dict[str, int]]]:
    """Current notes of exported kinds, plus every note they point to, plus the relations between them."""
    current = board.current_note_ids()
    specs = kinds.all_kinds()
    selected: dict[str, Note] = {}
    for kind, spec in specs.items():
        if spec.export:
            for note in board.notes(kind):
                selected[note.id] = note
    omitted: dict[str, dict[str, int]] = {}
    relations: list[dict[str, Any]] = []
    queue = sorted(selected)
    seen_rel: set[tuple[str, str, str, str]] = set()
    while queue:
        note_id = queue.pop()
        outgoing = board.outgoing(note_id)
        derived = [r for r in outgoing if r.type == "derived_from"]
        skip_mass = len(derived) > DERIVED_EXPORT_LIMIT
        for rel in outgoing:
            if rel.dst not in selected:
                target = board.get(rel.dst)
                if target is None:
                    continue
                if rel.type == "derived_from" and skip_mass and not specs[target.kind].export:
                    counts = omitted.setdefault(note_id, {})
                    counts[target.kind] = counts.get(target.kind, 0) + 1
                    continue
                selected[target.id] = target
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
    return selected, relations, omitted


def build_manifest(repo: RepoConfig, board: Board, frames: list[Frame], notes: dict[str, Note]) -> dict[str, Any]:
    runs = board.runs()
    current = board.current_run_ids()
    by_thinker: dict[str, dict[str, Any]] = {}
    by_model: dict[str, dict[str, Any]] = {}
    total = {"input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0}
    for run in runs:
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
            {"label": f.label, "commit": f.commit, "date": f.date, "frame": f.key} for f in frames if f.type == "snapshot"
        ],
        "pairs": [
            {"label": f.label, "from": f.commit_from, "to": f.commit, "frame": f.key, "from_label": f.label_from,
             "to_label": f.label_to}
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
        "usage": {**total, "by_thinker": dict(sorted(by_thinker.items())), "by_model": dict(sorted(by_model.items()))},
        "resolution": resolution,
    }


def export_board(repo: RepoConfig, board: Board, frames: list[Frame], out_root: Path | None = None) -> Path:
    out_root = out_root or results_dir()
    out = out_root / repo.name
    if out.exists():
        shutil.rmtree(out)
    notes, relations, omitted = select_notes(board)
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
        by_kind.setdefault(note.kind, []).append(item)
        if note.attachment_hash and specs[note.kind].export_attachment:
            path = out / "attachments" / f"{note.id}.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(board.attachment(note), ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    for kind, items in by_kind.items():
        _dump(out / "notes" / f"{kind}.json", {"kind": kind, "notes": items})
    _dump(out / "relations.json", relations)
    _dump(out / "manifest.json", build_manifest(repo, board, frames, notes))
    index_path = out_root / "index.json"
    index = json.loads(index_path.read_text(encoding="utf-8")) if index_path.exists() else {"repos": []}
    entry = {"name": repo.name, "display_name": repo.display_name, "github": repo.github}
    index["repos"] = sorted([r for r in index["repos"] if r["name"] != repo.name] + [entry], key=lambda r: r["name"])
    _dump(index_path, index)
    return out


def top_findings(board: Board, frame_key: str, limit: int = 20) -> list[tuple[int, str]]:
    """Rank and finding key of the top findings of one snapshot. The double-run test compares these."""
    ranked = sorted(board.notes("finding.ranked", frames=[frame_key]), key=lambda n: n.payload["rank"])
    return [(n.payload["rank"], n.payload["finding_key"]) for n in ranked[:limit]]
