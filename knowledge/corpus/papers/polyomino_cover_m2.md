# Polyomino Cover — Agent Briefing

- kind: paper-note
- title: Polyomino cover — agent briefing
- source: curated
- domain: polyomino_cover

## Modeling

- `problem_class`: `polyomino_cover` (aliases: `polyomino`, `poly`, `tiling_cover`).
- Schema: board / rows+cols / pieces — **no** `objective`, `placements`, or solution-shaped keys.
- Product solvers: `tools/solve_polyomino.py` and `tools/solve_polyomino_q3.py` (OR-Tools CP-SAT exact cover & placement modeling).

## Numbers Truth

- Never state placement counts or board cover optima in prose without running `tools/solve_polyomino*.py` and verifying via `tools/validate_solution.py`.
- Distinguish exact proven optima (`proven_optimal == True`) from time-limited feasible bounds.

## Pitfalls

- Add symmetry breaking (fix canonical orientation/anchor of the first piece) to reduce CP-SAT search space.
- Enforce connectivity constraints explicitly when required (`polyomino_connectivity.md`).

## See also

- Skills: `polyomino-cover`, `or-numbers-truth`, `or-solver-select`
