# OptDesk

Verifiable multi-agent operations research workbench for structured modeling, deterministic solving, and independent mathematical validation.

[![Version](https://img.shields.io/badge/Version-v1.1.2-2563eb.svg)](./VERSION)
[![Python](https://img.shields.io/badge/Python-3.11%20%7C%203.12%20%7C%203.13%20%7C%203.14-0284c7.svg)](./requirements.txt)
[![Solvers](https://img.shields.io/badge/Solvers-HiGHS%20%7C%20OR--Tools%20%7C%20SciPy-ea580c.svg)](./docs/solver-stack.md)

OptDesk accepts problem statements (Markdown, PDF, DOCX) and attached datasets (CSV, XLSX, JSON), runs deterministic data profiling, invokes specialized OR solvers or controlled reduction kernels, and verifies every output through independent recomputation before reporting metrics or generating a six-chapter paper.

## Demo

Click the preview to view or download the 1080p demo video (`docs/media/optdesk-demo.mp4`, 04:39, H.264/AAC):

[![OptDesk Demo Preview](./docs/media/optdesk-demo-preview.gif)](./docs/media/optdesk-demo.mp4)

| Web Studio Diagnosis & Input | Process Watch Drawer & Trace | Benchmark Comparison |
| :---: | :---: | :---: |
| ![Studio Diagnosis](./docs/media/optdesk-studio-diagnosis.jpg) | ![Watch Workbench](./docs/media/optdesk-watch-workbench.jpg) | ![Benchmark Table](./docs/media/optdesk-benchmark-table.jpg) |

## Design Principles

LLM-generated optimization scripts commonly fail in two ways: silent constraint omissions with inflated self-reported objectives, and claiming global optimality for heuristic feasible solutions. OptDesk enforces structural guardrails in code rather than prompts:

- **Isolated Validation (`Numbers Truth`)**: Solution objectives and feasibility metrics are written solely by solver adapters (`tools/solve_dispatch.py`) or sandboxed scripts (`scripts/custom_sandbox_gate.py`). Independent validators (`tools/validate_solution.py`, `tools/validators/`) recompute metrics from raw inputs and reject imports of solver libraries via AST inspection.
- **Honest Optimality Claims**: A solution can be labeled optimal only when `meta.exact == True` and `meta.proven_optimal == True`. Heuristic and time-limited runs report `FEASIBLE` along with bounds and gap where available (`optdesk/agents/optimality_claim_auditor.py`).
- **Strategy-Only Human Guidance**: Interactive confirmation and `human_steer` files let operators adjust modeling direction, solver selection, or time budgets while rejecting forbidden answer keys (`objective`, `tour`, `routes`, `proven_optimal`).
- **Isolated Agent Contexts**: Stages pass compact disk pointers (`notes/`, `outputs/`, `papers/`, `runs/`) instead of accumulating a shared chat transcript across agents.

## Architecture

| Component | Fast Mode (default) | Deep Mode (`--deep-rounds`) |
| :--- | :--- | :--- |
| **Control Plane** | Preflight probe + single `or_modeler` execution + independent validation | Adaptive 4-agent state machine (`optdesk/agents/adaptive_graph.py`) with bounded retries and evolution ledger (`optdesk/agents/evolution_ledger.py`) |
| **Agents & Cartridges** | Direct tool execution without paper drafting overhead (`skip_paper`) | 4 isolated specialists (`or_analyst`, `or_modeler`, `or_writer`, `or_reviewer`) + 11 domain cartridges and `general_or` fallback (`optdesk/agents/cartridges.py`) |
| **Output** | Standard JSON solution envelope + validation report | Solution envelope + validation report + rendered truth tables + 6-chapter paper + structured review |

Key building blocks:

- **Solver Library (`tools/`)**: 24 industrial OR solvers across routing, scheduling, location, cutting/packing, microgrid dispatch, inventory/finance/stochastic LP, and discrete/game theory, plus `solve_mock.py` and unified `solve_dispatch.py` / `solve_envelope.py` (`27` `solve_*.py` modules total), backed by 3-stage kernels in `tools/or_kernels/`.
- **Web Studio & Watch Drawer (`scripts/optdesk_watch.py`, `optdesk/web/`)**: Python stdlib `ThreadingHTTPServer` with Server-Sent Events (SSE), decoupled API handlers (`optdesk/web/api.py`), background job scheduler (`optdesk/web/jobs.py`), snapshot aggregator (`optdesk/watch_snapshot.py` + `optdesk/watch/`), and separated HTML/CSS/JS frontend (`optdesk/web/studio.html` + `optdesk/web/src/`).
- **Local Lexical Knowledge Base (`knowledge_svc/`, `knowledge/`)**: Zero-embedding bilingual retrieval combining BM25, SQLite FTS5, query expansion, and RRF fusion over 25 `SKILL.md` packs and `knowledge/skills/or-problems.md`.

## Validation Highlights

- **CUMCM 2025 Problem A (UAV smoke screen coverage, reference ~30.00 s)**: Fast mode reached `22.40 s` (vs. `4.50 s` direct single-shot LLM baseline, all 5 subproblems passing independent physical checks); Deep mode (6 evolution rounds) reached `25.90 s` under independent recomputation.
- **CUMCM 2026 Problem C (Campus PV-BESS-EV microgrid)**: Multi-period MILP dispatch across 334 days × 144 intervals with independent power-balance and SOC verification.
- **Industrial Tube Cutting & Polyomino Cover**: 3D tube unfolding with four-mode co-cutting DP / column generation / ALNS and CP-SAT exact-cover polyomino tiling.
- **Standard Benchmarks (`eval_or_bench/`)**: Reproducible TSPLIB (8 instances, `burma14` to `kroA100`), CVRPLIB (`A-n32-k5`), Taillard JSSP/FJSSP, and PSPLib RCPSP datasets under `fixtures/`.

## Quick Start

```bash
# 1. Install core dependencies (Python 3.11-3.14)
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# Optional extended solvers (PyVRP, PyJobShop, ALNS, QUBO, Nashpy), plotting, and image OCR
pip install -r requirements-optional.txt

# 2. Configure LLM credentials (optional for offline deterministic solving)
cp .env.example .env

# 3. Verify environment and launch Web Studio (http://127.0.0.1:8765)
python scripts/optdesk_doctor.py
./START.sh                         # Windows: START.bat
```

### Reproducible CLI Verification

```bash
# Fast TSPLIB contract probe (<2s, offline)
python eval_or_bench/contract_probe.py

# Dispatch an exact solver and inspect the JSON envelope
python tools/solve_dispatch.py shortest_path --mode networkx
python tools/solve_dispatch.py tsp_n8 --mode highs

# Run the full TSPLIB benchmark suite
./optdesk.sh bench
```

## Project Layout

| Path | Description |
| :--- | :--- |
| `START.sh` / `START.bat` | One-command Web Studio & Watch drawer launcher |
| `optdesk.sh` / `optdesk.bat` | Unified CLI dispatcher |
| `optdesk/` | Control plane (`graph_product.py`, `control_plane.py`), agents & cartridges (`optdesk/agents/`), watch snapshot aggregator (`optdesk/watch/`), Web Studio API/jobs/frontend (`optdesk/web/`) |
| `tools/` | `solve_*.py` solver modules, `or_kernels/`, `validate_solution.py`, and domain validators (`tools/validators/`) |
| `scripts/` | HTTP server (`optdesk_watch.py`), sandbox gate (`custom_sandbox_gate.py`), doctor, bootstrap, and release packaging |
| `knowledge/` & `knowledge_svc/` | Bilingual lexical retrieval (BM25 + SQLite FTS5) and OR modeling skill packs |
| `contracts/` & `fixtures/` | JSON schema contracts and benchmark datasets |
| `eval_or_bench/` | Reproducible benchmark runners and raw TSPLIB inputs |
| `demo/seed/` | Offline replay seed cases (`m0`, `live-btube`) |
| `docs/` & `specs/` | Architecture, user guide, solver reference, paper SOP, and living specifications |

## Documentation

- [Documentation Index](./docs/README.md)
- [Architecture Overview](./docs/ARCHITECTURE.md)
- [Installation Guide](./docs/install.md)
- [User Guide](./docs/user-guide.md)
- [Solver Stack](./docs/solver-stack.md)
- [Web Studio & Watch Frontend](./docs/watch-studio.md)
- [OR Paper SOP](./docs/or-paper-sop.md)
- [Changelog](./docs/CHANGELOG.md)
- [CLI Cheat Sheet](./OPTDESK.md)
- [Specifications](./specs/README.md)
