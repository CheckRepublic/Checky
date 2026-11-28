# 0234. A human reviews a draft in the dashboard, and a confirmed draft is frozen

## Status
Accepted. Refines 0120. Refined by 0268 (steps and batches are the occasions), 0269 (groups by year, the ground not_architecture) 0270 (the analysis behind a verdict follows later, not at once) and 0292 (the review moves to a page of its own per decision).

## Date
2026-11-28

## Context
The origin "confirmed" was reserved (0120), and `detector.rules` lets a confirmed decision stand behind a rule. No code wrote it. A track record of decisions is worth what the people who made them say about it, so a developer or architect has to be able to say whether a draft is right, and that verdict has to last.

## Decision
- A reviewer gives one of three verdicts on a derived decision: confirmed, confirmed with a correction (the reason and the alternatives in the words of the reviewer), or rejected. A fourth value, withdrawn, takes the verdicts on a decision back. Every verdict has a name, a time and a comment. The name is free text.
- The verdicts are lines of the review log `<data dir>/reviews/<repo>.jsonl` (`checky.reviews`). Lines are only appended. The last line about a decision holds, the earlier ones are its history.
- A line holds the decision as the reviewer saw it, and the pull requests, issues and commits its sources stood for.
- `feed.reviews` writes one `adr.review` note per line, with `in_force` on the line that holds.
- `adr.retro` reads these notes first. A confirmed decision is written from the text in its review, with origin "confirmed", `adr_status` "accepted" and note status "active". Its text is frozen: a later answer of the model with the same id is left out. A change that would lead a reviewed decision is put into no batch, and a step is still asked once (0268). A reviewed decision is not written again from an answer. A correction stands next to the model text (`reviewer_reason`, `reviewer_alternatives`) and does not replace it. A rejected decision is not written, and a single change with that id is not asked about.
- `checky review <repo> <adr id> --verdict ... --reviewer ...` works in three steps and says after each one where it stands (one JSON object per line with `--json`). Recorded: the line is appended to the log. This takes no lock on the board, so a verdict is taken at once, also while an earlier one is being applied. Applied: `feed.reviews` and `adr.retro` run and the export is written. A review asks `adr.retro` nothing new (`adr_ask` is off), so this step calls no model. Done: the thinkers that depend on decisions follow, and the export is written again.
- The dashboard answers a verdict after "recorded" and lets the command go on. The form says so, and asks for the page again every 2.5 seconds until the decision has changed. A reviewer can give the next verdict at once. Six commands per repository may be under way.
- In full, the command appends the line, runs the thinkers that read reviews or decisions and writes the export. When the board does not show the verdict after the run (no model, a refused note), the command says so and ends with an error. The line stays, and the next run applies it.
- The references a frozen decision may cite are those of the whole pack its draft was checked against, not only of the notes it lists as sources.
- The dashboard calls the command from the decisions page, as it calls `checky ask`, with the same program (`CHECKY_ASK_CMD` with `review` in place of `ask`). Where the dashboard has a login (0228), only an admin gives a verdict. 
- The form on the page has two fields and three buttons: the name, which the browser remembers, one optional note, Confirm, Reject and Not architecture, a rejection with a ground (0269), and Take back for a decision with a verdict. Confirm with a note is the correction, and the note is the reason in the words of the reviewer. With Reject the note is the comment. Alternatives can be given on the command line only.
- A decision in the list is a fold. Closed it shows the date, the title, the decision in two lines and the reason in one, and a handle "Show details". Open it adds context, alternatives and consequences, the note, one more fold "Sources and relations", and the form. A link to a decision opens its fold.
- In this list the mark of model-written text (0109) is the amber edge along the text and the chip with the model name beside the date. The tinted frame is left out here: fifteen tinted boxes hid the one sentence a reader looks for. `ModelText` itself is unchanged, the other pages keep the frame.
- Sources are grouped (pull requests, issues, commits, measured in the code), a pull request that is cited as change and as pull request is one row, and the sources that state the reason are marked. Relations are grouped by what they mean: replaces, changes a part of, about the same part of the system.
- The time strip above the list is a true time axis that fits the panel. It has one lane per tier (reviewed, reason stated, guesses), decisions close in time stack upwards, and the windows of `drift.changepoint` lie behind them as bands. The relations "supersedes" and "patches" are drawn for the decision the reader points at, "relates to" not at all.
- The strip zooms: buttons, a pinch (on a trackpad, in Safari and with two fingers on a touch screen), Ctrl or Cmd with the wheel around the pointer, and dragging to move. One wheel or pinch event changes the span by 15 % at most. A column holds six decisions, a count above it stands for the rest and zooms in when clicked. The shortest span is 14 days. The strip is laid out in the browser, so a zoom needs no request.
- Nothing but the marks moves in a zoom: the lanes keep the height they have with every decision shown, a mark that changes its row glides there, the list follows 300 ms after the last step, and it keeps its room while a filter is on, so the page does not get shorter under the reader. A sideways swipe, or Shift with the wheel, moves a zoomed strip through time, and a thin bar under the axis shows where the span lies in the whole history.
- The list below has a search field (title, decision, reason, id, pull request and issue numbers) and a sort order (oldest first, newest first, title). While the strip is zoomed, the list shows the decisions of the span the strip shows. The entries stay rendered on the server: the controls hide and order them.
- The decisions page groups the decisions by year (0269). In each year the documented and confirmed decisions and the drafts whose reason a pull request or issue states come first, and the drafts without a stated reason are a fold of guesses. Rejected decisions are a folded list with reviewer and comment. The computed confidence (0231) is not on the card.

## Consequences
- A verdict in the dashboard can call a model: `classify.drift`, the judgments and the topics run again when a decision changes. The run takes up to a few minutes.
- A confirmed decision does not gain from a later, better version of the thinker. To get a new draft, take the verdict back.
- The log lies in the data folder, not in Git. Deleting the data folder deletes the verdicts. The export holds the `adr.review` notes, not the log.
- Nobody checks who the reviewer is. A reader weighs a verdict by its name.
- The board still holds only what thinkers derive: the command writes a file, a feeder reads it.
- This supersedes the sentence of 0120 that `adr.retro` never writes "confirmed".

## Alternatives rejected
- A list of confirmed ids in the repo configuration: a yes without a name, a date or a way to object, in a place the reviewers never see. It was built first and replaced by this.
- A pull request with the draft as a Markdown file into the analysed repository: the strongest form, and only possible where the maintainers can be reached. It can follow.
- Bind a verdict to the id only: a later run could put another text under a confirmed id that no reviewer saw.
- Drop a verdict when the text changes: every new thinker version would throw the review work away.
- Show the verdict at once and apply it with the next run: the page and the analysis would disagree until then.
- A Git repository inside the data folder: a second repository that nobody pushes.
