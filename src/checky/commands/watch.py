"""``checky watch <repo>``: ``checky run`` in a loop, so the board and the export follow their sources.

One round per repo: update the sources when it is time (``git fetch`` on the clone, ``checky fetch`` for the
GitHub cache, and less often the reviews, see docs/adr/0280), run every thinker that has new input, and write
the export when a run changed something. The command is one process without a server. Stop it with Ctrl+C: the boards are as valid as after ``checky run``.
"""

from __future__ import annotations

import logging
import subprocess
import time
from collections.abc import Callable
from contextlib import closing
from pathlib import Path

import typer

from checky.board.doctor import check_board
from checky.board.lock import board_lock
from checky.board.store import Board
from checky.commands.fetch import WHAT, Transport, make_transport, run_fetch
from checky.commands.review import FIRST_STEP, apply_mode
from checky.config import RepoConfig, board_path, load_repo
from checky.export import export_board, exported_with_other_code, results_dir, status_path
from checky.gitrepo import GitRepo
from checky.llm.gateway import ModelGateway, ModelUnavailable, build_gateway
from checky.llm.usage import budget_state, now_iso
from checky.reviews import affected, waiting
from checky.runner.runner import Runner
from checky.runner.status import StatusFile

log = logging.getLogger("checky.watch")


def clone_url(github: str) -> str:
    return f"https://github.com/{github}.git"


def fetch_clone(cfg: RepoConfig, say: Callable[[str], None] = print) -> None:
    """``git fetch`` on the clone. A clone that cannot be fetched stays as it is. A clone that is missing
    is made from GitHub first, so a new machine or server needs no step by hand (docs/adr/0243)."""
    try:
        path = cfg.repo_path()
        if not path.exists() and cfg.github:
            say(f"no clone of {cfg.name} in {path}, cloning {cfg.github}")
            path.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run(["git", "clone", "--quiet", clone_url(cfg.github), str(path)], check=True, timeout=3600)
        git = GitRepo(path)
        git.fetch()
        git.close()
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError) as err:
        say(f"git fetch failed, the clone of {cfg.name} stays as it is: {err}")
        log.warning("%s: git fetch failed, the clone stays as it is: %s", cfg.name, err)


# The reviews cost few points of the GraphQL budget, but a walk takes about a quarter of an hour on Kafka. They
# have an interval of their own, so the hourly round stays as short as before (docs/adr/0280). The discussions
# read the pull requests of reviews.jsonl, so they come right after them (docs/adr/0315).
SLOW = ("reviews", "discussions")


def fetch_github(cfg: RepoConfig, say: Callable[[str], None] = print, transport: Transport | None = None) -> None:
    """``checky fetch`` for every endpoint but the reviews and discussions. A file that cannot be fetched stays."""
    if cfg.github:
        run_fetch(cfg, [w for w in WHAT if w not in SLOW], cfg.history_since, transport or make_transport(), say)


def fetch_reviews(cfg: RepoConfig, say: Callable[[str], None] = print, transport: Transport | None = None) -> None:
    """``checky fetch --what reviews,discussions``. Without a login the files stay as they are."""
    if cfg.github:
        run_fetch(cfg, list(SLOW), cfg.history_since, transport or make_transport(), say)


# What the status file says while a source is fetched: a fetch of the GitHub cache takes minutes, and the page
# must show it instead of the last round (docs/adr/0342).
PHASES = {"fetch_clone": "fetching the repository",
          "fetch_github": "fetching pull requests, issues and CI runs from GitHub",
          "fetch_reviews": "fetching reviews and discussions from GitHub"}


def fetch_sources(cfg: RepoConfig, due: list[Callable[..., None]], say: Callable[[str], None], *,
                  results: Path | None = None, source: str = "watch") -> None:
    """Fetch the sources that are due, and say so in the status file of the repo, with the last line of each
    fetch and a heartbeat. The round that follows writes its own status over it."""
    if not due:
        return
    status = StatusFile(status_path(cfg.name, results))
    status.write(state="running", source=source, round_started_at=now_iso(), finished_at=None, round=1, step=0,
                 steps=0, ran=0, failed=0, cost_usd=0.0, current=None, events=[], error=None,
                 budget=budget_state(), phase=PHASES.get(due[0].__name__, "fetching the sources"), detail=None)

    def told(text: str) -> None:
        say(text)
        status.write(often=True, detail=text[:200])

    with status.alive():
        for fetch in due:
            status.write(phase=PHASES.get(fetch.__name__, "fetching the sources"), detail=None)
            fetch(cfg, told)


def held_for_reviews(cfg: RepoConfig, store: Board, runner: Runner) -> set[str]:
    """The thinkers a round leaves out: those behind the decisions, while verdicts wait, the mode is "later"
    and the snapshots are the ones of the last run. A new commit moves the head, and then everything runs."""
    if apply_mode(cfg) != "later" or not waiting(store)["pending"]:
        return set()
    if store.get_meta("frames") != [frame.to_json() for frame in runner.frames]:
        return set()
    return affected(runner.order) - set(FIRST_STEP)


