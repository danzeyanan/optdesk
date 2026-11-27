# How Agents Should Use Retrieval (`retrieval.json`)

- kind: paper-note
- title: How agents should use retrieval (retrieval.json)
- source: curated
- domain: general_or

## Artifact

`notes/<slug>-retrieval.json` produced by `knowledge_svc.retrieve` when `knowledge_mode` is `seed` or `hybrid`.

## Practice

1. Open the retrieval JSON path from the stage brief.
2. Prefer hits with verifiable `source_path` under `knowledge/corpus/`.
3. Cite method pointers and DOIs using chunk IDs / source paths.
4. Never copy a number from a retrieved chunk as a proven optimum for the active problem instance.

## Modes

- `off`: no retrieval required.
- `seed`: domain seed graph facts (`knowledge/seed_graph/or_domain_seed.json`).
- `hybrid`: zero-embedding SQLite FTS5 (`porter unicode61`, 3x title weight) + bilingual ZH→EN query expansion over `knowledge/corpus/` merged with seed facts.
