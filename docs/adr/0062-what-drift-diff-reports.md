# 0062. What drift.diff reports and how large an item is

## Status

Accepted. Refined by 0275.

## Date

2026-11-28

## Context

A comparison of two snapshots over 20 months gives thousands of differences. A reader needs the few that matter first. A repo also grows: Artemis doubled its lines between t0 and head, so almost every module "grew by more than 25 percent". Artemis renamed many client modules in that time.

## Decision

- Edge items (`new_usage`, `edge_removed`, `edge_weight`) only for edges between modules that exist at both snapshots. Modules of one snapshot only are named in one `metric_delta` item on `repo.modules`.
- A new type `edge_targets`: a module edge that stayed, with other imports behind it. Pull request 13013 of Artemis replaced one import of a repository by one import of the api. The edge exercise to text has 23 references before and after, so no other type shows it. Per pair the 20 largest are written (`drift_edge_targets_max`).
- Cycles are the strongly connected components of the module graph. Match cycles by their overlapping modules. A new cycle or one that gained modules is `cycle_added`. A vanished cycle or one that lost modules is `cycle_removed`. Record the modules that `joined` or `left` when membership changes. Several cycles that overlap one later cycle produce `cycle_merged` (worse). One cycle that overlaps several later cycles produces `cycle_split` (better when modules left all cycles, neutral otherwise). A change in the cycle count is neutral when cycles merge or split, and its summary names the topology change.
- Repo metrics: every one that changed. Module metrics: the module itself must have changed by `drift_module_metric_min_relative` (25 percent), and a count must also have moved that much against the repo, as the share of the total of all modules. Fan-in and fan-out are compared as a share of the other modules. Compare instability when both values are defined. If the metric becomes defined or undefined, report that state without a numeric delta.
- Not compared: `module.files` (says what `module.loc` says), `module.churn_12m` (activity, not structure), `module.in_cycle` (the cycle items say it).
- `hotspot_emerging` needs a hotspot value at both snapshots. With the churn table the item also names the commits behind the value.
- Endpoints are compared by method and resolved path. An entry from the code comes before the same entry from a description file. `api_path_unresolved` counts unresolved entries at each snapshot. A matching method, file and handler with an unresolved path on the other side makes an addition or removal uncertain.
- `magnitude` is the share of the later system an item touches. Edges: changed references divided by all references, a new or removed edge adds one divided by all module edges. If the later totals are zero, use the earlier totals. Cycles: modules divided by all modules. Repo metrics: the relative change. Module counts: the change of the share. Fan-in and fan-out: changed edges divided by all module edges, using the earlier count when the later count is zero (0207). Hotspots: the rise divided by the number of hotspots. Endpoints: one divided by all endpoints.
- A light pair keeps only items at or above `drift_light_min_magnitude` (0.002). A key pair keeps all, sorted by magnitude. Both pairs report unresolved API paths and changes in metric availability even though these items have zero magnitude. Pair detail is part of the run fingerprint.
- `changes` stays empty. drift.diff does not read changes, and classify.drift finds them by module and date.
- Only `code.dependency_graph` is a required input. `metric.value` and `api.surface` are optional: a pair without them still gets its graph items, which is all a changepoint needs.

## Consequences

- Measured at t0..head: Artemis 1,355 items, including 1,146 definite endpoint changes and one unresolved path count. Kafka has 87 items. Hadoop has 90.
- With the rule against the repo, Artemis has 58 metric items, and the top of the list names what really moved: the client module "shared" was dissolved, the fan-in of core rose from 17 to 32.
- A renamed or new file is never an emerging hotspot. At Artemis head 90 of 134 hotspot files have no value at t0.
- In a quiet repo one commit can make a hotspot. Hadoop has 58 emerging hotspots, 33 of them with one commit in twelve months. The item says so.
- A renamed module shows as one removed and one added module. The edges of both are not reported.

## Alternatives rejected

- Module metrics by raw relative change only: on Artemis the list was filled with "lines, files, complexity and commits of X rose".
- Magnitude of a new usage by references only: it ranked below the fan-out change it causes.
- Rename detection with Git for hotspots: over 20 months it found 10 of 90 moved or new hotspot files of Artemis, and the result depends on Git settings.
- One item per edge of a new or removed module: hundreds of items for a rename.
