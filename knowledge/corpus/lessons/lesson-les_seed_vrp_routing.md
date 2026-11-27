# Lesson: les_seed_vrp_routing

- kind: lesson
- source_path: knowledge/lessons/les_seed_vrp_routing.json
- problem_class: vrp
- schema: optdesk.lesson.v1

## Summary

VRP/CVRPTW product path: OR-Tools Routing or PyVRP (HGS) for feasible multi-vehicle solutions; claim ladder stays non-proven; validate capacity and time windows.

## Key decisions

- default mode=ortools (or pyvrp for SOTA HGS CVRP/VRPTW/MDVRP)
- schema must include capacity / vehicle / demand fields when needed
- paper wording: feasible + independently recomputed, never global optimum

## Pitfalls

- Missing distance_matrix or capacity often fails validate
- Do not upgrade Routing or PyVRP feasible solutions to MIP proven optimal in prose

## Tags

vrp, ortools, pyvrp, routing, seed

## Authority

Process memory only. **Not** numeric authority. Optima only from solve+validate.
RAG holds a **searchable copy**; this is not a substitute for L0 solution JSON.
