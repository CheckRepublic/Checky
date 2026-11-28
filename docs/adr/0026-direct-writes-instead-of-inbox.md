# 0026. Direct writes through the gate instead of a durable inbox, NATS later

## Status
Accepted

## Date
2026-11-28

## Context
The concept included a durable inbox between sources and board. Checky pulls from Git, GitHub and files. It does not receive pushes.

## Decision
- Feeders are thinkers without input notes. They write through the write gate straight into the board.
- Note ids are content hashes, so a repeated feed adds nothing new (see 0002).
- The state of the source is part of the fingerprint of the run, so a changed source causes a new run.
- The interface stays one function, `WriteGate.submit`. A message system such as NATS can sit in front of it later.

## Consequences
- No buffer to run and no second store.
- Push-style sources would need the broker first.

## Alternatives rejected
A durable inbox between the feeders and the board.
