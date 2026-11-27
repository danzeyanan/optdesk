# Facility Location (CFLP) & Hub Location MIP

- kind: paper-note
- title: Facility Location (CFLP) & Hub Location MIP
- source: curated
- domain: integer_programming

## Problem class

- **Capacitated Facility Location Problem (CFLP)**: choose open facilities $y_j \in \{0,1\}$ (fixed cost $f_j$, capacity $C_j$) and assign customer demands $d_i$ via $x_{ij}$ (transportation cost $c_{ij}$) to minimize $\sum_j f_j y_j + \sum_{i,j} c_{ij} x_{ij}$.
  - Tight LP relaxation: include both aggregate capacity $\sum_i d_i x_{ij} \le C_j y_j$ and disaggregated upper bounds $x_{ij} \le y_j$.
- **Hub Location ($p$-Hub Median / Uncapacitated Hub)**: select $p$ hub nodes $h_k \in \{0,1\}$ with inter-hub discount factor $\alpha \in (0,1)$ to route origin-destination flows $w_{ij}$ via one or two hubs.

## OptDesk Solver Stack

- Product solvers: `tools/solve_facility.py` (CFLP) and `tools/solve_hub_location.py` (Hub Location) using HiGHS / `scipy.optimize.milp`.
- Validate capacities, demand satisfaction, and total cost via `tools/validate_solution.py`.
