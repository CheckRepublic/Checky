"""``checky watch <repo>``: ``checky run`` in a loop, so the board and the export follow their sources.

One round per repo: update the sources when it is time (``git fetch`` on the clone, ``checky fetch`` for the
GitHub cache), run every thinker that has new input, and write the export when a run changed something. The
command is one process without a server. Stop it with Ctrl+C: the boards are as valid as after ``checky run``.

``--org <org>`` adds the members of an org. They are read again every round, so a repo added to the org file
or found by its discovery joins without a restart. After a round, the org file of every org it changed is
written again.
"""

from __future__ import annotations

import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import typer

from checky.commands.fetch import WHAT, Transport, make_transport, run_fetch
from checky.config import OrgConfig, OrgMember, RepoConfig, board_path, load_org, load_repo, resolve_org
from checky.discovery import refresh_discovery
from checky.export import results_dir
from checky.gitrepo import GitRepo
from checky.llm.gateway import ModelGateway, ModelUnavailable, build_gateway
from checky.orgexport import MemberOutcome, export_org, first_line, org_file
from checky.runner.repo_run import run_repo


def clone_url(github: str) -> str:
    return f"https://github.com/{github}.git"


def ensure_clone(cfg: RepoConfig, say: Callable[[str], None] = print) -> Path:
    """The clone of the repo. A clone that is missing is made from GitHub first, so a new machine or server
    needs no step by hand (docs/adr/0243). Raises when the clone cannot be made."""
    path = cfg.repo_path()
    if not path.exists() and cfg.github:
        say(f"no clone of {cfg.name} in {path}, cloning {cfg.github}")
        path.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "clone", "--quiet", clone_url(cfg.github), str(path)], check=True, timeout=3600)
    return path


def fetch_clone(cfg: RepoConfig, say: Callable[[str], None] = print) -> None:
    """``git fetch`` on the clone, made first when it is missing. A clone that cannot be fetched stays as it is."""
    try:
        git = GitRepo(ensure_clone(cfg, say))
        git.fetch()
        git.close()
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError) as err:
        say(f"git fetch failed, the clone of {cfg.name} stays as it is: {err}")


def fetch_github(cfg: RepoConfig, say: Callable[[str], None] = print, transport: Transport | None = None) -> None:
    """``checky fetch`` for every endpoint. A file that cannot be fetched stays as it is."""
    if cfg.github:
        run_fetch(cfg, list(WHAT), cfg.history_since, transport or make_transport(), say)


def cycle(cfg: RepoConfig, board_file: Path, gateway: ModelGateway, *, results: Path | None = None,
          say: Callable[[str], None] = print) -> bool:
    """Run every thinker that has new input. Returns True when the export was written."""
    done = run_repo(cfg, board_file, gateway, export_unchanged=False, results=results, say=say)
    if done.exported is None:
        return False
    say(f"{len(done.report)} runs, {len(done.failed)} failed, cost {sum(r['cost_usd'] for r in done.report):.4f} USD, "
        f"exported to {done.exported}")
    return True


@dataclass
class Targets:
    """What a round runs: the repos named on the command line, then the members of each org, each repo once."""

    repos: list[RepoConfig]
    orgs: dict[str, tuple[OrgConfig, list[OrgMember]]]

    def configs(self) -> list[RepoConfig]:
        out = {cfg.name: cfg for cfg in self.repos}
        for _org, members in self.orgs.values():
            for member in members:
                out.setdefault(member.name, member.cfg)
        return list(out.values())


def resolve_targets(repos: list[RepoConfig], orgs: list[str], last: Targets | None,
                    say: Callable[[str], None]) -> Targets:
    """Read the org files and their discovery lists again. An org that cannot be read keeps its members of the
    last round, so an edit in progress stops nothing."""
    found: dict[str, tuple[OrgConfig, list[OrgMember]]] = {}
    for name in orgs:
        try:
            org = load_org(name)
            found[name] = (org, resolve_org(org, say))
        except Exception as err:  # a broken file or cache, read again next round
            if last is None or name not in last.orgs:
                raise
            say(f"{name}: the org cannot be read, its members of the last round run: {type(err).__name__}: {err}")
            found[name] = last.orgs[name]
    return Targets(repos, found)


@dataclass
class OrgRound:
    """What the last round left for the org files: the members of each org, and the repos whose round failed."""

    members: dict[str, list[str]] = field(default_factory=dict)
    failed: set[str] = field(default_factory=set)


