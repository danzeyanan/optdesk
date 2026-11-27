# LangGraph Stage Map for OptDesk (v1.0 Architecture)

- kind: paper-note
- title: LangGraph stage map for OptDesk (v1.0 architecture)
- source: curated product architecture
- domain: general_or

## Flow

`preflight (0-token)` → `retrieve (FTS5)` → `or_analyst` → `or_modeler` → `gate_schema` → `solve` → `gate_validate` → `or_writer` → `or_reviewer` (+ deterministic R1/R2 gates)

## Ownership

- **LangGraph (`optdesk/graph_product.py`)**: deterministic control plane, stage routing, retries, and `DomainCartridge` mounting.
- **4 LLM Specialists (`optdesk/agents/`)**: `or_analyst`, `or_modeler`, `or_writer`, `or_reviewer` running in isolated contexts via file handoffs (`notes/`, `outputs/`, `papers/`).
- **Deterministic Tools (`tools/`)**: numeric truth (`tools/solve_*.py` + `tools/validate_solution.py`).

Retrieval strengthens modeling and literature grounding; it never replaces solver execution or validation.
