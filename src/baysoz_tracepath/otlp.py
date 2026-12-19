from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .model import Issue, SpanRecord


def _to_int_ns(value: Any, field: str, issues: list[Issue], ctx: str) -> int | None:
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip():
        # OTLP JSON often encodes fixed64 as decimal strings.
        try:
            return int(value, 10)
        except ValueError:
            issues.append(
                Issue("TP001", "error", f"{ctx}: {field} is not a valid integer: {value!r}")
            )
            return None
    issues.append(Issue("TP001", "error", f"{ctx}: {field} must be int or numeric string"))
    return None


def _hex_id(value: Any, field: str, expected_len: int, issues: list[Issue], ctx: str) -> str | None:
    if not isinstance(value, str) or not value:
        issues.append(Issue("TP002", "error", f"{ctx}: {field} missing or not a string"))
        return None
    v = value.lower()
    if len(v) != expected_len:
        issues.append(Issue("TP002", "error", f"{ctx}: {field} must be {expected_len} hex chars"))
        return None
    try:
        int(v, 16)
    except ValueError:
        issues.append(Issue("TP002", "error", f"{ctx}: {field} is not valid hex"))
        return None
    if v == "0" * expected_len:
        issues.append(Issue("TP002", "error", f"{ctx}: {field} must not be all-zero"))
        return None
    return v


def _normalize_status(span: dict[str, Any]) -> str:
    status = span.get("status")
    if isinstance(status, dict):
        code = status.get("code")
        if isinstance(code, int):
            return {0: "UNSET", 1: "OK", 2: "ERROR"}.get(code, f"CODE_{code}")
        if isinstance(code, str):
            return code
    return "UNSET"


def _attrs_to_dict(attrs: Any) -> dict[str, Any]:
    if not isinstance(attrs, list):
        return {}
    out: dict[str, Any] = {}
    for item in attrs:
        if not isinstance(item, dict):
            continue
        key = item.get("key")
        val = item.get("value")
        if not isinstance(key, str):
            continue
        if isinstance(val, dict):
            # OTLP AnyValue oneof
            for k in ("stringValue", "intValue", "doubleValue", "boolValue"):
                if k in val:
                    out[key] = val[k]
                    break
            else:
                out[key] = val
        else:
            out[key] = val
    return out


def _service_name(resource: dict[str, Any]) -> str:
    attrs = _attrs_to_dict(resource.get("attributes"))
    name = attrs.get("service.name")
    if isinstance(name, str) and name.strip():
        return name.strip()
    return "unknown-service"


def load_otlp_json(path: str | Path) -> tuple[list[SpanRecord], list[Issue]]:
    issues: list[Issue] = []
    p = Path(path)
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return [], [Issue("TP000", "error", f"file not found: {p}")]
    except OSError as exc:
        return [], [Issue("TP000", "error", f"cannot read {p}: {exc}")]
    except json.JSONDecodeError as exc:
        return [], [Issue("TP000", "error", f"invalid JSON in {p}: {exc}")]

    if not isinstance(raw, dict):
        return [], [Issue("TP000", "error", "OTLP payload must be a JSON object")]

    resource_spans = raw.get("resourceSpans")
    if not isinstance(resource_spans, list):
        return [], [Issue("TP000", "error", "OTLP payload missing resourceSpans list")]

    spans: list[SpanRecord] = []
    seen: set[tuple[str, str]] = set()

    for rs in resource_spans:
        if not isinstance(rs, dict):
            issues.append(Issue("TP000", "error", "resourceSpans entry must be an object"))
            continue
        resource = rs.get("resource")
        resource = resource if isinstance(resource, dict) else {}
        service = _service_name(resource)
        scope_spans = rs.get("scopeSpans", [])
        if not isinstance(scope_spans, list):
            issues.append(Issue("TP000", "error", "scopeSpans must be a list"))
            continue
        for ss in scope_spans:
            if not isinstance(ss, dict):
                issues.append(Issue("TP000", "error", "scopeSpans entry must be an object"))
                continue
            span_list = ss.get("spans", [])
            if not isinstance(span_list, list):
                issues.append(Issue("TP000", "error", "spans must be a list"))
                continue
            for sp in span_list:
                if not isinstance(sp, dict):
                    issues.append(Issue("TP000", "error", "span entry must be an object"))
                    continue
                ctx = f"span[{sp.get('name', '?')!r}]"
                trace_id = _hex_id(sp.get("traceId"), "traceId", 32, issues, ctx)
                span_id = _hex_id(sp.get("spanId"), "spanId", 16, issues, ctx)
                if trace_id is None or span_id is None:
                    continue
                parent_raw = sp.get("parentSpanId", "")
                parent_span_id: str | None = None
                if isinstance(parent_raw, str) and parent_raw:
                    if parent_raw == "0" * 16:
                        parent_span_id = None
                    else:
                        parent_span_id = _hex_id(parent_raw, "parentSpanId", 16, issues, ctx)
                        if parent_span_id is None:
                            continue
                name = sp.get("name")
                if not isinstance(name, str) or not name.strip():
                    issues.append(
                        Issue("TP003", "error", f"{ctx}: span name missing", trace_id, span_id)
                    )
                    name = "<unnamed>"
                start_ns = _to_int_ns(sp.get("startTimeUnixNano"), "startTimeUnixNano", issues, ctx)
                end_ns = _to_int_ns(sp.get("endTimeUnixNano"), "endTimeUnixNano", issues, ctx)
                if start_ns is None or end_ns is None:
                    continue
                if end_ns < start_ns:
                    issues.append(Issue(
                        "TP004", "error",
                        f"{ctx}: endTimeUnixNano < startTimeUnixNano",
                        trace_id, span_id, name, service,
                    ))
                key = (trace_id, span_id)
                if key in seen:
                    issues.append(Issue(
                        "TP005", "error",
                        f"duplicate spanId within trace: {span_id}",
                        trace_id, span_id, name, service,
                    ))
                    continue
                seen.add(key)
                spans.append(SpanRecord(
                    trace_id=trace_id,
                    span_id=span_id,
                    parent_span_id=parent_span_id,
                    name=name.strip(),
                    service=service,
                    start_ns=start_ns,
                    end_ns=end_ns,
                    status=_normalize_status(sp),
                    attributes=_attrs_to_dict(sp.get("attributes")),
                ))

    if not spans and not any(i.severity == "error" for i in issues):
        issues.append(Issue("TP006", "warning", "no spans found in OTLP payload"))
    return spans, issues
