# 0074. Read API paths from Java syntax

## Status

Accepted

## Date

2026-11-28

## Context

Java annotations may span lines and contain arrays or concatenations. Comments and string literals can contain the same text as annotations.

## Decision

Check the blob bytes for route markers before parsing a production Java file. Read annotations from declarations and join class and method paths. Keep expressions that cannot be reduced to string literals and flag them as unresolved. Keep spec entries alongside annotation entries.

## Consequences

Annotation entries point to their annotation line. Spec entries use the endpoint line when supplied or the spec note's start line. Unrestricted Spring request mappings use `ANY`.

## Alternatives rejected

A text pattern alone would need to handle Java comments, nested expressions and the attachment of annotations to declarations.
