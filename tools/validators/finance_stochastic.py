"""Independent validators for portfolio optimization and two-stage stochastic LP."""
from __future__ import annotations

import math
from typing import Any

import numpy as np

EPS = 1e-4


def _portfolio_inputs(sol: dict[str, Any]) -> dict[str, Any]:
    """Return the raw financial input manifest carried by ``sol`` (or ``{}``).

    The Markowitz solver embeds an ``inputs`` block (asset names, expected
    returns, covariance matrix, prices) so the independent validator and the
    red team can recompute every reported metric from first principles.  Legacy
    payloads may instead expose the arrays at the top level; both shapes are
    accepted defensively.
    """
    if not isinstance(sol, dict):
        return {}
    for key in ("inputs", "input_manifest", "raw_problem"):
        block = sol.get(key)
        if isinstance(block, dict) and block:
            return block
    return sol


def _portfolio_array(value: Any, length: int) -> list[float] | None:
    """Coerce ``value`` to a length-``length`` float list, else ``None``."""
    if not isinstance(value, (list, tuple)) or len(value) != length:
        return None
    try:
        return [float(v) for v in value]
    except (TypeError, ValueError):
        return None


def validate_portfolio(problem_id: str, sol: dict[str, Any]) -> list[dict[str, Any]]:
    """Validate Markowitz Portfolio allocations and risk/return.

    Performs full independent recomputation of the reported metrics from the
    raw financial inputs (Numbers Truth):

      * ``weights_sum_to_one``            — allocations lie on the unit simplex
      * ``long_only_bounds``              — no negative (short) positions
      * ``expected_return_recompute``     — ``sum(w_i * mu_i)`` matches
      * ``volatility_recompute``          — ``sqrt(w^T Sigma w)`` matches
      * ``sharpe_recomputation``          — ``(ret - rf) / vol`` matches
      * ``discrete_shares_integrality``   — integer share lots only
      * ``discrete_capital_feasibility``  — share cost fits the capital budget

    The return/volatility recomputations are only emitted when the payload
    carries the matching raw inputs; legacy payloads therefore keep validating
    against the sharpe identity alone.
    """
    checks: list[dict[str, Any]] = []

    allocs = sol.get("allocations") or {}
    if not isinstance(allocs, dict) or not allocs:
        checks.append({"name": "allocations_presence", "ok": False, "detail": "Missing allocations"})
        return checks

    names = list(allocs.keys())
    try:
        weights = [float(allocs[name]) for name in names]
    except (TypeError, ValueError):
        checks.append({
            "name": "allocations_numeric",
            "ok": False,
            "detail": "allocation weights must be numeric",
        })
        return checks

    total_weight = sum(weights)
    weight_sum_ok = abs(total_weight - 1.0) <= 1e-3
    checks.append({
        "name": "weights_sum_to_one",
        "ok": weight_sum_ok,
        "got": round(total_weight, 4),
        "expected": 1.0,
    })

    all_non_negative = all(w >= -1e-5 for w in weights)
    checks.append({"name": "long_only_bounds", "ok": all_non_negative})

    vol = float(sol.get("volatility", 0.0) or 0.0)
    ret = float(sol.get("expected_return", 0.0) or 0.0)
    rf = float(sol.get("risk_free_rate", 0.02) or 0.0)
    sharpe = float(sol.get("sharpe_ratio", 0.0) or 0.0)

    inputs = _portfolio_inputs(sol)

    # Expected-return recomputation from the raw return vector.
    mu = _portfolio_array(inputs.get("expected_returns"), len(names))
    if mu is not None:
        recomputed_ret = sum(w * m for w, m in zip(weights, mu))
        checks.append({
            "name": "expected_return_recompute",
            "ok": abs(recomputed_ret - ret) <= 1e-3,
            "expected": ret,
            "got": round(recomputed_ret, 6),
        })

    # Volatility / variance recomputation from the raw covariance matrix.
    cov = inputs.get("cov_matrix")
    if isinstance(cov, (list, tuple)) and len(cov) == len(names):
        matrix = np.asarray(cov, dtype=float)
        if matrix.shape == (len(names), len(names)) and np.all(np.isfinite(matrix)):
            variance = float(np.dot(weights, np.dot(matrix, weights)))
            recomputed_vol = float(np.sqrt(max(variance, 0.0)))
            checks.append({
                "name": "volatility_recompute",
                "ok": abs(recomputed_vol - vol) <= 1e-3,
                "expected": vol,
                "got": round(recomputed_vol, 6),
            })

    # Sharpe identity.
    if vol > 0:
        recomputed_sharpe = (ret - rf) / vol
        checks.append({
            "name": "sharpe_recomputation",
            "ok": abs(recomputed_sharpe - sharpe) <= 1e-2,
            "expected": sharpe,
            "got": round(recomputed_sharpe, 4),
        })

    # Discrete integer-share allocation integrity and capital feasibility.
    discrete = sol.get("discrete_allocation")
    if isinstance(discrete, dict) and discrete:
        shares = discrete.get("shares")
        if isinstance(shares, dict) and shares:
            try:
                integral = all(
                    float(q) >= 0.0 and float(q) == int(float(q)) for q in shares.values()
                )
            except (TypeError, ValueError):
                integral = False
            checks.append({"name": "discrete_shares_integrality", "ok": bool(integral)})

            prices = discrete.get("prices") or inputs.get("prices") or {}
            total_value = discrete.get("total_portfolio_value")
            if isinstance(prices, dict) and prices and isinstance(total_value, (int, float)) \
                    and not isinstance(total_value, bool):
                invested = 0.0
                for name, qty in shares.items():
                    price = prices.get(name)
                    if isinstance(price, (int, float)) and not isinstance(price, bool):
                        invested += float(qty) * float(price)
                leftover = discrete.get("leftover_cash")
                leftover = float(leftover) if isinstance(leftover, (int, float)) \
                    and not isinstance(leftover, bool) else 0.0
                feasibility = (invested <= float(total_value) + 1e-6
                               and abs((invested + leftover) - float(total_value)) <= 1e-3)
                checks.append({
                    "name": "discrete_capital_feasibility",
                    "ok": bool(feasibility),
                    "invested": round(invested, 4),
                    "leftover": round(leftover, 4),
                    "total": float(total_value),
                })

    return checks


