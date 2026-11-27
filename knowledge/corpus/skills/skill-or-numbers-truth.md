# Skill export: or-numbers-truth

- kind: skill
- source_path: knowledge/skills/or-numbers-truth/SKILL.md
- note: RAG **copy** for hybrid retrieve.

---

---
name: or-numbers-truth
description: OptDesk numbers law — objective/path/tour/routes only from solve+validate; never invent optima in prose, memory, or skills.
---

# Numbers Truth (Non-Negotiable)

1. `objective`, path, tour, routes, schedules, and `proven_optimal` come **only** from `tools/solve_*` JSON + `tools/validate_solution.py` (or a physically isolated `outputs/<slug>-custom-validate.py`).
2. Never invent or vote on numeric optima in research notes, explanations, academic papers, memory lessons, or skills.
3. Whenever a number is cited, point to the verified solution JSON and validation report on disk.
4. Schema/model stage: **never** embed solution-shaped keys (`objective`, `tour`, `routes`, `path`).
5. Memory/lessons record **process and pitfalls only**; never treat remembered numbers as authority.
6. Never claim "global optimal" when `proven_optimal == False` or `status == "FEASIBLE"`.

## Verification Commands

```bash
.venv/bin/python tools/solve_dispatch.py <problem_id> --mode <mode>
.venv/bin/python tools/validate_solution.py --problem-id <id> --solution <path>
```
