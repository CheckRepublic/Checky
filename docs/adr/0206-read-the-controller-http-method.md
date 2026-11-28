# 0206. Read the controller's HTTP method restriction

## Status

Accepted.

## Date

2026-11-28

## Context

A Spring handler can declare its own HTTP methods or supply only a path. Its controller can also restrict the HTTP methods.

## Decision

Use the union of the controller and handler methods, as [Spring MVC does](https://github.com/spring-projects/spring-framework/blob/main/spring-webmvc/src/main/java/org/springframework/web/servlet/mvc/condition/RequestMethodsRequestCondition.java). Use `ANY` when both leave the method open.

## Consequences

A change to the class-level method can remove one endpoint and add another at the same path.

## Alternatives rejected

A handler-only reading hides changes to the controller's restriction.
