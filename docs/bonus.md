# Bonus comparison

For a snapshot pair that spans the cutoff, the bonus page compares change activity before and after
the date. It also compares later changes with a visible AI marker and without a visible marker.
The marker can be an explicit tool credit or a recognised AI bot account in a commit or pull request.
A change without a visible marker may still involve an AI tool.

![Before and after March 2025 on Artemis: changes per month, files per change, changes across modules and changes with a visible AI marker](screenshots/bonus.png)

Each group shows its observed dates. The same-period comparison uses the date range of the group
with a visible AI marker. The 14-day rework share counts only changes with 14 days of follow-up by
the later snapshot. These measures describe observed differences. They establish no cause.

A third comparison needs no marker: thinly reviewed changes after the cutoff against reviewed ones. A pull request
is thinly reviewed when it changed at least 50 lines, at most one person approved it and it drew at most one
inline review comment per 400 changed lines (`review_thin_*` in `config/ranking.yaml`). Only changes with a review
record count: a lone commit or a pull request missing from the cache is in neither group. A series per quarter
shows merged pull requests, changed lines and review comments since `history_since`. The finding `thin_review`
names a module with high fan-in that took many such lines in the year before a snapshot
([ADR 0281](adr/0281-thinly-reviewed-lines-are-placed-per-module-by-fan-in.md),
[ADR 0282](adr/0282-the-bonus-report-compares-thinly-reviewed-changes-and-shows-review-per-quarter.md)).
