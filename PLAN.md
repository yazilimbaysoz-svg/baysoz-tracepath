# Plan — baysoz-tracepath

**Baysöz Labs** <baysozlabs@proton.me>

## Goal
Ship an offline OTLP trace critical-path/self-time analyzer and regression-diff CLI for CI performance gates.

## Delivered (v0.1.0)
- [x] OTLP JSON (`resourceSpans`) parser with strict validation and explicit rule IDs.
- [x] Trace integrity checks (orphans, cycles, duplicate IDs, clock-skew bounds, root anomalies).
- [x] Self-time computation (merged child-interval union, clipped to parent).
- [x] Deterministic critical-path extraction (greedy tail-follow) with per-span contribution.
- [x] Baseline-vs-candidate diff with absolute+relative thresholds.
- [x] Output formats: text, JSON, SARIF 2.1.0.
- [x] CLI: `tracepath analyze` and `tracepath diff` with CI-friendly exit codes.
- [x] Tests covering parser, analyzer, diff, CLI, and SARIF.
- [x] CI workflow (pytest + ruff + semgrep + smoke).

## Quality Gates
- `uv run pytest -q`
- `ruff check --select E,F,W,S,B .`
- `semgrep --config p/default --error .`

## Next (v0.2+)
- Directory/batch mode: aggregate repeated trace fixtures into stable percentiles.
- Optional OTLP protobuf input adapter (`opentelemetry-proto`) as an extra.
- Span attribute filters (`--where service=api --where http.route=/checkout`).
- JUnit output for CI systems without SARIF ingestion.
- HTML flame-style critical-path report (static, offline).
