"""metric.change: functions plus decision points, and churn, per file and per module at one snapshot.

Per file, as tables over the production files: complexity and loc as parse.treesitter counts
them, churn_12m (commits in the 365 days before the snapshot) and hotspot. A file that did not
change in that time has churn 0.

The metrics ``file.complexity`` and ``module.complexity`` keep their names. What they count is the
functions of a file plus its decision points, and every text says so: the number follows the lines
of the file and has no effect of its own at equal size (docs/adr/0312).

hotspot = percentile of churn_12m times percentile of complexity, 0..1. The percentile of a
value is the share of the other production files with a smaller value (``_stats``), so a file
without a commit has hotspot 0, however many functions and decision points it has.

Per module: complexity (sum over its production files) and churn_12m (commits that touched a
production file of the module, also at an earlier path of the file, each commit once).
"""

from __future__ import annotations

from typing import Any

from checky.board.model import subject
from checky.runner.manifest import RunContext, Thinker, needs
from checky.thinkers._stats import percentile_ranks


class MetricChange(Thinker):
    id = "metric.change"
    version = "1.1.0"  # 1.1.0: the texts say functions plus decision points (docs/adr/0312). 1.0.1: the module churn follows a renamed file
    type = "deterministic"
    level = 2
    stage = 2
    frame = "snapshot"
    detail = "all"
    consumes = needs("history.churn", "code.symbols")
    produces = ("metric.value",)

    def run(self, ctx: RunContext) -> None:
        churn_note = ctx.one("history.churn")
        symbols_note = ctx.one("code.symbols")
        if churn_note is None or symbols_note is None:
            return
        label = ctx.frame.label
        symbols: dict[str, dict[str, Any]] = ctx.attachment(symbols_note)["files"]
        history = ctx.attachment(churn_note)
        changed: dict[str, dict[str, Any]] = history["files"]
        production = [p for p in sorted(symbols) if ctx.repo.role_of(p) == "production"]

        complexity = {p: symbols[p]["complexity"] for p in production}
        loc = {p: symbols[p]["loc"] for p in production}
        churn = {p: changed[p]["commits_12m"] if p in changed else 0 for p in production}
        churn_rank, complexity_rank = percentile_ranks(churn), percentile_ranks(complexity)
        hotspot = {p: round(churn_rank[p] * complexity_rank[p], 4) for p in production}

        def emit(metric: str, scope: str, value: float, summary: str, module: str | None = None, unit: str = "",
                 rows: dict[str, float] | None = None) -> None:
            who = subject("module", module) if module else subject("repo", ctx.repo.name)
            payload = {"metric": metric, "scope": scope, "value": value, "unit": unit, "commit": ctx.frame.commit}
            ctx.emit(ctx.note("metric.value", summary, [who], payload,
                              attachment={"rows": rows} if rows is not None else None),
                     sources=[churn_note, symbols_note])

        tables = (
            ("file.complexity", complexity, "functions plus decision points", "its functions plus decision points"),
            ("file.loc", loc, "lines", "its lines of code without blank lines"),
            ("file.churn_12m", churn, "commits", "the commits that changed it in the twelve months before"),
            ("file.hotspot", hotspot, "", "its hotspot value, the percentile of its churn times the percentile of "
                                          "its functions plus decision points"),
        )
        for metric, rows, unit, what in tables:
            top = min(rows, key=lambda p, rows=rows: (-rows[p], p)) if rows else None
            best = f"; the highest is {rows[top]} for {top}" if top else ""
            emit(metric, "file_table", len(rows),
                 f"For each of the {len(rows)} production files at {label}: {what}{best}.", unit=unit, rows=rows)

        by_module: dict[str, int] = {}
        for path in production:
            module = ctx.repo.module_of(path)[0]
            if module:
                by_module[module] = by_module.get(module, 0) + complexity[path]
        module_churn = history.get("modules", {})
        for module in sorted(by_module):
            emit("module.complexity", "module", by_module[module],
                 f"At {label}, the functions plus decision points of the production files of the module {module} "
                 f"sum to {by_module[module]}.", module, "functions plus decision points")
            commits = module_churn.get(module, {}).get("commits_12m", 0)
            emit("module.churn_12m", "module", commits,
                 f"At {label}, {commits} commits of the twelve months before touched the production files of the "
                 f"module {module}, also at their earlier paths.", module, "commits")
        ctx.log(f"{label}: {len(production)} production files, {sum(1 for v in hotspot.values() if v)} with a "
                f"hotspot value above 0")
