# Knowledge, Retrieval & Process Memory Specification

Scope: offline corpus retrieval and cross-run process memory. Problem-statement OCR and profiling are specified in [problem-intake.md](./problem-intake.md).

## Retrieval Pipeline (`knowledge_svc/`)

```text
knowledge/skills + knowledge/corpus
  -> chunking (knowledge_svc/ingest.py)
  -> three lexical channels:
       1. BM25 exact terms + CJK bigrams (weight 1.0)
       2. BM25 bilingual query expansion (weight 0.7)
       3. SQLite FTS5 disk-backed index (weight 0.8)
  -> RRF fusion (knowledge_svc/rrf_fuse.py)
  -> preflight knowledge pack (notes/<slug>-retrieval.json)
```

No embedding model or vector database is required. `knowledge_mode=hybrid` and `knowledge_mode=lexical` share this deterministic lexical engine; `knowledge_mode=seed` queries `knowledge/seed_graph/or_domain_seed.json`; `knowledge_mode=off` skips retrieval.

## Knowledge Assets

- **Skill Packs**: 25 `SKILL.md` directories under `knowledge/skills/` plus `knowledge/skills/or-problems.md`.
- **Export Allowlist**: `knowledge/export_allowlist.txt` controls corpus export via `./optdesk.sh knowledge-sync`.
- **Indexes (gitignored)**: `knowledge/bm25/`, `knowledge/fts/`, `knowledge/chunks/*.jsonl`.

## Process Memory Rules (`optdesk/process_memory.py`)

Memory priority (high to low): **Skill packs > L0 disk artifacts (`outputs/`, `notes/`, `papers/`) > L1 SQLite checkpoint > stripped lessons (`memory/lessons/`)**.

- Lessons record modeling patterns, solver selection, and repaired error patterns only.
- Authoritative numeric fields (`objective`, `tour`, `routes`, `optimal`, `proven_optimal`) are stripped before persistence (`strip_forbidden`) so memory can never leak fake answers across problems.
- Optional Cognee / MinerU cloud clients (`knowledge_svc/cognee_client.py`, `mineru_client.py`) are strictly off-path helpers, never required dependencies.

## Commands

```bash
./optdesk.sh knowledge-sync
./optdesk.sh knowledge-retrieve --query "polyomino CP-SAT" --topk 5
python scripts/knowledge_smoke.py --step all
```
