from __future__ import annotations

from collections import defaultdict

from .model import DiffResult, Issue, Regression, SpanAnalysis, SpanRecord, TraceAnalysis


def _build_index(spans: list[SpanRecord]) -> dict[str, SpanRecord]:
    return {s.span_id: s for s in spans}


def _children_map(spans: list[SpanRecord]) -> dict[str | None, list[SpanRecord]]:
    m: dict[str | None, list[SpanRecord]] = defaultdict(list)
    known = {s.span_id for s in spans}
    for s in spans:
        parent = s.parent_span_id if s.parent_span_id in known else None
        m[parent].append(s)
    # sort for determinism
    for k in list(m.keys()):
        m[k].sort(key=lambda x: (x.start_ns, x.end_ns, x.span_id))
    return m


def _merge_intervals(intervals: list[tuple[int, int]]) -> list[tuple[int, int]]:
    if not intervals:
        return []
    intervals = sorted(intervals)
    merged: list[tuple[int, int]] = []
    cs, ce = intervals[0]
    for s, e in intervals[1:]:
        if s <= ce:
            if e > ce:
                ce = e
        else:
            merged.append((cs, ce))
            cs, ce = s, e
    merged.append((cs, ce))
    return merged


def _overlap_ns(a_start: int, a_end: int, intervals: list[tuple[int, int]]) -> int:
    total = 0
    for s, e in intervals:
        if e <= a_start:
            continue
        if s >= a_end:
            break
        lo = max(a_start, s)
        hi = min(a_end, e)
        if hi > lo:
            total += hi - lo
    return total


def _self_time_ns(span: SpanRecord, children: list[SpanRecord]) -> tuple[int, int]:
    # clip children to span bounds
    clipped: list[tuple[int, int]] = []
    for c in children:
        s = max(span.start_ns, c.start_ns)
        e = min(span.end_ns, c.end_ns)
        if e > s:
            clipped.append((s, e))
    merged = _merge_intervals(clipped)
    child_union = sum(e - s for s, e in merged)
    self_time = span.duration_ns - child_union
    if self_time < 0:
        self_time = 0
    return self_time, child_union


def _detect_issues(spans: list[SpanRecord], by_id: dict[str, SpanRecord]) -> list[Issue]:
    issues: list[Issue] = []
    known = set(by_id.keys())
    for s in spans:
        if s.parent_span_id and s.parent_span_id not in known:
            issues.append(Issue(
                "TP101", "warning",
                f"orphan span: parent {s.parent_span_id} not found in trace",
                s.trace_id, s.span_id, s.name, s.service,
            ))
        if s.parent_span_id == s.span_id:
            issues.append(Issue(
                "TP102", "error",
                "span is its own parent",
                s.trace_id, s.span_id, s.name, s.service,
            ))
    # cycle detection per trace
    for s in spans:
        seen: set[str] = set()
        cur: str | None = s.span_id
        steps = 0
        while cur is not None and cur in known and steps <= len(spans) + 1:
            if cur in seen:
                issues.append(Issue(
                    "TP103", "error",
                    "parent cycle detected in trace",
                    s.trace_id, s.span_id, s.name, s.service,
                ))
                break
            seen.add(cur)
            cur = by_id[cur].parent_span_id
            steps += 1
    # overlapping siblings warning (informational but useful)
    by_parent: dict[str | None, list[SpanRecord]] = defaultdict(list)
    for s in spans:
        parent = s.parent_span_id if s.parent_span_id in known else None
        by_parent[parent].append(s)
    for parent, kids in by_parent.items():
        if len(kids) < 2:
            continue
        kids_sorted = sorted(kids, key=lambda x: (x.start_ns, x.end_ns))
        for i in range(len(kids_sorted) - 1):
            a, b = kids_sorted[i], kids_sorted[i + 1]
            if b.start_ns < a.end_ns:
                # Overlapping siblings are legal in concurrent traces.
                # We intentionally skip per-pair notes to avoid noise.
                _ = parent
                break
    # clock skew: child outside parent bounds
    for s in spans:
        if s.parent_span_id and s.parent_span_id in by_id:
            p = by_id[s.parent_span_id]
            if s.start_ns < p.start_ns or s.end_ns > p.end_ns:
                issues.append(Issue(
                    "TP104", "warning",
                    f"span extends outside parent bounds (parent={p.name})",
                    s.trace_id, s.span_id, s.name, s.service,
                ))
    # zero-duration root-ish spans
    for s in spans:
        if s.duration_ns == 0:
            issues.append(Issue(
                "TP105", "note",
                "zero-duration span",
                s.trace_id, s.span_id, s.name, s.service,
            ))
    return issues


