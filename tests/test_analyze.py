from __future__ import annotations

from pathlib import Path

from baysoz_tracepath.analyze import analyze_trace, diff_traces
from baysoz_tracepath.otlp import load_otlp_json


def test_analyze_critical_path(sample_trace_path: Path) -> None:
    spans, issues = load_otlp_json(sample_trace_path)
    assert not any(i.severity == "error" for i in issues)
    analysis = analyze_trace(spans)
    assert analysis.trace_id == "11111111111111111111111111111111"
    assert analysis.root_span_id == "0000000000000001"
    assert analysis.wall_time_ns == 100_000_000
    # critical path should include root and render->template tail
    assert "0000000000000001" in analysis.critical_path_span_ids
    assert "0000000000000004" in analysis.critical_path_span_ids
    assert "0000000000000005" in analysis.critical_path_span_ids
    # db.query ends at 50ms while render ends at 95ms, so render wins tail
    assert analysis.critical_path_span_ids[-1] == "0000000000000005"
    # ensure self-time computed
    by_name = {a.span.name: a for a in analysis.spans}
    # render duration 35ms but child template covers 25ms -> 10ms self
    assert abs(by_name["render"].self_time_ms - 10.0) < 0.01
    assert abs(by_name["template"].self_time_ms - 25.0) < 0.01


def test_diff_detects_regression(baseline_trace_path: Path, regressed_trace_path: Path) -> None:
    b_spans, _ = load_otlp_json(baseline_trace_path)
    c_spans, _ = load_otlp_json(regressed_trace_path)
    b = analyze_trace(b_spans)
    c = analyze_trace(c_spans)
    diff = diff_traces(b, c, threshold_pct=10.0, threshold_ms=1.0)
    keys = {(r.kind, r.name) for r in diff.regressions}
    assert ("wall_time", "wall_time") in keys
    assert any(
        r.name == "db.query" and r.kind == "self_time" for r in diff.regressions
    )
    assert any(r.delta_ms > 0 for r in diff.regressions)


def test_diff_no_regression_when_same(baseline_trace_path: Path) -> None:
    b_spans, _ = load_otlp_json(baseline_trace_path)
    b = analyze_trace(b_spans)
    c = analyze_trace(b_spans)
    diff = diff_traces(b, c, threshold_pct=10.0, threshold_ms=1.0)
    assert diff.regressions == []
