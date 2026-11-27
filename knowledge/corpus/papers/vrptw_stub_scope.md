# VRPTW Time Windows (Hard & Soft Time Windows)

- kind: paper-note
- title: VRPTW time windows — modeling & solver guide (formerly scope stub)
- source: curated
- domain: vrp

## Problem class

In **VRPTW** (Vehicle Routing Problem with Time Windows), each customer $i$ has a service time window $[e_i, l_i]$ and service duration $s_i$:
- **Hard time windows**: arrival before $e_i$ incurs waiting time $w_i = \max(0, e_i - a_i)$; arrival after $l_i$ is infeasible.
- **Soft time windows** (e.g., cold-chain / 冷链配送软时间窗): lateness $\max(0, a_i - l_i)$ is allowed with a linear penalty $\beta_i \max(0, a_i - l_i)$ in the objective.

## OptDesk solver stack

- **PyVRP HGS** (`tools/solve_pyvrp.py`): primary high-performance solver for CVRP, VRPTW, multi-depot, and time-windowed routing.
- **OR-Tools Routing** (`tools/solve_ortools.py`): supports time dimensions (`AddDimension` with waiting slack and soft/hard upper bounds `SetCumulVarSoftUpperBound`).
- **Numbers Truth**: never emit routes, arrival times, or costs without running the solver and verifying feasibility via `tools/validate_solution.py`.
