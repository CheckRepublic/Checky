# 0242. A new source is a file in the cache folder and a feeder

## Status

Accepted. Extends 0110.

## Date

2026-11-28

## Context

More kinds of events will be fed into Checky over time. A message broker such as Kafka was considered as
the common entry. The board is append only with content-hash ids (0001, 0002), so feeding the same event
twice gives the same note. The thinkers run per input set, the volume is a few events per hour, and there
is one consumer.

## Decision

- A source writes JSON lines into a file of its own in the cache folder of the repo, whole file or nothing
  (temp file, then rename), as `checky fetch` does (0110). One file per writer.
- One feeder per source reads its file and writes notes of a kind of its own. Its fingerprint is the hash of
  the file (`hash_files`), so a changed file is new input and the next round of `checky watch` runs it.
- Who fills the file is open: a poller, a receiver of webhooks, a command the dashboard runs.
- No message broker.

## Consequences

- A new source is a line format, a feeder module, a note kind and tests. The runner, the board and the
  dashboard do not change.
- A feeder reads its whole file in every run. That is fine for thousands of lines, not for millions.
- A consumer of a broker can be added later as one more writer of such a file.

## Alternatives rejected

- Kafka under the board: a broker to operate on every machine, for a volume and a single consumer that do
  not need one, and against 0238.
- One shared inbox file for all sources: two writers would need a lock, and one feeder would have to know
  every format.
- Writing notes to the board from outside the thinkers: it would pass the write gate by.
