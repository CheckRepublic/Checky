"""Find hot production files without a direct test reference.

A direct test reference is one of the two kinds test.map records: a test file imports the file, or a
test file calls one of its endpoints over HTTP (docs/adr/0273). One reference of either kind is enough:
this is no coverage measurement, and test.map does not read every way a test can build a path. A test
file that only carries the name of the file is no reference. The finding states it in
``measures.referenced_by_name``.

The summary says what was looked at for the file. Every finding says that no test file imports it. A
file with endpoints (``measures.endpoints``) also says what the look for calls over HTTP gave: no call
was found, or the endpoints could not be checked, because test.map read no call over HTTP in any test
file of the snapshot (the tests may send requests in a form it does not read) or could compare none of
the paths. A finding has no measure for the test files that import it or for the endpoints a test
calls: both are zero in every finding. A file without endpoints, and every file of a snapshot without an
API surface, names the import only.
The measures repeat the numbers of the hotspot: the commits of twelve months, the size of the file as
``_hotspots.size_measures`` states it, and ``complexity``, which counts functions plus decision points
(docs/adr/0312).
"""

from pathlib import PurePosixPath

from checky.board.model import Note, subject
from checky.runner.manifest import RunContext, Thinker, needs
from checky.thinkers._hotspots import size_measures, top_hotspot_paths


def _symbols(ctx: RunContext) -> Note | None:
    notes = ctx.board.notes("code.symbols", frames=[ctx.frame.key])
    return notes[-1] if notes else None


def _over_http(count: dict[str, int] | None, calls_read: bool) -> str:
    """What the summary says about calls of the endpoints of a file over HTTP. ``count`` is its entry in
    ``endpoints`` of the test map, ``calls_read`` whether test.map read such a call for any file."""
    if not count:
        return ""
    total, compared = count["total"], count["compared"]
    its = "its endpoint" if total == 1 else f"its {total} endpoints"
    if not calls_read:
        return f", and {its} could not be checked, because no call over HTTP was read in any test file"
    if not compared:
        paths = "its path" if total == 1 else "their paths"
        return f", and {its} could not be checked, because {paths} could not be compared"
    if compared < total:
        return (f", and no call over HTTP was found in a test file for the {compared} of {its} "
                "whose path could be compared")
    return f", and no call of {its if total == 1 else f'one of {its}'} over HTTP was found in a test file"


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
    version = "1.4.0"  # 1.4.0: the measures carry lines, functions and the most complex function (docs/adr/0312)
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
        file_tests, http_tests = tests["file_tests"], tests.get("http_tests", {})
        endpoints = tests.get("endpoints", {})  # empty when the snapshot has no API surface
        paths = sorted((p for p in hot_paths if not file_tests.get(p) and not http_tests.get(p)),
                       key=lambda p: (-rows[p], p))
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
            measures = {"hotspot": rows[path], "churn_12m": churn_rows.get(path),
                        **size_measures(files.get(path, {})),
                        "complexity": complexity_rows.get(path),
                        "referenced_by_name": bool(tests.get("by_name", {}).get(path))}
            if path in endpoints:
                measures["endpoints"] = endpoints[path]["total"]
            checked = f"no test file imports it{_over_http(endpoints.get(path), bool(http_tests))}"
            note = ctx.emit(ctx.note(
                "finding.candidate", f"{title}; {checked}.", subjects,
                {"commit": ctx.frame.commit, "detector": "untested_hotspot", "category": "testing",
                 "title": title, "measures": measures,
                 "files": [path], "modules": [module] if module else [],
                 "locations": _locations(ctx, path, files.get(path, {}).get("functions", []))},
                finding_key=f"untested_hotspot:{path}",
            ), sources=sources)
            if note:
                for evidence in (test_map, hotspot):
                    ctx.relate(note, evidence, "evidence", selector=path)
