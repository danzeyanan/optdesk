# Skill export: or-solver-select

- kind: skill
- source_path: knowledge/skills/or-solver-select/SKILL.md
- note: RAG **copy** for hybrid retrieve.

---

---
name: or-solver-select
description: Choose OptDesk solve_mode and solver engine across all 10 DomainCartridge packs and 27 OR solvers with honest optimality claims.
---

# Solver Selection & Claim Ladder (2025–2026 Stack)

| problem_class | default mode / engine | solver tool | optimality claim |
|---------------|-----------------------|-------------|------------------|
| `shortest_path` | `networkx` (Dijkstra) | `tools/solve_networkx.py` | **exact proven** (non-negative weights) |
| `network_flow` | `network_flow` (NetworkX) | `tools/solve_network_flow.py` | **exact proven** (polynomial) |
| `tsp` | `cpsat` (optional `highs` dual) | `tools/solve_cpsat.py` / `solve_highs.py` | **exact** when `OPTIMAL`; `ortools` is heuristic |
| `vrp` / `vrptw` | `ortools` or `pyvrp` (HGS) | `tools/solve_ortools.py` / `solve_pyvrp.py` | feasible heuristic, **not** proven optimal |
| `jssp` / `fjssp` | `jssp` (PyJobShop CP-SAT) | `tools/solve_jssp.py` | **exact** if `OPTIMAL`, else `FEASIBLE` with LB |
| `rcpsp` | `rcpsp` (CPM + CP-SAT) | `tools/solve_rcpsp.py` | **exact** if `OPTIMAL`, else `FEASIBLE` with CPM LB |
| `staff_rostering` | `staff_rostering` (CP-SAT) | `tools/solve_staff_rostering.py` | **exact** if `OPTIMAL`, else `FEASIBLE` |
| `facility_location` / `hub_location` | `facility_location` / `hub_location` (HiGHS MILP) | `tools/solve_facility.py` / `solve_hub_location.py` | **exact** if `OPTIMAL`, report MIP gap |
| `lot_sizing` | `lot_sizing` (Wagner-Whitin DP / HiGHS CLSP) | `tools/solve_lot_sizing.py` | **exact** (ULSP DP & CLSP MILP) |
| `portfolio_opt` | `portfolio_opt` (Convex QP / Risk Parity) | `tools/solve_portfolio.py` | **exact** convex QP (Tier-A) |
| `stochastic_lp` | `stochastic_lp` (HiGHS 2-stage LP) | `tools/solve_stochastic_lp.py` | **exact** LP + EVPI/VSS (Tier-A) |
| `microgrid_dispatch` | `microgrid` (HiGHS LP/MILP + MPC) | `tools/solve_microgrid.py` | **exact** per-horizon LP/MILP; MPC is rolling |
| `tube_cut` | `tube` (3D co-cut + remnant) | `tools/solve_tube_cut_b2026.py` | heuristic `FEASIBLE` (non-proven) |
| `bin_packing` | `bin_packing` (HiGHS / CP-SAT) | `tools/solve_binpack.py` | **exact** if `OPTIMAL`, else `FEASIBLE` |
| `polyomino_cover` | `polyomino` (CP-SAT + LNS) | `tools/solve_polyomino.py` | **exact** if `OPTIMAL`, else `FEASIBLE` vs area LB |
| `nlp_minlp` / `interval_coverage` | `sandbox` (`tools.or_kernels`) | 3-stage reduction + polish | `FEASIBLE` (`proven_optimal=False`) |
| CI / smoke fixture | `mock` | `tools/solve_mock.py` | fixture only |

## Rules

1. **Prefer exact tracks** whenever problem class and scale allow (Tier-A exact LP/QP/DP/graph solvers never need metaheuristics).
2. **Never upgrade heuristics to proven optimal**: `ortools` Routing, `pyvrp`, `tube_cut`, ALNS, LNS, and discretized NLP polish must keep `proven_optimal=False`.
3. **Always run independent validation** after solving (`tools/validate_solution.py` or isolated `*-custom-validate.py`).
4. **Set `preferred_solve_mode`** in schema to match the registered dispatch table; do not invent unregistered engine names.

## Dispatch

```bash
.venv/bin/python tools/solve_dispatch.py <problem_id> --mode <mode>
```

See `docs/solver-stack.md` and `specs/solvers-and-validate.md`.
