# 0176. The caller says what a judgment is about, and the thinker checks an answer before the note is built

## Status
Accepted. Refines 0057 and 0123.

## Date
2026-11-28

## Context
In the first live run on Artemis the write gate refused 6 of 10 judgments: five times the model wrote a description into `evidence[].note` instead of a note id, once a quote was not word for word in the cited note. The judgments of rank 1 and 2 were lost. The gate checks after `run` has returned, so the thinker could not ask again (0123 chose this, to have one implementation of the rule). A review also found that `judge.finding` replaced the finding id of an answer with the id of the candidate before any check (0057), so a judgment that names finding B was stored under finding A.

## Decision
- The answer schema is built per call. `finding` is an enum with one value, the id of the candidate. `evidence[].note` is an enum of the note ids of the pack of this call. `evidence` has at least one item.
- The thinker refuses an answer whose `finding` is not the candidate before the note is built. The caller stays the authority for what a judgment is about. The fake and test gateways do not check a schema, so this check is in the thinker too.
- Before `ctx.emit` the thinker runs the checks of the write gate on the answer (`model_support.gate_problem`): every cited id is in the pack, every quote stands word for word in the text of the cited note, and every pull request number, commit and back-ticked name of claim, impact and action occurs in the pack. The helper calls the functions of the gate, so the rule has one implementation.
- When a check fails, the thinker asks once more (`model_support.ask_checked`): the same request, the exact reason, how to avoid it, and the previous answer. When the second answer fails too, it is recorded with `ctx.reject` and the thinker goes on.
- The prompt asks for every module, file, class and function name in back-ticks, so the name check of the gate applies to it, and says that only names of the pack may appear.
- The kind `judgment` needs at least one evidence item. Version 1.2.0 of `judge.finding`.

## Consequences
- The gate checks the same again when the run ends. It stays the authority for what reaches the board.
- A second request costs about as much as the first. It is sent only after a failed check.
- A refused answer makes the run partial, and the finding is asked again at the next invocation (0151).
- Every call has its own schema, so the service compiles a schema per call.
- `gate_problem` must call what the gate calls. When the gate gets a stricter check for names or references, the helper must use it too, or the thinker passes an answer that the gate then refuses without a second request.

## Alternatives rejected
- Leave all checks to the gate (0123): the gate cannot ask again, and six paid answers of ten were lost.
- Repair an answer, for example drop a quote that fails: the claim may rest on it.
- More than one extra request: the cost per finding would have no clear bound.
