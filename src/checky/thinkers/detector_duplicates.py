"""detector.duplicates: the same code in two production files, found on tokens.

How a file becomes tokens: comments go, whitespace goes, import and package statements go
(they repeat everywhere and are no logic). Identifiers and literals stay as they are, so only
code that is the same word for word counts. This finds copies, not renamed variants.

How clones are found, with N = ``thresholds.duplicate_min_tokens``: every file is cut into
chunks of N/2 tokens, and the chunks go into an index. Then a window of N/2 tokens slides over
every file, token by token, and is looked up in the index. A common run of N tokens always
holds one whole chunk of the other file, so no such run is missed. Every hit is grown token by
token in both directions to the longest common run, and a hit inside a run that is already
known is skipped. Runs shorter than N are dropped. The index keeps the tokens themselves, not
a hash, so two different chunks never meet. A chunk that occurs in more than ``MAX_GROUP``
places is compared only with the nearest file before, so a block that is copied many times
costs linear time.

Lines: a run is cut to whole lines on both sides when at least N tokens remain, and it does not
start with a line of closing brackets, which belongs to the code before it. Otherwise the copy
sits inside long lines, and the finding names the lines the run touches (``whole_lines`` false).
The two places can differ in their number of lines, because comments and line breaks do not
count: the finding states the tokens and both line ranges.

One finding per pair of files: the longest run, with the number and size of the other runs of
the pair in the measures. See docs/adr/0042.

Files above ``duplicate_max_file_bytes`` and files that are not production source are skipped.
Tokens are kept per blob for the run of the program, so a file that two snapshots share is
read once.
"""

from __future__ import annotations

import re
from array import array
from bisect import bisect_left, bisect_right
from typing import Any

from checky.runner.manifest import RunContext, Thinker, needs
from checky.thinkers._findings import Draft, location, short, write

MAX_GROUP = 8
CLOSING = ("}", ")", "]", ";", ",")
_SKIP = re.compile(r'"""[\s\S]*?"""|"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'|`(?:\\.|[^`\\])*`'
                   r"|//[^\n]*|/\*[\s\S]*?\*/")
_IMPORT = {
    "java": re.compile(r"^[ \t]*(?:import|package)\s[^;]*;", re.MULTILINE),
    "typescript": re.compile(r"^[ \t]*(?:import\s*['\"][^'\"\n]*['\"]"
                             r"|(?:import|export)\b[^;'\"`=()]*?\bfrom\s*['\"][^'\"\n]*['\"]);?", re.MULTILINE),
}
_TOKEN = re.compile(r"[A-Za-z_$][\w$]*|\d[\w.]*|\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*'|\S")
_WORDS: dict[str, int] = {}  # token text -> number, the same for the whole run of the program
_TOKENS: dict[str, tuple[array, array, array]] = {}  # blob -> tokens, first token of each line, line numbers
File = tuple[str, str | None, array, array, array]  # path, module, then the three arrays of ``tokenize``
Run = tuple[int, int, int, int, int, int, int, bool]  # file a, file b, tokens, lines a, lines b, whole lines


def _blank(match: re.Match[str]) -> str:
    """Keep strings, drop comments. The line breaks of a comment stay, so line numbers hold."""
    text = match.group(0)
    return "\n" * text.count("\n") if text.startswith(("//", "/*")) else text


def tokenize(text: str, language: str) -> tuple[array, array, array]:
    """Token numbers of a file, the index of the first token of every line that has one, and its line number."""
    text = _SKIP.sub(_blank, text)
    pattern = _IMPORT.get(language)
    if pattern:
        text = pattern.sub(lambda m: "\n" * m.group(0).count("\n"), text)
    tokens, starts, lines = array("I"), array("I"), array("I")
    words = _WORDS
    for number, line in enumerate(text.split("\n"), start=1):
        found = _TOKEN.findall(line)
        if not found:
            continue
        starts.append(len(tokens))
        lines.append(number)
        for word in found:
            code = words.get(word)
            if code is None:
                code = words[word] = len(words)
            tokens.append(code)
    return tokens, starts, lines


