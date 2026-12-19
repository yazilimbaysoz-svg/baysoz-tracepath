from __future__ import annotations

import json
from typing import Any

from . import __version__
from .model import DiffResult, Issue, TraceAnalysis

RULE_DESCRIPTIONS: dict[str, str] = {
    "TP000": "OTLP payload could not be parsed or read",
    "TP001": "Invalid numeric timestamp field",
    "TP002": "Invalid trace/span identifier",
    "TP003": "Span name missing",
    "TP004": "Span end is before start",
    "TP005": "Duplicate spanId within a trace",
    "TP006": "No spans found in payload",
    "TP101": "Orphan span (parent missing)",
    "TP102": "Span is its own parent",
    "TP103": "Parent cycle detected",
    "TP104": "Span extends outside parent bounds (clock skew)",
    "TP105": "Zero-duration span",
    "TP106": "No root span found",
    "TP107": "Multiple root spans found",
    "TP201": "Critical-path regression exceeds threshold",
    "TP202": "Self-time regression exceeds threshold",
    "TP203": "Wall-time regression exceeds threshold",
}


def _sev_to_sarif(sev: str) -> str:
    return {"error": "error", "warning": "warning", "note": "note"}.get(sev, "warning")


def _issue_to_result(issue: Issue) -> dict[str, Any]:
    msg = issue.message
    loc: dict[str, Any] = {
        "physicalLocation": {"artifactLocation": {"uri": "trace"}},
        "message": {"text": msg},
    }
    props: dict[str, Any] = {}
    if issue.trace_id:
        props["traceId"] = issue.trace_id
    if issue.span_id:
        props["spanId"] = issue.span_id
    if issue.span_name:
        props["spanName"] = issue.span_name
    if issue.service:
        props["service"] = issue.service
    result: dict[str, Any] = {
        "ruleId": issue.rule_id,
        "level": _sev_to_sarif(issue.severity),
        "message": {"text": msg},
        "locations": [loc],
    }
    if props:
        result["properties"] = props
    return result


def render_text(analysis: TraceAnalysis) -> str:
    lines: list[str] = []
    lines.append("baysoz-tracepath — OTLP critical-path report")
    lines.append(f"trace_id: {analysis.trace_id}")
    lines.append(f"root_span_id: {analysis.root_span_id or '(none)'}")
    lines.append(f"wall_time_ms: {analysis.wall_time_ns / 1_000_000:.3f}")
    lines.append(f"critical_path_ms: {analysis.critical_path_ns / 1_000_000:.3f}")
    lines.append(f"spans: {len(analysis.spans)}")
    lines.append("")
    lines.append("CRITICAL PATH (root -> tail):")
    for sid in analysis.critical_path_span_ids:
        a = next((x for x in analysis.spans if x.span.span_id == sid), None)
        if a is None:
            lines.append(f"  - {sid}")
            continue
        lines.append(
            f"  - {a.span.service}::{a.span.name} span_id={sid} "
            f"dur={a.span.duration_ms:.3f}ms self={a.self_time_ms:.3f}ms "
            f"cp_contrib={a.critical_contribution_ns/1_000_000:.3f}ms status={a.span.status}"
        )
    lines.append("")
    lines.append("TOP SELF-TIME CONTRIBUTORS:")
    top = sorted(analysis.spans, key=lambda x: (-x.self_time_ns, x.span.start_ns))[:10]
    for a in top:
        flag = "*" if a.on_critical_path else " "
        lines.append(
            f" {flag} {a.span.service}::{a.span.name} self={a.self_time_ms:.3f}ms "
            f"dur={a.span.duration_ms:.3f}ms span_id={a.span.span_id}"
        )
    if analysis.issues:
        lines.append("")
        lines.append("ISSUES:")
        for i in analysis.issues:
            loc = f" trace={i.trace_id}" if i.trace_id else ""
            loc += f" span={i.span_id}" if i.span_id else ""
            lines.append(f"  - [{i.severity.upper()} {i.rule_id}] {i.message}{loc}")
    lines.append("")
    lines.append("Built by Baysöz Labs <baysozlabs@proton.me>")
    return "\n".join(lines)


