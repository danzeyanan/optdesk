# Solver selection matrix (OptDesk v1.0)

- kind: paper-note
- title: Solver selection matrix (OptDesk v1.0)
- source: curated (skill or-solver-select companion)
- domain: general_or

| Problem Class | Primary Solver Track | Tool Path |
|---------------|----------------------|-----------|
| `shortest_path` / graph | NetworkX Dijkstra / Bellman-Ford / Max-Flow | `tools/solve_networkx.py` |
| `tsp` | OR-Tools Routing / CP-SAT circuit (small $n$) | `tools/solve_ortools.py` |
| `vrp` / `cvrp` / `vrptw` | PyVRP HGS / OR-Tools Routing (capacity + time windows) | `tools/solve_pyvrp.py`, `tools/solve_ortools.py` |
| `jssp` / `fjssp` (setup times) | PyJobShop CP-SAT (NoOverlap + sequence-dependent setup) | `tools/solve_jssp.py` |
| `rcpsp` / `staff_rostering` | OR-Tools CP-SAT Cumulative / Interval scheduling | `tools/solve_rcpsp.py`, `tools/solve_staff_rostering.py` |
| `polyomino_cover` | OR-Tools CP-SAT exact cover / placement | `tools/solve_polyomino.py`, `tools/solve_polyomino_q3.py` |
| `cutting_stock` / `tube_cut` / `binpack` | HiGHS Column Generation / MILP / CP-SAT | `tools/solve_binpack.py`, `tools/solve_tube_cut_b2026.py`, `scripts/b_tube_solve.py` |
| `microgrid` (PV-BESS-EV MPC) | HiGHS / SciPy LP-MILP + Rolling-Horizon MPC | `tools/solve_microgrid.py` |
| `facility_location` / `hub_location` | HiGHS / SciPy MILP (CFLP, $p$-hub) | `tools/solve_facility.py`, `tools/solve_hub_location.py` |
| `lot_sizing` | Wagner-Whitin DP + HiGHS CLSP MILP | `tools/solve_lotsizing.py` |
| `portfolio` / `stochastic_lp` | Convex QP / 2-Stage Stochastic LP (HiGHS / SciPy) | `tools/solve_portfolio.py`, `tools/solve_stochastic_lp.py` |
| Generic LP / MILP | HiGHS (`highspy` / `scipy.optimize.milp`) | `tools/solve_highs.py` |

Selecting the wrong `solve_mode` produces infeasible or suboptimal results; always verify with `tools/validate_solution.py`.
