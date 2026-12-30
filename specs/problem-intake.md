# Problem Intake Specification

Scope: importing user problem directories/files, extracting structured text and tables, running deterministic data profiling, and enforcing forbidden-answer checks before modeling.

## Supported Inputs

- **Statements**: `.md`, `.txt`, `.pdf` (`pypdf` / `pypdfium2`), `.docx` (`python-docx`).
- **Datasets**: `.csv`, `.tsv`, `.json`, `.xlsx` (`openpyxl`), `.tsp`, `.sm`, `.col`.
- **Optional Image OCR**: `rapidocr-onnxruntime` + `opencv-python-headless` (from `requirements-optional.txt`) when configured.

## Pipeline Modules

| Module | Responsibility |
| :--- | :--- |
| `tools/intake_assets.py` | Safe text and spreadsheet profiling (sheet names, columns, sample rows; zero binary ZIP dumps) |
| `tools/intake_ocr.py` | Multi-source OCR orchestration and metadata validation |
| `tools/intake_parse.py` | Structured brief and `intake.json` generation |
| `tools/gate_intake.py` | Hard gate scanning for forbidden answer keys and missing metadata |
| `optdesk/studio_analyzer.py` | Workdir inbox profiling and optional LLM diagnosis |
| `optdesk/intake_discover.py` | Automatic problem-file discovery under `inbox/<slug>/` |

## Truth & Fail-Closed Rules

1. **No Forbidden Answer Keys**: `intake.json` recursively rejects `objective`, `optimal`, `objective_value`, `optima`, `optimal_value`, `optimal_cost`, `proven_optimal`, `best_cost`, `best_objective`, `tour`, `routes`, and `path`.
2. **No Silent Fixture Binding**: Free-form text or generic attachment names (e.g. `附件1.xlsx`) must never silently bind a golden fixture `problem_id` (`shortest_path`, `microgrid_dispatch`, etc.).
3. **Unregistered or Data-less Cases**: When no structured dataset or registered solver exists, Studio returns `BLOCKED` with `objective: null` instead of fabricating a result.
4. **Workspace Isolation**: Uploaded files are stored under `<OPTDESK_WORKDIR>/inbox/<slug>/` (gitignored); path traversal outside the case directory is rejected.
5. **No Truncation**: Intake preserves multi-subproblem statements intact so later questions (`Q2..Qn`) are not lost.
