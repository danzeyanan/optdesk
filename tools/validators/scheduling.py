"""Independent validators for scheduling problems (JSSP, RCPSP, Staff Rostering)."""
from __future__ import annotations

import math
from typing import Any

import numpy as np

EPS = 1e-4


def validate_jssp(problem_id: str, sol: dict[str, Any]) -> list[dict[str, Any]]:
    """Validate Job Shop Scheduling: precedence, no-overlap, makespan."""
    checks: list[dict[str, Any]] = []

    tasks = sol.get("schedule") or []
    if not isinstance(tasks, list) or not tasks:
        checks.append({"name": "schedule_presence", "ok": False, "detail": "Empty or missing schedule"})
        return checks

    # 1. Check task durations: duration == end - start
    duration_ok = True
    for t in tasks:
        if t.get("end", 0) - t.get("start", 0) != t.get("duration", 0):
            duration_ok = False
            break
    checks.append({"name": "task_duration_consistency", "ok": duration_ok})

    # 2. Check job precedence: within each job, task k starts after task k-1 ends
    jobs: dict[int, list[dict[str, Any]]] = {}
    for t in tasks:
        j_id = t.get("job_id", t.get("job", 0))
        jobs.setdefault(j_id, []).append(t)

    precedence_ok = True
    for j_id, j_tasks in jobs.items():
        # sort by task_id / task
        j_tasks_sorted = sorted(j_tasks, key=lambda x: x.get("task_id", x.get("task", 0)))
        for a, b in zip(j_tasks_sorted, j_tasks_sorted[1:]):
            if b.get("start", 0) < a.get("end", 0):
                precedence_ok = False
                break
        if not precedence_ok:
            break
    checks.append({"name": "job_precedence", "ok": precedence_ok})

    # 3. Check machine disjunctive constraint (no overlap)
    machines: dict[int, list[dict[str, Any]]] = {}
    for t in tasks:
        m_id = t.get("machine_id", t.get("machine", 0))
        machines.setdefault(m_id, []).append(t)

    no_overlap = True
    for m_id, m_tasks in machines.items():
        m_sorted = sorted(m_tasks, key=lambda x: x.get("start", 0))
        for a, b in zip(m_sorted, m_sorted[1:]):
            if b.get("start", 0) < a.get("end", 0):
                no_overlap = False
                break
        if not no_overlap:
            break
    checks.append({"name": "machine_no_overlap", "ok": no_overlap})

    # 4. Check makespan equals max end time
    recomputed_makespan = max((t.get("end", 0) for t in tasks), default=0)
    expected_obj = sol.get("objective", sol.get("makespan"))
    try:
        makespan_ok = math.isclose(
            recomputed_makespan, float(expected_obj), rel_tol=1e-9, abs_tol=1e-6
        )
    except (TypeError, ValueError):
        makespan_ok = False
    checks.append({
        "name": "makespan_objective_match",
        "ok": makespan_ok,
        "expected": expected_obj,
        "got": recomputed_makespan,
    })

    # 5. Setup-time consistency (换模时延): when a setup schedule is present,
    #    every consecutive pair on a machine must respect start >= prev_end + setup.
    setup = sol.get("setup")
    if setup not in (None, "none"):
        # group by machine, ordered by start
        by_machine: dict[int, list[dict[str, Any]]] = {}
        for t in tasks:
            by_machine.setdefault(t.get("machine_id", t.get("machine", 0)), []).append(t)

        setup_ok = True
        recomputed_total = 0
        for _m, m_tasks in by_machine.items():
            m_sorted = sorted(m_tasks, key=lambda x: x.get("start", 0))
            for a, b in zip(m_sorted, m_sorted[1:]):
                if isinstance(setup, int):
                    dur = setup
                else:
                    dur = setup.get((a.get("op"), b.get("op")), 0)
                if dur:
                    recomputed_total += dur
                    if b.get("start", 0) < a.get("end", 0) + dur:
                        setup_ok = False
        checks.append({"name": "setup_time_respected", "ok": setup_ok})

        if "total_setup_time" in sol:
            checks.append({
                "name": "total_setup_time_match",
                "ok": recomputed_total == sol.get("total_setup_time"),
                "expected": sol.get("total_setup_time"),
                "got": recomputed_total,
            })

    return checks