def cycle(cfg: RepoConfig, board_file: Path, gateway: ModelGateway, *, results: Path | None = None,
          say: Callable[[str], None] = print, source: str = "watch", interval: int | None = None,
          retry_after: dict[str, float] | None = None) -> bool:
    """Run every thinker that has new input. Returns True when the export was written.

    ``interval``: seconds until the next round, for the status file. None for a round that stands alone.
    ``retry_after``: when each unfinished run may be tried again, kept from round to round by the watcher."""
    told = {"source": source, "status": StatusFile(status_path(cfg.name, results), interval=interval)}
    with board_lock(board_file, lambda: say(f"Waiting for another command on {cfg.name}.")), \
            closing(Board(board_file)) as store:
        runner = Runner(cfg, store, gateway=gateway, log=say, retry_after=retry_after, **told)
        held = held_for_reviews(cfg, store, runner)
        if held:
            # verdicts wait and the repository has not moved: what stands behind the decisions stays as it is
            # until someone asks for it or a new commit comes (docs/adr/0270)
            runner.git.close()
            runner = Runner(cfg, store, gateway=gateway, log=say, only={t.id for t in runner.order} - held,
                            retry_after=retry_after, **told)
            say(f"{waiting(store)['pending']} reviewed decisions wait: the thinkers behind them run with the next "
                "commit, or with checky apply-reviews")
        store.set_meta("repo", cfg.name)
        report = runner.run()
        manifest = (results or results_dir()) / cfg.name / "manifest.json"
        if not runner.changed and not exported_with_other_code(manifest):
            return False
        for line in check_board(store) if runner.changed else []:
            say(f"board check: {line}")
        failed = sum(r["status"] == "failed" for r in report)
        told["status"].write(state="running", phase="writing the export for the pages")
        say(f"{len(report)} runs, {failed} failed, cost {sum(r['cost_usd'] for r in report):.4f} USD, "
            f"exported to {export_board(cfg, store, runner.frames, results)}")
        told["status"].write(state="idle", phase=None, finished_at=now_iso())
        return True


def register(app: typer.Typer) -> None:
    @app.command("watch")
    def watch(
        repos: list[str] = typer.Argument(..., help="Names of files in config/repos, or paths to YAML files."),
        interval: int = typer.Option(60, min=1, help="Seconds between two rounds."),
        fetch_interval: int = typer.Option(3600, min=0, help="Seconds between two `git fetch` of a clone. A new "
                                           "head runs every model thinker again."),
        github_interval: int = typer.Option(3600, min=0, help="Seconds between two fetches of the GitHub cache. "
                                            "Each one reads everything since history_since again."),
        review_interval: int = typer.Option(86400, min=0, help="Seconds between two fetches of the reviews of "
                                            "pull requests. A fetch reads every merged pull request since "
                                            "history_since again, about 15 minutes on Kafka."),
        llm: str | None = typer.Option(None, help="off | fake | live. Default: live when a key is set, else off."),
        results: Path | None = typer.Option(None, help="Folder for the export. Default: ./results"),
        once: bool = typer.Option(False, help="One round with a fetch of every source, then end."),
    ) -> None:
        """Keep the boards and the exports up to date until the command is stopped."""
        configs = [load_repo(repo) for repo in repos]
        try:
            gateway = build_gateway(llm)
        except ModelUnavailable as err:
            typer.echo(f"{err}. Run with --llm off or --llm fake.")
            raise typer.Exit(2) from err
        typer.echo(f"models: {gateway.mode}, a round every {interval}s, git fetch every {fetch_interval}s, "
                   f"GitHub cache every {github_interval}s, reviews every {review_interval}s")
        # per source: the seconds between two fetches, how to fetch, and when each repo was fetched last
        sources = [(fetch_interval, fetch_clone, {}), (github_interval, fetch_github, {}),
                   (review_interval, fetch_reviews, {})]
        # an unfinished run is not tried again in every round. A restart starts empty and tries each one once.
        retry_after: dict[str, float] = {}
        while True:
            for cfg in configs:
                try:
                    due = []
                    for every, fetch, last in sources:
                        if cfg.name not in last or time.monotonic() - last[cfg.name] >= every:
                            last[cfg.name] = time.monotonic()
                            due.append(fetch)
                    fetch_sources(cfg, due, typer.echo, results=results, source="once" if once else "watch")
                    cycle(cfg, board_path(cfg.name), gateway, results=results, say=typer.echo,
                          source="once" if once else "watch", interval=None if once else interval,
                          retry_after=retry_after)
                except Exception as err:  # one bad round must not end the watch: the next one tries again
                    typer.echo(f"{cfg.name}: round failed: {type(err).__name__}: {err}", err=True)
                    log.exception("%s: round of the watcher failed", cfg.name)
                    # a round that broke before a thinker ran wrote no status: the page must still see it
                    status = StatusFile.load(status_path(cfg.name, results))
                    if status.state.get("state") != "failed":
                        status.fail(f"{type(err).__name__}: {err}".splitlines()[0][:400],
                                    source="once" if once else "watch")
            if once:
                return
            time.sleep(interval)
