---
name: research-ops-skills
description: Operations Research experiment operations — reproducible solver sweeps, lower-bound auditing, multi-batch cutting/packing evaluation, and Numbers Truth evidence discipline.
---

# OR Experiment & Benchmark Operations (`research-ops-skills`)

> Governs disciplined experimentation across OptDesk's 4-agent workflow (`or_analyst`, `or_modeler`, `or_writer`, `or_reviewer`) and deterministic gates — especially for multi-stage industrial problems (3D tube co-cut nesting, polyomino cover, rolling-horizon microgrid MPC, and parametric sensitivity sweeps).

## 1. Reproducible Experiment Contract

Every benchmark, ablation, or sensitivity run MUST record:
- Exact solver engine & version (`highspy`, `ortools` CP-SAT, `pyjobshop`, `pyvrp`, `networkx`, or `tools/solve_tube_cut_b2026.py`).
- Fixed random `seed`, wall-clock `time_limit_s`, and identical discretization (`dt` / grid / kerf / tolerance) between solver and independent validator.
- Disk artifact pointers (`outputs/<slug>-solution.json`, `outputs/<slug>-validate.json`) — never cite unpersisted console numbers.

## 2. Cutting, Packing & Multi-Batch Rolling Evaluation

When evaluating cutting-stock, 3D tube co-cut nesting, or bin-packing solutions:
1. **Material Conservation**: Verify `sum(part_lengths) + kerf_loss - verified_cocut_gain + remnant == stock_length` for every active bar/bin.
2. **Co-Cut Geometry Sanity**: Co-cut overlap gain must be strictly non-negative and computed from real end-face geometry (`tools/solve_tube_cut_b2026.py`), never double-counted across adjacent pairs.
3. **Cross-Batch Remnant Ledger**: Track `Inventory(t) = Inventory(t-1) + reusable_remnants(t) - consumed_remnants(t) >= 0`; never consume a remnant shorter than the minimum usable threshold or before the batch that created it.
4. **Lower-Bound Audit**: Always compute a clean analytical lower bound (e.g., total net length / max stock length, or area bound `ceil(cells / max_piece_area)`) and report `optimality_gap` honestly.

## 3. Sensitivity & Ablation Discipline

- Vary one operational parameter at a time (e.g., kerf width, stock length mix, time limit, LNS window size, TOU tariff spread, or forecast error) and re-run both solver and validator on each point.
- Keep `proven_optimal=False` whenever a heuristic, LNS repair, or time-limited MILP/CP-SAT run terminates before proving optimality.
- Never extrapolate or interpolate unrun table cells in paper prose.

## 4. Anti-Patterns (Forbidden)

- Do not claim "global optimal" from a feasible heuristic or a time-limited solver.
- Do not mix different tolerance/discretization grids between solver and validator.
- Do not copy historical objective numbers from lessons or literature as live run results.
