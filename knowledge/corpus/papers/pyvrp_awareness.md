# PyVRP (Hybrid Genetic Search VRP Engine)

- kind: paper-note
- title: PyVRP (Hybrid Genetic Search VRP Engine)
- source: curated
- domain: vrp

## Role in OptDesk

**PyVRP** implements state-of-the-art Hybrid Genetic Search (HGS) for Vehicle Routing Problems (CVRP, VRPTW, multi-depot, heterogeneous fleet, prize-collecting, optional clients).

- Product solver: `tools/solve_pyvrp.py` (alongside `tools/solve_ortools.py` for OR-Tools Routing).
- Supports hard time windows, load capacities, reload/multiple depots, and VRPLIB / Solomon benchmarks.
- Always pair PyVRP runs with `tools/validate_solution.py` to independently recompute route distances, capacities, and time-window feasibility (Numbers Truth).
