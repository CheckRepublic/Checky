"""detector.rules: checks the dependency graph of a snapshot against the rules the repo states.

Two rule types (see the Rule schema):

- allowed_access: other modules may use a module only through the listed sub-packages. Every
  production edge between two files under ``modules_under`` whose target file lies outside these
  sub-packages of its module is a violation. Not checked: targets in a module of
  ``exempt_modules`` (the module has no such rule) and target classes on the ignore list of
  their module. This follows the architecture test of Artemis, which looks at the target only.
- forbidden_dependency: every production edge from a file of module ``from`` to a file of module ``to``.

One finding per rule, source module and target module. The check works on the imports the
resolver found, not on bytecode. Edges the resolver marked as heuristic count and are named as such.
The subject starts with the source module, so rank.score takes reach and activity from the modules,
and ``measures.file_edges`` and ``measures.heuristic_file_edges`` count the violating imports only, so
the confidence of the ranking is the share of them the resolver found through an import.

At most ``max_candidates_per_detector`` findings are written per rule and snapshot, the largest
first. The true numbers stand in one rule.check note per checked rule and snapshot: violating
imports, module pairs and findings written. A view reads the count from there. See docs/adr/0155
for why this is not a metric.value note.

A rule can rest on a decision: it names one in the field ``adr`` (a decision id), or its
``source_path`` is the file of a decision. Such a rule is checked only while a decision with origin
"documented" or "confirmed" stands behind it that is neither superseded nor rejected. A derived
decision is a draft and never causes a violation. See docs/adr/0061.
"""

from __future__ import annotations

from pathlib import PurePosixPath
from typing import Any

from checky.board.model import Note, subject
from checky.runner.manifest import RunContext, Thinker, needs, optional

MAX_LOCATIONS = 10
MAX_FILES = 20
BINDING_ORIGINS = ("documented", "confirmed")
Edge = tuple[int, str, int, str]  # heuristic flag, source file, line, target file


def ignored_paths(class_names: list[str]) -> tuple[str, ...]:
    """Path endings of the files that hold the given classes. A nested class lives in the file of its outer class."""
    out: set[str] = set()
    for name in class_names:
        parts = name.split(".")
        while parts:
            out.add("/".join(parts) + ".java")
            if len(parts) < 2 or not parts[-2][:1].isupper():
                break
            parts.pop()
    return tuple(sorted(out))


def access_violations(graph: dict[str, Any], params: dict[str, Any]) -> dict[tuple[str, str], list[Edge]]:
    prefix = str(params.get("modules_under", "")).rstrip("/") + "/"
    allowed = set(params.get("allowed_subpackages", []))
    exempt = set(params.get("exempt_modules", []))
    ignored = {module: ignored_paths(names) for module, names in (params.get("ignored") or {}).items()}
    files, file_module, modules = graph["files"], graph["file_module"], graph["modules"]
    found: dict[tuple[str, str], list[Edge]] = {}
    for src, dst, line, flag in graph["edges"]:
        a, b = file_module[src], file_module[dst]
        if a < 0 or b < 0 or a == b or modules[b] in exempt:
            continue
        source, target = files[src], files[dst]
        if not (source.startswith(prefix) and target.startswith(prefix)):
            continue
        inside = target[len(prefix):].split("/")  # module folder, sub-package, ..., file
        if len(inside) > 2 and inside[1] in allowed:
            continue
        if any(target.endswith("/" + ending) for ending in ignored.get(modules[b], ())):
            continue
        found.setdefault((modules[a], modules[b]), []).append((flag, source, line, target))
    return found


def forbidden_edges(graph: dict[str, Any], params: dict[str, Any]) -> dict[tuple[str, str], list[Edge]]:
    files, file_module, modules = graph["files"], graph["file_module"], graph["modules"]
    pair = (params.get("from"), params.get("to"))
    if pair[0] not in modules or pair[1] not in modules:
        return {}
    a, b = modules.index(pair[0]), modules.index(pair[1])
    edges = [(flag, files[src], line, files[dst]) for src, dst, line, flag in graph["edges"]
             if file_module[src] == a and file_module[dst] == b]
    return {pair: edges} if edges else {}


CHECKS = {"allowed_access": access_violations, "forbidden_dependency": forbidden_edges}


def decision_behind(rule: Note, decisions: list[Note]) -> tuple[bool, Note | None]:
    """(the rule may cause a violation, the decision in force behind it or None)."""
    named, path = rule.payload.get("adr"), rule.payload.get("source_path")
    behind = [d for d in decisions if (named and d.payload["adr_id"] == named)
              or (path and d.payload.get("path") == path)]
    in_force = [d for d in behind if d.payload["origin"] in BINDING_ORIGINS
                and d.payload.get("adr_status") not in ("superseded", "rejected")]
    if in_force:
        return True, in_force[0]
    return not (named or behind), None


