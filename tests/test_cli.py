from __future__ import annotations

import json
from pathlib import Path

from baysoz_tracepath.cli import main


def test_cli_version(capsys) -> None:
    try:
        main(["--version"])
    except SystemExit as e:
        assert e.code == 0
    out = capsys.readouterr().out
    assert "baysoz-tracepath" in out
    assert "Baysöz Labs" in out
    assert "baysozlabs@proton.me" in out


def test_cli_analyze_text(sample_trace_path: Path, capsys) -> None:
    code = main(["analyze", str(sample_trace_path), "--format", "text"])
    out = capsys.readouterr().out
    assert code == 0
    assert "CRITICAL PATH" in out
    assert "Baysöz Labs" in out
    assert "frontend::GET /checkout" in out


def test_cli_analyze_json(sample_trace_path: Path, capsys) -> None:
    code = main(["analyze", str(sample_trace_path), "--format", "json"])
    out = capsys.readouterr().out
    assert code == 0
    data = json.loads(out)
    assert data["tool"]["vendor"] == "Baysöz Labs"
    assert data["tool"]["email"] == "baysozlabs@proton.me"
    assert data["trace"]["span_count"] == 5
    assert data["trace"]["critical_path_ms"] > 0


def test_cli_analyze_sarif(sample_trace_path: Path, capsys) -> None:
    code = main(["analyze", str(sample_trace_path), "--format", "sarif"])
    out = capsys.readouterr().out
    assert code == 0
    data = json.loads(out)
    assert data["version"] == "2.1.0"
    assert data["runs"][0]["tool"]["driver"]["name"] == "baysoz-tracepath"


def test_cli_diff_regression(baseline_trace_path: Path, regressed_trace_path: Path, capsys) -> None:
    code = main([
        "diff",
        str(baseline_trace_path),
        str(regressed_trace_path),
        "--format", "json",
        "--threshold-pct", "10",
        "--threshold-ms", "1",
        "--fail-on-regression",
    ])
    out = capsys.readouterr().out
    data = json.loads(out)
    assert code == 2
    assert len(data["regressions"]) >= 1
    assert data["tool"]["vendor"] == "Baysöz Labs"


def test_cli_diff_sarif_has_regression_rules(
    baseline_trace_path: Path, regressed_trace_path: Path, capsys
) -> None:
    code = main([
        "diff",
        str(baseline_trace_path),
        str(regressed_trace_path),
        "--format", "sarif",
        "--threshold-pct", "10",
        "--threshold-ms", "1",
    ])
    out = capsys.readouterr().out
    data = json.loads(out)
    assert code == 0
    rule_ids = {r["id"] for r in data["runs"][0]["tool"]["driver"]["rules"]}
    assert "TP201" in rule_ids or "TP202" in rule_ids or "TP203" in rule_ids
    assert any(r["level"] == "error" for r in data["runs"][0]["results"])


def test_cli_analyze_bad_file(tmp_path: Path, capsys) -> None:
    bad = tmp_path / "nope.json"
    code = main(["analyze", str(bad), "--format", "json"])
    out = capsys.readouterr().out
    data = json.loads(out)
    assert code == 1
    assert any(i["rule_id"] == "TP000" for i in data["issues"])
