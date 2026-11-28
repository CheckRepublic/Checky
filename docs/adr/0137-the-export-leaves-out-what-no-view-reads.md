# 0137. The export leaves out what no view reads, by rules per kind

## Status
Accepted. Refines 0020 and 0130.

## Date
2026-11-28

## Context
The export goes into the Git repository. With all 34 thinkers it was 24.6 MB for Artemis, 10.5 MB for Kafka and 16.2 MB for Hadoop. The target is about 8 MB per repository. Measured on Artemis: `code.span` 6.6 MB (1261 of 3255 spans belong to drift items only, most of them one line of a new endpoint), `metric.value` 3.4 MB (3232 of 5224 notes are module values of light snapshots), `relations.json` 2.8 MB, `drift.item` 2.8 MB (1163 of 1879 items are added, removed or moved endpoints of one pair), `code.dependency_graph` 2.2 MB, `finding.candidate` 1.7 MB, `git.commit` 1.7 MB (the file lists of 57 commits). The dashboard shows a drift item with its locations, not with span notes. It lists a finding from `finding.ranked` when the candidate has no payload, and it shows a location without a span as a link.

## Decision
All rules are constants in one block at the top of `src/checky/export.py`. The board is not changed.

- Three sorts of frames. The last key snapshot is exported in full. An earlier key snapshot keeps its map, its metrics, its briefing and its whole ranking. A light frame keeps what a chart over time reads.
- `finding.candidate` and `code.span` (the detail of a finding): for every finding of the last key snapshot. At an earlier key snapshot for the first 20 findings of the ranking and for the findings a briefing names. Every other candidate there is an envelope (`payload_omitted`) without relations of its own. `finding.ranked` is always complete.
- `code.span` of a drift item: not exported. The item keeps `locations` and gets `omitted_evidence`.
- `metric.value` of a light snapshot: every repo value, and of the module values `module.instability` (with fan-in and fan-out in its details) and `module.loc`.
- `drift.item` of a light step: `new_usage`, `edge_removed`, `cycle_added`, `cycle_removed`, `cycle_merged`, `cycle_split`, and `api_path_unresolved`. Of a key pair: per type the 100 largest (magnitude, then title). An item with a verdict or in a changepoint always comes along.
- `code.dependency_graph`: the attachment with the edges between files only for the last key snapshot. The module edges with their sample references are in the payload of every key snapshot.
- `git.commit`: without the payload field `files`. The note names it in `payload_fields_omitted`. `n_files` stays.
- The manifest has `not_exported`: per kind the number of notes, how many of them are envelopes, the numbers per frame, for drift items per type, the frames without a graph attachment, and the payload fields left out.

## Consequences
- Measured on the same boards: Artemis 24.6 to 11.8 MB, Kafka 10.5 to 5.7 MB, Hadoop 16.2 to 8.7 MB. Artemis: `code.span` 6.6 to 1.7, `metric.value` 3.4 to 1.8, `drift.item` 2.8 to 0.9, `relations.json` 2.8 to 1.2, `finding.candidate` 1.7 to 1.1, `git.commit` 1.7 to 0.06, attachments 1.2 to 0.5.
- Artemis stays above the target. It has four key snapshots, and each earlier one costs about 1.7 MB: the module edges with samples (0.3 to 0.6 MB), the module metrics (0.3 MB), the ranking (0.25 MB), the findings shown, the relations. The next steps would each take something a view shows: the module metrics of earlier key snapshots (0.7 MB), the sample references of their edges, or the complete ranking there.
- At an earlier key snapshot a finding below rank 20 shows title, detector, score and factors, not its measures and locations. A module page there has no list of file edges.
- A query on the export returns fewer notes of these kinds than the same query on the board. `docs/views.md` says so.
- A trend chart of a module over the quarters has instability and size. Other module values exist at key snapshots only.

## Alternatives rejected
- Only the findings that differ between two key snapshots: the list of a snapshot would look complete and miss most findings.
- Compressed note files or shorter field names: the dashboard reads the current shape.
- A size floor for drift items: an endpoint change would show in a small repository and not in a large one.
- Leave out pull request texts and deployments: 0.3 MB each on Artemis, and both are evidence a reader may open.
