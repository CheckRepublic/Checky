# 0245. The checks of model text read counts, addresses and measures closer

## Status

Accepted. Refines 0199 and 0222. Replaces the known limits listed there.

## Date

2026-11-28

## Context

0199 and 0222 listed ten limits of the checks of model text. Five true texts were refused, and five false
ones passed. Each looser rule tried before had let an unsupported citation pass. A review of this plan named a
lookalike for every rule, and each lookalike is now a test that must stay refused.

## Decision

Write gate (`gate.py`):

- **A state and a count.** "Merged PRs: 37." is a count: a state word ("merged", "open", "closed" and a few more)
  before a plural label, a colon, one bare number that ends the sentence or the line. "Merged PRs: 2, 1 of them
  automated" too. "Related PRs: 14", "Fixing PR: 14", "Merged PRs: 14 was the cache fix" and "Merged PRs: 12,
  14 and 15" stay pull requests and are checked.
- **More pull requests.** "3 other PRs" and "2 more pull requests" are counts: a word that says so ("other",
  "more", "further", "additional") must stand before "PRs" or "pull requests". "PRs 12 and 14 pull requests
  from the queue" names two pull requests.
- **More counted nouns.** The closed list of counted things has plural nouns such as "services", "components",
  "dependencies". No singular was added: "PRs 12 and 1 release the fix" names pull request 1.
- **Marks around an address.** Only the marks that open an address (back-tick, stars, underscore, tilde after a
  blank or a bracket) are cut from the end of its path. A path that really ends in such a sign keeps it, and
  marks inside another address open nothing.
- **An address in back-ticks** is checked as an address, exactly as written, not as a name of code.
- **The revision of an address** must be a commit hash: "1a2b3c4-preview" is not the commit 1a2b3c4.
- **Acronym class names** ("HTTPClient", "IOException") are names of code in the kinds that check names
  without back-ticks. Not "APIs", "OAuth", "JUnit", "RESTful", and not a short list of tool names ("ESLint").

View texts (`views.py`):

- **"times".** "N times" is the multiplier "x" before a word of comparison ("the", "as", "larger" ...), a
  count before the end of a clause or a word of frequency ("a day", ", at t0"), and "times" before any other
  word. So "44.9x" matches "44.9 times the median", and "22 times as many" or "22x as often" does not match
  "22 times" or "22 times a day".
- **A change is bound to its measure.** A note that names its metric binds its changes to the words of that
  metric and its subject; otherwise a change with a sign belongs to its sentence. The clause before "rose by"
  names the measure, and only the changes with the most words in common count. A clause that names a measure
  no note records a change of is refused; a pronoun ("It rose by 14") counts every change.
- **More wordings of a change.** "a rise of N", "a drop of N", a verb before a percentage ("fell 38%") and
  "rose from A to B". From and to must agree with the verb and must be values before and after that one note
  records for that measure.
- **A counted thing.** "23 files" needs 23 next to "files" in a note, in the key of its field ("files": 23,
  "file_edges"), or in the unit or metric of a metric.value note. "23 commits" does not vouch for it.
- **A unit in a key.** A payload key that ends in a unit ("duration_seconds", "size_bytes", "_pct") vouches
  for that unit. "_min" does not: it may mean minimum.
- **A guessed filter.** A query whose text value no note of its kind has ("category": "hotspot") is refused
  with the values that exist. A number or a subject may match nothing.

## Consequences

- No thinker version changes, so no stored text is checked again. Run over the 103 model notes of the three
  boards, the new rules refuse one stored answer: the one with the guessed filter.
- A model that writes "23 files" for a count that a note holds without a thing, or "rose by" for a measure
  that no note names, is asked once more with the reason.

## Alternatives rejected

- Any plural noun as a count: a number read as a count is not checked, so an open rule hides pull requests.
- Counts bounded by the number of pull requests in the pack: an unrelated number of the pack vouched for them.
