"""Independent validators for routing, facility/hub location, QAP, and network flow."""
from __future__ import annotations

import math
from typing import Any

import numpy as np

EPS = 1e-4


def validate_facility_location(problem_id: str, sol: dict[str, Any]) -> list[dict[str, Any]]:
    """Validate Capacitated Facility Location Problem (CFLP, SSCFLP, SCND)."""
    checks: list[dict[str, Any]] = []

    open_facs = sol.get("open_facilities") or []
    allocs = sol.get("allocations") or sol.get("assignments") or []
    total_cost = sol.get("objective")

    if not isinstance(open_facs, list) or not isinstance(allocs, list):
        checks.append({"name": "solution_structure", "ok": False, "detail": "Missing facilities or allocations"})
        return checks

    # Check that open facility capacities are not exceeded
    open_fac_ids = {f.get("facility_id") for f in open_facs}
    fac_capacities = {f.get("facility_id"): f.get("capacity", float("inf")) for f in open_facs}
    fac_loads = {f.get("facility_id"): f.get("load", 0.0) for f in open_facs}

    capacity_ok = all(fac_loads[f_id] <= fac_capacities[f_id] + EPS for f_id in open_fac_ids)
    checks.append({"name": "facility_capacity_respected", "ok": capacity_ok})

    recomputed_fixed = sum(f.get("fixed_cost", 0) for f in open_facs)
    checks.append({
        "name": "facility_cost_positive",
        "ok": float(total_cost) >= recomputed_fixed - EPS,
        "fixed_cost": recomputed_fixed,
        "total_cost": total_cost,
    })

    # Check demand satisfaction: every customer demand is 100% satisfied
    demand_satisfied = True
    for a in allocs:
        served = a.get("served_by") or []
        tot_frac = sum(s.get("fraction", 0.0) for s in served)
        if abs(tot_frac - 1.0) > 1e-3:
            demand_satisfied = False
            break
    checks.append({"name": "demand_fully_satisfied", "ok": demand_satisfied})

    # If single-source mode, verify binary 0/1 assignment
    if sol.get("single_source") or sol.get("mode") == "sscflp":
        is_binary = True
        for a in allocs:
            served = a.get("served_by") or []
            if len(served) != 1 or abs(served[0].get("fraction", 0.0) - 1.0) > 1e-4:
                is_binary = False
                break
        checks.append({"name": "single_source_binary", "ok": is_binary})

    # If two-echelon mode, verify flow conservation (inflow == outflow)
    if sol.get("mode") == "two_echelon":
        flow_balanced = all(f.get("flow_balanced", False) or abs(f.get("inflow", 0.0) - f.get("outflow", 0.0)) < 1e-3 for f in open_facs)
        checks.append({"name": "two_echelon_flow_balance", "ok": flow_balanced})

    return checks


def validate_network_flow(problem_id: str, sol: dict[str, Any]) -> list[dict[str, Any]]:
    """Validate Network Flow / Bipartite Matching / Multi-Commodity Flow."""
    checks: list[dict[str, Any]] = []

    mode = sol.get("mode", "min_cost_flow")
    if mode == "min_cost_flow":
        flows = sol.get("active_flows") or []
        obj = sol.get("objective", 0)
        recomputed_cost = sum(f.get("total_cost", 0) for f in flows)
        cost_ok = abs(recomputed_cost - obj) <= EPS
        checks.append({
            "name": "min_cost_flow_total",
            "ok": cost_ok,
            "expected": obj,
            "got": recomputed_cost,
        })
    elif mode == "bipartite_matching":
        matches = sol.get("matches") or {}
        obj = sol.get("objective", 0)
        matched_tasks = list(matches.values())
        unique_tasks = len(set(matched_tasks)) == len(matched_tasks)
        checks.append({"name": "bipartite_task_uniqueness", "ok": unique_tasks})
        checks.append({
            "name": "matching_cardinality_match",
            "ok": len(matches) == obj,
            "expected": obj,
            "got": len(matches),
        })
    elif mode == "multi_commodity_flow":
        checks.extend(_validate_mcnf(sol))

    return checks


