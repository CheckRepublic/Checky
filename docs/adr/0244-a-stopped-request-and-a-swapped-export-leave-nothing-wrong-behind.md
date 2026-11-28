# 0244. A stopped request and a swapped export leave nothing wrong behind

## Status

Accepted. Extends 0090, 0152 and 0227.

## Date

2026-11-28

## Context

Two small gaps of the public dashboard, both accepted in the review of 0227:

- The Ask page stops a question after 90 seconds with SIGTERM, and `docker stop` stops the watcher the same way.
  Python ended at once, so the open reservation of a running model request was never settled. It stayed in
  `<log>.open` and counted as spent on every later day, also against the limit per day (0240).
- The export swaps the folder of a repo with two renames (old folder away, new folder in). Between them the
  folder is missing. A page that read a file in that moment showed empty. With the folder swapped every half
  second, 25 of 300 page loads were empty.

## Decision

- `checky` turns SIGTERM into a normal exit. An open request then runs its `finally` and writes its line with
  the worst case, as an interrupt already did.
- A reservation that is older than one hour (`OPEN_FOR_SECONDS`; the longest wait for one answer is 15 minutes)
  belongs to a process that died without a chance to clean up. The next reservation writes it as a line of
  its own with its worst case and the status `abandoned`, dated when it was made. It still counts for the
  overall limit, and for the limit per day only on its own day. `checky usage` lists it with the worst cases.
- Every line of the log names its reservation. Of several lines for one reservation only one counts: the line
  of the settled request, else the abandoned one. An open reservation that already has a line counts no more.
  So a request that answers after it was taken for abandoned, or a stop between writing the abandoned line and
  dropping the reservation, costs nothing twice.
- The dashboard reads a file of a repo again when it is missing, or when the read fails because it went
  missing after the check, once the new folder is there (at most about half a second). The list of note
  files is read again the same way.

## Consequences

- The same test as above: 0 of 287 page loads empty.
- A request that is still open after one hour would be written as abandoned while it runs; no request waits
  that long.

## Alternatives rejected

- A symbolic link per repo that is swapped in one step: `results/` is in Git, and a link there does not fit it.
