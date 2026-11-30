"""``checky chat <repo> <question> --context <page>``: a quick answer of Checky in his chat, without the board.

The dashboard calls this command with ``--json`` when the full answer (``checky ask``) fails for a reason
that is not the user's: no completed analysis while the board is rebuilt, a time limit, a model or budget
stop (docs/adr/0310). Checky answers from what the user sees on the page and from a few facts of the export
the dashboard reads anyway: the briefing headline and the titles of the top findings. One request to the
model of ``chat.quick`` (Opus at effort low) through the gateway, with its budget and its usage log. No board,
no lock (docs/adr/0290).
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any

import typer

from checky.commands.explain import _personas, _repo_name, clean_line
from checky.llm.gateway import ModelError, build_gateway

PURPOSE = "chat.quick"
MAX_QUESTION = 500  # the limit of the question field of the dashboard
MAX_CONTEXT = 4000  # the page as text, as for checky ask
MAX_HISTORY = 2000  # the last turns of the chat
MAX_REPLY = 700  # characters; the prompt asks for 1 to 4 short sentences, this only stops a runaway
TOP_FINDINGS = 5
MODULES_PER_FINDING = 3
_CONTROL = re.compile(r"[\x00-\x09\x0b-\x1f\x7f]+")  # every control character but the newline

SYSTEM = """You are Checky, a friendly and concrete colleague in the chat of a code analysis dashboard. The \
full analysis cannot be opened right now, so you answer quickly from what you are given: the page the user \
sees, a few facts of the last analysis, and the chat so far.

Rules:
- Answer in 1 to 4 short sentences. Get to the point; name the module, finding or number that answers it.
- Use only the page, the facts and the chat below. Never invent numbers, names, causes or trends.
- When they do not cover the question, say what you can see and what you cannot, and where on the \
dashboard the user could look.
- Answer in the language of the question, not of the page. The page is in English; a question in German \
gets a German answer.
- Speak to the user as "you". Plain, warm words. No greeting, no list, no headings, no em dashes.