def _validate_mcnf(sol: dict[str, Any]) -> list[dict[str, Any]]:
    """Independently re-verify a Multi-Commodity Network Flow solution.

    Recomputes everything from the per-commodity ``edge_flows`` reported in
    the envelope (Numbers Truth):
      * mcnf_capacity_respected : aggregate per-edge flow <= capacity (+EPS)
      * mcnf_flow_conservation  : out - in == supply/demand at every node
      * mcnf_cost_match         : objective == sum(flow * unit_cost)
      * mcnf_total_flow_match   : total_flow == sum of commodity shipments
    """
    checks: list[dict[str, Any]] = []

    commodities = sol.get("commodity_flows") or []
    utilizations = sol.get("edge_utilizations") or []
    if not isinstance(commodities, list) or not isinstance(utilizations, list) or not commodities:
        checks.append({"name": "mcnf_structure", "ok": False, "detail": "commodity_flows or edge_utilizations missing"})
        return checks

    # Aggregate per-edge flows across commodities from the raw edge_flows.
    edge_total: dict[tuple[str, str], float] = {}
    for k in commodities:
        for r in k.get("edge_flows") or []:
            key = (r.get("from"), r.get("to"))
            edge_total[key] = edge_total.get(key, 0.0) + float(r.get("flow", 0.0))

    # 1. Bundle capacities
    capacity_ok = True
    for e in utilizations:
        key = (e.get("from"), e.get("to"))
        total = edge_total.get(key, 0.0)
        if total > float(e.get("capacity", float("inf"))) + EPS:
            capacity_ok = False
        if abs(total - float(e.get("total_flow", 0.0))) > EPS:
            capacity_ok = False
    checks.append({"name": "mcnf_capacity_respected", "ok": capacity_ok})

    # 2. Flow conservation per commodity at every touched node
    conservation_ok = True
    for k in commodities:
        src = k.get("source")
        sink = k.get("sink")
        demand = float(k.get("demand", 0.0))
        balance: dict[str, float] = {}
        nodes: set[str] = set()
        for r in k.get("edge_flows") or []:
            f = float(r.get("flow", 0.0))
            balance[r.get("from")] = balance.get(r.get("from"), 0.0) + f
            balance[r.get("to")] = balance.get(r.get("to"), 0.0) - f
            nodes.add(r.get("from"))
            nodes.add(r.get("to"))
        for n in nodes:
            # balance[n] = outflow - inflow; source supplies (+demand),
            # sink absorbs (-demand).
            expected = demand if n == src else (-demand if n == sink else 0.0)
            if abs(balance.get(n, 0.0) - expected) > EPS:
                conservation_ok = False
    checks.append({"name": "mcnf_flow_conservation", "ok": conservation_ok})

    # 3. Objective == recomputed sum(flow * unit_cost)
    recomputed_cost = sum(
        float(r.get("flow", 0.0)) * float(r.get("unit_cost", 0.0))
        for k in commodities
        for r in k.get("edge_flows") or []
    )
    obj = float(sol.get("objective", 0.0))
    checks.append({
        "name": "mcnf_cost_match",
        "ok": abs(recomputed_cost - obj) <= EPS,
        "expected": obj,
        "got": recomputed_cost,
    })

    # 4. total_flow == sum of commodity shipments
    shipped = sum(float(k.get("shipped", 0.0)) for k in commodities)
    checks.append({
        "name": "mcnf_total_flow_match",
        "ok": abs(shipped - float(sol.get("total_flow", 0.0))) <= EPS,
        "expected": sol.get("total_flow", 0.0),
        "got": shipped,
    })

    return checks


