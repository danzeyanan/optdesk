# Lesson: les_run_thick-research-sp

- kind: lesson
- source_path: knowledge/lessons/les_run_thick-research-sp.json
- problem_class: shortest_path
- schema: optdesk.lesson.v1

## Summary

Promoted method from run `thick-research-sp` class=shortest_path mode=networkx: validate OK via exact Dijkstra.

## Key decisions

- solve_mode_used=networkx
- problem_class=shortest_path
- preferred_solve_mode=networkx
- schema_field source, target, weight_key present
- schema must not carry path/tour/routes/objective as answers
- retrieval mode=hybrid (bilingual lexical FTS5 + BM25 + seed graph)
- validate must independently recompute objective

## Pitfalls

- Use deterministic solvers (networkx/cpsat/highs/ortools); never invent LLM optima
- Switch to Bellman-Ford if negative edge weights appear (without negative cycles)
- Do not invent objective/path in prose or skill text

## Tags

shortest_path, promoted, method_skill, validate_ok, networkx

## Authority

Process memory only. **Not** numeric authority. Optima only from solve+validate.
RAG holds a **searchable copy**; this is not a substitute for L0 solution JSON.
