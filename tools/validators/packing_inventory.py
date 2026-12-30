"""Independent validators for 1D/2D/3D bin packing and multi-period lot sizing."""
from __future__ import annotations

import math
from typing import Any

import numpy as np

EPS = 1e-4


def _aabb_overlap_3d(
    a: tuple[float, float, float, float, float, float],
    b: tuple[float, float, float, float, float, float],
) -> bool:
    """Epsilon-tolerant AABB overlap test for [x, y, z, dx, dy, dz] boxes."""
    ax, ay, az, adx, ady, adz = a
    bx, by, bz, bdx, bdy, bdz = b
    return (
        ax < bx + bdx - EPS and ax + adx > bx + EPS
        and ay < by + bdy - EPS and ay + ady > by + EPS
        and az < bz + bdz - EPS and az + adz > bz + EPS
    )


def _aabb_overlap_2d(
    a: tuple[float, float, float, float],
    b: tuple[float, float, float, float],
) -> bool:
    """Epsilon-tolerant AABB overlap test for [x, y, w, h] rectangles."""
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return (ax < bx + bw - EPS and ax + aw > bx + EPS
            and ay < by + bh - EPS and ay + ah > by + EPS)


def validate_bin_packing(problem_id: str, sol: dict[str, Any]) -> list[dict[str, Any]]:
    """Validate Bin Packing across 1D / 2D / 3D modes (Numbers Truth).

    The validator detects the packing mode from the solution envelope and
    re-verifies the geometry independently from the reported coordinates:

    * **3D** (``mode == '3d'``): each item inside its bin bounds, no AABB
      overlap, and per-bin weight within ``max_weight``.
    * **2D** (``mode == '2d'``): each part inside its sheet bounds and no
      rectangle overlap.
    * **1D** (default / legacy): capacity respected, every item assigned once,
      and bin count matches the objective (original contract preserved).
    """
    checks: list[dict[str, Any]] = []
    mode = str(sol.get("mode", "1d")).lower()

    if mode == "3d":
        checks.extend(_validate_bin_packing_3d(sol))
    elif mode == "2d":
        checks.extend(_validate_bin_packing_2d(sol))
    else:
        checks.extend(_validate_bin_packing_1d(sol))
    return checks


def _validate_bin_packing_1d(sol: dict[str, Any]) -> list[dict[str, Any]]:
    """Validate 1D Bin Packing: capacity, assignment, bin count."""
    checks: list[dict[str, Any]] = []

    bins = sol.get("bins") or []
    if not isinstance(bins, list):
        checks.append({"name": "bins_presence", "ok": False, "detail": "Missing bins list"})
        return checks

    bin_cap = sol.get("bin_capacity", 100)
    total_assigned_items = set()
    capacity_ok = True

    for b in bins:
        items = b.get("items", [])
        weights = b.get("weights", [])
        if sum(weights) != b.get("total_weight", 0):
            capacity_ok = False
        if sum(weights) > bin_cap + EPS:
            capacity_ok = False
        for item in items:
            if item in total_assigned_items:
                # Duplicate item assigned
                checks.append({"name": "item_uniqueness", "ok": False, "detail": f"Item {item} duplicate"})
                return checks
            total_assigned_items.add(item)

    checks.append({"name": "bin_capacity_respected", "ok": capacity_ok})

    # Check total items match
    num_items = sol.get("num_items", len(total_assigned_items))
    checks.append({
        "name": "all_items_packed",
        "ok": len(total_assigned_items) == num_items,
        "expected": num_items,
        "got": len(total_assigned_items),
    })

    # Check objective matches bin count
    checks.append({
        "name": "bin_count_objective_match",
        "ok": len(bins) == sol.get("objective"),
        "expected": sol.get("objective"),
        "got": len(bins),
    })

    return checks


