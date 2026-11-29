"""feed.discussion: the discussion of merged pull requests, from ``discussions.jsonl`` that ``checky fetch`` fills.

A feeder of its own, like feed.pull_review (docs/adr/0242, 0280): the file changes on every fetch of the last 60
days, and no other kind should run again for that. Two kinds come out of it (docs/adr/0315):

- ``github.discussion``, one per pull request: counts of comments, reactions and emoji. Reactions live here and
  not on the comment, so a new reaction never changes a comment note and never asks the model again.
- ``github.comment``, only for the sampled comments of people: the cleaned text the tone question reads. No
  login, no reaction. The sample of a quarter is the ``tone_sample_per_quarter`` eligible comments with the
  smallest hash of their id, so a new comment in this quarter leaves the sample of a past quarter as it was.

Bots are counted apart and never sampled. Comments on pull requests opened by bots are counted, not sampled:
team.harmony leaves those pull requests out.
"""

from __future__ import annotations

import hashlib
import re
from typing import Any

from checky.board.model import subject
from checky.runner.manifest import RunContext, Thinker
from checky.sources import hash_files, read_jsonl, repo_url
from checky.thinkers._quarters import _date, _quarter_start

FILE = "discussions.jsonl"
TEXT_LIMIT = 2000  # characters of cleaned text the tone question reads
POSITIVE_REACTIONS = frozenset({"THUMBS_UP", "HEART", "HOORAY", "ROCKET", "LAUGH"})
NEGATIVE_REACTIONS = frozenset({"THUMBS_DOWN", "CONFUSED"})
# A small lexicon on purpose: only signs whose reading in a review is plain. A fire or a skull reads both ways.
POSITIVE_EMOJI = ("👍", "❤️", "❤", "🎉", "🚀", "😄", "😃", "😀", "😊", "🙂", "🙏", "👏", "💯", "✨", "🙌", "😍", "🥳")
NEGATIVE_EMOJI = ("👎", "😕", "😠", "😡", "🙄", "😤", "😞", "😒", "🤦")
POSITIVE_CODES = frozenset({"+1", "thumbsup", "heart", "tada", "rocket", "smile", "smiley", "grinning", "blush",
                            "slightly_smiling_face", "pray", "clap", "100", "sparkles", "raised_hands", "heart_eyes",
                            "partying_face"})
NEGATIVE_CODES = frozenset({"-1", "thumbsdown", "confused", "angry", "rage", "roll_eyes", "triumph", "disappointed",
                            "unamused", "facepalm"})
_SHORTCODE = re.compile(r":([a-z0-9_+-]+):")
_FENCE = re.compile(r"```.*?(?:```|\Z)|~~~.*?(?:~~~|\Z)", re.DOTALL)
_INLINE_CODE = re.compile(r"`[^`\n]*`")
_HTML_COMMENT = re.compile(r"<!--.*?(?:-->|\Z)", re.DOTALL)
_URL = re.compile(r"https?://\S+|www\.\S+")
_MENTION = re.compile(r"(?<![\w@])@[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?(?:/[A-Za-z0-9_.-]+)?")
_WORD = re.compile(r"[^\W\d_]{2}")


def strip_code(body: str) -> str:
    """The words of a comment: no code, no HTML comment (templates), no quoted line, no link."""
    text = _HTML_COMMENT.sub(" ", _FENCE.sub(" ", body or ""))
    text = _INLINE_CODE.sub(" ", text)
    text = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith(">"))
    return _URL.sub(" ", text)


def clean(body: str) -> str:
    """What the tone question reads: the words without code, quotes and links, and every login as ``@someone``.
    Cut after cleaning, so a long quote at the start cannot leave nothing to read."""
    return " ".join(_MENTION.sub("@someone", strip_code(body)).split())[:TEXT_LIMIT]


def emoji(text: str) -> tuple[int, int]:
    """Positive and negative emoji in a text, unicode and ``:shortcode:``."""
    codes = _SHORTCODE.findall(text)
    # "❤️" is "❤" with a variation selector: count the bare heart once
    hearts = text.count("❤")
    positive = sum(text.count(e) for e in POSITIVE_EMOJI if e not in ("❤️", "❤")) + hearts
    positive += sum(code in POSITIVE_CODES for code in codes)
    negative = sum(text.count(e) for e in NEGATIVE_EMOJI) + sum(code in NEGATIVE_CODES for code in codes)
    return positive, negative


def eligible(text: str) -> bool:
    """A comment with at least one word can be judged. An emoji alone is counted as a sign, not judged."""
    return bool(_WORD.search(text))


def sample_rank(comment_id: str) -> str:
    return hashlib.sha256(comment_id.encode("utf-8")).hexdigest()


def quarter_of(merged_at: str) -> str:
    start = _quarter_start(_date(merged_at.replace("Z", "+00:00")))
    return f"{start.year}-Q{(start.month - 1) // 3 + 1}"