def validate_stochastic_lp(problem_id: str, sol: dict[str, Any]) -> list[dict[str, Any]]:
    """Validate Two-Stage Stochastic LP solution and indicators independently."""
    checks: list[dict[str, Any]] = []

    first_stage = sol.get("first_stage_decision")
    if not isinstance(first_stage, dict) or not first_stage:
        checks.append({"name": "first_stage_presence", "ok": False, "detail": "Missing first_stage_decision"})
        return checks

    raw_prob = sol.get("raw_problem")
    if not isinstance(raw_prob, dict):
        checks.append({"name": "raw_problem_presence", "ok": False, "detail": "Missing raw_problem for validation"})
        return checks

    total_land = float(raw_prob.get("total_land_acres", 500.0))
    crops = raw_prob.get("crops", ["wheat", "corn", "sugar_beets"])
    planting_costs = {c: float(raw_prob["planting_cost_per_acre"][c]) for c in crops}
    quota = float(raw_prob.get("sugar_beet_quota", 6000.0))

    # 1. First stage land feasibility
    total_allocated = 0.0
    non_neg = True
    for c in crops:
        acres = float(first_stage.get(c, 0.0))
        if acres < -EPS:
            non_neg = False
        total_allocated += acres

    land_ok = non_neg and total_allocated <= total_land + EPS
    checks.append(
        {
            "name": "first_stage_land_constraint",
            "ok": land_ok,
            "allocated_acres": round(total_allocated, 4),
            "total_land_acres": total_land,
            "detail": None if land_ok else f"allocated {total_allocated} > total {total_land} or negative acres",
        }
    )

    # 2. First-stage cost recomputation
    recomputed_f_cost = sum(planting_costs[c] * float(first_stage[c]) for c in crops)
    rep_f_cost = sol.get("first_stage_cost")
    f_cost_ok = rep_f_cost is not None and abs(float(rep_f_cost) - recomputed_f_cost) <= 1.0
    checks.append(
        {
            "name": "first_stage_cost_recompute",
            "ok": f_cost_ok,
            "expected": round(recomputed_f_cost, 4),
            "got": rep_f_cost,
        }
    )

    # 3. Scenario recourse feasibility & net revenue recomputation
    scenarios = sol.get("scenarios") or []
    scen_ok = bool(scenarios)
    raw_scenarios = {s["name"]: s for s in raw_prob.get("scenarios", [])}
    expected_revenue = 0.0

    for sc in scenarios:
        s_name = sc.get("scenario")
        raw_s = raw_scenarios.get(s_name)
        if not raw_s:
            scen_ok = False
            break

        prob = float(sc.get("probability", raw_s["probability"]))
        yields = raw_s["yield_per_acre"]

        w_sold = float(sc.get("wheat_sold", 0.0))
        w_bought = float(sc.get("wheat_purchased", 0.0))
        c_sold = float(sc.get("corn_sold", 0.0))
        c_bought = float(sc.get("corn_purchased", 0.0))
        b_q_sold = float(sc.get("sugar_beets_quota_sold", 0.0))
        b_e_sold = float(sc.get("sugar_beets_excess_sold", 0.0))

        # Check balances
        wheat_prod = yields["wheat"] * float(first_stage.get("wheat", 0.0))
        if wheat_prod + w_bought - w_sold < float(raw_prob["internal_demand"]["wheat"]) - EPS:
            scen_ok = False
            break

        corn_prod = yields["corn"] * float(first_stage.get("corn", 0.0))
        if corn_prod + c_bought - c_sold < float(raw_prob["internal_demand"]["corn"]) - EPS:
            scen_ok = False
            break

        beet_prod = yields["sugar_beets"] * float(first_stage.get("sugar_beets", 0.0))
        if b_q_sold + b_e_sold > beet_prod + EPS or b_q_sold > quota + EPS:
            scen_ok = False
            break

        scen_net_rev = (
            float(raw_prob["selling_price"]["wheat"]) * w_sold
            + float(raw_prob["selling_price"]["corn"]) * c_sold
            + float(raw_prob["selling_price"]["sugar_beets_quota"]) * b_q_sold
            + float(raw_prob["selling_price"]["sugar_beets_excess"]) * b_e_sold
            - float(raw_prob["purchase_price"]["wheat"]) * w_bought
            - float(raw_prob["purchase_price"]["corn"]) * c_bought
        )
        expected_revenue += prob * scen_net_rev

    checks.append(
        {
            "name": "scenario_recourse_feasibility",
            "ok": scen_ok,
            "detail": None if scen_ok else "Recourse balances or quotas violated in scenarios",
        }
    )

    # 4. Expected Recourse Profit (RP) & Objective recomputation
    recomputed_rp = round(expected_revenue - recomputed_f_cost, 4)
    rep_obj = float(sol.get("objective", 0.0))
    rp_ok = abs(recomputed_rp - rep_obj) <= 1.0
    checks.append(
        {
            "name": "recompute_objective",
            "ok": rp_ok,
            "expected": recomputed_rp,
            "got": rep_obj,
        }
    )

    # 5. Stochastic indicators check (EVPI, VSS, WS >= RP >= EEV)
    indicators = sol.get("stochastic_indicators") or {}
    rp_ind = indicators.get("RP")
    ws_ind = indicators.get("WS")
    eev_ind = indicators.get("EEV")
    evpi_ind = indicators.get("EVPI")
    vss_ind = indicators.get("VSS")

    ind_ok = True
    ind_detail = None
    if None in (rp_ind, ws_ind, eev_ind, evpi_ind, vss_ind):
        ind_ok = False
        ind_detail = "Missing stochastic indicators"
    else:
        if abs(float(evpi_ind) - (float(ws_ind) - float(rp_ind))) > 0.01:
            ind_ok = False
            ind_detail = f"EVPI mismatch: got {evpi_ind}, expected {float(ws_ind) - float(rp_ind)}"
        elif abs(float(vss_ind) - (float(rp_ind) - float(eev_ind))) > 0.01:
            ind_ok = False
            ind_detail = f"VSS mismatch: got {vss_ind}, expected {float(rp_ind) - float(eev_ind)}"
        elif not (float(ws_ind) + EPS >= float(rp_ind) >= float(eev_ind) - EPS):
            ind_ok = False
            ind_detail = f"Fundamental stochastic inequality WS >= RP >= EEV violated: WS={ws_ind}, RP={rp_ind}, EEV={eev_ind}"

    checks.append(
        {
            "name": "stochastic_indicators_consistency",
            "ok": ind_ok,
            "detail": ind_detail,
        }
    )

    return checks
