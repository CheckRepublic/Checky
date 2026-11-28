# 0177. The keep key of a judgment covers what was sent, and evidence relations are part of the input set

## Status
Accepted. Refines 0055, 0056 and 0057.

## Date
2026-11-28

## Context
`judge.finding` kept a judgment while the notes of its pack had the same ids (0055). But the request holds more than the notes: the selectors of the graph edges come from the evidence relations of the candidate, a span text is cut, and the order follows the locations. A review showed the gap: when a selected graph edge changed, the request changed, but no note id did. The run was not started, and if it had been, the old judgment would have been kept.

## Decision
- `model_support.input_key` takes `sent`: what the request holds, in its order. `judge.finding` passes the list of pack entries as the model sees them. The key is the hash of the thinker, its version, its model identity, the note ids and this list.
- The fingerprint of `judge.finding` holds a hash of the evidence relations (source, target, selector) of the candidates of the top findings. A relation is no note, so only the fingerprint can make a changed relation a new input set (0009).
- The fingerprint reads the relations only in the snapshots the thinker works in.

## Consequences
- A changed relation of one candidate starts a new run. The keep rule asks again only for that finding.
- A change of how an entry is built changes every key. That is wanted: the model would see something else.
- The other model thinkers keep the key over note ids. Their requests hold nothing but cut notes.

## Alternatives rejected
- A selector field in the candidate only: the detectors state selectors as relations, and the pack follows relations.
- Put the relations into the keep key alone: without a new run the key is never computed.
