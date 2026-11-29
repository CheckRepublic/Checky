# 0325. The briefing is topics under three questions, and the charts move to Insights

## Status

Accepted. Builds on 0254. Replaces the tile grid, the card "To raise with your team" and the place of the
analysis charts on the start page. Removes the tab "Topics" and the header item "Authors".

## Date

2026-11-29

## Context

The start page had nine blocks for the CTO. The news the model chose started more than one screen down, below
the counted verdict table. A reader could not say after one minute what had happened. The team wanted a briefing
in the form a head of state gets: what do I need to know, what is wrong, what should I keep an eye on, and what
happened since I last looked. The look of the page (the hero, the key figures that hang over its edge, the
panels) was good and stays.

## Decision

- The start page keeps the hero and the key figures. Below them stand, in this order: "Look first", then one
  panel per question ("What is wrong", "Keep an eye on", "What happened since <day>"), then "Within the usual
  range".
- A topic is one candidate of the facts. Topics stand under each other. Each has the same anatomy: on the left
  the sentence, why it matters and the action "Understand" under the text; on the right one chart that fits the
  type of the topic. The model's tile gives the sentences; every number and every chart is read from the facts.
- The program decides the question a topic stands under: a broken rule, a worse structure of tier 1 and unusual
  bug reports are wrong; good news and changed endpoints are what happened; the rest is to keep an eye on.
  Good news always gets a row.
- "Look first" is one pull request that collects the warning signs of the period: it is large and has no
  approval, or it shows three signs. On most days there is none.
- The decisions dated inside the period are one row under "What happened", with a link to the Decisions page.
- "Understand" opens a page of the topic (`/<repo>/briefing/<topic>`): the chart, every measured item with the
  click that leads further, and how Checky knows.
- A new tab "Insights" holds the analysis charts that leave the start page: the files to be careful with and
  where the changes landed. What another tab already shows stays there and is not repeated: the module map on
  Map, the structure over time on Drift, the team signals on Team. The counted verdict stays on the briefing of
  the long period, where it answers the first question, and on the page "Before/after March 2025".
- The hero says the news only. The sentences "I compared ..." and "I did not look at ..." of the model and the
  label "Written by a model from measured facts" are not shown; one small line names what is not covered and
  links the source note.
- The tab bar loses the tab "Topics" with its page (the topic notes stay on the board and in the export) and
  the stamp of the head commit. The header loses the item "Authors": it looked like a setting and was a legend.

## Consequences

- The model sometimes writes that a written target is broken for a structure change, because its prompt calls
  tier 1 that way. Without a new rule break the row shows the program's sentence instead. The prompt is not
  changed here.
- The charts read numbers from sentences the program writes in `news_facts.py`. A sentence that does not match
  gives a list of the measured items, never a wrong chart.
- "What changed for users" is not built: only Artemis marks internal changes in the title of a pull request.
