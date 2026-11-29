"""Every setting a thinker reads while it runs is part of its fingerprint (docs/adr/0316).

A thinker runs again when its input set changes, and the fingerprint is the part of the input set that is no
note: thresholds of the ranking and limits of the repo. A setting that a thinker reads but leaves out of its
fingerprint can change without a new run, and the board then shows results of the old value.
"""

from __future__ import annotations

from typing import Any

from checky.board.model import canonical
from checky.board.store import Board
from checky.config import RepoConfig
from checky.llm.gateway import FakeGateway
from checky.runner.runner import Runner, discover

# Read while running, and no part of the input set, with the reason.
NO_INPUT = {
    "adr.retro reads limits.adr_budget_tokens": "moves where a run stops: that run is partial and goes on later",
    "adr.retro reads limits.adr_ask": "off: the run asks nothing and is partial, so the next run asks",
    "detector.change reads limits.cochange_max_files": "only stands in for a history.cochange note without max_files",
}


class Recording(dict):
    """A dict of settings that notes which values were read, by their path."""

    def __init__(self, data: dict[str, Any], path: tuple[str, ...], seen: set[tuple[str, ...]]):
        super().__init__({k: Recording(v, (*path, k), seen) if isinstance(v, dict) else v for k, v in data.items()})
        self.path, self.seen = path, seen

    def _note(self, key: str, value: Any) -> Any:
        if not isinstance(value, dict):
            self.seen.add((*self.path, key))
        return value

    def __getitem__(self, key):
        return self._note(key, super().__getitem__(key))

    def get(self, key, default=None):
        return self._note(key, super().get(key, default)) if key in self else default

    def items(self):
        return [(key, self[key]) for key in self]

    def values(self):
        return [self[key] for key in self]


def other(value: Any) -> Any:
    """Another value of the same type."""
    if isinstance(value, bool):
        return not value
    if isinstance(value, int | float):
        return value * 2 + 1
    if isinstance(value, str):
        return value + "x"
    if isinstance(value, list):
        return [*value, *value[:1]] if value else ["x"]
    return {"other": True}


def test_every_setting_a_thinker_reads_is_in_its_fingerprint(shop_config, tmp_path, monkeypatch):
    seen: set[tuple[str, ...]] = set()
    read: dict[tuple[str, str], set[tuple[str, ...]]] = {}  # (thinker, frame) -> what its run read
    contexts: dict[tuple[str, str], Any] = {}
    limits: dict[str, Any] = {}  # the value each limit had when it was read, with the default of that call

    def limit(self, key, default, inner=RepoConfig.limit):
        seen.add(("limits", key))
        limits.setdefault(key, inner(self, key, default))
        return inner(self, key, default)

    monkeypatch.setattr(RepoConfig, "limit", limit)
    thinkers = discover()
    for thinker in thinkers:
        def run(ctx, thinker=thinker, inner=thinker.run):
            seen.clear()
            try:
                inner(ctx)
            finally:
                contexts[thinker.id, ctx.frame.key] = ctx
                read[thinker.id, ctx.frame.key] = set(seen)
        thinker.run = run
    store = Board(tmp_path / "board.sqlite")
    runner = Runner(shop_config, store, gateway=FakeGateway(), thinkers=thinkers, log=lambda _m: None)
    runner.settings["ranking"] = Recording(runner.settings["ranking"], ("ranking",), seen)
    runner.run()
    assert sum(len(paths) for paths in read.values()) > 20, "the thinkers of the example read settings"

    by_id = {t.id: t for t in thinkers}
    missing = []
    for (thinker_id, frame), paths in sorted(read.items()):
        ctx, fingerprint = contexts[thinker_id, frame], type(by_id[thinker_id]).fingerprint
        before = canonical(fingerprint(by_id[thinker_id], ctx))
        for path in sorted(paths):
            if path[0] == "limits":
                kept = dict(ctx.repo.limits)
                ctx.repo.limits[path[1]] = other(limits[path[1]])
            else:
                holder = runner.settings
                for key in path[:-1]:
                    holder = dict.__getitem__(holder, key)
                kept = dict.__getitem__(holder, path[-1])
                dict.__setitem__(holder, path[-1], other(kept))
            try:
                if canonical(fingerprint(by_id[thinker_id], ctx)) == before:
                    missing.append(f"{thinker_id} reads {'.'.join(path)}")
            finally:
                if path[0] == "limits":
                    ctx.repo.limits.clear()
                    ctx.repo.limits.update(kept)
                else:
                    dict.__setitem__(holder, path[-1], kept)
    store.close()
    assert sorted(set(missing) - NO_INPUT.keys()) == []
    assert sorted(NO_INPUT.keys() - set(missing)) == [], "an entry of NO_INPUT is not needed any more"