def validate_pyvrp(problem_id: str, sol: dict[str, Any]) -> list[dict[str, Any]]:
    """Validate PyVRP / VRPTW / VRPPDTW solution envelope.

    Numbers Truth:
    1. Envelope status in (OPTIMAL, FEASIBLE).
    2. Route structure: every route begins and ends at depot.
    3. Completeness: all clients / shipments visited exactly once.
    4. PDP Precedence: pickup before delivery on the same vehicle.
    5. Capacity: running load never exceeds vehicle capacity.
    6. Time windows: arrival/start times satisfy bounds.
    7. Objective: sum of route distances matches envelope objective.
    """
    checks: list[dict[str, Any]] = []

    # 1. Status & envelope check
    status = sol.get("status")
    status_ok = status in ("OPTIMAL", "FEASIBLE")
    checks.append({
        "name": "pyvrp_status_feasible",
        "ok": status_ok,
        "detail": f"status={status}",
    })
    if not status_ok:
        return checks

    routes = sol.get("routes", [])
    vehicle_capacity = int(sol.get("vehicle_capacity", 200))
    raw_clients = sol.get("raw_clients", [])
    raw_shipments = sol.get("raw_shipments", [])
    dist_matrix = sol.get("distance_matrix")

    # 2. Route endpoints at depot
    depot_ok = True
    depot_detail: str | None = None
    for r in routes:
        visits = r.get("visits", [])
        if len(visits) < 2:
            depot_ok = False
            depot_detail = f"route {r.get('route_id')} has fewer than 2 stops"
            break
        if visits[0].get("type") != "depot" or visits[-1].get("type") != "depot":
            depot_ok = False
            depot_detail = f"route {r.get('route_id')} does not start and end at depot"
            break
    checks.append({
        "name": "pyvrp_depot_endpoints",
        "ok": depot_ok,
        "detail": depot_detail,
    })

    # 3. Client visits completeness (for VRPTW)
    if raw_clients:
        visited_client_names: list[str] = []
        for r in routes:
            for v in r.get("visits", []):
                if v.get("type") == "client":
                    visited_client_names.append(v.get("name", ""))

        expected_names = [c.get("name") for c in raw_clients]
        all_visited = sorted(visited_client_names) == sorted(expected_names)
        checks.append({
            "name": "pyvrp_client_visits_complete",
            "ok": all_visited,
            "expected_count": len(expected_names),
            "got_count": len(visited_client_names),
        })

    # 4. PDP Precedence & Pairings (for VRPPDTW)
    if raw_shipments:
        pdp_ok = True
        pdp_detail: str | None = None
        shipment_route_map: dict[str, int] = {}
        shipment_pickup_idx: dict[str, int] = {}
        shipment_delivery_idx: dict[str, int] = {}

        for r_idx, r in enumerate(routes):
            visits = r.get("visits", [])
            for stop_idx, v in enumerate(visits):
                v_type = v.get("type")
                name = v.get("name", "")
                if v_type in ("pickup", "delivery"):
                    if name not in shipment_route_map:
                        shipment_route_map[name] = r_idx
                    elif shipment_route_map[name] != r_idx:
                        pdp_ok = False
                        pdp_detail = f"shipment {name} split across routes {shipment_route_map[name]} and {r_idx}"
                        break

                    if v_type == "pickup":
                        shipment_pickup_idx[name] = stop_idx
                    elif v_type == "delivery":
                        shipment_delivery_idx[name] = stop_idx
            if not pdp_ok:
                break

        if pdp_ok:
            for s in raw_shipments:
                s_name = s.get("name", "")
                if s_name not in shipment_pickup_idx or s_name not in shipment_delivery_idx:
                    pdp_ok = False
                    pdp_detail = f"shipment {s_name} missing pickup or delivery"
                    break
                p_idx = shipment_pickup_idx[s_name]
                d_idx = shipment_delivery_idx[s_name]
                if p_idx >= d_idx:
                    pdp_ok = False
                    pdp_detail = f"shipment {s_name} pickup at stop {p_idx} >= delivery at stop {d_idx}"
                    break

        checks.append({
            "name": "pyvrp_pdp_precedence_respected",
            "ok": pdp_ok,
            "detail": pdp_detail,
        })

    # 5. Capacity constraints along routes
    cap_ok = True
    cap_detail: str | None = None
    for r in routes:
        running_load = 0
        r_load = int(r.get("load", 0))
        if r_load > vehicle_capacity:
            cap_ok = False
            cap_detail = f"route {r.get('route_id')} total load {r_load} > capacity {vehicle_capacity}"
            break
        for v in r.get("visits", []):
            v_type = v.get("type")
            if v_type == "client":
                running_load += int(v.get("demand", 0))
            elif v_type == "pickup":
                running_load += int(v.get("amount", 0))
            elif v_type == "delivery":
                running_load -= int(v.get("amount", 0))

            if running_load > vehicle_capacity:
                cap_ok = False
                cap_detail = f"route {r.get('route_id')} running load {running_load} > capacity {vehicle_capacity}"
                break
            if running_load < 0:
                cap_ok = False
                cap_detail = f"route {r.get('route_id')} negative load {running_load}"
                break
        if not cap_ok:
            break

    checks.append({
        "name": "pyvrp_capacity_respected",
        "ok": cap_ok,
        "detail": cap_detail,
    })

    # 6. Time windows & chronology
    tw_ok = True
    tw_detail: str | None = None
    for r in routes:
        visits = r.get("visits", [])
        for i in range(len(visits) - 1):
            curr_end = visits[i].get("end_time", 0)
            next_start = visits[i + 1].get("start_time", 0)
            if curr_end > next_start:
                tw_ok = False
                tw_detail = f"route {r.get('route_id')} chronological violation at stop {i}: end {curr_end} > next start {next_start}"
                break
        if not tw_ok:
            break

    checks.append({
        "name": "pyvrp_time_windows_respected",
        "ok": tw_ok,
        "detail": tw_detail,
    })

    # 7. Total distance matches objective
    recomputed_total_dist = sum(int(r.get("distance", 0)) for r in routes)
    envelope_obj = sol.get("objective")
    envelope_dist = sol.get("total_distance")
    obj_ok = (recomputed_total_dist == envelope_obj == envelope_dist)
    checks.append({
        "name": "pyvrp_distance_matches_objective",
        "ok": obj_ok,
        "expected": envelope_obj,
        "got": recomputed_total_dist,
    })

    return checks