def _grow(a: array, i: int, b: array, j: int, size: int) -> tuple[int, int]:
    """The longest common run through a[i:i+size] == b[j:j+size]: tokens in front of it and its whole length."""
    back = 0
    while back < i and back < j and a[i - back - 1] == b[j - back - 1]:
        back += 1
    length = size
    limit = min(len(a) - i, len(b) - j)
    step = 64
    while length + step <= limit and a[i + length:i + length + step] == b[j + length:j + length + step]:
        length += step
    while length < limit and a[i + length] == b[j + length]:
        length += 1
    return back, length + back


def _line(starts: array, lines: array, token: int) -> int:
    return lines[bisect_right(starts, token) - 1]


def _boundary(starts: array, total: int, position: int) -> bool:
    """True when a line starts at this token, or when the position is the end of the file."""
    if position == total:
        return True
    at = bisect_left(starts, position)
    return at < len(starts) and starts[at] == position


def _whole_lines(file_a: File, i: int, file_b: File, j: int, length: int) -> tuple[int, int] | None:
    """The part of a run that starts at a line start and ends at a line end in both files: offset and length."""
    tokens_a, starts_a = file_a[2], file_a[3]
    tokens_b, starts_b = file_b[2], file_b[3]
    closing = {_WORDS[word] for word in CLOSING if word in _WORDS}
    inside = starts_a[bisect_left(starts_a, i):bisect_right(starts_a, i + length)]
    begin = next((s - i for s in inside if s < i + length and tokens_a[s] not in closing
                  and _boundary(starts_b, -1, j + s - i)), None)
    if begin is None:
        return None
    ends = [s - i for s in inside if s - i > begin]
    if i + length == len(tokens_a):
        ends.append(length)
    end = next((k for k in reversed(ends) if _boundary(starts_b, len(tokens_b), j + k)), None)
    return (begin, end - begin) if end is not None else None


