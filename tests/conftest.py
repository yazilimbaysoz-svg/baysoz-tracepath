from __future__ import annotations

import json
from pathlib import Path

import pytest


def make_span(
    *,
    trace_id: str = "11111111111111111111111111111111",
    span_id: str,
    parent_span_id: str = "",
    name: str,
    service: str = "api",
    start_ms: float,
    end_ms: float,
    status: str = "OK",
) -> dict:
    code = {"UNSET": 0, "OK": 1, "ERROR": 2}.get(status, 1)
    base_ns = 1_700_000_000_000_000_000
    return {
        "traceId": trace_id,
        "spanId": span_id,
        "parentSpanId": parent_span_id,
        "name": name,
        "kind": 2,
        "startTimeUnixNano": str(base_ns + int(start_ms * 1_000_000)),
        "endTimeUnixNano": str(base_ns + int(end_ms * 1_000_000)),
        "status": {"code": code},
        "attributes": [],
    }


def wrap_otlp(spans: list[dict], service: str = "api") -> dict:
    return {
        "resourceSpans": [
            {
                "resource": {
                    "attributes": [
                        {"key": "service.name", "value": {"stringValue": service}}
                    ]
                },
                "scopeSpans": [{"scope": {"name": "test"}, "spans": spans}],
            }
        ]
    }


def wrap_otlp_multi(resource_spans: list[tuple[str, list[dict]]]) -> dict:
    out = []
    for service, spans in resource_spans:
        out.append(
            {
                "resource": {
                    "attributes": [
                        {"key": "service.name", "value": {"stringValue": service}}
                    ]
                },
                "scopeSpans": [{"scope": {"name": "test"}, "spans": spans}],
            }
        )
    return {"resourceSpans": out}


@pytest.fixture()
def sample_trace_path(tmp_path: Path) -> Path:
    # root: 0-100ms
    #  - db.query 10-50ms (critical tail contributor)
    #  - cache.get 5-10ms
    #  - render 60-95ms (critical tail)
    spans = [
        make_span(
            span_id="0000000000000001",
            name="GET /checkout",
            service="frontend",
            start_ms=0,
            end_ms=100,
        ),
        make_span(
            span_id="0000000000000002",
            parent_span_id="0000000000000001",
            name="db.query",
            service="db",
            start_ms=10,
            end_ms=50,
        ),
        make_span(
            span_id="0000000000000003",
            parent_span_id="0000000000000001",
            name="cache.get",
            service="cache",
            start_ms=5,
            end_ms=10,
        ),
        make_span(
            span_id="0000000000000004",
            parent_span_id="0000000000000001",
            name="render",
            service="frontend",
            start_ms=60,
            end_ms=95,
        ),
        make_span(
            span_id="0000000000000005",
            parent_span_id="0000000000000004",
            name="template",
            service="frontend",
            start_ms=65,
            end_ms=90,
        ),
    ]
    p = tmp_path / "trace.json"
    # mixed services: put per-service spans in separate resourceSpans
    payload = wrap_otlp_multi([
        ("frontend", [spans[0], spans[3], spans[4]]),
        ("db", [spans[1]]),
        ("cache", [spans[2]]),
    ])
    p.write_text(json.dumps(payload), encoding="utf-8")
    return p


@pytest.fixture()
def baseline_trace_path(tmp_path: Path) -> Path:
    spans = [
        make_span(
            span_id="0000000000000001",
            name="GET /checkout",
            service="frontend",
            start_ms=0,
            end_ms=100,
        ),
        make_span(
            span_id="0000000000000002",
            parent_span_id="0000000000000001",
            name="db.query",
            service="db",
            start_ms=10,
            end_ms=40,
        ),
        make_span(
            span_id="0000000000000003",
            parent_span_id="0000000000000001",
            name="render",
            service="frontend",
            start_ms=50,
            end_ms=90,
        ),
    ]
    p = tmp_path / "baseline.json"
    p.write_text(json.dumps(wrap_otlp_multi([
        ("frontend", [spans[0], spans[2]]),
        ("db", [spans[1]]),
    ])), encoding="utf-8")
    return p


@pytest.fixture()
def regressed_trace_path(tmp_path: Path) -> Path:
    spans = [
        make_span(
            span_id="00000000000000a1",
            name="GET /checkout",
            service="frontend",
            start_ms=0,
            end_ms=160,
        ),
        make_span(
            span_id="00000000000000a2",
            parent_span_id="00000000000000a1",
            name="db.query",
            service="db",
            start_ms=10,
            end_ms=90,
        ),
        make_span(
            span_id="00000000000000a3",
            parent_span_id="00000000000000a1",
            name="render",
            service="frontend",
            start_ms=100,
            end_ms=150,
        ),
    ]
    p = tmp_path / "candidate.json"
    p.write_text(json.dumps(wrap_otlp_multi([
        ("frontend", [spans[0], spans[2]]),
        ("db", [spans[1]]),
    ])), encoding="utf-8")
    return p
