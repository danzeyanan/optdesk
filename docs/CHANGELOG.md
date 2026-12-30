# Changelog

All notable changes to OptDesk are documented here.

## v1.1.2 (2026-12-07)

- Added FluxGate / OpenAI-compatible gateway support (`FLUXGATE_BASE_URL`, `FLUXGATE_API_KEY`, `FLUXGATE_MODEL`) with streaming and reasoning parameter passthrough across control plane, Studio analyzer, and Watch server.
- Added `--deep-rounds` control, `--from-stage model` resumption, and strategy-only `human_steer` injection in Deep Mode.
- Increased ReAct step budgets in Deep Mode modeling/writing/review stages and stopped premature rounding of `objective` in `tools/or_kernels/envelope_io.py`.
- Added paired solver/validator snapshot rollback via `best_validator_path()` in `optdesk/agents/evolution_ledger.py`.
- Completed repository-wide rebrand to OptDesk, consolidated the legacy standalone watch page into the Studio watch drawer, and updated demo media.
- Engineering hygiene pass: separated `studio.html` from CSS/JS assets, tightened CSP to `script-src 'self'`, decomposed `adaptive_graph.py`, `optdesk_watch.py`, `watch_snapshot.py`, and `tools/validators/extended_solvers.py`, split core/optional/dev requirements, removed duplicate fixtures and legacy scripts, and scrubbed machine-specific paths from seed artifacts.

## v1.1.1

- Switched `knowledge_svc.retrieve` to disk-backed SQLite FTS5 indexing to reduce runtime memory usage.
- Enforced minimal test-free release packaging in `scripts/pack_release.py`.

## v1.1.0

- Added DOCX/XLSX structured intake probing and hardened fail-closed `BLOCKED` semantics when datasets or adapters are missing.
- Improved Web Studio error reporting and interactive intake validation.

## v1.0.0

- Consolidated legacy domain agents into 4 isolated specialist agents, deterministic Python gates, and pluggable `DomainCartridge` packs.
- Unified CLI and Web Studio around pure Python LangGraph control plane (`optdesk/graph_product.py`) with 27 `tools/solve_*.py` modules and independent domain validators.
