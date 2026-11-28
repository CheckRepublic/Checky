# 0113. feed.docs reads decision records from folders by name

## Status

Accepted. Refined by 0235.

## Date

2026-11-28

## Context

`detector.rules` and the drift thinkers need documented decisions. There is no standard layout. Teams use the Nygard
form (Status, Context, Decision, Consequences), MADR (front matter, "Decision Outcome") or free text. Artemis has no ADR files.

## Decision

- A decision is a Markdown file (`.md`, `.markdown`) with a folder named `adr`, `adrs`, `decisions` or
  `architecture-decisions` (any depth, any case) in its path, in the tree of the head snapshot (the last snapshot by date).
  `README`, `index` and files with `template` in the name are skipped.
- Parsing, no model: optional YAML front matter; title is the first `#` heading, with a leading number or `ADR-0001:` removed;
  Status from front matter, a `## Status` section or a `Status:` line; date from front matter, a `Date:` line or a
  `## Date` section; sections `Context`, `Decision` (also `Decision Outcome`) and `Consequences` by heading, each cut to
  2000 characters. A deeper heading below a known section stays in that section. When neither Context nor Decision exists,
  the first two paragraphs stand in for them.
- Only the leading status word counts (0208). Skip a Markdown task marker before reading it. A status section that lists its choices as tasks states the checked one. Only a checked status word counts, also in Markdown emphasis (`- [x] _Rejected_`): a checked task that is no status (`- [x] Review completed`) does not override the status above it. Status words: superseded, deprecated or obsolete give `superseded`; rejected gives `rejected`; proposed, draft, pending or discussion
  give `proposed`; everything else, also a missing status, gives `accepted`. `rejected` is not in the list of the schema comment; the
  field is a plain string and the note status is set to `rejected` as well.
- Keep a timestamp from the file in UTC in both `date` and `valid_from`. For a day-only date, keep the day in `date` and
  use midnight UTC in `valid_from`. Without a date in the file, use the timestamp of the oldest commit that added it
  (`git log --diff-filter=A --follow` on the head commit, read only, last line). A file with neither is refused.
- `adr_id` is the file name without extension. If two folders hold the same name, the path without extension is used.
  Subject is `[adr <adr_id>, file <path>]`. Locator is `{commit, path, start 1, end last line, url}`. `origin` is `documented`.

## Consequences

- A decision folder with another purpose (a `decisions` folder of meeting minutes) would give notes. The summary names the path, so it is visible.
- Decisions at earlier snapshots are not read. A decision that was removed before the head does not appear.

## Alternatives rejected

- Reading ADRs at every snapshot: the rules are checked against the current decisions; drift is a separate thinker.
- A model to read free text: not needed, and the first paragraphs are a fair fallback.