def render_diff_text(diff: DiffResult) -> str:
    lines: list[str] = []
    lines.append("baysoz-tracepath — OTLP regression diff report")
    lines.append(f"baseline_trace: {diff.baseline_trace_id or '(none)'}")
    lines.append(f"candidate_trace: {diff.candidate_trace_id or '(none)'}")
    lines.append("")
    if diff.regressions:
        lines.append("REGRESSIONS:")
        for r in diff.regressions:
            lines.append(
                f"  - [{r.kind}] {r.key} baseline={r.baseline_ms:.3f}ms "
                f"candidate={r.candidate_ms:.3f}ms delta={r.delta_ms:+.3f}ms ({r.delta_pct:+.2f}%)"
            )
    else:
        lines.append("REGRESSIONS: none")
    if diff.improvements:
        lines.append("")
        lines.append("IMPROVEMENTS:")
        for r in diff.improvements:
            lines.append(
                f"  - [{r.kind}] {r.key} baseline={r.baseline_ms:.3f}ms "
                f"candidate={r.candidate_ms:.3f}ms delta={r.delta_ms:+.3f}ms ({r.delta_pct:+.2f}%)"
            )
    if diff.issues:
        lines.append("")
        lines.append("ISSUES:")
        for i in diff.issues:
            lines.append(f"  - [{i.severity.upper()} {i.rule_id}] {i.message}")
    lines.append("")
    lines.append("Built by Baysöz Labs <baysozlabs@proton.me>")
    return "\n".join(lines)


def to_json_analysis(analysis: TraceAnalysis) -> dict[str, Any]:
    return {
        "tool": {
            "name": "baysoz-tracepath",
            "version": __version__,
            "vendor": "Baysöz Labs",
            "email": "baysozlabs@proton.me",
        },
        "trace": {
            "trace_id": analysis.trace_id,
            "root_span_id": analysis.root_span_id,
            "wall_time_ms": round(analysis.wall_time_ns / 1_000_000, 6),
            "critical_path_ms": round(analysis.critical_path_ns / 1_000_000, 6),
            "critical_path_span_ids": analysis.critical_path_span_ids,
            "span_count": len(analysis.spans),
        },
        "spans": [
            {
                "trace_id": a.span.trace_id,
                "span_id": a.span.span_id,
                "parent_span_id": a.span.parent_span_id,
                "name": a.span.name,
                "service": a.span.service,
                "status": a.span.status,
                "start_unix_nano": a.span.start_ns,
                "end_unix_nano": a.span.end_ns,
                "duration_ms": round(a.span.duration_ms, 6),
                "self_time_ms": round(a.self_time_ms, 6),
                "on_critical_path": a.on_critical_path,
                "critical_contribution_ms": round(a.critical_contribution_ns / 1_000_000, 6),
            }
            for a in analysis.spans
        ],
        "issues": [issue_to_dict(i) for i in analysis.issues],
    }


def issue_to_dict(i: Issue) -> dict[str, Any]:
    return {
        "rule_id": i.rule_id,
        "severity": i.severity,
        "message": i.message,
        "trace_id": i.trace_id,
        "span_id": i.span_id,
        "span_name": i.span_name,
        "service": i.service,
    }


def to_json_diff(diff: DiffResult) -> dict[str, Any]:
    def reg(r: Any) -> dict[str, Any]:
        return {
            "key": r.key,
            "service": r.service,
            "name": r.name,
            "kind": r.kind,
            "baseline_ms": r.baseline_ms,
            "candidate_ms": r.candidate_ms,
            "delta_ms": r.delta_ms,
            "delta_pct": r.delta_pct,
        }

    return {
        "tool": {
            "name": "baysoz-tracepath",
            "version": __version__,
            "vendor": "Baysöz Labs",
            "email": "baysozlabs@proton.me",
        },
        "baseline_trace_id": diff.baseline_trace_id,
        "candidate_trace_id": diff.candidate_trace_id,
        "regressions": [reg(r) for r in diff.regressions],
        "improvements": [reg(r) for r in diff.improvements],
        "issues": [issue_to_dict(i) for i in diff.issues],
    }


def to_sarif(issues: list[Issue], source_name: str = "trace") -> dict[str, Any]:
    rules: list[dict[str, Any]] = []
    seen: set[str] = set()
    for i in issues:
        if i.rule_id in seen:
            continue
        seen.add(i.rule_id)
        rules.append({
            "id": i.rule_id,
            "name": i.rule_id,
            "shortDescription": {"text": RULE_DESCRIPTIONS.get(i.rule_id, i.rule_id)},
            "defaultConfiguration": {"level": _sev_to_sarif(i.severity)},
        })
    results = []
    for i in issues:
        r = _issue_to_result(i)
        # bind artifact to source name
        r["locations"][0]["physicalLocation"]["artifactLocation"]["uri"] = source_name
        results.append(r)
    return {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "baysoz-tracepath",
                        "version": __version__,
                        "informationUri": "https://github.com/yazilimbaysoz-svg/baysoz-tracepath",
                        "organization": "Baysöz Labs",
                        "rules": rules,
                    }
                },
                "results": results,
            }
        ],
    }


def render_json_analysis(analysis: TraceAnalysis) -> str:
    return json.dumps(to_json_analysis(analysis), indent=2, ensure_ascii=False)


def render_json_diff(diff: DiffResult) -> str:
    return json.dumps(to_json_diff(diff), indent=2, ensure_ascii=False)


def render_sarif(issues: list[Issue], source_name: str = "trace") -> str:
    return json.dumps(to_sarif(issues, source_name), indent=2, ensure_ascii=False)
