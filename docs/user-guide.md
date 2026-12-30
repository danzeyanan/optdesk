# OptDesk User Guide

See [README.md](../README.md) for a quick overview, [OPTDESK.md](../OPTDESK.md) for CLI shortcuts, and [ARCHITECTURE.md](./ARCHITECTURE.md) for module boundaries.

## Core Concepts

- **`OPTDESK_HOME`**: Installation root containing code, solvers, skills, and benchmark fixtures.
- **`OPTDESK_WORKDIR`**: Runtime workspace for `inbox/`, `outputs/`, `notes/`, `papers/`, and `runs/`.
- **`slug`**: Case identifier shared across artifact filenames (`outputs/<slug>-solution.json`, etc.).
- **Numbers Truth**: All reported objectives and metrics come from solver execution plus independent recomputation in `tools/validate_solution.py`.

## Mode 1: Web Studio & Watch Drawer

Launch with `./START.sh` (Windows: `START.bat`), then open `http://127.0.0.1:8765`.

1. **Import Problem Files**: Drag and drop a problem directory or select files (`MD`, `PDF`, `DOCX`, `CSV`, `XLSX`, `JSON`).
2. **Choose Execution Mode**:
   - **Fast Mode** (default): Preflight profiling, solver/sandbox modeling, and independent validation (`skip_paper=True`).
   - **Deep Mode**: Adaptive 4-agent pipeline (`or_analyst`, `or_modeler`, `or_writer`, `or_reviewer`) with configurable evolution rounds (`3`, `5`, or `8`), truth-table rendering, paper drafting, and review.
3. **Inspect Live Process**: Toggle the built-in Watch drawer to inspect stages, agent logs, tool events, and disk artifacts over SSE.
4. **Export Artifacts**: Download `solution.json`, `validate.json`, analysis notes, or generated Markdown paper.

If no structured dataset or matching solver adapter exists, Studio honestly returns `BLOCKED` with `objective: null` instead of substituting a fixture answer.

## Mode 2: Headless CLI

```bash
# Exact shortest path and TSP via unified dispatcher
python tools/solve_dispatch.py shortest_path --mode networkx
python tools/solve_dispatch.py tsp_n8 --mode highs

# Validate an existing solution independently
python tools/validate_solution.py --problem-id tube_cut_b2026 --solution demo/seed/live-btube/outputs/live-btube-solution.json

# Run pipeline headlessly or resume from checkpoint
./optdesk.sh run --problem-id shortest_path --solve-mode networkx --slug demo-sp --fresh
./optdesk.sh resume --thread-id demo-sp
./optdesk.sh run --from-stage model --thread-id demo-sp --deep-rounds 5
```

## Mode 3: Reproducible Benchmarks

```bash
# Fast TSPLIB contract probe (<2s, offline)
python eval_or_bench/contract_probe.py

# Full 8-instance TSPLIB benchmark
./optdesk.sh bench

# Synthetic tube-cutting benchmark
./optdesk.sh tube-benchmark
```

## Workspace Artifacts

```text
outputs/
  <slug>-solution.json       # Standard solver JSON envelope
  <slug>-validate.json       # Independent recomputation report
  <slug>-data-profile.json   # Structural input profile
  <slug>-tables.md           # Pre-rendered verified Markdown tables
notes/
  <slug>-analyst.md          # Analysis notes
  <slug>-human-steer.json    # Optional strategy-only guidance (no answer keys)
papers/
  <slug>.md                  # Optional 6-chapter paper (when skip_paper=False)
runs/<slug>/
  stages/*.json              # Stage snapshots
  agent_logs/*.jsonl         # Per-agent execution traces
```

## Solver Summary

See [solver-stack.md](./solver-stack.md) for the full catalog of all 24 industrial OR solvers, `solve_mock.py`, `solve_dispatch.py`, `solve_envelope.py`, and `tools/or_kernels/`.

## Troubleshooting

1. **LLM API errors or timeouts**: Check `FLUXGATE_API_KEY`, `DEEPSEEK_API_KEY`, or `XFYUN_API_KEY` in `.env`, or run offline with `OPTDESK_LIVE_SUBAGENT=0`.
2. **Optional solver import error**: Install `pip install -r requirements-optional.txt`.
3. **Stale frontend assets**: Run `python optdesk/web/build.py --force` and hard-refresh the browser (`Ctrl+F5`).
