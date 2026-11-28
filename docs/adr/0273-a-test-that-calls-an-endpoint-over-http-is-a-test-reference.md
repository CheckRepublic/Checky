# 0273. A test that calls an endpoint over HTTP is a direct test reference

## Status

Accepted. Refines 0072.

## Date

2026-11-28

## Context

`test.map` counted a production file as referenced by a test only when a test file imports it (0072), and
`detector.untested` reports every hotspot without such a reference. A REST controller is wired by the
framework: its tests send a request to a path and never import the class. Measured on Artemis without a
model: at head all 6 findings of the detector were controllers, at t0 8 of 14, before and after pull
request 13013 7 of 10. `ExamResource.java` was finding 23 of 152 at head, and 20 test files call it.

The endpoints of a snapshot are on the board: `api.surface` (stage 3) lists method, path template and file.

## Decision

- `test.map` reads `api.surface` as an optional input and records a second kind of direct reference. The
  attachment keeps the kinds apart: `file_tests` (a test file imports the file) and `http_tests` (a test
  file calls an endpoint of the file over HTTP). `endpoints` states per production file with endpoints how
  many it has (`total`), how many of them have a path that can be compared with a call (`compared`) and
  for how many a call was read (`called`). The payload counts `imported_files` and `http_called_files`.
  `referenced_files` counts the files with a reference of either kind.
- A call over HTTP is a method call in a Java test file whose name starts with `get`, `post`, `put`,
  `delete` or `patch` (`request.getList(path, ...)`, `get(path)`), or that gets the verb as an argument
  (`multipart(HttpMethod.PUT, path)`, and `multipart(path)` is POST), and whose first other argument is a
  path. The receiver is not looked at: what makes it a call of an endpoint is that verb and path fit one.
- The path is compared with the path template of every endpoint with that verb, segment by segment, not
  by prefix. A part that only the running test knows makes its segment a variable, and a variable segment
  fits a path variable of the template only. A fixed word fits the same word or a path variable. Among the
  fitting templates the call goes to those with the fewest path variables, as in the web framework
  (`/exams/active` before `/exams/{examId}`). A query string is cut off. A template without a fixed word and
  an endpoint whose path `api.surface` could not resolve are never compared.
- The forms of a path that are read: a string, a concatenation, `String.format` and `.formatted`, `{name}`
  placeholders, and a local variable, a constant or a method of the same file that returns the path (one
  return statement). Two unknown parts in a row may hide a slash: such a path is left out, and so is a
  path with an empty segment.
- A name stands for a text only when the file states it once: a local variable with a value, declared
  above the use in a block around it, otherwise the one field of that name. A parameter of a method or
  of a lambda, a loop, catch or pattern variable, a local variable without a value and a variable that a
  method around the use assigns again are parts that only the running test knows. So is a field that the
  file assigns anywhere, for example in a set-up method. At most 10 names are followed for one path.
- `detector.untested` reports a hotspot that has neither kind of reference. One reference of either kind
  is enough. The title stays. The summary says what was looked at. Every finding says "no test file
  imports it". A file with endpoints adds what the look for calls over HTTP gave:
  - "and no call of one of its N endpoints over HTTP was found in a test file",
  - "and no call over HTTP was found in a test file for the M of its N endpoints whose path could be
    compared",
  - "and its N endpoints could not be checked, because their paths could not be compared",
  - "and its N endpoints could not be checked, because no call over HTTP was read in any test file", when
    the test map of the snapshot has no reference over HTTP at all. The tests then send no request, or
    send it in a form that is not read. The thinker cannot tell the two apart.
- A finding has the measure `endpoints` when the file has endpoints. It has no measure for the test files
  that import the file or for the endpoints a test calls: both are zero in every finding. The test map
  keeps the two kinds apart.
- A snapshot without an `api.surface` note has no `http_tests` and no `endpoints`, the summary of the test
  map is the one of before, and a finding names the import only and has no measure about endpoints.

## Consequences

- Artemis, findings of the detector: t0 14 to 6, before and after 13013 10 to 3, head 6 to 0. Every finding
  that is gone is a controller, every finding that stays is a file without endpoints. At head: `ExamResource`
  41 of 42 endpoints called by 20 test files, `FileUploadExerciseResource` 11 of 11 by 7, `FileResource` 22
  of 27 by 4, `ParticipationResource` 4 of 4 by 7, `AttachmentVideoUnitResource` 8 of 8 by 5,
  `TextAssessmentResource` 10 of 10 by 5. The weakest references that remove a finding are those of
  `FileResource`: 8 of 20 endpoints at t0 and 12 of 33 before 13013, each time from one test file.