class FeedDiscussion(Thinker):
    id = "feed.discussion"
    version = "1.0.0"
    type = "feeder"
    level = 0
    stage = 3
    frame = "repo"
    sources = ("GitHub cache",)
    produces = ("github.discussion", "github.comment")

    def fingerprint(self, ctx: RunContext) -> Any:
        return {"file": hash_files([ctx.repo.cache_path() / FILE]),
                "sample": ctx.settings["ranking"]["harmony"]["tone_sample_per_quarter"]}

    def run(self, ctx: RunContext) -> None:
        path = ctx.repo.cache_path() / FILE
        if not path.exists():
            ctx.log(f"no {FILE} in {path.parent}, run `checky fetch {ctx.repo.name} --what reviews,discussions` with "
                    "a GitHub login; nothing to feed")
            return
        per_quarter = ctx.settings["ranking"]["harmony"]["tone_sample_per_quarter"]
        rows = {r["number"]: r for r in read_jsonl(path) if isinstance(r.get("number"), int)}
        # a pull request GitHub no longer has: the fetch keeps a placeholder so it does not ask again, there is
        # nothing to count
        gone = sorted(n for n, r in rows.items() if r.get("missing"))
        rows = {n: r for n, r in rows.items() if n not in gone}
        counted: dict[int, dict[str, Any]] = {}
        candidates: dict[str, list[tuple[str, int, dict, str]]] = {}  # quarter -> (rank, number, comment, text)
        for number in sorted(rows):
            row = rows[number]
            if not row.get("merged_at"):
                ctx.reject("github.discussion", f"pr {number} has no merged_at")
                continue
            counted[number] = payload = self._count(row)
            if row.get("author_type") == "Bot":
                continue
            for comment in row.get("comments") or []:
                text = clean(comment.get("body") or "")
                if comment.get("author_type") == "Bot" or not comment.get("id") or not eligible(text):
                    continue
                payload["comments_eligible"] += 1
                candidates.setdefault(quarter_of(row["merged_at"]), []).append(
                    (sample_rank(comment["id"]), number, comment, text))
        sampled: dict[int, list[tuple[dict, str]]] = {}
        for quarter in sorted(candidates):
            for _rank, number, comment, text in sorted(candidates[quarter], key=lambda c: (c[0], c[1]))[:per_quarter]:
                sampled.setdefault(number, []).append((comment, text))
        url = repo_url(ctx.repo.github)
        for number in sorted(counted):
            payload = counted[number]
            payload["comments_sampled"] = len(sampled.get(number, []))
            pr_url = f"{url}/pull/{number}"
            ctx.emit(ctx.note("github.discussion", _summary(payload), [subject("pr", str(number))],
                              {**payload, "url": pr_url}, valid_from=payload["merged_at"], locator={"url": pr_url}))
            for comment, text in sorted(sampled.get(number, []), key=lambda item: (item[0]["created_at"], item[0]["id"])):
                kind = comment.get("type") if comment.get("type") in ("conversation", "review", "inline") else "conversation"
                ctx.emit(ctx.note(
                    "github.comment", f"A sampled {_KIND_WORDS[kind]} on pull request #{number}.",
                    [subject("pr", str(number))],
                    {"comment_id": comment["id"], "number": number, "type": kind,
                     "created_at": comment.get("created_at") or "", "merged_at": payload["merged_at"], "url": pr_url,
                     "text": text},
                    valid_from=comment.get("created_at") or payload["merged_at"], locator={"url": pr_url}))
        ctx.log(f"{len(counted)} discussions and {sum(len(v) for v in sampled.values())} sampled comments from {path}"
                + (f"; {len(gone)} pull requests GitHub no longer has" if gone else ""))

    @staticmethod
    def _count(row: dict) -> dict[str, Any]:
        people = [c for c in row.get("comments") or [] if c.get("author_type") != "Bot"]
        positive, negative, other = _reactions(row.get("reactions"))
        signs = [emoji(strip_code(c.get("body") or "")) for c in people]
        for comment in people:
            more = _reactions(comment.get("reactions"))
            positive, negative, other = positive + more[0], negative + more[1], other + more[2]
        return {
            "number": row["number"], "merged_at": row["merged_at"],
            "author_type": "Bot" if row.get("author_type") == "Bot" else "User",
            "complete": row.get("complete") is not False,
            "comments_people": len(people), "comments_bots": len(row.get("comments") or []) - len(people),
            "participants": len({c.get("author") for c in people if c.get("author")}),
            "reactions_positive": positive, "reactions_negative": negative, "reactions_other": other,
            "emoji_positive": sum(p for p, _ in signs), "emoji_negative": sum(n for _, n in signs),
            "comments_eligible": 0, "comments_sampled": 0,
        }


_KIND_WORDS = {"conversation": "comment", "review": "review text", "inline": "inline review comment"}


def _reactions(groups: Any) -> tuple[int, int, int]:
    if not isinstance(groups, dict):
        return 0, 0, 0
    counts = {k: v for k, v in groups.items() if isinstance(v, int) and not isinstance(v, bool) and v > 0}
    positive = sum(v for k, v in counts.items() if k in POSITIVE_REACTIONS)
    negative = sum(v for k, v in counts.items() if k in NEGATIVE_REACTIONS)
    return positive, negative, sum(counts.values()) - positive - negative


def _plural(count: int, noun: str) -> str:
    return f"{count} {noun}{'' if count == 1 else 's'}"


def _summary(p: dict[str, Any]) -> str:
    return (f"Pull request #{p['number']}, merged on {p['merged_at'][:10]}, drew "
            f"{_plural(p['comments_people'], 'comment')} of people and {_plural(p['comments_bots'], 'bot comment')}, "
            f"with {p['reactions_positive'] + p['emoji_positive']} positive and "
            f"{p['reactions_negative'] + p['emoji_negative']} negative signs.")
