# 0275. An endpoint with another path is one drift item

## Status

Accepted. Refines 0062 and 0145.

## Date

2026-11-28

## Context

drift.diff compares the endpoints of two snapshots by method and resolved path (0062). An endpoint whose
path changed has no counterpart under that key, so it showed as one removed and one added endpoint, and
the drift page said so in its help text. Measured on Artemis between t0 and head: 373 removed and 709 added
endpoints. `GET /api/assessment/course/{courseId}/rating` became `/api/assessment/courses/{courseId}/rating`,
and the whole course API read as removed: `CourseResource.java` was split into six classes under
`/api/course/`, so `GET /api/core/courses/{courseId}` was "removed". A reader who asks what was taken out
of the API found these among the removals. Nine more of the removed endpoints still had their address at
head: only the name of a path variable had changed (`{competencyRelationId}` to `{relationId}`).

## Decision

- Two paths are the same address when they differ only in the names of their variables. A client sends a
  value, not the name. A pattern behind a colon (`{login:^[a-z]*$}`) decides which requests match and
  stays part of the address. This holds for every endpoint item: such an endpoint is neither removed nor
  added, and it is `api_changed` when its handler or file differs.
- A new item type `api_path_changed`: an endpoint that kept its method and its handler and has another
  path. One item with both paths (`path`, `path_before`), the handler, the later file and line, and the
  earlier file (`file_before`).
- `api_changed` keeps its meaning: the same method and path with another handler or file. For a client the
  two are opposites. A moved handler leaves the address alone, a changed path replaces it. One type for
  both would give one count and one export limit for both.
- The pairing looks only at endpoints that would otherwise be removed or added. A removed and an added
  endpoint are one endpoint when they have the same method and the same handler name and their class is
  the same. Three steps, each over what the step before left:
  1. The same file.
  2. The class moved: a file of the same name. Only an earlier file that serves no endpoint at the later
     snapshot and a later file that served none at the earlier one take part. A class of the same name
     that is still there is another class.
  3. The class was split or renamed: any file, with the same condition for the two files. A handler name
     alone says little (`get`, `list`, `update`), so the path must also end the same from its last fixed
     segment on (`/api/core/courses/{courseId}` and `/api/course/courses/{courseId}` both end in
     `courses/{}`), and a second candidate in any file refuses the pair.
- Only a pair without a second candidate counts. Two handlers of one name in one file that both got another
  path (overloads), or one removed endpoint and two added ones, stay removed and added. A handler without a
  name is not paired. An endpoint whose handler has an unresolved path on the other side is left out as
  before (0062).
- An entry of a description file is paired within its file only. Such files share their name
  (`openapi.yaml`) and their operation ids by convention, so the name of the file is no identity.
- The method must be the same. `GET` to `POST` is another request for a client and stays one removed and
  one added endpoint.
- Direction `neutral`. The direction says whether the structure got worse, and the drift page builds its
  list of regressions from it. A removed endpoint breaks a client at least as much and is neutral too, and
  the comparison cannot know whether a client outside the repository exists. That a path change needs a
  look is said by the type: it has a count of its own in `drift_totals` and on the page.
- Magnitude: one endpoint divided by all endpoints, as for the other endpoint items.
- The drift page counts path changes per module in a column of their own and shows the earlier path
  under the later one, and the earlier file when the class moved or was split. The bonus report names the count. The export needs no change: its limit applies per type.

## Consequences

- Measured at t0..head on the boards of the baseline: Artemis has 226 `api_path_changed` items, 85 in the
  same file, 87 with a moved class and 54 with a split or renamed class (45 of them from
  `CourseResource.java`). Removed endpoints go from 373 to 138, added ones from 709 to 474, moved ones
  from 64 to 66, the measured differences of the pair from 1,345 to 1,103. The other 876 items of the pair
  are the same notes. Kafka and Hadoop have no removed or added endpoint and do not change. Findings,
  ranking, briefings and verdicts are the same on all three.
- Of the nine endpoints that differ only in the name of a variable, seven are no item any more and two are
  `api_changed`: their handler was renamed in the same file.
- 31 pairs of the first two steps and 15 of the third were read in both snapshots: each is the same
  handler with another path.
- The third step was also measured on two more pairs of Artemis snapshots (t0 to June 2026, June 2026 to
  head). Over the three pairs 79 removed endpoints have exactly one added endpoint of the same method and
  handler name in another class. At least two of them are other endpoints: `getDeletionSummary` of a course
  and of an exercise, and `get` of an audit entry and of the course home page. The condition on the two
  files refuses both and lets 60 through, 54 of them at t0..head. The end of the path refuses `get` and
  lets `getDeletionSummary` through, so it is no replacement for the condition on the files. On these
  pairs it refuses nothing the files let through: it is there for a class that is deleted while another
  class with a handler of the same name is new.
- Not every changed path is found. Of the 138 endpoints that stay removed at t0..head, nine have exactly
  one added endpoint of the same method and handler name and are not paired: they moved out of a class
  that still serves endpoints or into one that served endpoints before (four of `AthenaResource` went to
  the new `AthenaInternalResource`). Five got another method (three `pullChanges` from `GET` to `POST`
  with another path, two from `POST` to `PATCH` on the same path). These 14 are no removal for a client.
  A handler that was renamed together with its path adds to them and cannot be paired by name.
- The export of Artemis holds 100 path changes, the limit per type (0137), of 226: the first by title,
  which are 36 `DELETE` and 64 `GET`. `drift.item.json` grows from 881 KB to 1,053 KB. The page says that
  the module counts use the exported endpoints.
- A class that was removed in one folder and added under the same name in another, with the same handler
  names, reads as a path change. For two versions of an API (`v1/Users.java` removed, `v3/Users.java`
  added) that is a matter of view.
- Whether a file is gone or new is read from the endpoint lists. A class that stays in the code without
  endpoints counts as gone. No such case on Artemis.

## Alternatives rejected

- `api_changed` for both cases: the labels of the page, the totals and the export limit of 100 would mix 66
  moved handlers with 226 changed paths.
- A path change item for a renamed variable: the item would state a change where a client calls the same
  address. Dropping the names only for paired endpoints would leave five more false removals whose address
  still exists.
- The file name alone, without asking whether the file moved: a class of the same name in another folder
  would be paired while the first class is still there. On Artemis the condition costs nothing: it
  refuses none of the 87 pairs.
- One step by file name only: two classes of one name in two folders that both changed their paths would be
  refused as two candidates.
- The method and the handler name alone, in any file: 19 more pairs over the three measured pairs, at
  least two of them false (see above). Names like `get`, `update` or `delete` are not unique across classes.
- The end of the path as the only condition of the third step: it pairs `getDeletionSummary` of a course
  with that of an exercise.
- Git instead of the endpoint lists to tell whether a file is gone: a class that stays without endpoints
  has handed its endpoints over as well, and the lists are at hand. The code names the limit.
- A changed method as the same endpoint: the request of a client changes, and removed plus added says so.
- Paths compared without a trailing slash: whether `/a` and `/a/` are one address depends on the framework
  and its version.
- Direction `worse`: 226 path changes next to the 14 regressions of the structure on the drift page of
  Artemis, while 138 removed endpoints stay neutral.
- A higher export limit for this type: the export of Artemis is above its target size (0137), and added
  and removed endpoints are cut by the same rule.
