"""Record visible markers on commit messages and pull requests.

The marker notes are the output of the current run: one note per current commit or pull request
that shows a marker. A pull request that was fetched again gives a new note in place of the old one.
"""

import re

from checky.board.model import subject
from checky.runner.manifest import RunContext, Thinker, needs, optional

_MARKERS = (
    ("claude", r"Claude\b", r"Claude[ \t]+Code", r"claude(?:-code)?"),
    ("copilot", r"(?:GitHub[ \t]+)?Copilot\b", r"(?:GitHub[ \t]+)?Copilot", r"copilot(?:-swe-agent)?"),
    ("cursor", r"Cursor\b", r"Cursor", r"cursor"),
    ("other", r"Devin\b", r"Devin", r"devin(?:-ai-integration)?"),
    ("other", r"aider\b", r"aider", r"aider"),
)
_OTHER_BOTS = re.compile(r"(?:dependabot(?:-preview)?|renovate(?:-bot)?|github-actions)")
_TRAILERS = [(tool, re.compile(rf"^[ \t]*(Co-authored-by:[ \t]*{author}[^\r\n]*)", re.I | re.M))
             for tool, author, _, _ in _MARKERS]
_MESSAGES = [
    (tool, re.compile(rf"Generated[ \t]+(?:with|by)[ \t]+(?:\[{name}\]|{name}\b)", re.I))
    for tool, _, name, _ in _MARKERS
]


def _marker(text: str, patterns) -> tuple[str, str] | None:
    matches = [(match.start(), tool, match[1] if match.lastindex else match[0])
               for tool, pattern in patterns if (match := pattern.search(text))]
    if matches:
        _, tool, marker = min(matches)
        return tool, marker.rstrip()
    return None


def _bot(author: str, author_type: str) -> tuple[str, str] | None:
    login = author.lower()
    if author_type != "Bot" and not login.endswith("[bot]"):
        return None
    login = login.removesuffix("[bot]")
    if _OTHER_BOTS.fullmatch(login):
        return None
    for tool, _, _, pattern in _MARKERS:
        if re.fullmatch(pattern, login):
            return tool, author
    if author and author_type == "Bot":
        return "other", author
    return None


class SignalAiMarker(Thinker):
    id = "signal.ai_marker"
    stage = 5
    frame = "repo"
    consumes = needs("git.commit") + optional("github.pull_request")
    produces = ("change.ai_signal",)

    def run(self, ctx: RunContext) -> None:
        for commit in ctx.inputs("git.commit"):
            payload = commit.payload
            sha = payload["sha"]
            trailer = _marker("\n".join(payload["trailers"]), _TRAILERS)
            message = _marker(f"{payload['subject']}\n{payload['body']}", _TRAILERS + _MESSAGES)
            match = trailer or message
            if match:
                self._emit(ctx, f"commit:{sha[:12]}", subject("commit", sha), payload["author_date"],
                           "commit_trailer" if trailer else "commit_message", match, commit)

        for pull in ctx.inputs("github.pull_request"):
            payload = pull.payload
            number = str(payload["number"])
            body = _marker(payload["body"], _TRAILERS + _MESSAGES)
            match = body or _bot(payload["author"], payload["author_type"])
            if match:
                self._emit(ctx, f"pr:{number}", subject("pr", number), payload["merged_at"] or payload["created_at"],
                           "pr_body" if body else "bot_author", match, pull)

    def _emit(self, ctx, change_ref, item, date, source, match, origin):
        tool, marker = match
        fields = {"valid_from": date} if date else {}
        ctx.emit(ctx.note(
            "change.ai_signal", f"{change_ref} has a visible AI marker.", [item],
            {"change_ref": change_ref, "tool": tool, "source": source, "marker": marker, "date": date},
            **fields,
        ), sources=[origin])