def _critical_path(
    span: SpanRecord,
    children_by_parent: dict[str | None, list[SpanRecord]],
) -> list[SpanRecord]:
    """Greedy critical path: follow the child interval contributing latest end coverage.

    This is a deterministic approximation suitable for CI regression gates: at each
    level we pick the child whose execution extends the parent's critical tail the
    furthest, then recurse into it. Overlapping children are handled by choosing the
    one with the maximum end time within the parent window; ties break by self-time then id.
    """
    path = [span]
    kids = [
        k
        for k in children_by_parent.get(span.span_id, [])
        if not (k.end_ns <= span.start_ns or k.start_ns >= span.end_ns)
    ]
    if not kids:
        return path
    # pick child that owns the latest point in the parent's window (critical tail)
    def score(c: SpanRecord) -> tuple[int, int, str]:
        end_clipped = min(c.end_ns, span.end_ns)
        return (end_clipped, c.duration_ns, c.span_id)
    best = max(kids, key=score)
    # but also ensure it meaningfully overlaps; if best ends at start, fall back to longest
    if min(best.end_ns, span.end_ns) <= span.start_ns:
        best = max(kids, key=lambda c: (c.duration_ns, -c.start_ns, c.span_id))
    path.extend(_critical_path(best, children_by_parent))
    return path


def analyze_trace(spans: list[SpanRecord]) -> TraceAnalysis:
    if not spans:
        return TraceAnalysis(
            trace_id="",
            spans=[],
            root_span_id=None,
            wall_time_ns=0,
            critical_path_span_ids=[],
            critical_path_ns=0,
            issues=[],
        )
    trace_id = spans[0].trace_id
    # enforce single trace
    spans = [s for s in spans if s.trace_id == trace_id]
    by_id = _build_index(spans)
    children_by_parent = _children_map(spans)
    issues = _detect_issues(spans, by_id)

    roots = children_by_parent.get(None, [])
    if len(roots) == 0:
        # cycle or all orphaned - pick earliest span as pseudo-root
        root = min(spans, key=lambda s: (s.start_ns, s.duration_ns, s.span_id))
        issues.append(
            Issue(
                "TP106",
                "warning",
                "no root span found; using earliest span as root",
                trace_id,
            )
        )
    else:
        root = min(roots, key=lambda s: (s.start_ns, -s.duration_ns, s.span_id))
        if len(roots) > 1:
            issues.append(Issue(
                "TP107", "warning",
                f"multiple root spans ({len(roots)}); selected earliest as primary root",
                trace_id, root.span_id, root.name, root.service,
            ))

    # compute self times
    analyses: list[SpanAnalysis] = []
    for s in spans:
        kids = [k for k in children_by_parent.get(s.span_id, []) if k.span_id in by_id]
        self_ns, child_union = _self_time_ns(s, kids)
        analyses.append(SpanAnalysis(span=s, self_time_ns=self_ns, children_time_ns=child_union))

    # critical path from root
    cp = _critical_path(root, children_by_parent)
    cp_ids = [s.span_id for s in cp]
    cp_set = set(cp_ids)

    # Critical contribution: self-time of spans on the critical path.
    # This answers "how much of this span's own work is on the latency-critical chain?"
    contrib: dict[str, int] = {}
    self_by_id = {a.span.span_id: a.self_time_ns for a in analyses}
    for s in cp:
        contrib[s.span_id] = self_by_id.get(s.span_id, 0)

    # Critical-path duration: wall time of root (the end-to-end bound). The path explains
    # which chain dominates that wall time; contributions sum to the path's own self-time.
    critical_path_ns = root.duration_ns

    # mark analyses
    by_span_id = {a.span.span_id: a for a in analyses}
    for sid in cp_set:
        if sid in by_span_id:
            a = by_span_id[sid]
            a.on_critical_path = True
            a.critical_contribution_ns = contrib.get(sid, 0)

    # sort analyses: critical path first by contribution desc, then by self-time desc
    analyses.sort(key=lambda a: (
        0 if a.on_critical_path else 1,
        -a.critical_contribution_ns,
        -a.self_time_ns,
        a.span.start_ns,
        a.span.span_id,
    ))

    return TraceAnalysis(
        trace_id=trace_id,
        spans=analyses,
        root_span_id=root.span_id,
        wall_time_ns=root.duration_ns,
        critical_path_span_ids=cp_ids,
        critical_path_ns=critical_path_ns,
        issues=issues,
    )


