# Solver Stack & Validation Reference

OptDesk provides 24 industrial OR solvers, a deterministic mock fixture (`solve_mock.py`), and unified dispatch/envelope modules (`solve_dispatch.py`, `solve_envelope.py`) — `27` `tools/solve_*.py` modules in total — supported by 3-stage kernels in `tools/or_kernels/`.

## Dispatch & Validation Seam

```text
Caller -> tools/solve_dispatch.py -> tools/solve_*.py -> tools/solve_envelope.py -> tools/validate_solution.py
```

Custom scripts generated for non-standard problems must pass `scripts/custom_sandbox_gate.py`, which performs AST banned-import inspection and isolated subprocess recomputation.

## Honesty Rules

- `status` is one of `OPTIMAL`, `FEASIBLE`, `INFEASIBLE`, `ERROR`, or `BLOCKED`.
- `meta.exact` (bool), `meta.proven_optimal` (bool), and `meta.method_class` (`exact` | `metaheuristic` | `fixture`) are enforced by `solve_envelope.py`.
- `proven_optimal=True` with `exact=False` is rejected as invalid.
- Heuristic and time-limited runs report `FEASIBLE` with bounds/gap where available.

## Solver Catalog

### 1. Routing, Flow & Graph Theory
| Module | Engine / Algorithm | Problem Classes |
| :--- | :--- | :--- |
| `solve_networkx.py` | NetworkX Dijkstra / Bellman-Ford | `shortest_path` (exact) |
| `solve_cpsat.py` | OR-Tools CP-SAT circuit model | `tsp` (exact, small `N`) |
| `solve_highs.py` | HiGHS MIP (MTZ formulation) | `tsp` (exact, small `N`) |
| `solve_ortools.py` | OR-Tools Routing (GLS) | `vrp`, `vrptw` (heuristic) |
| `solve_pyvrp.py` | PyVRP Hybrid Genetic Search (optional) | `pyvrp`, `vrptw`, `pdp` (heuristic) |
| `solve_network_flow.py` | NetworkX / OR-Tools min-cost max-flow | `network_flow` (exact) |

### 2. Scheduling
| Module | Engine / Algorithm | Problem Classes |
| :--- | :--- | :--- |
| `solve_jssp.py` | PyJobShop / CP-SAT with setup times (optional) | `jssp`, `fjssp` |
| `solve_rcpsp.py` | CPM lower bound + CP-SAT cumulative (optional) | `rcpsp` |
| `solve_staff_rostering.py` | OR-Tools CP-SAT shift rostering | `staff_rostering` |

### 3. Facility, Hub & Assignment
| Module | Engine / Algorithm | Problem Classes |
| :--- | :--- | :--- |
| `solve_facility.py` | HiGHS MIP (CFLP / p-median) | `facility_location` |
| `solve_hub_location.py` | HiGHS MIP (p-hub / USAHLP) | `hub_location` |
| `solve_qap.py` | Linearized MIP + local search | `qap` |

### 4. Cutting, Packing & Geometry
| Module | Engine / Algorithm | Problem Classes |
| :--- | :--- | :--- |
| `solve_binpack.py` | 1D MIP, 2D `rectpack`, 3D `py3dbp` (optional) | `bin_packing` |
| `solve_polyomino.py` | CP-SAT exact cover | `polyomino_cover` |
| `solve_polyomino_q3.py` | Multi-objective polyomino layout | `polyomino_cover` (Q3) |
| `solve_tube_cut_b2026.py` | Column generation + DP + ALNS + carry-over ledger | `tube_cut` |

### 5. Energy & Microgrid
| Module | Engine / Algorithm | Problem Classes |
| :--- | :--- | :--- |
| `solve_microgrid.py` | Multi-period LP/MILP + rolling-horizon MPC | `microgrid_dispatch` |

### 6. Inventory, Finance & Stochastic LP
| Module | Engine / Algorithm | Problem Classes |
| :--- | :--- | :--- |
| `solve_lot_sizing.py` | Wagner-Whitin DP + CLSP MIP | `lot_sizing` |
| `solve_portfolio.py` | Convex QP (Markowitz / risk parity) | `portfolio_opt` |
| `solve_stochastic_lp.py` | Two-stage stochastic LP | `stochastic_lp` |

### 7. Discrete Optimization & Game Theory
| Module | Engine / Algorithm | Problem Classes |
| :--- | :--- | :--- |
| `solve_max_clique.py` | Complement-graph duality + CP-SAT | `max_clique`, `independent_set` |
| `solve_graph_coloring.py` | DSATUR + CP-SAT | `graph_coloring` |
| `solve_qubo_ising.py` | Simulated annealing / `dimod` (optional) | `qubo_ising` |
| `solve_game_theory.py` | Nashpy Lemke-Howson / support enum (optional) | `game_theory` |
| `solve_mock.py` | Frozen offline fixture | `mock` (replay/smoke only) |

## Three-Stage Kernels (`tools/or_kernels/`)

- `milp_reduction.py` — Discrete candidate reduction to MILP/CP-SAT
- `interval_coverage.py` — Exact continuous interval union measure
- `lns_hybrid.py` — Warm-start and large neighborhood search
- `nlp_minlp.py` — Continuous local polishing helpers
- `envelope_io.py` — Full-precision JSON envelope writer

## Independent Validators (`tools/validators/`)

| Validator Module | Scope |
| :--- | :--- |
| `scheduling.py` | JSSP, RCPSP, Staff Rostering |
| `routing_location.py` | PyVRP, Facility Location, Hub Location, QAP, Network Flow |
| `packing_inventory.py` | 1D/2D/3D Bin Packing, Lot Sizing |
| `finance_stochastic.py` | Portfolio Optimization, Stochastic LP |
| `graph_discrete.py` | Graph Coloring, Max Clique, Independent Set, QUBO/Ising, Game Theory |
| `tube_cut.py` | 3D Tube Cutting (v1 & v2) |
| `microgrid_dispatch.py` | PV-BESS-EV Microgrid balance and SOC checks |
| `extended_solvers.py` | Backward-compatible re-export facade |

Invariant mutation testing is provided by `optdesk/agents/dimo_mutator.py` (5 classes: conservation/balance break, capacity violation, precedence inversion, invalid dual bound, and raw input hash mismatch).
