# 0115. feed.scan reads SARIF, ranks by severity before it caps

## Status

Accepted. Revised by 0162.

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
- Paths, revisions, result filtering and duplicate selection follow 0162. Head results take the first slots under the cap of 2000 (0217). Within each group,
  results are sorted by severity. The log states how many were dropped.
- A file that is not JSON is recorded as refused.

## Consequences

- Findings without a verified path have the repo as subject.

## Alternatives rejected

- Level only: osv-scanner would give `medium` for every finding.
- Cutting in file order: the dropped set would depend on the order inside the scanner file.
