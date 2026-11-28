# 0074. Read API paths from Java syntax

## Status

Accepted

## Date

2026-11-28

## Context

Java annotations may span lines and contain arrays or concatenations. Comments and string literals can contain the same text as annotations.

## Decision

Check the blob bytes for route markers before parsing a production Java file. Read annotations from declarations. Strip slashes from the class prefix before testing whether it is empty and joining it to the method path.

Resolve static final strings declared in the class or an enclosing class, including concatenations of literals and other supported constants. Also resolve qualified references to other top-level classes in the file, or to a class in the snapshot when an explicit import, a package-qualified reference or the same package identifies one matching production Java file. When reading that class, use only its own constants. Wildcard imports, static imports, inheritance and computed expressions remain unresolved.

Flag unresolved expressions so drift can count them separately from definite route changes. Keep spec entries alongside annotation entries.

## Consequences

Annotation entries point to their annotation line. Spec entries use the operation line when available and null otherwise. Spring request mappings combine the methods declared by the controller and handler (0206). If neither declares a method, use `ANY`.

## Alternatives rejected

A text pattern alone would need to handle Java comments, nested expressions and the attachment of annotations to declarations.
