# Control Plane & Human Steer Specification

## Core Modules

| Module | Responsibility |
| :--- | :--- |
| `optdesk/control_plane.py` | Single entry for graph compilation, initial state defaults, and LLM client selection |
| `optdesk/graph_product.py` | Product LangGraph topology, conditional edges, and SQLite checkpointer setup |
| `optdesk/nodes.py` | Authoritative stage node wrappers |
| `optdesk/agents/adaptive_graph.py` | Deep Mode adaptive state machine (backed by `trace_runner.py`, `doc_gates.py`, `modeler_runner.py`) |
| `optdesk/human_steer.py` | Strategy-only human guidance validation, persistence, and CTA generation |
| `optdesk/run_optdesk.py` | Headless CLI driver (`run`, `status`, `list`, `--resume`, `--from-stage`, `--deep-rounds`) |

## Retry Ceilings (Deterministic Circuit Breakers)

| Counter | Max | Trigger | On Exhaustion |
| :--- | ---: | :--- | :--- |
| `schema_repair` | 2 | Schema validation failure | `human_required=True` |
| `solver_tune` | 3 | White-listed parameter retune | Escalate to `validate_repair` |
| `validate_repair` | 2 | Independent validation failure | `human_required=True` |
| `revise_count` | 2 | Reviewer `FATAL` findings | Stop honestly / mark human required |

## Field Ownership

| Fields / Artifacts | Owner |
| :--- | :--- |
| `ocr_raw`, `problem_brief`, `data-profile.json` | Intake & preflight probe |
| `retrieval_docs`, `skill_context` | Retrieval node |
| `schema`, `schema_path` | `model` (`or_modeler`) |
| `solution`, `objective`, `status` | `solve` (solver adapter or sandbox gate only) |
| `validation_report`, `gate_validate_ok` | `gate_validate` (`tools/validate_solution.py`) |
| `paper_path`, `paper_draft` | `draft_paper` (`or_writer`) |
| `review_report`, `review_grade` | `review_pack` (`or_reviewer`) |

No LLM node may write or overwrite authoritative solution numbers.

## Strategy-Only Human Steer

`notes/<slug>-human-steer.json` allows operators to steer runs without compromising Numbers Truth:

- **Allowed**: Solver mode selection (`lg.solve_mode`), method hints (`pi.prefer_methods`), modeling notes (`pi.notes`), pinned knowledge chunks.
- **Forbidden (recursively rejected)**: `objective`, `optimal`, `objective_value`, `optima`, `best_cost`, `tour`, `routes`, `path`, `proven_optimal`, `global_optimal`.

## Checkpointing & Resume

- SQLite checkpointer state lives under `runs/optdesk.sqlite` (gitignored).
- Supports `--resume --thread-id <slug>` and `--from-stage <stage> --deep-rounds <N>`.
