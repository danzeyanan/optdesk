# OptDesk Architecture Overview

Pure Python architecture for verifiable operations research modeling, solving, validation, and reporting (`v1.1.2`).

## Data Flow

```text
Input (MD / PDF / DOCX / CSV / XLSX / JSON)
  -> Deterministic Preflight & Data Profile (optdesk/studio_analyzer.py, tools/intake_assets.py)
  -> Fast Mode (single or_modeler + solver/sandbox + independent validation)
     OR Deep Mode (optdesk/agents/adaptive_graph.py: 4 specialists + evolution ledger)
  -> Independent Recomputation (tools/validate_solution.py, tools/validators/*, custom_sandbox_gate.py)
  -> Optional Truth-Table Rendering, Paper Drafting (docs/or-paper-sop.md), and Review Gates
```

## Module Layout

| Path | Responsibility |
| :--- | :--- |
| `START.sh`, `START.bat`, `optdesk.sh`, `optdesk.bat` | Cross-platform launchers for Web Studio and CLI |
| `optdesk/control_plane.py`, `optdesk/graph_product.py` | LangGraph control plane, checkpointer, and product graph topology |
| `optdesk/agents/adaptive_graph.py` | Adaptive Tier-A/B/C state machine facade |
| `optdesk/agents/trace_runner.py` | Isolated agent invocation, wall-clock cancellation, brief builder, anti-cosplay guards, tier classification |
| `optdesk/agents/doc_gates.py` | Deterministic truth-table rendering, doc gate checks, review parsing, objective sense inference |
| `optdesk/agents/modeler_runner.py` | Modeler execution, fenced-script salvage, evolution ledger recording, validator & Tier-C focus runners |
| `optdesk/agents/cartridges.py`, `optdesk/agents/domain_analytics.py` | 11 domain cartridges + `general_or` fallback (12 total) and domain profiling/inspection tools |
| `optdesk/web/studio.html`, `optdesk/web/src/`, `optdesk/web/build.py` | Separated HTML/CSS/JS Web Studio UI with built-in Watch drawer |
| `optdesk/web/api.py`, `optdesk/web/jobs.py`, `scripts/optdesk_watch.py` | Decoupled API handlers, background job scheduler, and stdlib `ThreadingHTTPServer` + SSE transport |
| `optdesk/watch_snapshot.py`, `optdesk/watch/` | Disk-only snapshot aggregator (`events.py`, `problem_view.py`, `diagnostics.py`) with zero LLM imports |
| `tools/solve_*.py`, `tools/or_kernels/` | 24 industrial OR solvers + `solve_mock.py` + `solve_dispatch.py` / `solve_envelope.py` (`27` modules) + 3-stage kernels |
| `tools/validate_solution.py`, `tools/validators/` | Domain-split independent validators (`scheduling.py`, `routing_location.py`, `packing_inventory.py`, `finance_stochastic.py`, `graph_discrete.py`, `tube_cut.py`, `microgrid_dispatch.py`) |
| `knowledge_svc/`, `knowledge/skills/` | Zero-embedding bilingual lexical RAG (BM25 + SQLite FTS5 + RRF) over 25 `SKILL.md` packs and `or-problems.md` |

## Core Contracts

1. **Numbers Truth**: Objectives and physical metrics are written only by solver adapters or sandbox-gated scripts (`scripts/custom_sandbox_gate.py`). Validators recompute from raw inputs and reject solver imports via AST inspection.
2. **Honest Optimality Claims**: Global optimality claims require both `meta.exact == True` and `meta.proven_optimal == True`.
3. **Isolated File Handoffs**: Agents run on single-message briefs with compact disk pointers under `notes/`, `outputs/`, `papers/`, and `runs/` — no shared growing chat history and no silent mid-document truncation.
4. **Single Control Plane & Offline Safety**: Both CLI and Web Studio respect `live_subagent=False` (`OPTDESK_LIVE_SUBAGENT=0`) for deterministic offline execution.
5. **Home vs. Workdir Separation**: `OPTDESK_HOME` locates code and fixtures; `OPTDESK_WORKDIR` stores case inputs and runtime artifacts (`inbox/`, `outputs/`, `notes/`, `papers/`, `runs/`).