- Artemis at head: 228 of 239 files with endpoints have a reference over HTTP, 1145 of 1232 endpoints are
  called, and 5418 instead of 5230 production files have a direct test reference. Of the 11 files without,
  4 are imported by a test. Read by hand, the other 7: `AdminScheduleResource`, `AdminMetricsResource`,
  `IrisResource`, `TheiaConfigurationResource` and `PublicBuildAgentAddressResource` have no test of the
  controller. `TutorialGroupsConfigurationResource` and `PublicLtiResource` have tests the thinker does
  not read, the first because the path comes from a helper of a base class, the second because
  `api.surface` could not resolve its two paths.
- Precision at Artemis head: all 7856 calls that fit an endpoint are calls on the request helper of the
  tests, on a MockMvc request builder or on a loopback client. 15 matches were read in the test and in the
  controller, all are right. The rule for names costs one of the calls that were read right: in
  `TextAssessmentIntegrationTest` one branch assigns the path again and the other sends the first value.
  Without the rule the branch that assigns was read as a POST that the test never sends. No count of a
  file or of an endpoint changes.
- `called` is no exact count. It is too low where a test builds the path in a form that is not read: of 30
  endpoints drawn from the 87 without a call at Artemis head, a search finds no test for 19, and 11 are
  tested. Not read: a path from another file (a constant or a helper of a base class), from a field that a
  set-up method assigns, from the answer of an earlier request, from a text block or from a helper that
  fills a template; a segment the test passes in as a variable where the template has a fixed word; an
  absolute address (`"http://localhost:" + port + "/api/..."`); a client that names the path in a call of
  its own (`webTestClient.get().uri(path)`) or builds it call by call; a request object
  (`new HttpGet(path)`); a helper with the verb not in front (`executeGet(url, path)`); tests that are not
  Java. It is too high where endpoints of one file differ only in their request parameters: they share
  verb and template, so one call counts for all of them (9 endpoints of `ComplaintResource` and
  `AdminAuditResource` at Artemis head).
- The receiver is not looked at, so a stubbed client (`when(client.getForObject(path))`), a map
  (`cache.get(path)`) or `response.getHeader(path)` counts when verb and path fit an endpoint. None of
  these is among the receivers at Artemis head.
- Kafka and Hadoop: no reference over HTTP is found and no finding changes. Hadoop tests build the path
  call by call (`target.path("ws").path("v1")`) or use `HttpURLConnection`, Kafka tests use
  `new HttpGet("/connectors")` and `executeGet`. The 6 findings at Hadoop head and the 7 at t0 stay, none
  is a file with endpoints. The 26 files with endpoints of the two repositories are protected by imports
  only. One of them that becomes a hotspot without an import is reported as before, and its summary says
  that its endpoints could not be checked. `HttpFSServer.java` is just below the cut at Hadoop t0.
- A template that two files declare with the same verb gives a call to both (Hadoop: the resource manager
  and the router, 52 templates). A template of one fixed word (`/health`) fits every call with a verb in
  its name and that word as the path. Neither happens in the three repositories.
- `test.map` now reads and parses every Java test file that has a string starting with a slash, unless no
  endpoint can be compared. Artemis, four snapshots: 0.9 s before, 5.6 to 6.0 s after (head 0.3 s to
  2.5 s). After the change Kafka takes 0.9 s and Hadoop 4 s per snapshot. A file with an expression that
  is nested too deeply for the reader is named in the log and gives no call.

## Alternatives rejected

- A search for the path prefix of the controller: every controller below `/api/exam` would count as tested
  as soon as one of them is.
- A variable segment of the test also fits a fixed word of the template: `"/api/courses/" + id + "/" + name`
  would fit every endpoint two levels below `/api/courses`.
- Report a controller with a low share of called endpoints, or name the endpoints no test calls: the count
  is not exact, and about a third of the endpoints without a read call are tested. An import says as
  little about coverage, and one import was always enough.
- Every string in a test file that looks like a path, without a call: the verb is unknown, so GET and
  DELETE of one path could not be told apart, and expected values and mocked addresses would count.
- Constants and helpers of other test files: needs the types of the test classes. It would add 1 of the 239
  Artemis files with endpoints.
- The value of the last assignment above the use: which assignment holds at the use depends on the
  branches of the method. It would bring back 1 of 7857 calls at Artemis head.
- No finding for a file whose endpoints could not be checked: a repository without any test over HTTP
  would lose the findings that are right. The summary names the limit instead.
- Measures for the importing tests and the called endpoints in the finding: both are zero in every
  finding, and they pushed `referenced_by_name` off the briefing card, which shows six measures.
