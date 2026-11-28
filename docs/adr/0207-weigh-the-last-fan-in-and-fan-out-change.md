# 0207. Keep the magnitude when the last edge disappears

## Status

Accepted. Refines 0062.

## Date

2026-11-28

## Context

A fall in fan-in or fan-out had zero magnitude when the later graph had no edges.

## Decision

Use the earlier edge count to weigh fan-in and fan-out changes when the later count is zero.

## Consequences

A change caused by the last removed edge can appear in a light pair.

## Alternatives rejected

Dividing by the later edge count alone loses a change that the edge comparison measures.
