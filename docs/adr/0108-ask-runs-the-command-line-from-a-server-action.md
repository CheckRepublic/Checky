# 0108. Ask runs the command line from a server action

## Status
Accepted

## Date
2026-11-28

## Context
The ask page takes a typed question and shows the answer, a view spec. The answer agent lives on the Python side. The dashboard reads only exported files, and the command may be missing on a demo machine.

## Decision
A server action starts the command with `child_process.execFile`, without a shell: `uv run checky ask <repo> <text> --persona <p> --json` in the repository root (the parent of `dashboard/`, or `CHECKY_ROOT`), with a timeout of 120 seconds. The question is one argument. It is cut to one line, has at most 500 characters and must not start with a dash, so it cannot be read as an option.

`CHECKY_ASK_CMD` replaces `uv run checky ask`. It is a command line (split at spaces, quotes group words) or a JSON list of strings. The words `{repo}`, `{text}` and `{persona}` are filled in; without `{text}` the default arguments are appended.

The command prints one JSON object. On success the action keeps the result in a small store of the server process and redirects to `/<repo>/ask?answer=<id>`. The page reads the answer from the export when the command has written it there, else from the store, and passes the printed notes to the renderer as a fallback. Token use and cost of the question come from the store. On failure the action returns the reason to the form: command not found, timeout, exit code with the first lines of stderr, or the `error` field of the output. The lists of earlier and saved questions do not depend on the command.

## Consequences
- An answer has an address that can be reloaded and shared once it is in the export.
- The page works as a reader of earlier answers on a machine without Python.
- The store holds 40 results and is lost when the server stops. Token use of one question is then no longer shown, because the export does not record it per question.
- Tests use `dashboard/scripts/fake-ask.mjs` through `CHECKY_ASK_CMD`.

## Alternatives rejected
- A route handler with a fetch from the browser: more client code for the same result.
- Return the rendered answer from the action: the answer would have no address and would be gone after a reload.
- Start the command through a shell: the question would be interpreted.
