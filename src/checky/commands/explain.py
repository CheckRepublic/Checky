"""``checky explain <repo> --title <t> --text <box text>``: one line from Checky about a box of the dashboard.

The dashboard calls this command with ``--json`` when Checky stands at a box: in "Show me", on the tour,
on a drop and in a notice. The line says what the box means for the reader, not what it shows: the reader
sees the numbers already (docs/adr/0305). With ``--notable`` it is the notice instead: the page picked one
row of the box that stands out (docs/adr/0302), and the line says what stands out and why it matters. One
request to the model of ``box.explain`` (Opus at effort low) through the gateway, with its budget and its
usage log. The box text comes from the page, so the command needs no board and takes no lock: a box line
never waits for the analysis (docs/adr/0290).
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
MAX_NOTABLE = 600  # the row that stands out and why, as the dashboard builds it (checkyNotice.ts)
MAX_LINE = 300  # characters; the prompt asks for about 30 words, this only stops a runaway

SYSTEM = """You are Checky, a friendly colleague who knows code analysis. Someone sees one box of a code \
analysis dashboard for the first time. Say what it means for them, in two short sentences:
1. What the content of the box tells you, in plain words, at most 14 words.
2. Why that matters to the reader, given what they care about, at most 16 words. When the box says nothing \
about that, say what the box lets them check instead.

Rules:
- Every fact about this repository must come from the box text. Do not add a cause, a scope (most of the \
system, the core, everywhere), a time or event (before release, soon, this sprint), a person or a risk that \
the box text does not state. General knowledge of what a measure means is fine.
- Be concrete: name the module, rule or measure as the box names it, not "this metric" or "things".
- Use no judgment word (risky, critical, healthy, fine, worrying, good, bad) unless the box shows it as a mark, \
such as worse, better or against the goal.
- The reader sees the title and the numbers. Do not read them out. Use at most one number, only when it makes \
the point.
- Speak to the reader as "you". Do not name their role. Do not start with "This box", "This chart" or "This shows".
- Plain, warm English. No greeting, no list, no quotes around the line, no em dashes.

The style, for another box ("Merged changes: 6, usual 5 a day"): "About as many merges as on a usual day. \
Your team kept its normal pace, so the day needs no extra look from you."

Answer with JSON only: {"line": "..."}."""

NOTICE_SYSTEM = """You are Checky, a friendly colleague who knows code analysis. You looked at one box of a \
code analysis dashboard, and one row of it stands out. Point it out to the reader the way a colleague would: \
what stands out here and why it matters, in one or two short sentences, at most 35 words in all.

You get the box text, the row that stands out with its column names, and why it stands out.

Rules:
- Start with the thing that stands out, named as the box names it: the module, the rule, the measure.
- Use exactly one number: the one that makes the point, usually the first one in "Why it stands out". Do not \
read out the row, and do not quote the other numbers of the reason. Compare only as the reason does: when the \
next row is close, say it is the most, not that it leads by far.
- Say why it matters in plain words: what that measure means for the code or for the team, as general \
knowledge. Every fact about this repository must come from the box text, the row or the reason. Do not add \
a cause, a time, a person, a trend or a risk they do not state. Do not tell the reader what to do.
- Use no judgment word (risky, critical, healthy, worrying, bad) unless the row shows it as a mark.
- Speak to the reader as "you". Do not name their role. No greeting, no "Heads up", no list, no quotes \
around the line, no em dashes.

The style, for another box (row "Module: billing · Findings: 12", it stands out because "the highest \
Findings of 20 rows, 12; the next row has 11, the middle row 3"): "billing carries 12 findings, the most of \
any module. A change there is the most likely to run into an old problem."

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


def user_message(repo: str, title: str, text: str, page: str, persona: dict[str, Any] | None,
                 notable: str = "") -> str:
    lines = [f"Repository: {repo}"]
    if page:
        lines.append(f"Page: {page}")
    if persona:  # what the role asks, not its name: a named role comes back as "For a CTO, ..."
        lines.append(f"The reader cares about: {persona.get('implicit_question', '')}".rstrip())
    lines += [f"Box title: {title}", "Box text, as the reader sees it:", text or "(no text)"]
    if notable:
        lines += ["The row that stands out:", notable]
    return "\n".join(lines)


def _fake_line(title: str, notable: str) -> dict[str, Any]:
    if notable:
        return {"line": f"One row of {title} stands out. Look at it before you go on."}
    return {"line": f"This is where you check {title} before you go on."}


def explain(repo: str, title: str, text: str, *, page: str = "", persona: str = "", notable: str = "",
            llm: str | None = None) -> dict[str, Any]:
    """One line about a box: {"line", "model", "seconds", "cost_usd"}, with "error" and line None when there is none.

    With ``notable`` (the row that stands out and why) the line is the notice: what stands out and why it matters.
    """
    out: dict[str, Any] = {"line": None, "model": "", "seconds": 0.0, "cost_usd": 0.0}
    started = time.monotonic()
    try:
        gateway = build_gateway(llm)
        result = gateway.claude(purpose=PURPOSE, system=NOTICE_SYSTEM if notable else SYSTEM,
                                user=user_message(_repo_name(repo), title, text, page, _personas().get(persona),
                                                  notable),
                                schema=SCHEMA, fake=lambda: _fake_line(title, notable), max_tokens=1000,
                                effort="low")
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
        notable: str = typer.Option("", help=f"The row that stands out and why, at most {MAX_NOTABLE} characters: "
                                    "the line is then the notice."),
        as_json: bool = typer.Option(False, "--json", help="Print one JSON object and nothing else."),
        llm: str | None = typer.Option(None, help="off | fake | live. Default: live when a key is set, else off."),
    ) -> None:
        """Say in one or two sentences what a box of the dashboard means for the reader. Needs no board.

        With --notable: say what stands out in the box and why it matters (the notice, docs/adr/0302).
        """
        title = " ".join(title.split())
        if not title:
            raise typer.BadParameter("the title is empty", param_hint="--title")
        if len(title) > MAX_TITLE:
            raise typer.BadParameter(f"at most {MAX_TITLE} characters, this one has {len(title)}", param_hint="--title")
        if len(text) > MAX_TEXT:
            raise typer.BadParameter(f"at most {MAX_TEXT} characters, this one has {len(text)}", param_hint="--text")
        if len(notable) > MAX_NOTABLE:
            raise typer.BadParameter(f"at most {MAX_NOTABLE} characters, this one has {len(notable)}",
                                     param_hint="--notable")
        known = sorted(_personas())
        if persona and persona not in known:
            raise typer.BadParameter(f"unknown persona {persona}, known: {', '.join(known)}", param_hint="--persona")
        out = explain(repo, title, text.strip(), page=" ".join(page.split())[:MAX_PAGE], persona=persona,
                      notable=notable.strip(), llm=llm)
        if as_json:
            typer.echo(json.dumps(out, ensure_ascii=False))
        elif out["line"]:
            typer.echo(out["line"])
            typer.echo(f"{out['model']}, {out['seconds']:.2f} s, {out['cost_usd']:.6f} USD")
        else:
            typer.echo(f"No line: {out['error']}")
        if not out["line"]:
            raise typer.Exit(1)
