# 0138. "Fix first" takes at most three findings of one detector

## Status
Accepted. Refines 0045.

## Date
2026-11-28

## Context
The briefing opens with the first findings of the ranking. On Kafka and Hadoop the first ten are almost all hotspots, seven of one package in a row. A reader sees one finding seven times and no cycle and no rule violation. The score is right for each of them: the ranking orders single findings, it does not choose a list.

## Decision
- The score and `finding.ranked.rank` stay as they are. The findings view still shows the whole ranking.
- `briefing.persona` selects `fix_first` in the order of the persona and takes at most `max_per_detector` findings of one detector. The number is in `config/ranking.yaml` under `briefing`, default 3. A repo file can override it. 0 switches the limit off.
- The payload states `max_per_detector` and `passed_over`: per detector the number of findings the selection went past because the detector was full. It counts up to the last finding taken, or to the end of the ranking when the list did not fill. A view can say "and 12 more hotspots".
- The newcomer sees hotspots only, by design. This list has no limit.
- `briefing.persona` has version 1.1.0.

## Consequences
- The first screen shows several kinds of problems. The rank next to each entry is still the rank of the whole ranking, so gaps in the numbers are visible.
- The mood and the module lights are computed from the whole ranking, as before.
- The limit is per detector, not per package or module. Three hotspots of one package can still stand in a row.

## Alternatives rejected
- Lower the severity of hotspots: it changes the order for every view and hides the single worst hotspot.
- Group findings of one package into one finding: a new kind of finding with its own evidence, too large a change for the briefing.
- A limit per module: a module cycle and a rule violation in the same module are different problems.
