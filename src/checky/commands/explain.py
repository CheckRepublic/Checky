"""``checky explain <repo> --title <t> --text <box text>``: one line from Checky about a box of the dashboard.

The dashboard calls this command with ``--json`` when Checky stands at a box: in "Show me", on the tour,
on a drop and in a notice. The line says what the box means for the reader, not what it shows: the reader
sees the numbers already (docs/adr/0305). One request to a cheap, fast model through the gateway, with its
budget and its usage log. The box text comes from the page, so the command needs no board and takes no
lock: a box line never waits for the analysis (docs/adr/0290).
"""

from __future__ import annotations

import json
import re
import time
from typing import Any

import typer

from checky.config import config_dir, load_repo, load_yaml
from checky.llm.gateway import ModelError, build_gateway

PURPOSE = "box.explain"
MAX_TITLE = 200
MAX_TEXT = 2000
MAX_PAGE = 60
MAX_LINE = 300  # characters; the prompt asks for about 26 words, this only stops a runaway

SYSTEM = """You are Checky, a friendly colleague. Someone sees one box of a code analysis dashboard for the \
first time. Say what its content means, in two short sentences:
1. What the content of the box means, at most 12 words.
2. What to look at in the box, or the one conclusion the box text supports by itself, at most 14 words.

Rules:
- Every claim must follow from the box text alone. Do not add a cause, a consequence, a scope (most of the \
system, the core, everywhere), a time or event (before release, soon, this sprint), a risk, or advice that the box \
text does not state.
- Use no judgment word (risky, critical, healthy, fine, worrying, good, bad) unless the box shows it as a mark, \
such as worse, better or against the goal.
- "The reader cares about" only decides which part of the box you talk about. Do not answer that question when \
the box does not.
- The reader sees the title and the numbers. Do not read them out. Use at most one number, only when it makes \
the point.
- When the box text says little, say what the box measures, and nothing about this repository.
- Speak to the reader as "you". Do not name their role. Do not start with "This box", "This chart" or "This shows".
- Plain, warm English. No greeting, no list, no quotes around the line, no em dashes.

The style, for another box ("Merged changes: 6, usual 5 a day"): "About as many merges as on a usual day. The \
usual value beside it is the one to compare with."

Answer with JSON only: {"line": "..."}."""

SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["line"],
    "properties": {"line": {"type": "string", "minLength": 1}},
}

_DASHES = re.compile("\\s*[\u2014\u2013]\\s*")  # em and en dash


def clean_line(text: str, limit: int = MAX_LINE) -> str:
    """The line as Checky says it: one line, no em or en dash (house style), no quotes around it, cut at a word."""
    line = re.sub("(\\d)\\s*[\u2013\u2014]\\s*(\\d)", r"\1 to \2", " ".join(str(text).split()))  # a range of numbers
    line = _DASHES.sub(", ", line).strip().strip('"\u201c\u201d').strip()
    line = re.sub(r",\s*([.!?])", r"\1", line)  # a dash before the end leaves ", ." behind
    if len(line) > limit:
        head = line[: limit - 1]
        line = head[: max(head.rfind(" "), 1)].rstrip(" ,;:") + "\u2026"
    return line


def _personas() -> dict[str, dict[str, Any]]:
    rows = load_yaml(config_dir() / "personas.yaml").get("personas") or []
    return {str(row["persona_id"]): row for row in rows if isinstance(row, dict) and row.get("persona_id")}


def _repo_name(repo: str) -> str:
    """The display name of the repository. A dashboard repository without a repo file (the samples) keeps its name."""
    try:
        return load_repo(repo).display_name or repo
    except Exception:  # noqa: BLE001 - any missing or broken repo file: the name is enough for one line
        return repo


def user_message(repo: str, title: str, text: str, page: str, persona: dict[str, Any] | None) -> str:
    lines = [f"Repository: {repo}"]
    if page:
        lines.append(f"Page: {page}")
    if persona:  # what the role asks, not its name: a named role comes back as "For a CTO, ..."
        lines.append(f"The reader cares about: {persona.get('implicit_question', '')}".rstrip())
    lines += [f"Box title: {title}", "Box text, as the reader sees it:", text or "(no text)"]
    return "\n".join(lines)


def _fake_line(title: str) -> dict[str, Any]:
    return {"line": f"This is where you check {title} before you go on."}


def explain(repo: str, title: str, text: str, *, page: str = "", persona: str = "",
            llm: str | None = None) -> dict[str, Any]:
    """One line about a box: {"line", "model", "seconds", "cost_usd"}, with "error" and line None when there is none."""
    out: dict[str, Any] = {"line": None, "model": "", "seconds": 0.0, "cost_usd": 0.0}
    started = time.monotonic()
    try:
        gateway = build_gateway(llm)
        result = gateway.claude(purpose=PURPOSE, system=SYSTEM,
                                user=user_message(_repo_name(repo), title, text, page, _personas().get(persona)),
                                schema=SCHEMA, fake=lambda: _fake_line(title), max_tokens=1000, effort="low")
    except ModelError as err:
        if err.result is not None:  # an attempt was paid for: it counts
            out.update(model=err.result.model, cost_usd=round(err.result.cost_usd, 8))
        out.update(error=str(err), seconds=round(time.monotonic() - started, 3))
        return out
    line = clean_line(result.data.get("line", ""))
    out.update(model=result.model, cost_usd=round(result.cost_usd, 8), seconds=round(time.monotonic() - started, 3))
    if line:
        out["line"] = line
    else:
        out["error"] = "the model gave an empty line"
    return out


def register(app: typer.Typer) -> None:
    @app.command("explain")
    def explain_command(
        repo: str = typer.Argument(..., help="Name of the repository, as the dashboard knows it."),
        title: str = typer.Option(..., help="The title of the box."),
        text: str = typer.Option("", help=f"The visible text of the box, at most {MAX_TEXT} characters."),
        page: str = typer.Option("", help="The page or view the box is on, for example briefing."),
        persona: str = typer.Option("", help="cto | engineer. Default: no role."),
        as_json: bool = typer.Option(False, "--json", help="Print one JSON object and nothing else."),
        llm: str | None = typer.Option(None, help="off | fake | live. Default: live when a key is set, else off."),
    ) -> None:
        """Say in one or two sentences what a box of the dashboard means for the reader. Needs no board."""
        title = " ".join(title.split())
        if not title:
            raise typer.BadParameter("the title is empty", param_hint="--title")
        if len(title) > MAX_TITLE:
            raise typer.BadParameter(f"at most {MAX_TITLE} characters, this one has {len(title)}", param_hint="--title")
        if len(text) > MAX_TEXT:
            raise typer.BadParameter(f"at most {MAX_TEXT} characters, this one has {len(text)}", param_hint="--text")
        known = sorted(_personas())
        if persona and persona not in known:
            raise typer.BadParameter(f"unknown persona {persona}, known: {', '.join(known)}", param_hint="--persona")
        out = explain(repo, title, text.strip(), page=" ".join(page.split())[:MAX_PAGE], persona=persona, llm=llm)
        if as_json:
            typer.echo(json.dumps(out, ensure_ascii=False))
        elif out["line"]:
            typer.echo(out["line"])
            typer.echo(f"{out['model']}, {out['seconds']:.2f} s, {out['cost_usd']:.6f} USD")
        else:
            typer.echo(f"No line: {out['error']}")
        if not out["line"]:
            raise typer.Exit(1)
