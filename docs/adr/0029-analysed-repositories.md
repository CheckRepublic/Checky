# 0029. The analysed repositories are Artemis, Kafka and Hadoop, not n8n

## Status
Accepted

## Date
2026-11-28

## Context
The challenge requires three open-source repositories: the shared `ls1intum/Artemis` and two own ones. They must be at least two years old and have 300,000 lines without assets.

## Decision
- Artemis (MIT, created 2016): Java server and TypeScript client.
- Kafka (`apache/kafka`, Apache 2.0, created 2011): 1.58 million non-empty lines, 1.43 million of them Java. About 120,000 Scala lines in the core stay out.
- Hadoop (`apache/hadoop`, Apache 2.0, created 2014): 2.98 million non-empty lines, 2.67 million of them Java.
- n8n is dropped. Its Sustainable Use License is not open source.
- Counts come from the plan, not from a new count.

## Consequences
- Java and TypeScript need parsers. Scala is not covered.
- Kafka pull requests point to Jira tickets, so a pull request and an issue are optional inputs when changes are linked.
- Kafka and Hadoop need their own module rules. The plan has not studied them yet.

## Alternatives rejected
n8n: not open source.