Answer with JSON only: {"reply": "..."}."""

SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["reply"],
    "properties": {"reply": {"type": "string", "minLength": 1}},
}


def clean_text(text: str, limit: int, *, keep_end: bool = False) -> str:
    """Text from the page as lines: no control characters, at most ``limit`` characters."""
    text = _CONTROL.sub(" ", text).strip()
    return (text[-limit:] if keep_end else text[:limit]).strip()


def _notes(folder: Path, kind: str) -> list[dict[str, Any]]:
    data = json.loads((folder / "notes" / f"{kind}.json").read_text(encoding="utf-8"))
    return [n for n in data.get("notes", []) if isinstance(n, dict) and isinstance(n.get("payload"), dict)]


def export_facts(repo: str, persona: str, results: Path | None = None) -> list[str]:
    """A few lines the dashboard shows anyway: the briefing headline and the top findings of the head.

    Read from the export (results/<repo>/), never from the board. Anything missing or broken (an export that
    is being swapped, a repository without one) gives fewer lines, never an error.
    """
    if results is None:
        from checky.export import results_dir

        results = results_dir()
    facts: list[str] = []
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", repo) or ".." in repo:  # a name, never a path
        return facts
    folder = results / repo
    try:
        manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return facts
    head = next((s for s in manifest.get("snapshots") or [] if isinstance(s, dict) and s.get("label") == "head"), None)
    if head:
        facts.append(f"Last analysed commit: {str(head.get('commit', ''))[:12]} of {str(head.get('date', ''))[:10]}")
    try:
        role = persona or "cto"
        briefings = [n for n in _notes(folder, "briefing.today")
                     if n["payload"].get("role") == role and n["payload"].get("compare") == "prev"]
        if briefings and briefings[0]["payload"].get("headline"):
            facts.append(f"Briefing of the day, against the day before: {briefings[0]['payload']['headline']}")
    except (OSError, ValueError, AttributeError):
        pass
    try:
        frame = head.get("frame") if head else None
        ranked = sorted((n for n in _notes(folder, "finding.ranked") if n.get("frame") == frame),
                        key=lambda n: n["payload"].get("rank") or 10**9)[:TOP_FINDINGS]
        lines = []
        for note in ranked:
            payload = note["payload"]
            modules = [s.get("ref") for s in note.get("subject") or [] if isinstance(s, dict) and s.get("type") == "module"]
            where = ", ".join(modules[:MODULES_PER_FINDING])
            if len(modules) > MODULES_PER_FINDING:
                where += f" and {len(modules) - MODULES_PER_FINDING} more"
            line = f"{payload.get('rank')}. {payload.get('title')} (score {float(payload.get('score') or 0):.2f}"
            lines.append(line + (f"; modules {where})" if where else ")"))
        if lines:
            facts.append("Top findings, the first ones to fix:\n" + "\n".join(lines))
    except (OSError, ValueError, AttributeError, TypeError):
        pass
    return facts


def user_message(repo: str, question: str, context: str, history: str, facts: list[str],
                 persona: dict[str, Any] | None) -> str:
    parts = [f"Repository: {repo}"]
    if persona:
        parts.append(f"The user usually wants to know: {persona.get('implicit_question', '')}".rstrip())
    parts.append("Facts of the last analysis:\n" + ("\n".join(facts) if facts else "(none available)"))
    parts.append("The page the user sees:\n" + (context or "(no page text)"))
    if history:
        parts.append("The chat so far:\n" + history)
    parts.append(f"Question: {question}")
    return "\n\n".join(parts)


def _fake_reply(question: str, facts: list[str]) -> dict[str, Any]:
    seen = f" I see {len(facts)} facts of the last analysis." if facts else ""
    return {"reply": f"From this page I can only answer part of \"{question[:60]}\".{seen}"}


def chat(repo: str, question: str, *, context: str = "", history: str = "", persona: str = "",
         llm: str | None = None) -> dict[str, Any]:
    """One quick answer: {"reply", "model", "seconds", "cost_usd"}, with "error" and reply None when there is none."""
    out: dict[str, Any] = {"reply": None, "model": "", "seconds": 0.0, "cost_usd": 0.0}
    started = time.monotonic()
    facts = export_facts(repo, persona)
    try:
        gateway = build_gateway(llm)
        result = gateway.claude(purpose=PURPOSE, system=SYSTEM,
                                user=user_message(_repo_name(repo), question, context, history, facts,
                                                  _personas().get(persona)),
                                schema=SCHEMA, fake=lambda: _fake_reply(question, facts), max_tokens=1000,
                                effort="low")
    except ModelError as err:
        if err.result is not None:  # an attempt was paid for: it counts
            out.update(model=err.result.model, cost_usd=round(err.result.cost_usd, 8))
        out.update(error=str(err), seconds=round(time.monotonic() - started, 3))
        return out
    reply = clean_line(result.data.get("reply", ""), MAX_REPLY)
    out.update(model=result.model, cost_usd=round(result.cost_usd, 8), seconds=round(time.monotonic() - started, 3))
    if reply:
        out["reply"] = reply
    else:
        out["error"] = "the model gave an empty reply"
    return out


def register(app: typer.Typer) -> None:
    @app.command("chat")
    def chat_command(
        repo: str = typer.Argument(..., help="Name of the repository, as the dashboard knows it."),
        question: str = typer.Argument(..., help=f"The question, at most {MAX_QUESTION} characters."),
        context: str = typer.Option("", help=f"What the user sees on the page, as text. Cut at {MAX_CONTEXT}."),
        history: str = typer.Option("", help=f"The last turns of the chat. The last {MAX_HISTORY} characters are kept."),
        persona: str = typer.Option("", help="cto | engineer. Default: no role."),
        as_json: bool = typer.Option(False, "--json", help="Print one JSON object and nothing else."),
        llm: str | None = typer.Option(None, help="off | fake | live. Default: live when a key is set, else off."),
    ) -> None:
        """Answer a question in Checky's chat from the page and the export alone. Needs no board."""
        question = " ".join(question.split())
        if not question:
            raise typer.BadParameter("the question is empty", param_hint="QUESTION")
        if len(question) > MAX_QUESTION:
            raise typer.BadParameter(f"at most {MAX_QUESTION} characters, this one has {len(question)}",
                                     param_hint="QUESTION")
        known = sorted(_personas())
        if persona and persona not in known:
            raise typer.BadParameter(f"unknown persona {persona}, known: {', '.join(known)}", param_hint="--persona")
        out = chat(repo, question, context=clean_text(context, MAX_CONTEXT),
                   history=clean_text(history, MAX_HISTORY, keep_end=True), persona=persona, llm=llm)
        if as_json:
            typer.echo(json.dumps(out, ensure_ascii=False))
        elif out["reply"]:
            typer.echo(out["reply"])
            typer.echo(f"{out['model']}, {out['seconds']:.2f} s, {out['cost_usd']:.6f} USD")
        else:
            typer.echo(f"No reply: {out['error']}")
        if not out["reply"]:
            raise typer.Exit(1)