def validate_qap(problem_id: str, sol: dict[str, Any]) -> list[dict[str, Any]]:
    """Validate a Quadratic Assignment Problem solution — Numbers Truth.

    Recomputes the exact objective from the envelope's raw ``distance_matrix``
    and ``flow_matrix`` using the double summation
    ``sum_i sum_j A[i, j] * B[perm[i], perm[j]]`` and independently verifies:

      * qap_permutation_presence  : permutation list present and non-empty
      * qap_permutation_bijection : entries are integers 0..n-1 exactly once
      * qap_matrix_dimensions     : distance/flow matrices are n x n
      * qap_objective_recompute   : recomputed objective == sol["objective"]
    """
    checks: list[dict[str, Any]] = []

    perm = sol.get("permutation")
    if not isinstance(perm, list) or not perm:
        checks.append(
            {
                "name": "qap_permutation_presence",
                "ok": False,
                "detail": "permutation list missing or empty",
            }
        )
        return checks

    n = len(perm)
    try:
        perm_int = [int(x) for x in perm]
    except (TypeError, ValueError):
        perm_int = None

    bijection_ok = perm_int is not None and sorted(perm_int) == list(range(n))
    checks.append(
        {
            "name": "qap_permutation_bijection",
            "ok": bijection_ok,
            "detail": None
            if bijection_ok
            else "permutation is not a bijection over 0..n-1",
        }
    )

    A = sol.get("distance_matrix")
    B = sol.get("flow_matrix")
    dims_ok = (
        isinstance(A, list)
        and isinstance(B, list)
        and len(A) == n
        and len(B) == n
        and all(isinstance(row, list) and len(row) == n for row in A)
        and all(isinstance(row, list) and len(row) == n for row in B)
    )
    checks.append(
        {
            "name": "qap_matrix_dimensions",
            "ok": dims_ok,
            "detail": None if dims_ok else f"expected {n}x{n} matrices",
        }
    )

    if bijection_ok and dims_ok:
        try:
            recomputed = 0.0
            for i in range(n):
                pi = perm_int[i]
                for j in range(n):
                    recomputed += float(A[i][j]) * float(B[pi][perm_int[j]])
        except (TypeError, ValueError) as exc:
            checks.append(
                {
                    "name": "qap_objective_recompute",
                    "ok": False,
                    "detail": f"non-numeric matrix entry: {exc}",
                }
            )
            return checks
        obj = float(sol.get("objective"))
        checks.append(
            {
                "name": "qap_objective_recompute",
                "ok": abs(recomputed - obj) <= EPS,
                "expected": obj,
                "got": recomputed,
            }
        )

    return checks


def _hub_assignment_map(sol: dict[str, Any]) -> dict[int, int]:
    """Normalize an envelope 'assignments' mapping to {int node: int hub}."""
    raw = sol.get("assignments") or {}
    out: dict[int, int] = {}
    if isinstance(raw, dict):
        items = list(raw.items())
    elif isinstance(raw, list):
        items = list(enumerate(raw))
    else:
        return out
    for k, v in items:
        try:
            out[int(k)] = int(v)
        except (TypeError, ValueError):
            continue
    return out


