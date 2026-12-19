from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True, frozen=True)
class SpanRecord:
    trace_id: str
    span_id: str
    parent_span_id: str | None
    name: str
    service: str
    start_ns: int
    end_ns: int
    status: str
    attributes: dict[str, Any] = field(default_factory=dict)

    @property
    def duration_ns(self) -> int:
        d = self.end_ns - self.start_ns
        return d if d >= 0 else 0

    @property
    def duration_ms(self) -> float:
        return self.duration_ns / 1_000_000


@dataclass(slots=True)
class SpanAnalysis:
    span: SpanRecord
    self_time_ns: int
    children_time_ns: int
    on_critical_path: bool = False
    critical_contribution_ns: int = 0

    @property
    def self_time_ms(self) -> float:
        return self.self_time_ns / 1_000_000


@dataclass(slots=True)
class TraceAnalysis:
    trace_id: str
    spans: list[SpanAnalysis]
    root_span_id: str | None
    wall_time_ns: int
    critical_path_span_ids: list[str]
    critical_path_ns: int
    issues: list["Issue"]


@dataclass(slots=True, frozen=True)
class Issue:
    rule_id: str
    severity: str  # error|warning|note
    message: str
    trace_id: str | None = None
    span_id: str | None = None
    span_name: str | None = None
    service: str | None = None


@dataclass(slots=True)
class DiffResult:
    baseline_trace_id: str | None
    candidate_trace_id: str | None
    regressions: list["Regression"]
    improvements: list["Regression"]
    issues: list[Issue]


@dataclass(slots=True, frozen=True)
class Regression:
    key: str
    service: str
    name: str
    baseline_ms: float
    candidate_ms: float
    delta_ms: float
    delta_pct: float
    kind: str  # critical_path|self_time|wall_time