def _validate_bin_packing_3d(sol: dict[str, Any]) -> list[dict[str, Any]]:
    """Independently re-verify a 3D packing from reported coordinates."""
    checks: list[dict[str, Any]] = []
    bins = sol.get("bins") or []
    if not isinstance(bins, list) or not bins:
        checks.append({"name": "bins_presence", "ok": False, "detail": "Missing bins list"})
        return checks

    in_bounds = True
    no_overlap = True
    weight_ok = True
    placed_names: set[str] = set()

    for b in bins:
        bw, bh, bd = b.get("width", 0), b.get("height", 0), b.get("depth", 0)
        max_w = b.get("max_weight", 0)
        boxes: list[tuple[float, ...]] = []
        for it in b.get("items", []):
            x, y, z = it["x"], it["y"], it["z"]
            dx, dy, dz = it["dx"], it["dy"], it["dz"]
            placed_names.add(it.get("name"))
            if x < -EPS or y < -EPS or z < -EPS:
                in_bounds = False
            if dx <= 0 or dy <= 0 or dz <= 0:
                in_bounds = False
            if x + dx > bw + EPS or y + dy > bh + EPS or z + dz > bd + EPS:
                in_bounds = False
            boxes.append((x, y, z, dx, dy, dz))
        if b.get("total_weight", 0) > max_w + EPS:
            weight_ok = False
        for i in range(len(boxes)):
            for j in range(i + 1, len(boxes)):
                if _aabb_overlap_3d(boxes[i], boxes[j]):
                    no_overlap = False

    num_items = sol.get("num_items", len(placed_names))
    unfitted = set(sol.get("unfitted_items", []))
    checks.append({"name": "bin_3d_in_bounds", "ok": in_bounds})
    checks.append({"name": "bin_3d_no_overlap", "ok": no_overlap})
    checks.append({"name": "bin_3d_weight_respected", "ok": weight_ok})
    checks.append({"name": "bin_3d_all_items_packed", "ok": len(placed_names) == num_items,
                   "expected": num_items, "got": len(placed_names)})
    checks.append({"name": "bin_3d_no_unfitted_expected", "ok": not unfitted,
                   "unfitted": sorted(unfitted)})
    return checks


def _validate_bin_packing_2d(sol: dict[str, Any]) -> list[dict[str, Any]]:
    """Independently re-verify a 2D nesting from reported coordinates."""
    checks: list[dict[str, Any]] = []
    bins = sol.get("bins") or []
    if not isinstance(bins, list) or not bins:
        checks.append({"name": "bins_presence", "ok": False, "detail": "Missing bins list"})
        return checks

    in_bounds = True
    no_overlap = True
    placed_names: set[str] = set()

    for b in bins:
        bw, bh = b.get("width", 0), b.get("height", 0)
        rects: list[tuple[float, ...]] = []
        for p in b.get("parts", []):
            x, y, w, h = p["x"], p["y"], p["w"], p["h"]
            placed_names.add(p.get("name"))
            if x < -EPS or y < -EPS or w <= 0 or h <= 0:
                in_bounds = False
            if x + w > bw + EPS or y + h > bh + EPS:
                in_bounds = False
            rects.append((x, y, w, h))
        for i in range(len(rects)):
            for j in range(i + 1, len(rects)):
                if _aabb_overlap_2d(rects[i], rects[j]):
                    no_overlap = False

    num_parts = sol.get("num_parts", len(placed_names))
    unfitted = set(sol.get("unfitted_parts", []))
    checks.append({"name": "bin_2d_in_bounds", "ok": in_bounds})
    checks.append({"name": "bin_2d_no_overlap", "ok": no_overlap})
    checks.append({"name": "bin_2d_all_parts_placed", "ok": len(placed_names) == num_parts,
                   "expected": num_parts, "got": len(placed_names)})
    checks.append({"name": "bin_2d_no_unfitted_expected", "ok": not unfitted,
                   "unfitted": sorted(unfitted)})
    return checks