def validate_staff_rostering(problem_id: str, sol: dict[str, Any]) -> list[dict[str, Any]]:
    """Validate Staff Rostering: coverage, one-shift, night-rest, consecutive limit.

    Recomputes everything from the envelope ``roster`` and ``shift_demands``
    (Numbers Truth — no solver is re-run).
    """
    checks: list[dict[str, Any]] = []

    roster = sol.get("roster") or {}
    shift_demands = sol.get("shift_demands") or []
    max_consec = int(sol.get("max_consecutive_days", 5))
    num_days = int(sol.get("num_days", len(shift_demands)))
    working_shifts = ["Morning", "Afternoon", "Night"]

    if not isinstance(roster, dict) or not roster:
        checks.append({"name": "roster_presence", "ok": False, "detail": "roster empty or missing"})
        return checks

    # 1. roster_daily_coverage: for every day and working shift, the number of
    #    assigned staff >= the required demand.
    coverage_ok = True
    coverage_detail: str | None = None
    for d in range(num_days):
        demand = shift_demands[d] if d < len(shift_demands) else {}
        for s in working_shifts:
            need = demand.get(s, 0)
            if need <= 0:
                continue
            assigned = sum(
                1 for emp_schedule in roster.values()
                if emp_schedule[d] == s
            )
            if assigned < need:
                coverage_ok = False
                coverage_detail = f"day {d} {s}: assigned {assigned} < demand {need}"
                break
        if not coverage_ok:
            break
    checks.append({"name": "roster_daily_coverage", "ok": coverage_ok,
                   "detail": coverage_detail})

    # 2. roster_one_shift_per_day: each employee has exactly one shift per day.
    one_shift_ok = True
    one_shift_detail: str | None = None
    for emp, schedule in roster.items():
        if len(schedule) != num_days:
            one_shift_ok = False
            one_shift_detail = f"{emp}: {len(schedule)} entries, expected {num_days}"
            break
    checks.append({"name": "roster_one_shift_per_day", "ok": one_shift_ok,
                   "detail": one_shift_detail})

    # 3. roster_night_shift_rest: Night on day d → not Morning on day d+1.
    night_rest_ok = True
    night_rest_detail: str | None = None
    for emp, schedule in roster.items():
        for d in range(num_days - 1):
            if schedule[d] == "Night" and schedule[d + 1] == "Morning":
                night_rest_ok = False
                night_rest_detail = f"{emp}: Night on day {d} followed by Morning on day {d+1}"
                break
        if not night_rest_ok:
            break
    checks.append({"name": "roster_night_shift_rest", "ok": night_rest_ok,
                   "detail": night_rest_detail})

    # 4. roster_consecutive_days_limit: no employee works > max_consec days in a row.
    consecutive_ok = True
    consecutive_detail: str | None = None
    for emp, schedule in roster.items():
        run = 0
        for d in range(num_days):
            if schedule[d] in working_shifts:
                run += 1
                if run > max_consec:
                    consecutive_ok = False
                    consecutive_detail = f"{emp}: {run} consecutive workdays ending day {d} > {max_consec}"
                    break
            else:
                run = 0
        if not consecutive_ok:
            break
    checks.append({"name": "roster_consecutive_days_limit", "ok": consecutive_ok,
                   "detail": consecutive_detail})

    return checks


def _precedence_pair(pair: Any) -> tuple[int, int] | None:
    """Normalize a precedence entry to (u, v); accepts dict or [u, v]."""
    try:
        if isinstance(pair, dict):
            u = int(pair.get("u", pair.get("from")))
            v = int(pair.get("v", pair.get("to")))
        else:
            u, v = int(pair[0]), int(pair[1])
        return u, v
    except (TypeError, ValueError, KeyError, IndexError):
        return None


def validate_rcpsp(problem_id: str, sol: dict[str, Any]) -> list[dict[str, Any]]:
    """Validate RCPSP: precedence, renewable capacity per time slot, makespan.

    Recomputes everything from the envelope (schedule, precedences,
    resource_capacities) — Numbers Truth, no solver is re-run.
    """
    checks: list[dict[str, Any]] = []

    schedule = sol.get("schedule") or []
    if not isinstance(schedule, list) or not schedule:
        checks.append({"name": "schedule_presence", "ok": False,
                       "detail": "empty or missing schedule"})
        return checks

    starts: dict[int, int] = {}
    ends: dict[int, int] = {}
    demands: dict[int, list[int]] = {}
    for e in schedule:
        aid = int(e["activity_id"])
        starts[aid] = int(e["start"])
        ends[aid] = int(e["end"])
        demands[aid] = [int(d) for d in (e.get("demands") or [])]

    # 1. Duration consistency: end - start == duration for every activity.
    dur_ok = all(ends[a] - starts[a] == int(e["duration"]) for e in schedule
                 for a in [int(e["activity_id"])])
    checks.append({"name": "rcpsp_duration_consistency", "ok": dur_ok})

    # 2. Schedule completeness: ids cover 0..num_activities-1.
    n_expected = int(sol.get("num_activities", len(schedule)))
    ids_ok = sorted(starts) == list(range(n_expected))
    checks.append({"name": "rcpsp_schedule_completeness", "ok": ids_ok,
                   "expected": n_expected, "got": len(starts)})

    # 3. Precedences: start[v] >= end[u] for every (u, v) pair.
    prec_ok = True
    prec_detail: str | None = None
    for pair in sol.get("precedences") or []:
        uv = _precedence_pair(pair)
        if uv is None:
            prec_ok = False
            prec_detail = f"bad precedence entry: {pair!r}"
            break
        u, v = uv
        if u not in ends or v not in starts:
            prec_ok = False
            prec_detail = f"precedence {u}->{v} references unknown activity"
            break
        if starts[v] < ends[u]:
            prec_ok = False
            prec_detail = f"start[{v}]={starts[v]} < end[{u}]={ends[u]}"
            break
    checks.append({"name": "rcpsp_precedence_respected", "ok": prec_ok,
                   "detail": prec_detail})

    # 4. Renewable capacities at each integer time slot t.
    caps_raw = sol.get("resource_capacities") or []
    caps = [int(c) for c in caps_raw]
    n_res = int(sol.get("num_resources", len(caps)))
    horizon = max(ends.values(), default=0)
    cap_ok = True
    cap_detail: str | None = None
    for t in range(horizon):
        for r in range(n_res):
            used = sum(
                demands[a][r] if r < len(demands[a]) else 0
                for a in starts
                if starts[a] <= t < ends[a]
            )
            cap = caps[r] if r < len(caps) else 0
            if used > cap:
                cap_ok = False
                cap_detail = f"t={t} R{r}: used {used} > capacity {cap}"
                break
        if not cap_ok:
            break
    checks.append({"name": "rcpsp_resource_capacities_respected", "ok": cap_ok,
                   "detail": cap_detail})

    # 5. Makespan: max(end) == makespan == objective.
    recomputed = max(ends.values(), default=0)
    makespan = sol.get("makespan")
    obj = sol.get("objective")
    ms_ok = recomputed == makespan == obj
    checks.append({"name": "rcpsp_makespan_matches_objective", "ok": ms_ok,
                   "expected": obj,
                   "got": recomputed})

    return checks
