# OptDesk CLI Reference (`OPTDESK.md`)

Primary UI launcher: `./START.sh` (Windows: `START.bat`).
Unified CLI dispatcher: `./optdesk.sh` (Windows: `optdesk.bat`).

## Common Commands

| Command | Description |
| :--- | :--- |
| `./START.sh` / `START.bat` | Launch Web Studio & Watch drawer on `http://127.0.0.1:8765` |
| `./optdesk.sh setup` | Create/check `.venv`, install dependencies, install demo seed, run doctor |
| `./optdesk.sh doctor` | Check Python, core imports, solvers, frontend assets, workdir, and `.env` |
| `./optdesk.sh bench` | Run `eval_or_bench/contract_probe.py` and `run_full_benchmark.py` |
| `./optdesk.sh demo-m0` | Run the M0 shortest-path demo pipeline (`--slug m0`) |
| `./optdesk.sh tube-solve` | Run the tube-cutting solver through `solve_dispatch` |
| `./optdesk.sh polyomino-solve` | Run the CP-SAT polyomino cover solver |
| `./optdesk.sh polyomino-q3` | Run the multi-objective polyomino layout solver |
| `./optdesk.sh microgrid-solve` | Run the microgrid dispatch solver |
| `./optdesk.sh routing-solve` | Run the OR-Tools routing solver |
| `./optdesk.sh validate` | Run `tools/validate_solution.py` independently |
| `./optdesk.sh pack-release` | Build release archive in `dist/` |

## Workflow Examples

```bash
# 1. Start Web Studio (custom port and slug)
./START.sh 8765 live-btube

# 2. Direct solver dispatch and validation
./optdesk.sh routing-solve shortest_path
./optdesk.sh polyomino-solve polyomino_b_q1
./optdesk.sh polyomino-q3 --rows 12 --cols 11 --time-limit-s 10
./optdesk.sh validate --problem-id tube_cut_b2026 --solution demo/seed/live-btube/outputs/live-btube-solution.json

# 3. Knowledge base sync and lexical retrieval
./optdesk.sh knowledge-sync
./optdesk.sh knowledge-retrieve --query "polyomino CP-SAT" --topk 5

# 4. Run pipeline headlessly or resume
./optdesk.sh run --problem-id shortest_path --solve-mode networkx --slug demo-sp --fresh
./optdesk.sh resume --thread-id demo-sp
```

## Notes

- Core runtime dependencies are in `requirements.txt`; extended solvers, plotting, and optional image OCR live in `requirements-optional.txt`.
- Development tests (`test_*.py`, `conftest.py`) are gitignored and kept local only; `./optdesk.sh test` runs them automatically if present.
