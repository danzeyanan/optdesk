# Architecture Specification

OptDesk is a pure-Python operations research workbench (`v1.1.2`) combining deterministic solvers, independent recomputation validators, isolated specialist agents, and a local Web Studio UI.

## Runtime Stack

- **Orchestration**: LangGraph (`optdesk/control_plane.py`, `optdesk/graph_product.py`, `optdesk/agents/adaptive_graph.py`) with SQLite checkpointing.
- **LLM Access**: Direct OpenAI-compatible clients configured via `.env` (FluxGate, DeepSeek, iFlytek Spark), bypassed when `live_subagent=False` (`OPTDESK_LIVE_SUBAGENT=0`).
- **Web Server**: Python stdlib `ThreadingHTTPServer` + Server-Sent Events (SSE) (`scripts/optdesk_watch.py`), decoupled API (`optdesk/web/api.py`), and background jobs (`optdesk/web/jobs.py`).
- **Frontend**: Pure HTML `optdesk/web/studio.html` built by `optdesk/web/build.py`, linking `/static/css/*` and `/static/js/*` with strict `script-src 'self'` CSP and an embedded Watch drawer.
- **Knowledge**: Zero-embedding bilingual lexical retrieval (`knowledge_svc/`: BM25 + SQLite FTS5 + query expansion + RRF) over 25 `SKILL.md` packs and `knowledge/skills/or-problems.md`.

## Core Layers

1. **Launcher & Web Studio**: `START.sh`, `START.bat`, `optdesk.sh`, `optdesk.bat`, `optdesk/web/`, `optdesk/studio_analyzer.py`.
2. **Solvers & Kernels**: 24 industrial OR solvers + `solve_mock.py` + `solve_dispatch.py` / `solve_envelope.py` (`27` `tools/solve_*.py` modules) plus 3-stage kernels (`tools/or_kernels/`).
3. **Independent Validation**: `tools/validate_solution.py`, domain validators (`tools/validators/`), `scripts/custom_sandbox_gate.py`, and `optdesk/agents/dimo_mutator.py`.
4. **4 Agents + 11+1 Cartridges**: `or_analyst`, `or_modeler`, `or_writer`, `or_reviewer` backed by 11 domain cartridges and `general_or` fallback (`optdesk/agents/cartridges.py`).

## Architectural Invariants

- **Numbers Truth**: Solution objectives and feasibility come only from solver adapters or sandbox-gated scripts plus independent recomputation.
- **No LLM Supervisor Polling**: Stage transitions and retry limits are deterministic Python conditional edges.
- **Isolated File Handoffs**: Agents receive single-message briefs pointing to disk artifacts under `notes/`, `outputs/`, `papers/`, and `runs/` with no silent mid-document truncation.
- **Complexity Tiers**: `Tier-A` (exact polynomial/convex), `Tier-B` (single combinatorial problem with bound/gap), `Tier-C` (sequential multi-subproblem contest with per-question ledger).
- **Home vs. Workdir Separation**: Code and fixtures live under `OPTDESK_HOME`; case data and runtime artifacts live under `OPTDESK_WORKDIR`.
