# Skill export: alns-metaheuristic

- kind: skill
- source_path: knowledge/skills/alns-metaheuristic/SKILL.md
- note: RAG **copy** for hybrid retrieve.

---

---
name: alns-metaheuristic
description: Adaptive Large Neighbourhood Search (ALNS) framework for heuristic routing, scheduling, and cutting/packing when exact MILP/CP-SAT stalls.
---

# ALNS Metaheuristic Playbook

> OptDesk numbers authority remains `tools/solve_*` + `tools/validate_solution.py`. ALNS is a metaheuristic — **always** report `status="FEASIBLE"` and `proven_optimal=False`.

## When to Use ALNS

- Large-scale VRP/VRPTW/PDPTW (>100 customers) where `pyvrp` (HGS) or `ortools` Routing needs custom side constraints not supported out of the box.
- Large scheduling, cutting-stock, or multi-period assignment problems where cold CP-SAT / HiGHS stalls after finding an initial feasible incumbent.
- **Do NOT** use ALNS on Tier-A exact problems (Shortest Path, Network Flow, LP, ULSP Wagner-Whitin, Convex Portfolio QP, small MILP).

## Core Architecture (4 Components)

1. **Destroy Operators** (remove 10%–35% of the current solution):
   - *Random removal*: escapes local basins.
   - *Worst-cost removal*: targets highest marginal-cost customers/jobs/bins.
   - *Shaw / Related removal*: removes geographically, temporally, or resource-coupled items together so repair can re-pack them cleanly.
2. **Repair Operators** (rebuild feasibility):
   - *Greedy insertion*: minimum incremental cost subject to hard constraints.
   - *Regret-k insertion* (typically `k=2` or `k=3`): prioritizes items whose second-best insertion is much worse than their best.
   - *Exact subproblem repair (Matheuristic / LNS)*: solve a small CP-SAT or HiGHS MILP on the destroyed subset with `AddHint` warm-start.
3. **Adaptive Operator Weights**:
   - Track exponentially decayed scores `w_i <- (1 - rho) * w_i + rho * score_i` (reward tiers: new global best > improved current > accepted worse > rejected).
   - Sample destroy/repair pairs via roulette wheel (`pip install alns` provides `ALNS`, `RouletteWheel`, `SimulatedAnnealing`, `RecordToRecordTravel`).
4. **Acceptance & Termination**:
   - Simulated Annealing (`exp(-delta / T)`) or Record-to-Record Travel (`new_obj <= (1 + eps) * best_obj`).
   - Always set a fixed `seed` for reproducibility and enforce a deterministic wall-clock budget.

## Validation & Honesty Gate

- Every candidate accepted as incumbent must satisfy hard constraints; recompute the final objective independently from raw problem data via `tools/validate_solution.py` or a physically isolated `*-custom-validate.py`.
- Report `best_bound` (if an LP/area/CPM relaxation is available) alongside `objective` and `optimality_gap`, never claiming global optimality.
