# baysoz-tracepath

[![CI](https://github.com/yazilimbaysoz-svg/baysoz-tracepath/actions/workflows/ci.yml/badge.svg)](https://github.com/yazilimbaysoz-svg/baysoz-tracepath/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.13%2B-3776AB)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![SARIF](https://img.shields.io/badge/output-SARIF%202.1.0-0f766e)](https://sarifweb.azurewebsites.net/)

**Offline OTLP trace critical-path, self-time, and regression-diff oracle for CI performance gates.**

Built by **Baysöz Labs** — <baysozlabs@proton.me> — https://github.com/yazilimbaysoz-svg

`baysoz-tracepath` reads OpenTelemetry OTLP JSON trace exports (the `resourceSpans` format) and answers two questions deterministically, without a backend, without network, and without LLMs:

1. **Where did the latency actually go?** It computes per-span *self-time* (duration minus merged child intervals) and extracts a deterministic *critical path* that explains end-to-end wall time.
2. **Did this change regress?** It diffs a baseline trace against a candidate trace and emits thresholded regressions as text, JSON, or SARIF 2.1.0 for CI gates.

## Why

Traces show spans, but spans lie by omission: a 100 ms parent can be mostly waiting on one child, or it can hide 60 ms of its own work. Aggregate metrics hide which path regressed. Backend UIs are great for humans but not hermetic CI contracts. `tracepath` turns OTLP trace artifacts into deterministic, reviewable evidence.

## Install

```bash
uv venv
uv pip install -e .
```

Or run directly with uv:

```bash
uv run --from . tracepath --version
```

## Usage

Analyze a trace:

```bash
tracepath analyze trace.json
tracepath analyze trace.json --format json
tracepath analyze trace.json --format sarif --out tracepath.sarif
```

Diff baseline vs candidate (CI gate):

```bash
tracepath diff baseline.json candidate.json --threshold-pct 20 --threshold-ms 5 --fail-on-regression
tracepath diff baseline.json candidate.json --format sarif --out tracepath-diff.sarif
```

## Real CLI output

Command:

```bash
tracepath analyze examples/checkout.json --format text
```

Output:

```text
baysoz-tracepath — OTLP critical-path report
trace_id: 11111111111111111111111111111111
root_span_id: 0000000000000001
wall_time_ms: 100.000
critical_path_ms: 100.000
spans: 5

CRITICAL PATH (root -> tail):
  - frontend::GET /checkout span_id=0000000000000001 dur=100.000ms self=20.000ms cp_contrib=20.000ms status=OK
  - frontend::render span_id=0000000000000004 dur=35.000ms self=10.000ms cp_contrib=10.000ms status=OK
  - frontend::template span_id=0000000000000005 dur=25.000ms self=25.000ms cp_contrib=25.000ms status=OK

TOP SELF-TIME CONTRIBUTORS:
   db::db.query self=40.000ms dur=40.000ms span_id=0000000000000002
 * frontend::template self=25.000ms dur=25.000ms span_id=0000000000000005
 * frontend::GET /checkout self=20.000ms dur=100.000ms span_id=0000000000000001
 * frontend::render self=10.000ms dur=35.000ms span_id=0000000000000004
   cache::cache.get self=5.000ms dur=5.000ms span_id=0000000000000003

Built by Baysöz Labs <baysozlabs@proton.me>
```

Diff output (regression gate):

```text
baysoz-tracepath — OTLP regression diff report
baseline_trace: 11111111111111111111111111111111
candidate_trace: 22222222222222222222222222222222

REGRESSIONS:
  - [wall_time] __trace__::wall_time baseline=100.000ms candidate=160.000ms delta=+60.000ms (+60.00%)
  - [self_time] db::db.query baseline=30.000ms candidate=80.000ms delta=+50.000ms (+166.67%)
  - [self_time] frontend::render baseline=40.000ms candidate=50.000ms delta=+10.000ms (+25.00%)

Built by Baysöz Labs <baysozlabs@proton.me>
```

## Architecture

```
OTLP JSON (resourceSpans)
   -> otlp.py      parse/validate -> SpanRecord + Issues (TP000-TP006)
   -> analyze.py   index/tree -> self-time, critical path, integrity rules (TP101-TP107)
   -> analyze.py   diff       -> thresholded regressions (TP201-TP203)
   -> report.py    render     -> text | json | SARIF 2.1.0
   -> cli.py       exit codes -> 0 ok / 1 error / 2 regression
```

Key design choices:
- **Self-time** = span duration minus the merged union of child intervals clipped to the parent. Overlapping children are not double-counted.
- **Critical path** = deterministic greedy tail-follow from the root: at each hop select the child that owns the latest end within the current window (ties: duration, span id). Contribution is accumulated as non-overlapping fresh coverage.
- **Diff** aggregates by `service::name` so repeated spans (e.g. N queries) compare stably.
- **No runtime deps**. Stdlib only. Python 3.13+.

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for details.

## Rule IDs

| Rule | Meaning |
|---|---|
| TP000-TP006 | Parse/shape/timestamp/id/integrity input errors |
| TP101-TP107 | Trace structure anomalies (orphans, cycles, skew, roots) |
| TP201 | Critical-path regression (SARIF diff) |
| TP202 | Self-time regression (SARIF diff) |
| TP203 | Wall-time regression (SARIF diff) |

## CI integration

```yaml
- name: Trace regression gate
  run: |
    uv run tracepath diff traces/baseline.json traces/candidate.json \
      --threshold-pct 15 --threshold-ms 5 \
      --format sarif --out tracepath.sarif --fail-on-regression
```

Upload `tracepath.sarif` as a code-scanning artifact to surface regressions in pull requests.

## Development

```bash
uv venv
uv pip install -e .
uv pip install pytest ruff
uv run pytest -q
uv run ruff check --select E,F,W,S,B .
uv run --with semgrep semgrep --config p/default --error .
```

## Security

See [SECURITY.md](SECURITY.md). Report issues to <baysozlabs@proton.me>.

## License

MIT — Copyright (c) 2026 Baysöz Labs <baysozlabs@proton.me>. See [LICENSE](LICENSE).

## Attribution

`baysoz-tracepath` is built and maintained by **Baysöz Labs** (<baysozlabs@proton.me>).
