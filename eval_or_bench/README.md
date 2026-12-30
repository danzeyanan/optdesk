# OptDesk Benchmark & Evaluation Suite

Deterministic benchmarking suite evaluating `solve_dispatch` -> `validate_solution` on public operations research datasets, independent of LLM output.

## Contents

- **`raw_tsp/`**: Authentic TSPLIB source files (`burma14`, `ulysses16`, `gr17`, `bayg29`, `swiss42`, `att48`, `eil51`, `kroA100`). Converted JSON fixtures live under `fixtures/benchmarks/`.
- **`tsplib_converter.py`**: Converts `.tsp` files into `ProblemSchema`-compliant fixtures (defaults to `fixtures/benchmarks/`).
- **`contract_probe.py`**: Fast contract probe on small fixtures and `burma14` (<2s).
- **`run_full_benchmark.py`**: Runs all 8 TSPLIB instances and writes `results/summary.{json,md}` (gitignored).
- **`run_cvrp_baseline.py`**: Offline CVRPLIB `A-n32-k5` baseline runner.
- **`run_tube_synthetic_benchmark.py`**: Synthetic benchmark runner for tube cutting optimization.

## Commands

```bash
# Via unified CLI
./optdesk.sh bench

# Direct invocation
python eval_or_bench/contract_probe.py
python eval_or_bench/run_full_benchmark.py
python eval_or_bench/run_cvrp_baseline.py
python eval_or_bench/run_tube_synthetic_benchmark.py
```

Gap formula: `(solver_obj - published_optimal) / published_optimal * 100%`. All metrics are recomputed independently by `tools/validate_solution.py`.
