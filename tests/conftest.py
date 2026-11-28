from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

# Command output must read the same on a terminal, in a pipe and in CI: no colours, no line wrapping.
os.environ.pop("FORCE_COLOR", None)
os.environ["NO_COLOR"] = "1"
os.environ["TERM"] = "dumb"
os.environ["COLUMNS"] = "200"

from checky.board.store import Board  # noqa: E402
from checky.config import RepoConfig  # noqa: E402
from checky.llm.gateway import FakeGateway  # noqa: E402
from checky.runner.runner import Runner  # noqa: E402
from fixtures.build_fixture import (  # noqa: E402
    build_fixture,
    build_storefront,
    fixture_config_dict,
    storefront_config_dict,
)


@pytest.fixture(scope="session")
def shop(tmp_path_factory) -> dict:
    """The example repository, built once per test session."""
    root = tmp_path_factory.mktemp("shop")
    repo = build_fixture(root)
    return {"repo": repo, "cache": root / "github-cache", "root": root}


@pytest.fixture()
def shop_config(shop) -> RepoConfig:
    return RepoConfig.model_validate(fixture_config_dict(shop["repo"], shop["cache"]))


@pytest.fixture(scope="session")
def storefront(tmp_path_factory) -> dict:
    """The second example repository, which uses the shop. Built once per test session."""
    root = tmp_path_factory.mktemp("storefront")
    repo = build_storefront(root)
    return {"repo": repo, "cache": root / "storefront-cache", "root": root}


@pytest.fixture()
def storefront_config(storefront) -> RepoConfig:
    return RepoConfig.model_validate(storefront_config_dict(storefront["repo"], storefront["cache"]))


@pytest.fixture()
def board(tmp_path) -> Board:
    store = Board(tmp_path / "board.sqlite")
    yield store
    store.close()


def run_pipeline(cfg: RepoConfig, board_file: Path, **kw) -> tuple[Board, Runner]:
    """Run every discovered thinker on the example repo with the fake model gateway."""
    store = Board(board_file)
    kw.setdefault("gateway", FakeGateway())
    kw.setdefault("log", lambda _m: None)
    runner = Runner(cfg, store, **kw)
    runner.run()
    return store, runner


@pytest.fixture(scope="session")
def shop_board(shop, tmp_path_factory) -> tuple[Board, Runner]:
    """One full run of all thinkers on the example repo, shared by the tests that only read."""
    cfg = RepoConfig.model_validate(fixture_config_dict(shop["repo"], shop["cache"]))
    return run_pipeline(cfg, tmp_path_factory.mktemp("board") / "shop.sqlite")


def requires(*thinker_ids: str):
    """Skip a test when a thinker it needs is not in this build. The build stages are stacked:
    a test of an early stage may check behaviour that only shows with a thinker of a later one."""
    from checky.runner.runner import discover

    missing = sorted(set(thinker_ids) - {t.id for t in discover()})
    return pytest.mark.skipif(bool(missing), reason=f"needs {', '.join(missing)} from a later build stage")