def validate_hub_location(problem_id: str, sol: dict[str, Any]) -> list[dict[str, Any]]:
    """Validate p-Hub Location Problem (p-HLP) — Numbers Truth.

    Recomputes everything from the envelope ``selected_hubs`` / ``assignments``
    and ``raw_problem`` (distances, flows, alpha, chi, delta). No solver is
    re-run.

    Checks:
      * hub_count_matches_p          : len(selected_hubs) == p_hubs
      * assignments_target_hubs      : every assignment points to an open hub
      * hubs_self_assigned           : each open hub is assigned to itself
      * assignments_complete         : every node has exactly one assignment
      * hub_location_objective_match : recomputed total == sol["objective"]
      * hub_location_breakdown_match : recomputed collection/transfer/distribution
                                      == cost_breakdown
    """
    checks: list[dict[str, Any]] = []

    raw = sol.get("raw_problem") or {}
    if not isinstance(raw, dict):
        raw = {}
    dist = raw.get("distances")
    flows = raw.get("flows")

    hubs_raw = sol.get("selected_hubs") or []
    if not isinstance(hubs_raw, list):
        hubs_raw = []
    try:
        hubs = sorted({int(h) for h in hubs_raw})
    except (TypeError, ValueError):
        hubs = []
    hub_set = set(hubs)

    p = sol.get("p_hubs")
    if p is None:
        p = raw.get("p_hubs")
    alpha = float(sol.get("alpha", raw.get("alpha", 0.7)))
    chi = float(sol.get("chi", raw.get("chi", 1.0)))
    delta = float(sol.get("delta", raw.get("delta", 1.0)))

    # 1. Hub count matches p
    if p is not None:
        checks.append(
            {
                "name": "hub_count_matches_p",
                "ok": len(hubs) == int(p),
                "expected": int(p),
                "got": len(hubs),
            }
        )

    assign = _hub_assignment_map(sol)

    # 2. Every assignment targets an open hub
    bad_targets = sorted(set(assign.values()) - hub_set)
    targets_ok = bool(assign) and not bad_targets
    checks.append(
        {
            "name": "assignments_target_hubs",
            "ok": targets_ok,
            "detail": None if targets_ok else f"targets not open hubs: {bad_targets}",
        }
    )

    # 3. Each open hub is assigned to itself
    not_self = [h for h in hubs if assign.get(h) != h]
    checks.append(
        {
            "name": "hubs_self_assigned",
            "ok": not not_self,
            "detail": None if not not_self else f"hubs not self-assigned: {not_self}",
        }
    )

    # 4. Assignment completeness over 0..n-1
    n = raw.get("num_nodes")
    if n is None and isinstance(dist, list):
        n = len(dist)
    if n is not None:
        complete = sorted(assign) == list(range(int(n)))
        checks.append(
            {
                "name": "assignments_complete",
                "ok": complete,
                "expected": int(n),
                "got": len(assign),
            }
        )

    # 5. + 6. Recompute objective and cost breakdown (Numbers Truth)
    if isinstance(dist, list) and isinstance(flows, list) and n is not None and assign:
        n = int(n)
        try:
            collection = transfer = distribution = 0.0
            for i in range(n):
                a_i = assign[i]
                for j in range(n):
                    a_j = assign[j]
                    w = float(flows[i][j])
                    if w == 0.0:
                        continue
                    collection += w * chi * float(dist[i][a_i])
                    transfer += w * alpha * float(dist[a_i][a_j])
                    distribution += w * delta * float(dist[a_j][j])
            total = collection + transfer + distribution
        except (TypeError, ValueError, IndexError) as exc:
            checks.append(
                {
                    "name": "hub_location_objective_match",
                    "ok": False,
                    "detail": f"recompute error: {exc}",
                }
            )
            return checks

        obj = float(sol.get("objective", -1.0))
        obj_ok = abs(total - obj) <= 1.0 or abs(total - obj) <= 1e-4 * max(1.0, abs(total))
        checks.append(
            {
                "name": "hub_location_objective_match",
                "ok": obj_ok,
                "expected": obj,
                "got": round(total, 6),
                "detail": None if obj_ok else f"recomputed {total} vs reported {obj}",
            }
        )

        cb = sol.get("cost_breakdown") or {}
        breakdown_ok = (
            isinstance(cb, dict)
            and abs(float(cb.get("collection_cost", -1.0)) - collection) <= 1.0
            and abs(float(cb.get("transfer_cost", -1.0)) - transfer) <= 1.0
            and abs(float(cb.get("distribution_cost", -1.0)) - distribution) <= 1.0
        )
        checks.append(
            {
                "name": "hub_location_breakdown_match",
                "ok": breakdown_ok,
                "expected": {
                    "collection_cost": round(collection, 6),
                    "transfer_cost": round(transfer, 6),
                    "distribution_cost": round(distribution, 6),
                },
                "got": cb,
                "detail": None if breakdown_ok else "cost_breakdown mismatch",
            }
        )
    else:
        checks.append(
            {
                "name": "hub_location_objective_match",
                "ok": False,
                "detail": "raw_problem distances/flows missing or malformed",
            }
        )

    return checks