def common_runs(files: list[File], size: int) -> list[Run]:
    """Common runs of at least ``size`` tokens between two different files, sorted."""
    width = max(1, size // 2)
    item = array("I").itemsize
    step = width * item
    raw = [f[2].tobytes() for f in files]
    index: dict[bytes, list[tuple[int, int]]] = {}
    for number, data in enumerate(raw):
        for at in range(0, len(data) - step + 1, step):
            index.setdefault(data[at:at + step], []).append((number, at // item))
    covered: dict[tuple[int, int, int], list[tuple[int, int]]] = {}  # (file a, file b, offset) -> runs in a
    runs: set[Run] = set()
    for b, data in enumerate(raw):
        file_b = files[b]
        for at in range(0, len(data) - step + 1, item):
            places = index.get(data[at:at + step])
            if places is None:
                continue
            j = at // item
            if len(places) > MAX_GROUP:
                nearest = bisect_left(places, (b, -1)) - 1
                places = places[nearest:nearest + 1] if nearest >= 0 else []
            for a, i in places:
                if a >= b:
                    break  # each pair of files once: the chunk comes from the earlier file
                known = covered.setdefault((a, b, i - j), [])
                if any(low <= i < high for low, high in known):
                    continue
                file_a = files[a]
                back, length = _grow(file_a[2], i, file_b[2], j, width)
                start_a, start_b = i - back, j - back
                known.append((start_a, start_a + length))
                if length < size:
                    continue
                cut = _whole_lines(file_a, start_a, file_b, start_b, length)
                whole = cut is not None and cut[1] >= size
                if whole:
                    start_a, start_b, length = start_a + cut[0], start_b + cut[0], cut[1]
                runs.add((a, b, length,
                          _line(file_a[3], file_a[4], start_a), _line(file_a[3], file_a[4], start_a + length - 1),
                          _line(file_b[3], file_b[4], start_b), _line(file_b[3], file_b[4], start_b + length - 1),
                          whole))
    return sorted(runs)


class DetectorDuplicates(Thinker):
    id = "detector.duplicates"
    version = "1.0.0"
    type = "deterministic"
    level = 2
    stage = 2
    frame = "snapshot"
    consumes = needs("repo.snapshot")
    produces = ("finding.candidate",)

    def fingerprint(self, ctx: RunContext) -> Any:
        thresholds = ctx.settings["ranking"]["thresholds"]
        return {"min_tokens": thresholds["duplicate_min_tokens"], "max_bytes": thresholds["duplicate_max_file_bytes"],
                "cap": ctx.repo.limit("max_candidates_per_detector", 40)}

    def run(self, ctx: RunContext) -> None:
        snapshot = ctx.one("repo.snapshot")
        if snapshot is None:
            return
        thresholds = ctx.settings["ranking"]["thresholds"]
        size, max_bytes = thresholds["duplicate_min_tokens"], thresholds["duplicate_max_file_bytes"]
        files: list[File] = []
        skipped = 0
        for entry in ctx.attachment(snapshot)["files"]:  # sorted by path
            if entry["role"] != "production" or not entry["language"]:
                continue
            if entry["size"] > max_bytes:
                skipped += 1
                continue
            if entry["blob"] not in _TOKENS:
                text = ctx.git.read_blob(entry["blob"]).decode("utf-8", errors="replace")
                _TOKENS[entry["blob"]] = tokenize(text, entry["language"])
            files.append((entry["path"], entry["module"], *_TOKENS[entry["blob"]]))

        runs = common_runs(files, size)
        by_pair: dict[tuple[int, int], list[tuple[int, int, int, int, int, bool]]] = {}
        for run in runs:
            by_pair.setdefault(run[:2], []).append(run[2:])
        by_modules: dict[tuple[str, ...], list[int]] = {}
        for (a, b), found in by_pair.items():
            pair = tuple(sorted((files[a][1] or "", files[b][1] or "")))
            stats = by_modules.setdefault(pair, [0, 0])
            stats[0] += 1
            stats[1] += sum(r[0] for r in found)

        drafts = []
        for (a, b), found in sorted(by_pair.items()):
            tokens, start_a, end_a, start_b, end_b, whole = max(found, key=lambda r: (r[0], -r[1], -r[3]))
            path_a, module_a = files[a][:2]
            path_b, module_b = files[b][:2]
            pair = tuple(sorted((module_a or "", module_b or "")))
            lines_a, lines_b = end_a - start_a + 1, end_b - start_b + 1
            name_a, name_b = short(path_a), short(path_b)
            if name_a == name_b:
                name_a, name_b = path_a, path_b
            more = f"; the two files share {len(found)} such runs" if len(found) > 1 else ""
            if whole:
                title = (f"Duplicate code: lines {start_a} to {end_a} of {name_a} and lines {start_b} to {end_b} of "
                         f"{name_b} hold the same {tokens} tokens")
                summary = (f"{path_a} lines {start_a} to {end_a} and {path_b} lines {start_b} to {end_b} hold the "
                           f"same {tokens} tokens{more}.")
            else:
                title = (f"Duplicate code: {tokens} tokens of {name_a} (line {start_a}) are also in {name_b} "
                         f"(line {start_b})")
                summary = (f"{path_a} and {path_b} share a run of {tokens} tokens that starts inside line {start_a} "
                           f"of the first and line {start_b} of the second file{more}.")
            payload = {
                "category": "change_risk", "title": title,
                "measures": {"tokens": tokens, "lines": min(lines_a, lines_b), "lines_a": lines_a, "lines_b": lines_b,
                             "whole_lines": whole, "runs": len(found),
                             "tokens_in_all_runs": sum(r[0] for r in found), "module_pair": list(pair),
                             "file_pairs_in_module_pair": by_modules[pair][0],
                             "tokens_in_module_pair": by_modules[pair][1]},
                "locations": [location(path_a, start_a, end_a, f"same code as {name_b}, lines {start_b} to {end_b}"),
                              location(path_b, start_b, end_b, f"same code as {name_a}, lines {start_a} to {end_a}")],
                "modules": sorted({m for m in (module_a, module_b) if m}), "files": [path_a, path_b],
            }
            drafts.append(Draft("duplicates", f"{path_a}:{start_a}|{path_b}:{start_b}", (-tokens, path_a, path_b),
                                summary, payload, about="file"))
        written = write(ctx, drafts, [snapshot])
        ctx.log(f"{ctx.frame.label}: {len(files)} files, {skipped} skipped for their size, {len(runs)} common runs "
                f"in {len(by_pair)} pairs of files, {written.get('duplicates', 0)} findings")