class DetectorRules(Thinker):
    id = "detector.rules"
    version = "1.1.0"
    type = "deterministic"
    level = 2
    stage = 3
    frame = "snapshot"
    consumes = needs("code.dependency_graph", "rule") + optional("adr")
    produces = ("finding.candidate", "rule.check")

    def fingerprint(self, ctx: RunContext) -> Any:
        return {"cap": ctx.repo.limit("max_candidates_per_detector", 40)}

    def run(self, ctx: RunContext) -> None:
        graph_note = ctx.one("code.dependency_graph")
        if graph_note is None:
            return
        graph = ctx.attachment(graph_note)
        decisions = ctx.inputs("adr")
        cap = ctx.repo.limit("max_candidates_per_detector", 40)
        for rule in sorted(ctx.inputs("rule"), key=lambda n: n.payload["rule_id"]):
            p = rule.payload
            check = CHECKS.get(p["type"])
            if check is None:
                ctx.reject("rule", f"rule {p['rule_id']} has the unknown type {p['type']}", "rule", rule.summary)
                continue
            binding, decision = decision_behind(rule, decisions)
            if not binding:
                ctx.log(f"rule {p['rule_id']} is not checked: no documented or confirmed decision stands behind it")
                continue
            found = check(graph, p.get("params") or {})
            order = sorted(found, key=lambda pair: (-len(found[pair]), pair))
            edges = sum(len(found[pair]) for pair in order)
            ctx.log(f"rule {p['rule_id']} at {ctx.frame.label}: {len(order)} module pairs with {edges} imports"
                    + (f", the {cap} largest are written" if len(order) > cap else ""))
            self._check(ctx, graph_note, rule, decision, edges, len(order), min(len(order), cap))
            for pair in order[:cap]:
                self._finding(ctx, graph_note, rule, decision, pair, sorted(found[pair]))

    @staticmethod
    def _check(ctx: RunContext, graph_note: Note, rule: Note, decision: Note | None, edges: int, pairs: int,
               written: int) -> None:
        """The true numbers of one rule at this snapshot, also when the cap cut the findings or there are none."""
        rule_id = rule.payload["rule_id"]
        if not pairs:
            summary = f"At {ctx.frame.label} no import breaks the rule {rule_id}."
        else:
            summary = (f"At {ctx.frame.label} {edges} import{'' if edges == 1 else 's'} in {pairs} module "
                       f"pair{'' if pairs == 1 else 's'} break{'s' if edges == 1 else ''} the rule {rule_id}"
                       + (f"; the {written} largest pairs are findings." if written < pairs else "."))
        ctx.emit(
            ctx.note("rule.check", summary, [subject("rule", rule_id), subject("repo", ctx.repo.name)],
                     {"rule_id": rule_id, "violations": edges, "module_pairs": pairs, "findings_written": written,
                      "commit": ctx.frame.commit}),
            sources=[graph_note, rule, *([decision] if decision else [])])

    @staticmethod
    def _finding(ctx: RunContext, graph_note: Note, rule: Note, decision: Note | None, pair: tuple[str, str],
                 edges: list[Edge]) -> None:
        p = rule.payload
        source, target = pair
        sources = sorted({e[1] for e in edges})
        heuristic = sum(e[0] for e in edges)
        imports = f"{len(edges)} import{'s' if len(edges) != 1 else ''} in {len(sources)} file{'s' if len(sources) != 1 else ''}"
        named = f" ({heuristic} of them heuristic)" if heuristic else ""
        approximation = (p.get("approximation") or "").split(". ")[0].strip().rstrip(".")
        how = f"the check works on imports{f' ({approximation})' if approximation else ''}"
        if p["type"] == "allowed_access":
            names = list(p["params"].get("allowed_subpackages", []))
            packages = " and ".join(filter(None, [", ".join(names[:-1]), *names[-1:]]))
            title = f"{source} uses {target} outside its api: {imports}"
            summary = (f"At {ctx.frame.label} {source} uses {target} outside the packages {packages} with {imports}{named}, "
                       f"against the rule {p['rule_id']}; {how}.")
        else:
            title = f"{source} depends on {target}, which the rule forbids"
            summary = (f"At {ctx.frame.label} {source} depends on {target} with {imports}{named}, "
                       f"which the rule {p['rule_id']} forbids; {how}.")
        targets: dict[str, int] = {}
        for edge in edges:
            targets[edge[3]] = targets.get(edge[3], 0) + 1
        selector = f"{source}->{target}"
        payload = {
            "commit": ctx.frame.commit, "detector": "rule_violation", "category": "architecture", "title": title,
            "measures": {"edges": len(edges), "files": len(sources), "target_files": len(targets),
                         "heuristic_edges": heuristic, "heuristic_share": round(heuristic / len(edges), 4),
                         "file_edges": len(edges), "heuristic_file_edges": heuristic},  # what rank.score reads
            "locations": [{"path": path, "start": line, "end": line,
                           "role": f"{'heuristic reference to' if flag else 'import of'} {PurePosixPath(dst).name}"}
                          for flag, path, line, dst in edges[:MAX_LOCATIONS]],
            "graph_selectors": [selector], "modules": [source, target], "files": sources[:MAX_FILES],
            "details": {"rule_id": p["rule_id"], "rule_type": p["type"], "rule_title": p["title"],
                        "approximation": p.get("approximation", ""),
                        "decision": decision.payload["adr_id"] if decision else None,
                        "targets": [{"path": path, "edges": count} for path, count in
                                    sorted(targets.items(), key=lambda t: (-t[1], t[0]))[:MAX_LOCATIONS]]},
        }
        note = ctx.emit(
            ctx.note("finding.candidate", summary,
                     [subject("module", source), subject("module", target), subject("rule", p["rule_id"])], payload,
                     finding_key=f"rule_violation:{p['rule_id']}|{source}|{target}"),
            sources=[graph_note, rule, *([decision] if decision else [])])
        if note is None:
            return
        ctx.relate(note, rule, "violates")
        if decision:
            ctx.relate(note, decision, "violates")
        ctx.relate(note, graph_note, "evidence", selector=selector)
