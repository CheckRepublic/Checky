# 0198. English is the language of the tool

## Status

Accepted

## Date

2026-11-28

## Context

The team speaks German, the event and the jury use English, and the three analysed repositories are written
in English.

## Decision

Everything the tool writes or shows is English: note summaries, model prompts and answers, the dashboard,
the command line, the documentation and the decision records. The wording is simple English with short
sentences.

## Consequences

A summary can be shown next to code and pull request text without a change of language. The full-text
search needs one language only.

## Alternatives rejected

German summaries with an English dashboard: the search and the model text would mix two languages.
