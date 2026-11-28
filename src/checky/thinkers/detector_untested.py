"""Find hot production files without a direct test reference."""

from pathlib import PurePosixPath

from checky.board.model import Note, subject
from checky.runner.manifest import RunContext, Thinker, needs
from checky.thinkers._hotspots import top_hotspot_paths


def _symbols(ctx: RunContext) -> Note | None:
    notes = ctx.board.notes("code.symbols", frames=[ctx.frame.key])
    return notes[-1] if notes else None


def _locations(ctx, path, functions):
    if not functions:
        try:
            end = min(30, len(ctx.read_file(path).splitlines()))
        except KeyError:
            return []
        return [{"path": path, "start": 1, "end": end}] if end else []
    function = min(functions, key=lambda f: (-f["complexity"], f["start"], f["end"], f["name"]))
    return [{"path": path, "start": function["start"], "end": function["end"], "role": "most complex function"}]


class DetectorUntested(Thinker):
    id = "detector.untested"
    version = "1.1.0"
    level = 2
    stage = 4
    consumes = needs("code.test_map", "metric.value")
    produces = ("finding.candidate",)

    def fingerprint(self, ctx: RunContext):
        symbols = _symbols(ctx)
        return (ctx.settings["ranking"]["thresholds"]["hotspot_percentile"],
                ctx.repo.limit("max_candidates_per_detector", 40), symbols.id if symbols else None)

    def run(self, ctx: RunContext) -> None:
        test_map = ctx.one("code.test_map")
        metrics = {
            n.payload["metric"]: n for n in ctx.inputs("metric.value", frame=ctx.frame.key)
            if n.payload["scope"] == "file_table"
        }
        hotspot = metrics.get("file.hotspot")
        if test_map is None or hotspot is None:
            return
        tests = ctx.attachment(test_map)
        rows = ctx.attachment(hotspot)["rows"]
        hot_paths = top_hotspot_paths(rows, ctx.settings["ranking"]["thresholds"]["hotspot_percentile"])
        paths = sorted((p for p in hot_paths if not tests["file_tests"].get(p)), key=lambda p: (-rows[p], p))
        cap = ctx.repo.limit("max_candidates_per_detector", 40)
        if len(paths) > cap:
            ctx.log(f"Dropped {len(paths) - cap} candidates beyond the limit of {cap}.")
        if not paths[:cap]:
            return

        symbols = _symbols(ctx)
        files = ctx.attachment(symbols)["files"] if symbols else {}
        churn = metrics.get("file.churn_12m")
        complexity = metrics.get("file.complexity")
        churn_rows = ctx.attachment(churn)["rows"] if churn else {}
        complexity_rows = ctx.attachment(complexity)["rows"] if complexity else {}
        sources = [n for n in (test_map, hotspot, churn, complexity, symbols) if n is not None]
        for path in paths[:cap]:
            module, _ = ctx.repo.module_of(path)
            subjects = [subject("file", path)]
            if module:
                subjects.append(subject("module", module))
            title = f"Hotspot without a direct test reference: {PurePosixPath(path).name}"
            note = ctx.emit(ctx.note(
                "finding.candidate", f"{title}.", subjects,
                {"commit": ctx.frame.commit, "detector": "untested_hotspot", "category": "testing",
                 "title": title, "measures": {"hotspot": rows[path], "churn_12m": churn_rows.get(path),
                                             "complexity": complexity_rows.get(path),
                                             "referenced_by_name": bool(tests.get("by_name", {}).get(path))},
                 "files": [path], "modules": [module] if module else [],
                 "locations": _locations(ctx, path, files.get(path, {}).get("functions", []))},
                finding_key=f"untested_hotspot:{path}",
            ), sources=sources)
            if note:
                for evidence in (test_map, hotspot):
                    ctx.relate(note, evidence, "evidence", selector=path)
