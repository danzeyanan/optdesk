# Solvers & Independent Validation Specification

## Unified Seam

| Module | Role |
| :--- | :--- |
| `tools/solve_envelope.py` | Standard solution JSON envelope schema and honesty validation |
| `tools/solve_dispatch.py` | Single adapter router for all registered `solve_*.py` modules |
| `tools/validate_solution.py` | Independent recomputation dispatcher |
| `tools/validators/` | Domain-split pure recomputation validators (`scheduling.py`, `routing_location.py`, `packing_inventory.py`, `finance_stochastic.py`, `graph_discrete.py`, `tube_cut.py`, `microgrid_dispatch.py`, facade `extended_solvers.py`) |
| `scripts/custom_sandbox_gate.py` | AST banned-import scan + isolated subprocess recomputation for custom scripts |
| `optdesk/agents/dimo_mutator.py` | Five-class physical invariant mutation tester |

## Status & Honesty Contract

- `status`: `OPTIMAL` | `FEASIBLE` | `INFEASIBLE` | `ERROR` | `BLOCKED`.
- `meta.exact` (bool), `meta.proven_optimal` (bool), `meta.method_class` (`exact` | `metaheuristic` | `fixture`).
- Invalid combination: `proven_optimal=True` with `exact=False` is rejected.
- Heuristic and time-limited runs report `FEASIBLE` with bounds/gap where available.
- Missing datasets or unregistered domains return `BLOCKED` with `objective: null` — never fall back to a mock or golden fixture answer.

## Solver Inventory

OptDesk includes 24 industrial OR solvers, `solve_mock.py` (offline smoke fixture), and `solve_dispatch.py` / `solve_envelope.py` (`27` `tools/solve_*.py` modules total), plus 3-stage kernels in `tools/or_kernels/`. See [docs/solver-stack.md](../docs/solver-stack.md) for the complete catalog.

## Independent Recomputation & DIMO Invariants

Validators recompute constraints and objective values from raw problem inputs without trusting solver self-reports and without importing optimizer packages. `optdesk/agents/dimo_mutator.py` tests five tamper classes:

1. Target/objective tampering
2. Hard constraint / capacity violation
3. Dimension or item-coverage omission
4. Precedence / state flip
5. Raw input hash or dual-bound mismatch

## Verification Commands

```bash
python tools/solve_dispatch.py shortest_path --mode networkx
python tools/validate_solution.py --problem-id tube_cut_b2026 --solution demo/seed/live-btube/outputs/live-btube-solution.json
python eval_or_bench/contract_probe.py
```
