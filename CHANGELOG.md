# Changelog

All notable changes to `baysoz-tracepath` are documented here.

## [0.1.0] - 2026-12-19

### Added
- Initial release by **Baysöz Labs** <baysozlabs@proton.me>.
- OTLP JSON (`resourceSpans`) trace parser with structural validation (TP000-TP006).
- Trace integrity analysis: orphan parents, cycles, duplicate span IDs, clock-skew bounds, root anomalies (TP101-TP107).
- Self-time computation using merged child-interval union clipped to parent bounds.
- Deterministic critical-path extraction with per-span contribution.
- Baseline-vs-candidate regression diff with `--threshold-pct` and `--threshold-ms` gates.
- Report formats: human text, JSON, SARIF 2.1.0.
- CLI commands: `tracepath analyze` and `tracepath diff`.
- CI workflow with pytest, ruff, and semgrep.