def export_orgs(targets: Targets, exported: set[str], failed: dict[str, str], before: OrgRound,
                results: Path | None, say: Callable[[str], None]) -> OrgRound:
    """Write the org file of every org this round changed: a member was exported, failed, or failed in the last
    round (it may be fine again without new input), a member joined or left, or the file is missing. An org
    whose numbers did not change keeps its file anyway (checky.orgexport)."""
    out_root = (results or results_dir()).resolve()
    touched = exported | set(failed) | before.failed
    for name, (org, members) in targets.orgs.items():
        names = [m.name for m in members]
        if not (set(names) & touched or before.members.get(name) != names or not org_file(out_root, org.name).exists()):
            continue
        outcomes = [MemberOutcome(m.name, m.source, "failed", failed[m.name]) for m in members if m.name in failed]
        try:
            export_org(org, members, outcomes, results, say)
        except Exception as err:  # the next round that changes the org tries again
            say(f"{name}: org export failed: {first_line(err)}")
    return OrgRound({name: [m.name for m in members] for name, (_org, members) in targets.orgs.items()}, set(failed))


def register(app: typer.Typer) -> None:
    @app.command("watch")
    def watch(
        repos: list[str] | None = typer.Argument(None, help="Names of files in config/repos, or paths to YAML files."),
        org: list[str] | None = typer.Option(None, "--org", help="An org of config/orgs, or a path to its file. "
                                             "Repeatable. Its members are read again every round."),
        interval: int = typer.Option(60, min=1, help="Seconds between two rounds."),
        fetch_interval: int = typer.Option(3600, min=0, help="Seconds between two `git fetch` of a clone. A new "
                                           "head runs every model thinker again."),
        github_interval: int = typer.Option(3600, min=0, help="Seconds between two fetches of the GitHub cache. "
                                            "Each one reads everything since history_since again."),
        discover_interval: int = typer.Option(86400, min=0, help="Seconds between two discoveries of the repos "
                                              "of an org that discovers its members."),
        llm: str | None = typer.Option(None, help="off | fake | live. Default: live when a key is set, else off."),
        results: Path | None = typer.Option(None, help="Folder for the export. Default: ./results"),
    ) -> None:
        """Keep the boards and the exports up to date until the command is stopped."""
        orgs = org or []
        if not repos and not orgs:
            raise typer.BadParameter("name at least one repo or one --org")
        configs = [load_repo(repo) for repo in repos or []]
        said: set[str] = set()

        def once(line: str) -> None:  # the org files are read every round, their notes are worth one line
            if line not in said:
                said.add(line)
                typer.echo(line)

        targets = resolve_targets(configs, orgs, None, once)
        try:
            gateway = build_gateway(llm)
        except ModelUnavailable as err:
            typer.echo(f"{err}. Run with --llm off or --llm fake.")
            raise typer.Exit(2) from err
        typer.echo(f"models: {gateway.mode}, a round every {interval}s, git fetch every {fetch_interval}s, "
                   f"GitHub cache every {github_interval}s")
        # per source: the seconds between two fetches, how to fetch, and when each repo was fetched last
        sources = [(fetch_interval, fetch_clone, {}), (github_interval, fetch_github, {})]
        discovered: dict[str, float] = {}  # when each org was discovered last
        org_round = OrgRound()
        while True:
            for name, (org_cfg, _members) in targets.orgs.items():
                if org_cfg.discover is None:
                    continue
                if name not in discovered or time.monotonic() - discovered[name] >= discover_interval:
                    discovered[name] = time.monotonic()
                    try:
                        refresh_discovery(org_cfg, make_transport(), typer.echo)
                    except Exception as err:  # the old list stays, the next interval tries again
                        typer.echo(f"{name}: discovery failed: {type(err).__name__}: {err}", err=True)
            targets = resolve_targets(configs, orgs, targets, once)
            exported: set[str] = set()  # the repos whose export this round wrote
            failed: dict[str, str] = {}  # the repos whose round failed, with the first line of the error
            for cfg in targets.configs():
                try:
                    for every, fetch, last in sources:
                        if cfg.name not in last or time.monotonic() - last[cfg.name] >= every:
                            last[cfg.name] = time.monotonic()
                            fetch(cfg, typer.echo)
                    if cycle(cfg, board_path(cfg.name), gateway, results=results, say=typer.echo):
                        exported.add(cfg.name)
                except Exception as err:  # one bad round must not end the watch: the next one tries again
                    failed[cfg.name] = first_line(err)
                    typer.echo(f"{cfg.name}: round failed: {type(err).__name__}: {err}", err=True)
            org_round = export_orgs(targets, exported, failed, org_round, results, typer.echo)
            time.sleep(interval)
