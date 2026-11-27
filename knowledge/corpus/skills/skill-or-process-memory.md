# Skill export: or-process-memory

- kind: skill
- source_path: knowledge/skills/or-process-memory/SKILL.md
- note: RAG **copy** for hybrid retrieve.

---

---
name: or-process-memory
description: Use OptDesk process memory — past solve process and key decisions via lessons retrieve/record; never numeric authority.
---

# Process Memory (≠ Skill)

- **Memory (`knowledge/lessons/*.json`)** = how a past problem class was solved + key pitfalls and modeling decisions.
- **Skill (`knowledge/skills/*/SKILL.md`)** = reusable OR methodology and solver playbooks.
- **Never** treat lesson numbers as authority; always compute and verify via `tools/solve_*` + `tools/validate_solution.py`.

## Auto Path (Product Pipeline)

The deterministic retrieve stage writes `notes/<slug>-lessons.json` and `notes/<slug>-lessons.md` via `optdesk.process_memory` (zero-embedding lexical matching).

## CLI

```bash
./optdesk.sh memory-search --query "VRP capacity" --class vrp
./optdesk.sh memory-record --slug <slug> --class <pc> --summary "..."
```

(On Windows, use `optdesk.bat` with the same arguments.)

## When Researching or Modeling

1. Read `notes/<slug>-lessons.md` if present.
2. Apply **process and constraint-check** tips only.
3. Never copy past objectives, routes, or schedules into schema, code, or paper prose as truth.
