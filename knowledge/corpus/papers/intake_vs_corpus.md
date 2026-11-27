# Intake OCR vs Knowledge Corpus

- kind: paper-note
- title: Intake OCR vs knowledge corpus
- source: curated product law
- domain: general_or

| Aspect | Problem Intake | Knowledge Corpus RAG |
|--------|---------------|----------------------|
| Input | Case files / PDFs / tables for **this problem** | OR papers, method notes & skills for **OptDesk retrieval** |
| Path | Web Studio / `optdesk/studio_analyzer.py` | `knowledge/corpus/` + SQLite FTS5 `hybrid` |
| Parser | Deterministic data profiler / OCR | MinerU / pypdf offline extract for corpus PDFs |
| Output | Preflight profile & intake JSON | `notes/<slug>-retrieval.json` |

Never dump problem-specific `solution.json` keys into the knowledge corpus.
