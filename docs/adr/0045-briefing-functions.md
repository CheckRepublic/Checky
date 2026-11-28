# 0045. Mood, module lights and trend of a briefing

## Status

Refined by 0246. Accepted

## Date

2026-11-28

## Context

The briefing is written from templates and fixed functions, so it exists without a model. The
task names four moods but no order between them. On Artemis 65 of 67 modules are part of a module
cycle, and the repo has grown by half in two years.

## Decision

- Mood, first match wins: calm (no finding), happy (fewer findings of the alarm detectors than at
  the previous key snapshot, and no module cycle that it did not have), alarmed (a finding of an
  alarm detector among the first `alarm_top`), attentive. The alarm detectors are
  `rule_violation` and `cycle.module`. The payload states the reason in one sentence.
- Happy comes before alarmed. Otherwise a repo with one old rule violation could never show an
  improvement.
- A module is red when it has a finding of an alarm detector or one in the top `red_top_share` of
  the ranking, amber with any other finding, green without one. A finding that names more than
  `red_max_module_share` of all modules turns none of them red. A finding that names at most
  two modules always counts as local.
- Trend: `repo.cross_module_refs`, `repo.cycle_count` and `repo.module_edges` over all snapshots
  up to this one in analysis frame order, the light ones too. The verdict compares with the previous key snapshot. Lower
  is better. References are divided by the number of files and edges by the number of modules
  first (`trend_relative_to`). A change within `trend_steady_band` is steady.
- `fix_first` leaves out findings that only say a source is missing. The newcomer gets the top
  hotspots and an empty selection when there are none. The architect gets rule violations,
  cycles and unstable dependencies first. The rank
  shown is the rank of the whole ranking.
- The metric notes of other snapshots and the ranking of the previous key snapshot are looked up
  on the board. Their ids are in the fingerprint.

## Consequences

- Artemis at head: 9 red, 57 amber and 1 green module instead of 65 red ones.
- Growth alone is not "worse". Artemis at head has 5% more references per file than at the
  snapshot before, and that is what the verdict says.
- A snapshot without any ranked finding has no briefing, because the ranking is a needed input. The start
  page then shows the repository overview. "The detectors ran and found nothing" and "the detectors did not
  run" look the same to this thinker: it reads notes, and neither case leaves one.

## Alternatives rejected

- Alarmed before happy: simple, but then the mascot never smiles on a real repo.
- Raw numbers for the trend: every growing repo would get worse at every snapshot.
- Red for every module of every cycle: true, and useless as a map.
