# Job-Shop & Flexible Job-Shop Scheduling (JSSP / FJSSP)

- kind: paper-note
- title: Job-Shop & Flexible Job-Shop Scheduling (JSSP / FJSSP)
- source: curated
- domain: scheduling

## Problem class

- **JSSP**: $n$ jobs, $m$ machines; each job has a precedence-ordered sequence of operations assigned to fixed machines.
- **FJSSP**: each operation may be processed on any machine in an eligible subset $M_{j,o}$ with machine-dependent duration $p_{j,o,k}$.
- **Sequence-dependent setup times (换模时延)**: switching from operation $a$ to operation $b$ on machine $k$ requires transition time $s_{a,b,k}$ before $b$ can start.
- **Objective**: minimize makespan $C_{\max} = \max_j C_j$ (or total weighted tardiness $\sum w_j T_j$).

## CP-SAT / PyJobShop Modeling

- Represent each operation as an interval variable `IntervalVar(start, duration, end)` (or `OptionalIntervalVar` for FJSSP machine choice).
- Enforce machine capacity via `AddNoOverlap` (or `AddCircuit` with setup transition arcs $s_{a,b,k}$ for sequence-dependent setup times).
- Enforce job precedence via `end(o) <= start(o+1)`.
- Always compute lower bounds (critical-path job sum & machine load bound) to report optimality gaps honestly.

## OptDesk Solver Stack

- Product solver: `tools/solve_jssp.py` (PyJobShop + OR-Tools CP-SAT; supports Taillard JSSP, FJSSP, sequence-dependent setup times, and Gantt PNG export).
- Validate every schedule (precedence, no-overlap, setup gaps, makespan) via `tools/validate_solution.py`.
