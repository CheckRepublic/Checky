# 0060. What a change is and what link.change attaches to it

## Status

Accepted

## Date

2026-11-28

## Context

Later thinkers ask "which change did this" and "what was it meant to do". Git has commits, GitHub has pull requests and issues, and Kafka and Hadoop keep their tickets in Jira. A clone alone must be enough to get changes.

## Decision

- One `change` note per pull request that has commits on the default branch, and one per other commit. A commit belongs to a merged pull request when it is the cached merge commit or Git shows that the merge, reachable from the default ref, brought it in from its second parent (0202). When neither applies, use the pull request number in the commit subject. The id is `pr:N` or `commit:<first 12 characters of the sha>`.
- A number in a commit subject makes a `pr:N` change also when the pull request is not in the cache. Title and intent then come from the commit. If the cache identifies the number as an issue or an unmerged pull request, keep the commit as its own change and link the cached note.
- `issue_numbers` has three sources: a number after a closing keyword in the text ("Fixes #12"), unless that number is a pull request on the board. A plain "#12" when 12 is an issue on the board. An issue on the board whose title or text names the pull request.
- `external_refs` are upper-case key, dash, number, from title and text. A short list drops the frequent names that are no tickets (UTF, SHA, ISO, JDK, GPT, CWE, PR).
- `intent` is the title plus the first 600 characters of the text. HTML comments, checklist lines and headings with no text under them are removed first.
- `release` is the first release published at or after the merge date. `ci` counts the runs on the union of the constituent commits and the cached merge commit (0202).
- The ordered module patterns and the default ref's head are part of the run fingerprint (0202). The subject is the pull request or the commit plus the five modules with the most changed files. Sources are the commits. The pull request, the issues on the board and the commits get a `relates_to` relation. If a commit note has a truncated file list, read the full paths from Git before counting unique files and finding the modules.

## Consequences

- Measured on the three repos: Artemis 6,288 changes (5,294 grouped by pull request), Kafka 8,116 (8,042), Hadoop 2,091 (1,954).
- The release is a comparison of dates. A maintenance release of an older branch can be named although it does not contain the commit.
- The list of names that are no tickets is short. Rare false tickets stay, for example "RFC-7231".
- A cache update can revise the change notes. The board shows the output of the selected run, as described in 0130.

## Alternatives rejected

- Only pull requests from the cache: Kafka and Hadoop commits of a clone without cache would have no pull request number.
- Issues only from closing keywords: the example repository and many real issues link the other way, the issue names the pull request.
- Asking Git which release contains a commit: one `git tag --contains` per change is too slow for thousands of changes.
