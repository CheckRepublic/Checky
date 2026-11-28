# 0042. Duplicate search on token chunks

## Status

Accepted. Refined by 0193.

## Date

2026-11-28

## Context

`detector.duplicates` must find copies of at least N tokens (`duplicate_min_tokens`, 120) in up
to 8,000 Java files in about two minutes, in plain Python. Hadoop has 5.7 million tokens after
comments and imports are removed. A hash of every window of N tokens of every file would need
millions of dictionary entries.

## Decision

- Tokens: comments, whitespace and import and package statements are dropped. Identifiers and
  literals stay. Java and TypeScript operators use the longest matching token.
  Numeric, string and character literals stay whole, as do TypeScript regular expression
  literals. The tokenizer records their lines.
  Only word-for-word copies count.
- Every file is cut into chunks of N/2 tokens. The chunks go into an index, keyed by the tokens
  themselves. Then a window of N/2 tokens slides over every file, token by token, and is looked
  up. A common run of N tokens always holds one whole chunk of the other file, so no such run is
  missed. A hit is grown token by token to the longest common run.
- Each pair of files is looked at once: the chunk comes from the file that is first by path.
- A chunk that occurs in more than 8 places is compared only with the nearest file before.
- A run is cut to whole lines on both sides when at least N tokens remain, and it does not start
  with a line of closing brackets. Otherwise the finding keeps the lines the run touches and says
  `whole_lines` false.
- One finding per pair of files: the longest run. The measures count the other runs of the pair
  and the pairs and tokens of the pair of modules. The key holds both paths and both first lines.
- Tokens are kept per language and blob for the run of the program.

## Consequences

- Measured with cold token caches at Hadoop head: 2.80 seconds to read and tokenize 8,172 files
  (5,639,616 tokens), and 0.81 seconds to search.
- Renamed variants of a block are not found. That is a limit of the method, stated in the
  module text.
- A block with hundreds of copies (the protobuf wrappers of Hadoop) shows as a chain of pairs,
  not as every pair.
- The key changes when the lines above a copy change. Then the finding counts as new.

## Alternatives rejected

- A window only at every line start: fast, but it missed 8 of 16 pairs on Artemis, copies that
  sit inside long lines.
- A rolling hash of every window of N tokens: the index grows with the number of tokens.
- Normalised identifiers: finds more, but also much boilerplate, and the reader can no longer
  check a finding by reading two places side by side.
