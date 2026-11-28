# 0115. feed.scan reads SARIF, ranks by severity before it caps

## Status

Accepted

## Date

2026-11-28

## Context

Third-party scanners write SARIF 2.1.0. `import.scan` later turns the findings into candidates, and says "not analysed"
when there is no scan. The one scanner we run, osv-scanner, writes absolute `file://` paths of the working tree, gives
the CVSS score in the rule property `security-severity`, and sets the level `warning` on every result.
It writes no line numbers for lock files.

## Decision

- Input: the files in `sarif` of the repo configuration (`${CHECKY_DATA}` allowed, relative paths from the project root).
  When the list is empty, `<CHECKY_DATA>/sarif/<repo>.sarif` if it exists. No file: no notes and one log line.
- Severity: CVSS `security-severity` of the rule or result (9 and above `critical`, 7 `high`, 4 `medium`, above 0 `low`);
  else a `severity` property that is one of those words; else the SARIF level (`error` is `high`, `warning` is `medium`,
  `note` is `low`, `none` is `info`). The original level and the score stay in the payload (`level`, `cvss`).
  The level mapping is a convention of ours, not part of SARIF.
- Package and advisory: the `Package '<name>' is vulnerable to` message of osv-scanner gives `package`, and the rule id is
  then the `advisory`; other tools give them through the result or rule properties `package` and `advisory`, or not at all.
- Path: a `file://` URI is made relative to the repo root, so no local path reaches the board or the export.
- Order and cap: findings are deduplicated on tool, rule, path, line and package, sorted by severity, path, rule, line,
  and only then cut to 2000. The log line says how many were dropped.
- Locator: `{path, commit of the head snapshot, start, end}`; `start` and `end` only when the tool gives a line.
  `valid_from` is the head snapshot date. The summary names the tool, rule, severity, package and path.
- A file that is not JSON is recorded as refused.

## Consequences

- The scan describes the clone's working tree, which may differ from the head commit. The locator says head.
- Findings without a path (rare) have the repo as subject.

## Alternatives rejected

- Level only: osv-scanner would give `medium` for every finding.
- Cutting in file order: the dropped set would depend on the order inside the scanner file.
