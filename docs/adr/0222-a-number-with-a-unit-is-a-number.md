# 0222. A number with a unit is a number

## Status

Accepted. Refines 0082 and 0184.

## Date

2026-11-28

## Context

A text of a view may state only numbers that a listed note contains (0082), and headings follow the same
rule (0184). The rule read a number only when no letter followed it, so that the digits of a hash or of a
name are not taken for a number. That also let every number with a unit pass: "42ms", "37x", "120k", "90s".
None of them had to be in a note. An internal review found it, and a second reviewer confirmed it on the
final code.

## Decision

- A number may carry letters behind it, of any length ("42ms", "120Mbps"). The digits are the value, the
  letters are its unit. A currency before the number is its unit too ("USD 42", "$42", "€42"), and it
  stays with a scale behind the number: "$42k" is not "€42k". Digits grouped by thousands are one number
  ("$1,200", "11,152 file edges"), and every item of a list is a number of its own ("[11,17]").
- A sign directly before the quantity belongs to it. A number with a sign needs that sign in a note:
  "+$1,200" is not "-$1,200". A number without a sign may state the size of a negative value ("fell by
  0.12" for -0.12). The hyphen of a range or of a date is no sign.
- Value and unit must match together. "42ms" in a note vouches for "42ms" in a text. It does not vouch for
  "42", "42s" or "42 seconds": a measure that is wrong by a factor of 1,000 must not pass because its digits
  are right. A number without a unit in a note vouches only for that number without a unit.
- A unit of measure may also stand after a blank, in the note and in the text: "42 milliseconds", "15
  percent", "7 days", "42 megabytes". The units of time, size and money and the percent sign have one name
  each (`_UNITS`, `_SIZES`), so "42 ms", "42ms" and "42 milliseconds" are the same number, and "42 seconds"
  is another. Short size units keep their case: "42MB" is megabytes and "42Mb" is megabits.
- The list of units of measure is closed. A word after a blank that is not on it is no unit: "23 commits" in
  a text needs the number 23 in a note, not the word. So a text can still name another thing than the note
  counts ("23 files" for "23 commits"), and a unit that is not on the list is not compared after a blank.
- Digits behind a letter, an underscore or a dot are still no number ("v12", "n_12ab"), and digits followed by
  letters and more digits are not either ("1eee080c", a time stamp such as "28T10"). Seven or more signs
  that are all hexadecimal in lower case are a commit hash ("1234abc"), which the write gate checks. A
  known unit behind the digits is never part of a hash ("500000B").

- A text that says "rose by N", "fell by N" and the like needs one change of that size and direction in
  its notes. A change is what a note records with a sign: the payload field `delta` and every quantity
  written with "+" or "-" ("-38%", "+2%"). "Increased by 12" is refused when a note holds the delta -12,
  "increased by 38%" when a note says "(-38%)". A value before or after a change is no change: "20" in "fell
  from 32 to 20" does not vouch for "by 20". When the notes hold a rise and a fall of the same size, the
  sentence could mean either and is refused: the reason tells the model to state the values before and
  after. Only the wording with "by" is read. Any other wording of a direction is not read. The blocks of a
  view show the recorded values themselves, and the dashboard marks a text as written by a model (0109).

## Consequences

- An ordinal is its number: "22nd" and "99.4th" need 22 and 99.4 in a note.
- "x" behind a number stays a unit of its own. "44.9x" is refused for a note that writes "44.9 times": a
  note also writes "22 times" for a count of occurrences, and "22x as many" would then pass. The reason
  names the number, and the model is asked once more.
- A text that adds a unit of measure to a number that a note holds without one ("42 seconds" for a payload
  value 42) is refused. The reason names the number, and the model is asked once more.
- The version of `answer.agent` rises, so answers kept under the weaker rule are asked again.
- A short hash made of digits and at most three letters at its end reads as a number. A commit is cited with
  the word "commit", and the write gate checks that form.

## Alternatives rejected

- A list of known units: it misses the next unit a model writes.
- Any run of letters behind the digits: it reads hashes as numbers.
