# CORPUS layout (OptDesk Knowledge Base)

**Status:** living inventory · audited & modernized for OptDesk v1.0 (zero-embedding SQLite FTS5 + bilingual ZH→EN query expansion)

| Path | Role | Count |
|------|------|-------|
| `knowledge/corpus/*.md` | Core curated anchor notes (Dijkstra, CVRP, README) | **3** |
| `knowledge/corpus/papers/*.md` | Curated OR method notes + 20 domain literature slices + top-500 catalog | **74** |
| `knowledge/corpus/papers/lit_abs/` | Literature abstracts + modeling sketches (top-200 OR papers) | **201** |
| `knowledge/corpus/papers/lit/` | Unique bibliography notes (deduplicated against `lit_abs/`) | **26** |
| `knowledge/corpus/papers/_from_mineru/` | Clean OR PDF fulltext extracts + minimal eval fixtures | **90** |
| `knowledge/corpus/skills/` | Allowlisted skill **search copies** (`export_allowlist.txt`) | **19** (after export) |
| `knowledge/corpus/lessons/` | Lesson search copies (`optdesk.lesson.v1`) | **5+** (after export) |
| `knowledge/lessons/*.json` | Canonical process lessons (`optdesk.lesson.v1`) | tracked seeds |
| `knowledge/or_papers_top500.json` | Top-500 OR bibliography metadata for `knowledge_pack.py` (not fulltext) | 500 entries |
| `knowledge/export_allowlist.txt` | Allowlist of skills exported into FTS5 RAG | 19 skills |

## Rules

1. RAG provides **OR modeling & literature hints** for `or_analyst` / `or_modeler` / `or_writer` — never authoritative optima.
2. Never place `solution.json`, optimal objectives, or solved routes/tours into the corpus.
3. Default retrieval mode is `hybrid` (zero-embedding SQLite FTS5 `porter unicode61` with 3x title weight + bilingual ZH→EN expansion + seed graph facts).
4. Runtime index lives at `knowledge/fts/chunks_fts.db`; per-case retrieval outputs go to `notes/<slug>-retrieval.json`.

## Rebuild & Verify

```bash
.venv/bin/python scripts/export_agent_knowledge_corpus.py --clear-exports
.venv/bin/python -m knowledge_svc.ingest --clear
.venv/bin/python scripts/knowledge_eval.py --strict-theme
```

## Not in git (optional local)

- `knowledge/inbox_pdf/` large raw PDFs
- `knowledge/chunks/*.jsonl` runtime chunk cache
- `knowledge/fts/chunks_fts.db` SQLite FTS5 index (rebuilt deterministically)
