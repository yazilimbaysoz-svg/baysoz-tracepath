from __future__ import annotations

import json
from pathlib import Path

from baysoz_tracepath.otlp import load_otlp_json


def test_load_valid_otlp(sample_trace_path: Path) -> None:
    spans, issues = load_otlp_json(sample_trace_path)
    assert not any(i.severity == "error" for i in issues)
    assert len(spans) == 5
    names = {s.name for s in spans}
    assert "GET /checkout" in names
    assert "db.query" in names


def test_invalid_json(tmp_path: Path) -> None:
    p = tmp_path / "bad.json"
    p.write_text("{nope", encoding="utf-8")
    spans, issues = load_otlp_json(p)
    assert spans == []
    assert any(i.rule_id == "TP000" for i in issues)


def test_missing_resourcespans(tmp_path: Path) -> None:
    p = tmp_path / "bad.json"
    p.write_text(json.dumps({"foo": []}), encoding="utf-8")
    spans, issues = load_otlp_json(p)
    assert spans == []
    assert any("resourceSpans" in i.message for i in issues)


def test_duplicate_span_id(tmp_path: Path) -> None:
    span = {
        "traceId": "11111111111111111111111111111111",
        "spanId": "aaaaaaaaaaaaaaaa",
        "parentSpanId": "",
        "name": "a",
        "startTimeUnixNano": "1",
        "endTimeUnixNano": "2",
    }
    payload = {
        "resourceSpans": [
            {"resource": {"attributes": []}, "scopeSpans": [{"spans": [span, dict(span)]}]}
        ]
    }
    p = tmp_path / "dup.json"
    p.write_text(json.dumps(payload), encoding="utf-8")
    spans, issues = load_otlp_json(p)
    assert len(spans) == 1
    assert any(i.rule_id == "TP005" for i in issues)


def test_bad_timestamp(tmp_path: Path) -> None:
    span = {
        "traceId": "11111111111111111111111111111111",
        "spanId": "aaaaaaaaaaaaaaaa",
        "parentSpanId": "",
        "name": "a",
        "startTimeUnixNano": "not-a-number",
        "endTimeUnixNano": "2",
    }
    payload = {"resourceSpans": [{"resource": {}, "scopeSpans": [{"spans": [span]}]}]}
    p = tmp_path / "badts.json"
    p.write_text(json.dumps(payload), encoding="utf-8")
    spans, issues = load_otlp_json(p)
    assert spans == []
    assert any(i.rule_id == "TP001" for i in issues)
