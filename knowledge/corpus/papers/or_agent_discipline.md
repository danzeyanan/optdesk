# OR Modeling Discipline for OptDesk Agents

- kind: paper-note
- title: OR modeling discipline for OptDesk agents
- source: curated
- domain: general_or

## 4-Agent Pipeline + Deterministic Gates

1. **`or_analyst`** — Reads deterministic preflight data profile + FTS5 retrieval hits, identifies mathematical class, selects `DomainCartridge` and complexity tier (`A` / `B` / `C`). No numeric optima claims without solver output.
2. **`or_modeler`** — Builds `schema.json` (forbidden: `objective`, `path`, `tour`, `routes`, `placements`), invokes registered solvers (`tools/solve_*.py`) or controlled Python MIP/CP-SAT scripts, tracks lower bounds & optimality gaps.
3. **Deterministic Validator (`tools/validate_solution.py`)** — Independently recomputes objective & feasibility from raw problem data (Numbers Truth authority).
4. **`or_writer` & `or_reviewer`** — Writes 6-chapter academic OR papers around verified truth tables and audits with deterministic R1/R2/Optimality-Claim gates.

## Knowledge Mode

- `seed` — domain seed graph (`knowledge/seed_graph/or_domain_seed.json`).
- `hybrid` — zero-embedding disk-backed SQLite FTS5 (`porter unicode61`, 3x title weight) + bilingual ZH→EN query expansion over `knowledge/corpus/` + seed facts.
- Retrieval artifact: `notes/<slug>-retrieval.json`.

## Memory vs Skill vs RAG

- **Skill (`knowledge/skills/`)** — executable procedure loaded on demand.
- **Lesson (`knowledge/lessons/`)** — process memory (`optdesk.lesson.v1`); never authoritative numbers.
- **RAG (`knowledge/corpus/`)** — runtime reference corpus (curated notes, OR papers, allowlisted skill/lesson search copies).

## Forbidden

- Inventing optima in prose or claiming "global optimal" when `proven_optimal == False`.
- Dumping `solution.json` into the knowledge corpus.
- Claiming RAG fine-tunes model weights.
