# 0114. API descriptions are read at every snapshot by the same thinker

## Status

Accepted

## Date

2026-11-28

## Context

`api.surface` compares the endpoints of two snapshots and needs the OpenAPI or Swagger file of each. The catalogue has
one row `feed.docs` for decisions and API descriptions. A thinker has one frame, and the decisions are one set
for the repo, while the API descriptions belong to a commit.

## Decision

- `feed.docs` has the frame `repo`. It lists the tree of each snapshot commit itself (`ctx.git.ls_tree`, commits
  deduplicated, so `t0` and `head` on one commit give one set) and writes one `api.spec` note per spec file and commit.
  The note has `payload.commit` and `valid_from` equal to the snapshot date. Consumers choose by `payload.commit`.
- Candidates: files ending in `.yaml`, `.yml` or `.json`, at most 5 MB, not under `node_modules`, not `package-lock.json`.
  A file is a spec when its name contains `openapi` or `swagger`, or when its first 4 KB hold an unindented
  `openapi:` or `swagger:` key (also in quotes). The text is then parsed (PyYAML with the C loader when present, or
  `json`) and must be a mapping with a top-level `openapi` or `swagger` key. Reading all 930 YAML and JSON blobs of the Artemis head
  tree took less than a second.
- A parsed blob is kept in memory by its blob id, so a file that did not change between snapshots is parsed once.
- Endpoints: every `get put post delete options head patch trace` operation under `paths`, as `{method, path, operation_id, line}`,
  sorted by path then method, stored as the attachment `{"endpoints": [...]}`. `payload.endpoints` is their count. `format` is
  `openapi` for both families; the version string is kept in `payload.version`.
- The line is the one-based source position of the operation key in a YAML or JSON spec, when available. It is null
  if the key has no position under its path, for example when it came from a YAML merge.
- Locator: `{commit, path, start 1, end last line, url}`.
- `fingerprint()` is the sorted list of the snapshot commits.

## Consequences

- A spec generated at build time (not in Git) is not seen. Artemis commits `config/openapi/openapi.yaml`.
- A file with the key but a broken body is skipped silently (no note), because it is not a usable spec.

## Alternatives rejected

- One frame per snapshot: the catalogue has a single `feed.docs` row, and the decisions would be read again for each snapshot.
- Name only: misses `api.yaml` style names; the 4 KB peek is cheap.
