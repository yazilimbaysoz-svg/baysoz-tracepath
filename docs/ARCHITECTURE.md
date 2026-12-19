# Architecture — baysoz-tracepath

**Baysöz Labs** <baysozlabs@proton.me>

## Overview

`baysoz-tracepath` is a single-process, offline CLI/library that ingests OTLP JSON trace exports and produces deterministic performance-causality reports.

```
OTLP JSON file(s)
      │
      v
 [otlp.py]  parse + validate resourceSpans/scopeSpans/spans
      │  SpanRecord stream + parse Issues
      v
 [analyze.py]  build parent/child index
      │        ├─ self-time = span.duration - union(child intervals clipped to span)
      │        ├─ critical path = greedy tail-follow from root
      │        └─ diff = per (service,name) self-time/critical/wall deltas
      v
 [report.py]  text | json | sarif(2.1.0)
      │
      v
 [cli.py]  analyze / diff commands, exit codes for CI
```

## Modules

### `model.py`
Pure dataclasses (no I/O):
- `SpanRecord`: normalized span (trace/span/parent IDs, service, name, nanos, status, attrs).
- `SpanAnalysis`: per-span self-time, child-union time, critical-path flags/contribution.
- `TraceAnalysis`: trace-level aggregate (wall time, root, critical path ids, issues).
- `Issue`: rule-id/severity/message/location (used for both parse findings and SARIF).
- `Regression` / `DiffResult`: baseline-vs-candidate delta model.

### `otlp.py`
- Accepts OTLP JSON `resourceSpans` shape (the OpenTelemetry Collector/SDK export form).
- Tolerates OTLP JSON idiosyncrasies: fixed64 timestamps as decimal strings, mixed int/string.
- Validates: JSON shape, hex IDs (16/32 chars, non-zero), timestamps, end>=start, duplicate span IDs.
- Extracts `service.name` from resource attributes; defaults to `unknown-service`.
- Never guesses: malformed fields produce explicit `TPxxx` issues.

### `analyze.py`
- Groups spans by trace; selects primary trace deterministically (most spans, then lexicographic id).
- Indexes by `span_id`, builds deterministic children map (sorted by start,end,id).
- **Self-time**: clip child intervals to parent bounds, merge overlaps, subtract union from parent duration.
- **Integrity checks**: orphan parent, self-parent, parent cycles, out-of-bounds child (clock skew), zero-duration spans, missing/multiple roots.
- **Critical path**: deterministic greedy algorithm.
  - start at root
  - among children overlapping the current span, pick the child with latest end clipped to current window (tail owner); tie-break by duration then span_id
  - recurse; accumulate fresh (non-overlapped) contribution along path
  - result is a root->tail chain explaining wall-clock latency
- **Diff**: aggregates spans by `service::name` key (sum of self-time/critical contribution) to remain stable when spans repeat (e.g., N DB queries). Flags regressions when both absolute (`--threshold-ms`) and relative (`--threshold-pct`) thresholds are exceeded. Reports wall-time, per-key self-time, and per-key critical-path contribution deltas.

### `report.py`
- `text`: human report (critical path chain, top self-time contributors, issues).
- `json`: machine-readable analysis/diff with tool metadata (name/version/vendor/email).
- `sarif`: SARIF 2.1.0 with rule catalog and issue results; diff maps regressions to TP201/TP202/TP203.

### `cli.py`
- `tracepath analyze <file> [--format text|json|sarif] [--out FILE] [--fail-on none|warning|error]`
- `tracepath diff <baseline> <candidate> [--threshold-pct N] [--threshold-ms N] [--fail-on-regression] [--format ...]`
- Exit codes: `0` clean, `1` parse/analysis errors (or fail-on threshold), `2` regressions (when requested).

## Determinism & Safety

- No network, no DB, no background services.
- No `eval`/`exec`, no deserialization beyond `json`.
- Sorted iteration everywhere ties matter.
- Input size bounded by OS/file; parser uses stdlib `json` only (no YAML/XML attack surface).

## Rule IDs

| Rule | Severity | Meaning |
|---|---|---|
| TP000 | error | Payload read/parse/shape failure |
| TP001 | error | Invalid numeric timestamp |
| TP002 | error | Invalid trace/span/parent ID |
| TP003 | error | Missing span name |
| TP004 | error | end < start |
| TP005 | error | Duplicate spanId in trace |
| TP006 | warning | No spans found |
| TP101 | warning | Orphan span (missing parent) |
| TP102 | error | Span is its own parent |
| TP103 | error | Parent cycle |
| TP104 | warning | Child outside parent bounds (clock skew) |
| TP105 | note | Zero-duration span |
| TP106 | warning | No root span; used earliest |
| TP107 | warning | Multiple roots; selected earliest |
| TP201 | error | Critical-path regression (diff SARIF) |
| TP202 | error | Self-time regression (diff SARIF) |
| TP203 | error | Wall-time regression (diff SARIF) |

## Extension Points

- Add OTLP protobuf ingestion (optional extra dependency) behind a separate adapter.
- Add span-kind/attribute filters for focused diffs.
- Add p50/p95 aggregation over trace sets (directory mode) while preserving deterministic single-trace mode.
