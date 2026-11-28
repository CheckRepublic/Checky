"""detector.review: thinly reviewed lines that land in a module much else depends on.

A finding per module, not per file: a file finding fired on dozens of files of the same busy module, and the
question a reader asks is where unread code piles up. The finding fires for a module when, in the
``review_thin_window_days`` before the snapshot,

- the module is at or above ``review_thin_reach_percentile`` of the module fan-in (the reach rank.score reads
  for a module finding),
- at least ``review_thin_min_module_lines`` lines were added to its production files by thinly reviewed pull
  requests (the rule of review.depth), and
- these are at least the share ``review_thin_min_share`` of the lines added there by pull requests with a review
  record. Changes without a record and pull requests of bots count neither way.

The window ends at the snapshot, so every snapshot has its own count. Locations are the start of the files
that took the most of these lines. The evidence is the review notes of the largest of these pull requests,
each of which leads to its change and its pull request. See docs/adr/0281.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from checky.runner.manifest import RunContext, Thinker, needs
from checky.thinkers._findings import HEAD_LINES, Draft, location, write
from checky.thinkers._stats import Metrics, percentile_ranks
from checky.thinkers.review_depth import THRESHOLDS as RULE

THRESHOLDS = ("review_thin_window_days", "review_thin_reach_percentile", "review_thin_min_module_lines",
              "review_thin_min_share", *RULE)
EVIDENCE = 20  # review notes per finding; measures count all of them
PLACES = 3


def _date(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)


def _plural(count: int, noun: str) -> str:
    return f"{count:,} {noun}{'' if count == 1 else 's'}"


def _approved_by(most: int) -> str:
    if most == 0:
        return "nobody approved"
    return "at most one person approved" if most == 1 else f"at most {most} people approved"


def _impact(module: str, lines: int, comments: int, fan_in: float, modules: int, most: int) -> str:
    """Why the finding matters, from its measures. It says what the module carries, not that the lines are wrong."""
    drew = "no inline review comment" if comments == 0 else f"{_plural(comments, 'inline review comment')} in all"
    users, others = int(fan_in), modules - 1
    if users == 0:
        where, reach = f"{module}, which no other module depends on yet", "stays in that module for now"
    else:
        verb = "depends" if users == 1 else "depend"
        where = (f"{module}, which the only other module depends on" if others == 1
                 else f"{module}, which {users} of the {others} other modules {verb} on")
        reach = "can reach " + ("that module" if users == 1 else f"those {users} modules")
    return (f"{lines:,} lines that {_approved_by(most)} and that drew {drew} landed in {where}. A mistake in them "
            f"{reach}, and the review record shows next to no discussion of them.")


def _action(module: str, largest: int, largest_lines: int, pulls: int, most: int) -> str:
    approvals = "an approval" if most == 0 else "a second approval" if most == 1 else f"at least {most + 1} approvals"
    read = (f"Read pull request #{largest} after the fact ({largest_lines:,} lines added to {module})" if pulls == 1
            else f"Read the largest of these pull requests after the fact, starting with #{largest} "
                 f"({largest_lines:,} lines added to {module})")
    return f"{read}, or require {approvals} for changes to {module}."


def _ordinal_rank(module: str, fan_in: dict[str, float]) -> int:
    """1 for the module with the highest fan-in. Equal values share the better place."""
    return 1 + sum(value > fan_in[module] for value in fan_in.values())


class DetectorReview(Thinker):
    id = "detector.review"
    version = "1.1.0"
    type = "deterministic"
    level = 2
    stage = 3
    frame = "snapshot"
    consumes = needs("change.review", "metric.value")
    produces = ("finding.candidate",)

    def fingerprint(self, ctx: RunContext) -> Any:
        thresholds = ctx.settings["ranking"]["thresholds"]
        return {"thresholds": {key: thresholds[key] for key in THRESHOLDS},
                "cap": ctx.repo.limit("max_candidates_per_detector", 40)}

    def run(self, ctx: RunContext) -> None:
        thresholds = ctx.settings["ranking"]["thresholds"]
        metrics = Metrics(ctx, ctx.inputs("metric.value", frame=ctx.frame.key))
        fan_in = metrics.values("module.fan_in")
        if not fan_in:
            ctx.log(f"{ctx.frame.label}: no module fan-in at this snapshot, nothing to place")
            return
        reach = percentile_ranks(fan_in)
        end = _date(ctx.frame.date)
        start = end - timedelta(days=thresholds["review_thin_window_days"])
        notes = [n for n in ctx.inputs("change.review")
                 if not n.payload["bot"] and start < _date(n.payload["merged_at"]) <= end]
        present = set(metrics.rows("file.reach")) or set(metrics.rows("file.loc"))
        loc = metrics.rows("file.loc")

        added: dict[str, int] = {}
        thin: dict[str, list[tuple[int, Any]]] = {}
        for note in notes:
            for module, lines in note.payload["module_added"].items():
                added[module] = added.get(module, 0) + lines
                if note.payload["thin"]:
                    thin.setdefault(module, []).append((lines, note))

        drafts: list[Draft] = []
        for module in sorted(thin):
            if module not in reach or reach[module] < thresholds["review_thin_reach_percentile"]:
                continue
            group = sorted(thin[module], key=lambda item: (-item[0], item[1].payload["pr_number"]))
            lines = sum(item[0] for item in group)
            share = lines / added[module]
            if lines < thresholds["review_thin_min_module_lines"] or share < thresholds["review_thin_min_share"]:
                continue
            files: dict[str, int] = {}
            for _lines, note in group:
                for path, count in note.payload["file_added"].items():
                    if ctx.repo.module_of(path)[0] == module and (not present or path in present):
                        files[path] = files.get(path, 0) + count
            top_files = sorted(files, key=lambda path: (-files[path], path))
            changes = [note.payload for _lines, note in group]
            rank, modules = _ordinal_rank(module, fan_in), len(fan_in)
            most = thresholds["review_thin_max_approvals"]
            pulls = len(group)
            title = f"{module} took {lines:,} lines through {_plural(pulls, 'thinly reviewed pull request')}"
            no_approval = sum(c["approvals"] == 0 for c in changes)
            self_merged = sum(c["self_merge"] for c in changes)
            comments = sum(c["review_comments"] for c in changes)
            summary = (
                f"{title} in the {thresholds['review_thin_window_days']} days up to {ctx.frame.date[:10]}. "
                f"That is {share * 100:.0f}% of the {added[module]:,} lines added to {module} by pull "
                f"requests with a review record in that time. Of these pull requests {no_approval} had no approval "
                f"and {self_merged} {'was' if self_merged == 1 else 'were'} merged by the author; together they "
                f"drew {_plural(comments, 'review comment')}. {module} ranks {rank} of {modules} "
                f"modules by fan-in (modules that "
                f"depend on it). Thinly reviewed means at most {_plural(most, 'approval')} "
                f"and at most {thresholds['review_thin_max_comments_per_100']} review comments per 100 changed "
                f"lines, on a pull request of at least {thresholds['review_thin_min_lines']} changed lines."
            )
            largest, largest_lines = group[0][1].payload["pr_number"], group[0][0]
            payload = {
                "category": "change_risk", "title": title,
                # Stated without a model: the risk and a next step follow from the measures alone, so the page
                # can show them for every thin_review finding, judged or not.
                "impact": _impact(module, lines, comments, fan_in[module], modules, most),
                "action": _action(module, largest, largest_lines, pulls, most),
                "measures": {
                    "thin_lines": lines, "added_lines": added[module], "thin_share": round(share, 4),
                    "thin_pull_requests": len(group), "without_approval": no_approval,
                    "self_merged": self_merged, "review_comments": comments,
                    "fan_in": fan_in[module], "fan_in_rank": rank, "modules": modules,
                    "reach_percentile": reach[module], "window_from": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "window_to": ctx.frame.date,
                },
                "locations": [location(path, 1, max(1, min(HEAD_LINES, int(loc.get(path) or HEAD_LINES))),
                                       f"took {files[path]:,} of these lines") for path in top_files[:PLACES]],
                "modules": [module], "files": top_files[:PLACES],
                "details": {"pull_requests": [c["pr_number"] for c in changes[:EVIDENCE]]},
            }
            evidence = [(note, note.payload["change_id"]) for _lines, note in group[:EVIDENCE]]
            if "module.fan_in" in metrics.module and module in metrics.module["module.fan_in"]:
                evidence.append((metrics.module["module.fan_in"][module], module))
            drafts.append(Draft("thin_review", module, (-lines * reach[module], module), summary, payload, evidence))

        written = write(ctx, drafts, [])
        ctx.log(f"{ctx.frame.label}: {len(notes)} pull requests with a review record in the window, "
                + (", ".join(f"{n} {d}" for d, n in written.items()) or "no findings"))
