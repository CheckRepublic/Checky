# 0178. A pack note shows the text that may be quoted, apart from data and pointers

## Status
Accepted. Refines 0057.

## Date
2026-11-28

## Context
The write gate searches a quote in the flattened text of the cited note (`gate.note_text`). The model saw the note as JSON: `{id, kind, summary, payload}`. Two things did not match. The graph note was sent with the selectors of its edges as payload ("orders->billing"), but the note stores the two ends of an edge apart, so a quote copied from the request failed the gate. And a quote of JSON syntax or of a number with its key is not in the flattened text either.

## Decision
- `judge.finding` sends each pack note as `{id, kind, quotable, payload}` (`model_support.quote_entry`).
- `quotable` is a list of texts, the only ones a quote may be copied from: the summary, then every text of the payload as sent that has a space or a line break in it. Names, paths and ids are left out: the model names them in back-ticks and does not quote them. For a `code.span` it is the summary and the code, and the code is sent once.
- Each of these texts is a part of one text of the note. A quote is one line or a part of one line, so it stands word for word in what the gate searches. A test checks this for every line of every pack entry.
- `payload` holds the fields of the note as data, cut, for reading.
- `pointers` holds navigation data that is no text of the note. The graph note has an empty payload and its selectors as pointers. The prompt says that a pointer is not quoted and not put in back-ticks.
- The prompt names the three parts and what each is for.

## Consequences
- Short texts of a note are sent twice, in `payload` and in `quotable`. Code is not.
- A quote over two lines can still pass when both lines stand in one text of the note. The prompt does not offer it.
- A selector in back-ticks is refused by the name check, because it is in no note. The prompt asks for the edge in words.
- `adr.retro` and `topic.cluster` cite notes without quotes and keep the entry `{id, kind, summary, payload}`.

## Alternatives rejected
- Send the flattened text of the gate as it is: keys and structure are lost, and the model cannot read measurements from it.
- Let the gate search the JSON text that was sent: the gate would need the request, and a reader checks a quote against the note.
- Put the selectors into the graph note: the note stores its edges as data, and one text per edge would repeat them.
