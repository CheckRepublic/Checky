# 0116. Real data: GitHub cache per repo and one osv-scanner run per clone

## Status

Accepted

## Date

2026-11-28

## Context

The feeders need real input for Artemis, Kafka and Hadoop. The challenge asks for a scanner result as input to
`import.scan`, and for the three repos only one scanner is available without setup: osv-scanner (Homebrew).

## Decision

- The GitHub cache lives outside the repository, in `<CHECKY_DATA>/github-cache/<repo>/` (the default of `RepoConfig.cache_path()`).
  It is filled by `checky fetch <repo>` with the defaults, `since` 2023-01-01.
- The scanner runs once per clone, on the working tree as it is, read only:
  `osv-scanner scan source -r --format sarif --output-file <CHECKY_DATA>/sarif/<repo>.sarif <clone>`.
  Network use is left on. The help text of `--offline` says it disables features that need the network, so the scanner uses the network by default;
  what exactly it sends was not checked.
  Exit code 1 means "vulnerabilities found" and is not a failure. A run longer than 10 minutes is stopped.
- The file is not copied into the repository. `feed.scan` finds it by its default name (see 0115).

## Consequences

- osv-scanner finds only what lock files and manifests state. The head trees of Kafka and Artemis hold `build.gradle` files and no
  `gradle.lockfile`, so their Gradle dependencies are not covered; the result there comes from Python, Rust, npm and similar files. The report says so.
- Maven `pom.xml` files with a snapshot version of the repo itself cannot be resolved; the scanner logs this and goes on.
- The working tree of the clone is the state of its last checkout, which may differ from the head commit of the run.

## Alternatives rejected

- A second scanner (CodeQL, Semgrep): setup time, and the task names SARIF input, not a specific tool.
- The offline mode of osv-scanner: needs databases downloaded first (`--download-offline-databases`), and the task does not require it.
