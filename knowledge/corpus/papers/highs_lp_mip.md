# HiGHS for LP/MIP and Infeasibility Debugging

- kind: paper-note
- title: HiGHS for LP/MIP and Infeasibility Debugging
- source: curated
- domain: general_or

## Role in OptDesk

**HiGHS** (`highspy` / `scipy.optimize.milp`) is OptDesk's core open-source LP and MILP solver (`tools/solve_highs.py`, `tools/solve_facility.py`, `tools/solve_microgrid.py`, `tools/solve_lotsizing.py`, `tools/solve_stochastic_lp.py`).

## Modeling & Solver Options

- Use sparse CSC/CSR constraint matrices for large models; avoid dense $O(n^2)$ arrays.
- Set `mip_rel_gap` and `time_limit` explicitly; record `proven_optimal` strictly from solver status (`kOptimal` with gap $\le \epsilon$).
- Never claim "global optimal" if terminated on time limit with `proven_optimal == False`.

## Diagnosing MILP Infeasibility (IIS / Conflict Refiner)

When HiGHS reports `Infeasible` (or `Unbounded`):
1. **Solve LP relaxation first**: if the LP relaxation is infeasible, inspect dual rays (`Farkas` proof) to find conflicting constraints.
2. **Elastic / Phase-I relaxation (manual IIS)**: add non-negative slack variables $s_i^+, s_i^- \ge 0$ to suspect constraints and minimize $\sum_i (s_i^+ + s_i^-)$. Non-zero slacks in the minimum-violation solution pinpoint the Irreducible Inconsistent Subsystem (IIS) / conflict set.
3. **Common root causes**: incompatible variable bounds (`lb > ub`), demand exceeding total capacity ($\sum d_i > \sum C_k$), time-window deadlocks, or wrong constraint sign ($\le$ vs $\ge$).

## Numbers Truth

All objectives and feasibility claims must pass `tools/validate_solution.py`.
