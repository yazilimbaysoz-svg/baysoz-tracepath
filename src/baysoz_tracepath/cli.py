from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __author__, __email__, __version__
from .analyze import analyze_trace, diff_traces
from .model import Issue
from .otlp import load_otlp_json
from .report import (
    render_diff_text,
    render_json_analysis,
    render_json_diff,
    render_sarif,
    render_text,
)


def _version_text() -> str:
    return f"baysoz-tracepath {__version__} — {__author__} <{__email__}>"


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="tracepath",
        description=(
            "baysoz-tracepath: Offline OTLP trace critical-path, self-time, and "
            "regression-diff oracle for CI performance gates. Built by Baysöz Labs "
            f"<{__email__}>."
        ),
    )
    p.add_argument("--version", action="version", version=_version_text())
    sub = p.add_subparsers(dest="command", required=True)

    analyze = sub.add_parser(
        "analyze",
        help="Analyze an OTLP JSON trace export and report critical path + self-time.",
    )
    analyze.add_argument("input", help="Path to OTLP JSON trace file (resourceSpans format).")
    analyze.add_argument(
        "--format",
        choices=["text", "json", "sarif"],
        default="text",
        help="Output format (default: text).",
    )
    analyze.add_argument("--out", help="Write output to file instead of stdout.")
    analyze.add_argument(
        "--fail-on",
        choices=["none", "warning", "error"],
        default="error",
        help="Exit non-zero when issues at/above this severity exist (default: error).",
    )

    diff = sub.add_parser(
        "diff",
        help="Compare baseline vs candidate OTLP traces and flag regressions.",
    )
    diff.add_argument("baseline", help="Baseline OTLP JSON trace file.")
    diff.add_argument("candidate", help="Candidate OTLP JSON trace file.")
    diff.add_argument(
        "--format",
        choices=["text", "json", "sarif"],
        default="text",
        help="Output format (default: text).",
    )
    diff.add_argument("--out", help="Write output to file instead of stdout.")
    diff.add_argument(
        "--threshold-pct",
        type=float,
        default=20.0,
        help="Minimum percent delta to flag (default: 20).",
    )
    diff.add_argument(
        "--threshold-ms",
        type=float,
        default=5.0,
        help="Minimum absolute delta in ms to flag (default: 5).",
    )
    diff.add_argument(
        "--fail-on-regression",
        action="store_true",
        help="Exit 2 when regressions are detected.",
    )

    return p


def _write(text: str, out: str | None) -> None:
    if out:
        Path(out).write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
        if not text.endswith("\n"):
            sys.stdout.write("\n")


def _max_severity(issues: list[Issue]) -> str:
    rank = {"note": 1, "warning": 2, "error": 3}
    best = 0
    name = "none"
    for i in issues:
        r = rank.get(i.severity, 0)
        if r > best:
            best = r
            name = i.severity
    return name


def _should_fail(severity: str, fail_on: str) -> bool:
    rank = {"none": 0, "note": 1, "warning": 2, "error": 3}
    return rank.get(severity, 0) >= rank.get(fail_on, 3) and fail_on != "none"


def cmd_analyze(args: argparse.Namespace) -> int:
    spans, issues = load_otlp_json(args.input)
    # still analyze what we can
    # group by trace; pick the largest trace deterministically
    by_trace: dict[str, list] = {}
    for s in spans:
        by_trace.setdefault(s.trace_id, []).append(s)
    if by_trace:
        # pick trace with most spans then lexicographic
        trace_id = sorted(by_trace.keys(), key=lambda t: (-len(by_trace[t]), t))[0]
        analysis = analyze_trace(by_trace[trace_id])
        analysis.issues = [*issues, *analysis.issues]
    else:
        from .model import TraceAnalysis

        analysis = TraceAnalysis(
            trace_id="",
            spans=[],
            root_span_id=None,
            wall_time_ns=0,
            critical_path_span_ids=[],
            critical_path_ns=0,
            issues=issues,
        )

    fmt = args.format
    if fmt == "json":
        out = render_json_analysis(analysis)
    elif fmt == "sarif":
        out = render_sarif(analysis.issues, source_name=str(args.input))
    else:
        out = render_text(analysis)
    _write(out, args.out)

    worst = _max_severity(analysis.issues)
    return 1 if _should_fail(worst, args.fail_on) else 0


def cmd_diff(args: argparse.Namespace) -> int:
    b_spans, b_issues = load_otlp_json(args.baseline)
    c_spans, c_issues = load_otlp_json(args.candidate)

    def pick(spans: list) -> list:
        by: dict[str, list] = {}
        for s in spans:
            by.setdefault(s.trace_id, []).append(s)
        if not by:
            return []
        tid = sorted(by.keys(), key=lambda t: (-len(by[t]), t))[0]
        return by[tid]

    b_pick = pick(b_spans)
    c_pick = pick(c_spans)
    b_analysis = analyze_trace(b_pick)
    c_analysis = analyze_trace(c_pick)
    b_analysis.issues = [*b_issues, *b_analysis.issues]
    c_analysis.issues = [*c_issues, *c_analysis.issues]

    result = diff_traces(
        b_analysis,
        c_analysis,
        threshold_pct=args.threshold_pct,
        threshold_ms=args.threshold_ms,
    )
    # carry parse/analysis issues forward (but don't duplicate rule spam in diff output)
    parse_errors = [i for i in [*b_analysis.issues, *c_analysis.issues] if i.severity == "error"]
    if parse_errors:
        result.issues = [*parse_errors, *result.issues]

    fmt = args.format
    if fmt == "json":
        out = render_json_diff(result)
    elif fmt == "sarif":
        # represent regressions as issues for SARIF
        sarif_issues: list[Issue] = list(result.issues)
        for r in result.regressions:
            rule = {"critical_path": "TP201", "self_time": "TP202", "wall_time": "TP203"}.get(
                r.kind, "TP201"
            )
            sarif_issues.append(
                Issue(
                    rule,
                    "error",
                    f"Regression {r.kind} {r.key}: {r.baseline_ms:.3f}ms -> {r.candidate_ms:.3f}ms "
                    f"(delta {r.delta_ms:+.3f}ms, {r.delta_pct:+.2f}%)",
                    trace_id=result.candidate_trace_id,
                    span_name=r.name,
                    service=r.service,
                )
            )
        out = render_sarif(sarif_issues, source_name=str(args.candidate))
    else:
        out = render_diff_text(result)
    _write(out, args.out)

    if args.fail_on_regression and result.regressions:
        return 2
    if parse_errors:
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.command == "analyze":
        return cmd_analyze(args)
    if args.command == "diff":
        return cmd_diff(args)
    parser.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
