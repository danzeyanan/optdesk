# Multi-Agent Specification

OptDesk uses **4 permanent isolated LLM specialists**, deterministic Python gates, and **11 domain cartridges + `general_or` fallback** (12 total in `optdesk/agents/cartridges.py`).

## Permanent Specialists (`optdesk/agents/workers.py`)

| Role | Responsibility | Forbidden | Primary Tools |
| :--- | :--- | :--- | :--- |
| `or_analyst` | Read data profile and skills, classify constraints and mathematical class, pick cartridge and tier | Solving or guessing objective values | `read_problem_file`, `search_or_knowledge`, `consult_or_skill`, `profile_<domain>_data` |
| `or_modeler` | Build `schema.json`, dispatch solvers or write sandbox-gated Python scripts, track bounds/gaps | Writing fake `solution.json` objectives or silently dropping hard constraints | `execute_or_solver`, `execute_python_sandbox`, `get_problem_formulation_template`, `inspect_<domain>_solution` |
| `or_writer` | Draft six-chapter paper (`docs/or-paper-sop.md`) around Python-rendered truth tables | Altering verified numbers or claiming optimality when `proven_optimal=False` | `read_problem_file`, `consult_or_skill` |
| `or_reviewer` | Produce structured review (`FATAL` / `MAJOR` / `MINOR`) paired with R1/R2/claim gates | Unbounded revision loops (capped by `max_retries`) | `read_problem_file` |

## Context Isolation & File Handoffs

- Every LLM invocation uses a fresh single-message brief containing only task instructions and compact disk paths (`notes/`, `outputs/`, `papers/`, `runs/`).
- No growing `MessagesState` chat history is shared across agents, and problem statements are never silently truncated mid-document.
- Anti-cosplay guard (`optdesk/agents/trace_runner.py`): unbacked writes without tool execution are quarantined and retried within budget.

## Tier Routing

- **Tier-A**: Exact polynomial/convex classes (`shortest_path`, `network_flow`, `lot_sizing`, `portfolio_opt`, `stochastic_lp`, `game_theory`).
- **Tier-B**: Hard combinatorial single problems (JSSP, VRPTW, RCPSP, CFLP, rostering, bin packing, tube cutting, polyomino, microgrid).
- **Tier-C**: Multi-subproblem cases with explicit sequential `subproblems` passed via `notes/<slug>-ledger.json`.

## Offline Safety

- Setting `live_subagent=False` (`OPTDESK_LIVE_SUBAGENT=0`) bypasses external LLM API calls so deterministic checks never hang.