def _span_key(a: SpanAnalysis) -> str:
    return f"{a.span.service}::{a.span.name}"


def diff_traces(
    baseline: TraceAnalysis,
    candidate: TraceAnalysis,
    *,
    threshold_pct: float = 20.0,
    threshold_ms: float = 5.0,
) -> DiffResult:
    issues: list[Issue] = []
    base_map: dict[str, list[SpanAnalysis]] = defaultdict(list)
    cand_map: dict[str, list[SpanAnalysis]] = defaultdict(list)
    for a in baseline.spans:
        base_map[_span_key(a)].append(a)
    for a in candidate.spans:
        cand_map[_span_key(a)].append(a)

    regressions: list[Regression] = []
    improvements: list[Regression] = []

    all_keys = sorted(set(base_map) | set(cand_map))
    for key in all_keys:
        b_list = base_map.get(key, [])
        c_list = cand_map.get(key, [])
        if not b_list or not c_list:
            continue
        # aggregate by sum of self-time (stable for repeated spans like db.query)
        b_self = sum(x.self_time_ns for x in b_list) / 1_000_000
        c_self = sum(x.self_time_ns for x in c_list) / 1_000_000
        b_cp = sum(x.critical_contribution_ns for x in b_list) / 1_000_000
        c_cp = sum(x.critical_contribution_ns for x in c_list) / 1_000_000
        service = c_list[0].span.service
        name = c_list[0].span.name

        def maybe_add(
            kind: str,
            b: float,
            c: float,
            *,
            _key: str = key,
            _service: str = service,
            _name: str = name,
        ) -> None:
            delta = c - b
            pct = ((delta / b) * 100.0) if b else (100.0 if c > 0 else 0.0)
            reg = Regression(
                key=_key,
                service=_service,
                name=_name,
                baseline_ms=round(b, 4),
                candidate_ms=round(c, 4),
                delta_ms=round(delta, 4),
                delta_pct=round(pct, 2),
                kind=kind,
            )
            abs_ok = abs(delta) >= threshold_ms
            pct_ok = abs(pct) >= threshold_pct
            if abs_ok and pct_ok:
                if delta > 0:
                    regressions.append(reg)
                else:
                    improvements.append(reg)

        maybe_add("self_time", b_self, c_self)
        # only report critical-path deltas for spans that are on critical path in either side
        if any(x.on_critical_path for x in b_list) or any(x.on_critical_path for x in c_list):
            maybe_add("critical_path", b_cp, c_cp)

    # wall-time regression
    b_wall = baseline.wall_time_ns / 1_000_000
    c_wall = candidate.wall_time_ns / 1_000_000
    delta = c_wall - b_wall
    pct = ((delta / b_wall) * 100.0) if b_wall else (100.0 if c_wall > 0 else 0.0)
    if abs(delta) >= threshold_ms and abs(pct) >= threshold_pct:
        reg = Regression(
            key="__trace__::wall_time",
            service="(trace)",
            name="wall_time",
            baseline_ms=round(b_wall, 4),
            candidate_ms=round(c_wall, 4),
            delta_ms=round(delta, 4),
            delta_pct=round(pct, 2),
            kind="wall_time",
        )
        if delta > 0:
            regressions.append(reg)
        else:
            improvements.append(reg)

    regressions.sort(key=lambda r: (-r.delta_ms, r.kind, r.key))
    improvements.sort(key=lambda r: (r.delta_ms, r.kind, r.key))
    return DiffResult(
        baseline_trace_id=baseline.trace_id or None,
        candidate_trace_id=candidate.trace_id or None,
        regressions=regressions,
        improvements=improvements,
        issues=issues,
    )
