# Market Research — baysoz-tracepath

**Author:** Baysöz Labs <baysozlabs@proton.me>  
**Date:** 2026-12-19  
**Domain:** systems-observability / distributed tracing performance gates

## Problem

Teams collect OpenTelemetry (OTLP) traces but lack a deterministic, offline way to answer two CI-blocking questions:

1. **Which spans actually explain end-to-end latency?** Raw span lists and waterfall charts show duration, but not *self-time* (time not explained by child spans) or the *critical path* (the chain that determines wall-clock latency). Engineers chase the wrong slow span.
2. **Did this change regress trace latency?** Observability backends (Jaeger, Tempo, Honeycomb) provide UI diffing but require running services, network access, and vendor accounts. They cannot act as a hermetic CI gate.

This gap shows up repeatedly in practice:
- OTLP JSON is the portable interchange format (OTel Collector file exporter, CI artifacts, `otel-cli` dumps), but most tools assume a live backend.
- Performance regressions in microservices often hide in self-time inflation (N+1 queries, serialization) or critical-path shifts (a cache miss moving work to a slower branch) — neither visible from aggregate metrics alone.
- Existing "trace analysis" repos skew toward visualization UIs, demo apps, or vendor-specific formats rather than offline, diffable, machine-readable CI contracts.

## Ecosystem Scan (GitHub, 2026-12)

Searches performed:
- `gh search repos "otlp trace analyzer cli" --limit 10 --sort stars` → no mature standalone CLI match.
- `gh search repos "ebpf observability cli"` / `gh search repos "opentelemetry profiling pprof"` → unrelated or empty results for this specific niche.
- `gh search issues "opentelemetry trace analysis slow critical path"` → no dominant open issue cluster indicating an existing standard tool.

Adjacent space (not direct substitutes):
- **Jaeger/Tempo UIs**: require backend infra; not CI-native, not offline diff gates.
- **otel-cli / otelcol**: transport/export, not analysis.
- **pprof / Parca / Pyroscope**: profiling signals (samples), different data model than distributed traces.
- **OpenTelemetry Weaver / semantic-convention checkers**: schema/policy checks (a space Baysöz Labs already covers with `baysoz-semconvproof`), not latency-path analysis.

## Gap

No lightweight, offline, dependency-minimal CLI that:
- ingests OTLP JSON traces (the real wire/export format),
- computes **self-time** (parent minus merged child intervals) to expose hidden work,
- computes a deterministic **critical path** for end-to-end latency explanation,
- diffs baseline vs candidate traces and emits **CI-gateable regressions** with thresholds,
- outputs **text/JSON/SARIF 2.1.0** for humans, automation, and code scanning surfaces,
- runs with zero services, zero LLMs, zero network.

## Product

`baysoz-tracepath` — an offline OTLP trace critical-path, self-time, and regression-diff oracle.

### Why it fits Baysöz Labs portfolio
The existing portfolio contains deep OTLP/observability oracles (`baysoz-semconvproof`, `baysoz-traceskew`, `baysoz-logcanon`, `baysoz-samplerproof`, etc.) focused on *correctness/conformance*. `baysoz-tracepath` complements them with the missing *performance causality* axis: given a conforming trace, where did the time go, and did it regress?

### Target users
- Platform/SRE teams gating service changes in CI with trace fixtures.
- Backend engineers debugging latency regressions from captured OTLP exports.
- OSS projects that publish trace artifacts from integration tests and want deterministic perf checks.

### Differentiators
- Offline & deterministic: same input => same report.
- Real OTLP JSON input (not a toy custom format).
- Self-time + critical path + regression diff in one tool.
- SARIF output makes regressions visible in GitHub code scanning / CI annotations.
- Zero runtime dependencies, Python 3.13+, stdlib only.

## Risk / Scope Control
- Not a distributed tracing backend.
- Not a statistical profiler; it analyzes concrete trace instances (the right unit for CI gates).
- Critical path uses a deterministic greedy tail-selection algorithm (documented) appropriate for regression gating; it does not claim optimality over arbitrary concurrent DAG schedules.
