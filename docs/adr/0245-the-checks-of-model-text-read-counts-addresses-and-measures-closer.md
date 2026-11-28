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

- **A state and a count.** "Merged PRs: 37." is a count: a state word ("merged", "open", "opened", "closed",
  "new", "total") right before a plural label, a colon, one bare number that ends the line. "Merged PRs: 2, 1 of
  them automated" too. "Related PRs: 14", "Reverted PRs: 14", "Fixing PR: 14", "Merged PRs: 14 was the cache
  fix", "Merged PRs: 14; it fixed the cache", "Merged PRs: 12, 14 and 15", a list that goes on in the next line,
  and a state word in an earlier line stay pull requests and are checked.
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
- **Acronym class names** ("HTTPClient", "IOException", "JSONObject") are names of code in the kinds that
  check names without back-ticks: an acronym, then words that end in a usual part of a class name ("Client",
  "Exception", "Service" ...). Not "APIs", "OAuth", "JUnit", "RESTful", "ESLint" or a product name such as
  "CAMPUSOnline". "XMLParser.parse()" stays one name.
- **Both checks read a back-ticked address the same way**, exactly as written.

View texts (`views.py`):

- **"times".** "N times" is the multiplier "x" before a word of comparison ("the median", "as many", "a typical
  module"), a count before the end of a clause, a word of frequency, an adverb, or a period ("a day", "the
  previous day", "recently"), and "times" before any other word. So "44.9x" matches "44.9 times the median", and
  "22 times as many" or "22x as often" does not match "22 times" or "22 times a day".
- **A change is bound to its metric.** The claim is read first: the metric of Checky it names, the modules it
  names (also with a hyphen, or after "of"), and the direction of a dependency ("from client-a to client-b").
  Only changes of that metric, of notes about those modules and in that direction count; the change of another
  metric never does. A note that names its metric binds its changes to that metric and its subjects. Each metric of Checky has the words that name it (`_METRIC_WORDS`: "fan-in", "module edges" or
  "dependencies", "lines of code" or "code" ...), so fan-in does not vouch for fan-out. Of several metrics the one
  named last before the first preposition wins: "module edges" are edges, "references between modules" are
  references. A change that a sentence states without a metric belongs to the clause that shares most words
  with it. A clause that names a measure no note records a change of is refused; a pronoun ("It rose by 14")
  counts every change. "A rise of 14 in module edges" reads the measure after the number.
- **More wordings of a change.** "a rise of N", "a drop of N", a verb before a percentage ("fell 38%") and
  "rose from A to B", also with an adverb ("dropped sharply from", "rose sharply by"). From and to must agree with the verb and
  must be values before and after, with their units, that one note records for that measure: "before"/"after",
  "weight_before"/"weight_after" and the like, or "rose from A to B" in its text, rounded as the text writes
  them. A pair under keys that name it ("commits_before") belongs to that measurement only; a dependency that
  a drift item removes has 0 after it. A range without a verb of change ("lines from 120 to 134") is no change.
- **A counted thing.** "23 files" is refused when the notes hold 23 only as other things: as the head noun
  right after it ("680 module edges" counts edges), as the last noun of its key ("file_edges"), or by the unit
  or metric of its note. A number that the notes hold without a counted thing says nothing about it.
- **A unit in a key.** A payload key that ends in a unit ("duration_seconds", "size_bytes", "_pct") vouches
  for that unit. "_min" does not (it may mean minimum), and neither does a key with a window
  ("commits_last_30_days").
- **A guessed filter.** A query whose text value no note of its kind matches ("category": "hotspot") is
  refused with the values that exist, unless the schema of the kind names that value ("verdict": "disputed"
  when no judgment is disputed). A number or a subject may match nothing.

## Consequences

- No thinker version changes, so no stored text is checked again. Run over the 103 model notes of the three
  boards, the new rules refuse one stored answer: the one with the guessed filter. Run over the summary of
  every note of the main kinds, as a text about that note, they refuse nothing that was accepted before.
- A model that writes "23 files" for a count that a note holds without a thing, or "rose by" for a measure
  that no note names, is asked once more with the reason.

## Known limits

Three review rounds and two rounds of an adversarial search found these. Each is accepted as rare or as the
price of a rule that refuses true texts otherwise:

- A count of a listed noun ends a list of pull requests, so a number after it is not read: "PRs 13013, 2
  services, and 99 changed the scheduler". The same was true before for "2 commits".
- A missing comma makes the noun of the next clause a counted thing: "After PRs 13013 and 99 errors are logged
  once" reads 99 as a count of errors.
- A state heading with one number is a count, also when the next line speaks of it as one pull request
  ("Merged PRs: 99" and then "It fixed the cache"), and also when it lists one pull request ("**Merged PRs:**
  13014").
- "Dependencies" is a word for edges: "client-account has 12 dependencies on other modules" is refused for a
  fan-out of 12 modules, and "its dependency count rose 83%" names no metric. The reason tells the model what
  the notes say, and it is asked once more.
- References are not imports: "dropped all 199 imports" is refused for "199 references". A count of references
  also holds references that the import resolution only guessed, so it does not state a number of imports.

## Alternatives rejected

- Any plural noun as a count: a number read as a count is not checked, so an open rule hides pull requests.
- Counts bounded by the number of pull requests in the pack: an unrelated number of the pack vouched for them.
