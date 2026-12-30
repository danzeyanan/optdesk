# OptDesk Specifications Index (`specs/`)

Living technical specifications for OptDesk (`v1.1.2`). When code and specs diverge, executable code and independent validation output (`Numbers Truth`) take precedence and the affected spec must be updated.

## Specification Map

| Spec | Scope |
| :--- | :--- |
| [architecture.md](./architecture.md) | Core architecture, module boundaries, and runtime stack |
| [control-plane.md](./control-plane.md) | LangGraph state machine, retry ceilings, field ownership, and strategy-only `human_steer` |
| [solvers-and-validate.md](./solvers-and-validate.md) | Dispatch seam, solver catalog, envelope honesty rules, and independent validators |
| [multi-agent.md](./multi-agent.md) | Four isolated specialist agents and 11+1 `DomainCartridge` registry |
| [contracts.md](./contracts.md) | JSON contracts (`intake`, `problem_schema`, `solution`, `validate_report`, `chunk`, `retrieval_hit`) |
| [problem-intake.md](./problem-intake.md) | Drag-and-drop import, PDF/DOCX/XLSX extraction, OCR, and data profiling |
| [process-visibility.md](./process-visibility.md) | Watch snapshot schema, SSE streaming, and Studio Watch drawer |
| [knowledge-and-retrieval.md](./knowledge-and-retrieval.md) | Bilingual lexical RAG (BM25 + SQLite FTS5), skill packs, and process memory |
| [paper-and-review.md](./paper-and-review.md) | Six-chapter paper pipeline, truth tables, and R1/R2/claim gates |

## Precedence

1. Executable source code + independent validation output (`tools/validate_solution.py`)
2. Active specifications under `specs/`
3. Repository rules in `AGENTS.md`
4. User documentation under `docs/`
