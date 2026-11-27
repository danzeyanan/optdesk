# MILP Formulation Tips & Infeasibility / IIS Debugging

- kind: paper-note
- title: MILP formulation tips & infeasibility / IIS debugging for LLM modelers
- source: curated
- domain: general_or

## Formulation Best Practices

- **Index sets first**: explicitly define sets ($I, J, T$), parameters (data), and decision variables before writing constraints.
- **Tight Big-$M$**: never use arbitrary `1e9` for Big-$M$ (causes numerical instability and weak LP relaxations). Derive data-dependent tight bounds $M_i = \text{ub}_i - \text{lb}_i$, or use indicator constraints / CP-SAT `OnlyEnforceIf`.
- **Linearize products**: replace binary $\times$ continuous ($y \cdot x$) via McCormick envelopes ($z \le M y, z \le x, z \ge x - M(1-y), z \ge 0$).
- **Symmetry breaking**: add lexicographic ordering ($y_1 \ge y_2 \ge \dots$) for identical machines/bins/vehicles.
- **Document units**: keep time (min vs hr), energy (kW vs kWh), and currency consistent across every constraint.

## Debugging Infeasible MILPs (IIS / Conflict Refinement)

1. **Check LP relaxation**: distinguish continuous infeasibility from integrality infeasibility.
2. **Elastic relaxation (IIS proxy)**: add penalty slacks $s_r \ge 0$ to constraints and minimize $\sum s_r$; constraints with $s_r^* > 0$ form the conflict set (Irreducible Inconsistent Subsystem / IIS).
3. **Bounds & scaling audit**: check for `lb > ub`, conflicting equality constraints, or coefficient ranges $> 10^6$.

## OptDesk Discipline

Schema carries structure and clean data pointers; solver tools (`tools/solve_*.py`) own the MIP/CP-SAT execution, and `tools/validate_solution.py` independently verifies every constraint.
