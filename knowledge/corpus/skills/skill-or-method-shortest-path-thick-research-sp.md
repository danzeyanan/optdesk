# Skill export: or-method-shortest-path-thick-research-sp

- kind: skill
- source_path: knowledge/skills/or-method-shortest-path-thick-research-sp/SKILL.md
- note: RAG **copy** for hybrid retrieve.

---

---
name: or-method-shortest-path-thick-research-sp
description: Compressed OR method playbook for shortest_path (NetworkX Dijkstra exact track). Process checklist only — not numeric authority.
---

# Method Skill: `or-method-shortest-path-thick-research-sp`

> **Compressed process memory** (reusable playbook).
> **Not** L0 solution authority. Optima come strictly from `tools/solve_networkx.py` + `tools/validate_solution.py`.

## Provenance

- `source_run_slug`: `thick-research-sp`
- `problem_class`: `shortest_path`
- `solve_mode`: `networkx`
- `validate_ok`: `True`
- `knowledge_mode`: `hybrid` (bilingual lexical FTS5 + BM25 + seed graph)

## Compressed Playbook

- Use `solve_mode=networkx` (`tools/solve_networkx.py`) for non-negative edge weights (exact proven Dijkstra).
- Verify schema contains `source`, `target`, and `weight_key` fields.
- Never include answer-shaped keys (`path`, `tour`, `routes`, `objective`) in `schema.json`.
- Always run `tools/validate_solution.py` to independently recompute path cost and edge continuity.
- Cite retrieved `chunk_id`s from `notes/<slug>-retrieval.json` when documenting algorithm choice.

## Pitfalls

- Do not route shortest-path problems to heuristic VRP/Routing engines when an exact graph algorithm applies.
- If negative edge weights exist (without negative cycles), switch from Dijkstra to Bellman-Ford (`knowledge/corpus/papers/sp_bellman_ford_note.md`).
- Never invent or recall path lengths in prose or skill text.

## Reference Corpus

- `knowledge/corpus/papers/sp_bellman_ford_note.md`

## Authority

- Skill = reusable process checklist.
- Lesson JSON (`knowledge/lessons/les_run_thick-research-sp.json`) = searchable process memory.
- Verified numbers live exclusively in `outputs/<slug>-solution.json` and `outputs/<slug>-validate.json`.