def validate_lot_sizing(problem_id: str, sol: dict[str, Any]) -> list[dict[str, Any]]:
    """Validate Multi-Period Lot Sizing (ULSP / CLSP) — Numbers Truth.

    Recomputes everything from the envelope ``schedule`` + raw data
    (``raw_demands``, ``setup_costs``, ``holding_costs``, ``unit_cost``,
    ``capacity``, ``safety_stock``, ``initial_inventory``) — no solver is
    re-run.

    Checks:
      * lot_sizing_flow_balance        : I_{t-1} + x_t - I_t == d_t for all t
      * lot_sizing_setup_consistency   : x_t > 0 implies setup y_t == 1
      * lot_sizing_capacity_respected  : x_t <= capacity (when specified)
      * lot_sizing_safety_stock        : I_t >= safety_stock for all t
      * lot_sizing_demand_match        : schedule demand == raw_demands
      * lot_sizing_period_cost_recompute: per-period setup/holding/production
                                        costs recomputed from raw rates
      * lot_sizing_objective_match     : objective == recomputed total cost
      * lot_sizing_totals_match        : envelope totals match recomputation
    """
    checks: list[dict[str, Any]] = []

    schedule = sol.get("schedule") or []
    if not isinstance(schedule, list) or not schedule:
        checks.append({"name": "schedule_presence", "ok": False,
                       "detail": "empty or missing schedule"})
        return checks

    raw_demands = sol.get("raw_demands") or []
    if not isinstance(raw_demands, list) or len(raw_demands) != len(schedule):
        checks.append({"name": "raw_demands_presence", "ok": False,
                       "detail": f"raw_demands length {len(raw_demands)} != schedule length {len(schedule)}"})
        return checks

    initial_inventory = float(sol.get("initial_inventory", 0.0))
    unit_cost = float(sol.get("unit_cost", 0.0))
    capacity = sol.get("capacity")
    safety_stock = float(sol.get("safety_stock", 0.0))
    setup_costs_raw = sol.get("setup_costs") or []
    holding_costs_raw = sol.get("holding_costs") or []

    # 1. Flow balance: I_{t-1} + x_t - I_t == d_t for every period.
    flow_ok = True
    flow_detail: str | None = None
    prev_inv = initial_inventory
    for i, s in enumerate(schedule):
        d = float(s.get("demand", 0.0))
        x = float(s.get("production", 0.0))
        inv = float(s.get("inventory", 0.0))
        if abs(prev_inv + x - inv - d) > EPS:
            flow_ok = False
            flow_detail = (f"period {s.get('period', i+1)}: "
                           f"prev_inv {prev_inv} + x {x} - I {inv} != d {d}")
            break
        prev_inv = inv
    checks.append({"name": "lot_sizing_flow_balance", "ok": flow_ok,
                   "detail": flow_detail})

    # 2. Setup consistency: production in a period implies a setup charge.
    setup_ok = True
    setup_detail: str | None = None
    for s in schedule:
        x = float(s.get("production", 0.0))
        if x > EPS and not s.get("setup"):
            setup_ok = False
            setup_detail = f"period {s.get('period')}: x={x} > 0 but setup=False"
            break
    checks.append({"name": "lot_sizing_setup_consistency", "ok": setup_ok,
                   "detail": setup_detail})

    # 3. Capacity: x_t <= capacity (when specified).
    if capacity is not None:
        cap_ok = True
        cap_detail: str | None = None
        for s in schedule:
            x = float(s.get("production", 0.0))
            if x > float(capacity) + EPS:
                cap_ok = False
                cap_detail = f"period {s.get('period')}: x={x} > capacity {capacity}"
                break
        checks.append({"name": "lot_sizing_capacity_respected", "ok": cap_ok,
                       "detail": cap_detail})

    # 4. Safety stock: every inventory level (including the initial one)
    #    stays above the safety-stock floor.
    ss_ok = initial_inventory >= safety_stock - EPS
    ss_detail: str | None = None
    if not ss_ok:
        ss_detail = f"initial_inventory {initial_inventory} < safety_stock {safety_stock}"
    for s in schedule:
        inv = float(s.get("inventory", 0.0))
        if inv < safety_stock - EPS:
            ss_ok = False
            ss_detail = f"period {s.get('period')}: I={inv} < safety_stock {safety_stock}"
            break
    checks.append({"name": "lot_sizing_safety_stock", "ok": ss_ok,
                   "detail": ss_detail})

    # 5. Demand integrity: schedule demand matches raw_demands.
    demand_ok = True
    demand_detail: str | None = None
    for i, s in enumerate(schedule):
        if abs(float(s.get("demand", 0.0)) - float(raw_demands[i])) > EPS:
            demand_ok = False
            demand_detail = (f"period {s.get('period', i+1)}: "
                             f"demand {s.get('demand')} != raw_demands[{i}] {raw_demands[i]}")
            break
    checks.append({"name": "lot_sizing_demand_match", "ok": demand_ok,
                   "detail": demand_detail})

    # 6. Per-period cost recomputation from the raw rates (Numbers Truth).
    cost_ok = True
    cost_detail: str | None = None
    for i, s in enumerate(schedule):
        k = float(setup_costs_raw[i]) if i < len(setup_costs_raw) else 0.0
        h = float(holding_costs_raw[i]) if i < len(holding_costs_raw) else 0.0
        exp_setup = k if s.get("setup") else 0.0
        exp_hold = h * float(s.get("inventory", 0.0))
        exp_prod = unit_cost * float(s.get("production", 0.0))
        for label, expected, reported in (
            ("setup_cost", exp_setup, float(s.get("setup_cost", 0.0))),
            ("holding_cost", exp_hold, float(s.get("holding_cost", 0.0))),
            ("production_cost", exp_prod, float(s.get("production_cost", 0.0))),
        ):
            if abs(expected - reported) > EPS:
                cost_ok = False
                cost_detail = (f"period {s.get('period', i+1)} {label}: "
                               f"expected {expected}, got {reported}")
                break
        if not cost_ok:
            break
    checks.append({"name": "lot_sizing_period_cost_recompute", "ok": cost_ok,
                   "detail": cost_detail})

    # 7. Objective == recomputed total cost from raw data.
    recomputed_setup = sum(
        float(setup_costs_raw[i]) * (1.0 if s.get("setup") else 0.0)
        for i, s in enumerate(schedule)
        if i < len(setup_costs_raw)
    )
    recomputed_hold = sum(
        float(holding_costs_raw[i]) * float(s.get("inventory", 0.0))
        for i, s in enumerate(schedule)
        if i < len(holding_costs_raw)
    )
    recomputed_prod = unit_cost * sum(
        float(s.get("production", 0.0)) for s in schedule
    )
    recomputed_total = recomputed_setup + recomputed_hold + recomputed_prod
    obj = float(sol.get("objective", -1.0))
    checks.append({
        "name": "lot_sizing_objective_match",
        "ok": abs(recomputed_total - obj) <= EPS,
        "expected": obj,
        "got": recomputed_total,
    })

    # 8. Envelope totals agree with the recomputation.
    checks.append({
        "name": "lot_sizing_total_setup_match",
        "ok": abs(recomputed_setup - float(sol.get("total_setup_cost", -1.0))) <= EPS,
        "expected": sol.get("total_setup_cost"),
        "got": recomputed_setup,
    })
    checks.append({
        "name": "lot_sizing_total_holding_match",
        "ok": abs(recomputed_hold - float(sol.get("total_holding_cost", -1.0))) <= EPS,
        "expected": sol.get("total_holding_cost"),
        "got": recomputed_hold,
    })
    checks.append({
        "name": "lot_sizing_total_production_match",
        "ok": abs(recomputed_prod - float(sol.get("total_production_cost", -1.0))) <= EPS,
        "expected": sol.get("total_production_cost"),
        "got": recomputed_prod,
    })

    return checks
