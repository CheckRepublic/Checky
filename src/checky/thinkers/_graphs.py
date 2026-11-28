"""Reading help for the dependency graph note. Shared by the thinkers of stage 2, holds no thinker.

The attachment of a ``code.dependency_graph`` note is compact: file names once, edges as index
quadruples. ``GraphView`` gives the questions the metric and detector thinkers ask of it:
which files are production code, which file edges lie between two modules, and which files or
modules form a cycle.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

import networkx as nx

from checky.board.model import Note

Edge = tuple[str, str, int, int]  # source file, target file, line of the import, flag (1 = heuristic)


def components(nodes: Iterable[Any], edges: Iterable[tuple[Any, Any]]) -> list[list[Any]]:
    """Strongly connected components with more than one node. Each sorted, the list sorted too."""
    graph = nx.DiGraph()
    graph.add_nodes_from(nodes)
    graph.add_edges_from(edges)
    found = [sorted(c) for c in nx.strongly_connected_components(graph) if len(c) > 1]
    return sorted(found)


class GraphView:
    def __init__(self, note: Note, attachment: dict[str, Any], role_of: Any = None):
        self.note = note
        self.files: list[str] = attachment["files"]
        self.modules: list[str] = attachment["modules"]
        self._file_module: list[int] = attachment["file_module"]
        self.edges: list[list[int]] = attachment["edges"]  # production code only
        marks = attachment.get("file_test")
        if marks is None:  # an older graph note: ask the configuration
            marks = [0 if role_of(path) == "production" else 1 for path in self.files]
        self.production: list[int] = [i for i, mark in enumerate(marks) if not mark]
        self._between: dict[tuple[str, str], list[Edge]] | None = None

    def module(self, index: int) -> str | None:
        module = self._file_module[index]
        return self.modules[module] if module >= 0 else None

    def module_of(self) -> dict[str, str | None]:
        return {self.files[i]: self.module(i) for i in self.production}

    def named_edges(self) -> list[Edge]:
        files = self.files
        return [(files[s], files[d], line, flag) for s, d, line, flag in self.edges]

    def between(self) -> dict[tuple[str, str], list[Edge]]:
        """File edges between two different modules, by (source module, target module), sorted."""
        if self._between is None:
            found: dict[tuple[str, str], list[Edge]] = {}
            for s, d, line, flag in self.edges:
                a, b = self.module(s), self.module(d)
                if a and b and a != b:
                    found.setdefault((a, b), []).append((self.files[s], self.files[d], line, flag))
            self._between = {pair: sorted(edges) for pair, edges in sorted(found.items())}
        return self._between

    def module_edges(self) -> dict[tuple[str, str], int]:
        """Weight of every module edge, from the payload of the note."""
        return {(e["src"], e["dst"]): e["weight"] for e in self.note.payload["module_edges"]}

    def module_cycles(self) -> list[list[str]]:
        names = [m["name"] for m in self.note.payload["modules"]]
        return components(names, self.module_edges())

    def file_cycles(self) -> list[list[int]]:
        """Cycles of the production file graph as lists of file indexes."""
        return components(self.production, ((s, d) for s, d, _line, _flag in self.edges))
