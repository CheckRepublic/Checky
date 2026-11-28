"""``checky org list|discover|run|export <org>``: the repos of an org file, each analysed as a repo of its own.

An org adds no board: every member keeps its board, its clone and its export. ``org run`` runs the members one
after the other, and a member that fails stops none of the others. ``org run`` and ``org export`` then write
the org file ``results/_orgs/<org>.json`` from the boards (checky.orgexport).
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import typer

from checky.commands.fetch import make_transport
from checky.commands.watch import ensure_clone, fetch_clone
from checky.config import OrgConfig, OrgMember, board_path, load_org, resolve_org
from checky.discovery import refresh_discovery
from checky.llm.gateway import ModelGateway, ModelUnavailable, build_gateway
from checky.orgexport import MemberOutcome, export_org, first_line
from checky.runner.repo_run import run_repo


def _open(name: str, say: Callable[[str], None], discover: bool = False) -> tuple[OrgConfig, list[OrgMember]]:
    try:
        org = load_org(name)
        if discover:
            refresh_discovery(org, make_transport(), say)
        return org, resolve_org(org, say)
    except (OSError, ValueError) as err:  # a ValidationError and an OrgError are ValueErrors
        say(f"cannot read the org {name}: {err}")
        raise typer.Exit(2) from err


def run_members(members: list[OrgMember], gateway: ModelGateway, *, max_stage: int = 5, only: set[str] | None = None,
                results: Path | None = None, clone: bool = True, fetch: bool = False,
                say: Callable[[str], None] = print) -> list[MemberOutcome]:
    """Run and export every member in turn. A member that fails is recorded with its error, the rest still run.
    ``fetch`` runs ``git fetch`` on every clone first. A clone that cannot be fetched runs as it is."""
    outcomes: list[MemberOutcome] = []
    for member in members:
        cfg = member.cfg
        say(f"== {cfg.name} ({member.source})")
        try:
            path = ensure_clone(cfg, say) if clone else cfg.repo_path()
            if not path.exists():
                if not clone:
                    say(f"{cfg.name}: no clone in {path}, left out")
                    outcomes.append(MemberOutcome(cfg.name, member.source, "missing"))
                    continue
                raise FileNotFoundError(f"no clone in {path} and no 'github' name to clone it from")
            if fetch:
                fetch_clone(cfg, say)
            # A member without new input keeps its export: its generated_at is part of the org file, so a
            # second run of an unchanged org leaves both the member exports and the org file alone.
            done = run_repo(cfg, board_path(cfg.name), gateway, max_stage=max_stage, only=only,
                            export_unchanged=False, results=results, say=say)
        except Exception as err:  # one member must not stop the org
            outcomes.append(MemberOutcome(cfg.name, member.source, "failed", first_line(err)))
            say(f"{cfg.name}: failed: {first_line(err)}")
            continue
        report = done.report
        say(f"{len(report)} runs, {len(done.failed)} failed, cost {sum(r['cost_usd'] for r in report):.4f} USD"
            + (f", exported to {done.exported}" if done.exported else ""))
        outcomes.append(MemberOutcome(cfg.name, member.source, "ok", failed_runs=len(done.failed)))
    return outcomes


def register(app: typer.Typer) -> None:
    org_app = typer.Typer(no_args_is_help=True, help="The repos of an org file in config/orgs.")
    app.add_typer(org_app, name="org")

    @org_app.command("list")
    def list_cmd(org: str = typer.Argument(..., help="Name of a file in config/orgs, or a path to a YAML file.")) -> None:
        """The members of the org: where each comes from, and whether its clone and its board exist. Offline."""
        cfg, members = _open(org, typer.echo)
        typer.echo(f"{cfg.display_name}: {len(members)} repos")
        for m in members:
            clone = "clone" if m.cfg.repo_path().exists() else "no clone"
            board = "board" if board_path(m.name).exists() else "no board"
            typer.echo(f"{m.name:30} {m.source:10} {clone:8}  {board:8}  {m.cfg.github or '-'}")

    @org_app.command("discover")
    def discover_cmd(org: str = typer.Argument(..., help="Name of a file in config/orgs, or a path to a YAML file.")
                     ) -> None:
        """List the repos of the GitHub org into the discovery cache. The filters apply when the org is read."""
        cfg, _members = _open(org, lambda _line: None)
        code = refresh_discovery(cfg, make_transport(), typer.echo)
        if code:
            raise typer.Exit(code)

    @org_app.command("run")
    def run_cmd(
        org: str = typer.Argument(..., help="Name of a file in config/orgs, or a path to a YAML file."),
        max_stage: int = typer.Option(5, help="Run only thinkers up to this build stage."),
        only: str | None = typer.Option(None, help="Comma-separated thinker ids."),
        llm: str | None = typer.Option(None, help="off | fake | live. Default: live when a key is set, else off."),
        results: Path | None = typer.Option(None, help="Folder for the exports. Default: ./results"),
        clone: bool = typer.Option(True, help="Clone a member that has no clone yet from its GitHub name."),
        fetch: bool = typer.Option(False, help="`git fetch` every clone first. Without it the clones are read as "
                                   "they are, as `checky run` does."),
        discover: bool = typer.Option(False, help="Refresh the list of discovered repos first."),
    ) -> None:
        """Run every member of the org like `checky run`, one after the other."""
        cfg, members = _open(org, typer.echo, discover=discover)
        try:
            gateway = build_gateway(llm)
        except ModelUnavailable as err:
            typer.echo(f"{err}. Run with --llm off or --llm fake.")
            raise typer.Exit(2) from err
        typer.echo(f"models: {gateway.mode}, {len(members)} repos in {cfg.name}")
        outcomes = run_members(members, gateway, max_stage=max_stage, only=set(only.split(",")) if only else None,
                               results=results, clone=clone, fetch=fetch, say=typer.echo)
        # also when members failed: the org file then shows which ones, and the others with their new numbers
        typer.echo(f"org exported to {export_org(cfg, members, outcomes, results, typer.echo)}")
        counts = {s: sum(o.status == s for o in outcomes) for s in ("ok", "failed", "missing")}
        typer.echo(f"{cfg.name}: {counts['ok']} ok, {counts['failed']} failed, {counts['missing']} missing")
        for o in outcomes:
            if o.status == "failed":
                typer.echo(f"  {o.name}: {o.error}")
        if any(o.status == "failed" or o.failed_runs for o in outcomes):
            raise typer.Exit(1)

    @org_app.command("export")
    def export_cmd(
        org: str = typer.Argument(..., help="Name of a file in config/orgs, or a path to a YAML file."),
        results: Path | None = typer.Option(None, help="Folder for the exports. Default: ./results"),
    ) -> None:
        """Write results/_orgs/<org>.json from the boards of the members. Runs nothing."""
        cfg, members = _open(org, typer.echo)
        typer.echo(f"org exported to {export_org(cfg, members, None, results, typer.echo)}")
