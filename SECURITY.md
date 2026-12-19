# Security Policy — baysoz-tracepath

**Baysöz Labs** <baysozlabs@proton.me>

## Scope

`baysoz-tracepath` is an offline CLI/library that parses OTLP JSON trace files supplied by the user and emits analysis reports. It does not make network connections, does not execute trace contents, and does not require credentials.

## Threat Model

| Threat | Mitigation |
|---|---|
| Malformed JSON / unexpected types | Strict parsing with explicit validation; errors reported as TP000-TP006 issues, no crashes. |
| Huge integers / timestamp abuse | Python big-int safe arithmetic; timestamps parsed as ints only; invalid values rejected. |
| Path traversal / arbitrary file read | CLI reads only user-supplied path arguments; no implicit globbing or remote fetch. |
| Code execution via payload | No `eval`, no `exec`, no shell interpolation of trace data; JSON parsed via stdlib `json`. |
| SARIF/JSON injection | Outputs are serialized with `json.dumps`; text output is plain formatted strings. |
| Dependency supply chain | Zero runtime dependencies; dev/CI tools pinned by project workflow. |

## Safe Usage

- Treat trace files as untrusted input.
- Run in CI with least-privilege filesystem access.
- Use `--fail-on error` (default for analyze) to gate on parse/structural errors.

## Reporting

Report security issues privately to **Baysöz Labs** at <baysozlabs@proton.me>. Include reproduction input, affected version, and impact assessment.

## Supported Versions

| Version | Supported |
|---|---|
| 0.1.x | yes |
