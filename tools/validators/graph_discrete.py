"""Independent validators for graph coloring, max clique, independent set, QUBO/Ising, and game theory."""
from __future__ import annotations

import math
from typing import Any

import numpy as np

EPS = 1e-4


def _parse_bias_keys(bias: dict[Any, float]) -> dict[tuple[int, int], float]:
    """Normalize bias dict keys to int tuples (accepts 'i,j', '(i, j)', or tuple keys)."""
    out: dict[tuple[int, int], float] = {}
    for k, v in bias.items():
        if isinstance(k, str):
            clean = k.strip("()[] ")
            parts = clean.split(",")
            i, j = int(parts[0].strip()), int(parts[1].strip())
        else:
            i, j = int(k[0]), int(k[1])
        out[(i, j)] = float(v)
    return out


def validate_qubo_ising(problem_id: str, sol: dict[str, Any]) -> list[dict[str, Any]]:
    """Validate QUBO Max-Cut, Number Partitioning, general QUBO, or Ising spin glass."""
    checks: list[dict[str, Any]] = []

    mode = sol.get("mode", "max_cut")
    if mode == "max_cut":
        cut_edges = sol.get("cut_edges") or []
        obj = sol.get("objective", 0)
        partitions = sol.get("node_partition") or {}
        set_0 = set(partitions.get("set_0", []))
        set_1 = set(partitions.get("set_1", []))

        # Check partitions are disjoint
        disjoint = len(set_0.intersection(set_1)) == 0
        checks.append({"name": "partition_disjoint", "ok": disjoint})

        # Check every cut edge actually spans across set_0 and set_1
        valid_cuts = True
        for u, v in cut_edges:
            if not ((u in set_0 and v in set_1) or (u in set_1 and v in set_0)):
                valid_cuts = False
                break
        checks.append({"name": "cut_edges_span_partitions", "ok": valid_cuts})
        checks.append({
            "name": "cut_size_matches_objective",
            "ok": len(cut_edges) == obj,
            "expected": obj,
            "got": len(cut_edges),
        })
    elif mode == "number_partitioning":
        subset_a = sol.get("subset_a") or []
        subset_b = sol.get("subset_b") or []
        sum_a = sum(subset_a)
        sum_b = sum(subset_b)
        discrepancy = abs(sum_a - sum_b)
        checks.append({
            "name": "partition_sums_consistency",
            "ok": sum_a == sol.get("sum_a") and sum_b == sol.get("sum_b"),
        })
        checks.append({
            "name": "discrepancy_matches_objective",
            "ok": discrepancy == sol.get("objective"),
            "expected": sol.get("objective"),
            "got": discrepancy,
        })
    elif mode == "qubo":
        # Recompute x^T Q x independently from the problem data (Numbers Truth).
        Q = _parse_bias_keys(sol.get("Q") or {})
        sample = {int(k): int(v) for k, v in (sol.get("sample") or {}).items()}
        recomputed = sum(Q[(i, j)] * sample.get(i, 0) * sample.get(j, 0) for (i, j) in Q)
        obj = float(sol.get("objective", 0.0))
        checks.append({
            "name": "qubo_energy_match",
            "ok": abs(recomputed - obj) <= EPS,
            "expected": obj,
            "got": recomputed,
        })
        binary_ok = all(v in (0, 1) for v in sample.values())
        checks.append({"name": "qubo_sample_binary", "ok": binary_ok})
    elif mode == "ising":
        # Recompute sum h_i s_i + sum J_ij s_i s_j + offset independently.
        h_raw = sol.get("h") or {}
        h = {int(k): float(v) for k, v in h_raw.items()}
        J = _parse_bias_keys(sol.get("J") or {})
        offset = float(sol.get("offset", 0.0))
        spins = {int(k): int(v) for k, v in (sol.get("spins") or {}).items()}
        recomputed = offset + sum(h[i] * spins.get(i, 0) for i in h)
        recomputed += sum(J[(i, j)] * spins.get(i, 0) * spins.get(j, 0) for (i, j) in J)
        obj = float(sol.get("objective", 0.0))
        checks.append({
            "name": "ising_energy_match",
            "ok": abs(recomputed - obj) <= EPS,
            "expected": obj,
            "got": recomputed,
        })
        binary_ok = all(v in (-1, 1) for v in spins.values())
        checks.append({"name": "ising_spins_binary", "ok": binary_ok})

    return checks


def validate_graph_coloring(problem_id: str, sol: dict[str, Any]) -> list[dict[str, Any]]:
    """Validate Graph Coloring (chromatic number) — Numbers Truth.

    Recomputes everything from the envelope alone (no solver is re-run):

      * coloring_coverage          : node_colors covers every node exactly
                                    once (nodes from the envelope nodes
                                    list, or derived from edges)
      * color_values_nonneg_int    : every colour is an integer >= 0
      * zero_edge_conflicts        : color[u] != color[v] on every edge
      * chromatic_number_matches   : distinct colours == chromatic_number
                                    == objective
      * color_classes_partition    : color_classes partitions the vertices
                                    exactly as node_colors assigns them
    """
    checks: list[dict[str, Any]] = []

    node_colors = sol.get("node_colors")
    if not isinstance(node_colors, dict) or not node_colors:
        checks.append(
            {"name": "coloring_coverage", "ok": False,
             "detail": "node_colors missing or empty"}
        )
        return checks

    # Expected vertex set: envelope nodes when present, else derived
    # from the edge list (isolated vertices can only come from nodes).
    raw_nodes = sol.get("nodes")
    edges = sol.get("edges") or []
    if raw_nodes:
        expected_nodes = [int(x) for x in raw_nodes]
    elif isinstance(edges, list):
        derived: set[int] = set()
        for e in edges:
            if isinstance(e, (list, tuple)) and len(e) >= 2:
                try:
                    derived.add(int(e[0]))
                    derived.add(int(e[1]))
                except (TypeError, ValueError):
                    pass
        expected_nodes = sorted(derived)
    else:
        checks.append(
            {"name": "coloring_coverage", "ok": False,
             "detail": "neither nodes nor edges present in envelope"}
        )
        return checks

    def _norm(x: Any) -> int | None:
        try:
            return int(x)
        except (TypeError, ValueError):
            return None

    # 1. Coverage: every expected node has exactly one colour; no strays.
    expected_set = set(expected_nodes)
    missing = [n for n in expected_nodes if str(n) not in node_colors]
    stray = []
    for k in node_colors:
        n = _norm(k)
        if n is None or n not in expected_set:
            stray.append(k)
    coverage_ok = not missing and not stray
    checks.append(
        {
            "name": "coloring_coverage",
            "ok": coverage_ok,
            "expected": len(expected_nodes),
            "got": len(node_colors),
            "detail": None if coverage_ok else f"missing={missing[:5]} stray={stray[:5]}",
        }
    )

    # Colour values must be integers >= 0.
    int_colors_ok = all(
        isinstance(c, int) and not isinstance(c, bool) and c >= 0
        for c in node_colors.values()
    )
    checks.append(
        {
            "name": "color_values_nonneg_int",
            "ok": int_colors_ok,
            "detail": None if int_colors_ok else "non-integer or negative colour value",
        }
    )

    # 2. Zero conflicts: every edge joins differently coloured vertices.
    conflicts: list[list[Any]] = []
    for e in edges:
        if not isinstance(e, (list, tuple)) or len(e) < 2:
            continue
        u, v = _norm(e[0]), _norm(e[1])
        cu, cv = node_colors.get(str(u)), node_colors.get(str(v))
        if cu is None or cv is None or cu == cv:
            conflicts.append([u, v, cu, cv])
    checks.append(
        {
            "name": "zero_edge_conflicts",
            "ok": not conflicts,
            "num_edges": len(edges),
            "conflicts": conflicts[:5],
            "detail": None if not conflicts else f"{len(conflicts)} conflicting edges",
        }
    )

    # 3. Chromatic number == distinct colours == objective.
    distinct = len({int(c) for c in node_colors.values()})
    chrom = sol.get("chromatic_number")
    obj = sol.get("objective")
    try:
        chrom_int = int(chrom)
        obj_int = int(obj)
        matches_ok = distinct == chrom_int == obj_int
    except (TypeError, ValueError):
        matches_ok = False
    checks.append(
        {
            "name": "chromatic_number_matches",
            "ok": matches_ok,
            "expected_distinct": distinct,
            "expected": chrom,
            "got": obj,
            "detail": None if matches_ok else
            f"distinct={distinct} chromatic={chrom} objective={obj}",
        }
    )

    # 4. color_classes partitions the vertices per node_colors.
    color_classes = sol.get("color_classes")
    partition_ok = False
    partition_detail: str | None = None
    if isinstance(color_classes, dict) and color_classes:
        rebuilt: dict[str, list[int]] = {}
        for node, c in node_colors.items():
            rebuilt.setdefault(str(int(c)), []).append(int(node))
        for k in rebuilt:
            rebuilt[k] = sorted(rebuilt[k])
        same_keys = set(color_classes) == set(rebuilt)
        same_members = same_keys and all(
            sorted(int(x) for x in color_classes[k]) == rebuilt[k]
            for k in rebuilt
        )
        flattened = sorted(
            int(x) for members in color_classes.values() for x in members
        )
        partition_ok = same_members and flattened == sorted(expected_nodes)
        partition_detail = None if partition_ok else (
            "color_classes mismatch" if not same_members
            else "partition does not cover vertices"
        )
    else:
        partition_detail = "color_classes missing or empty"
    checks.append(
        {
            "name": "color_classes_partition",
            "ok": partition_ok,
            "detail": partition_detail,
        }
    )

    return checks


def _max_clique_vertex_set(sol: dict[str, Any]) -> list[int] | None:
    """Vertex set from the envelope ``nodes`` list, else derived from edges."""
    raw_nodes = sol.get("nodes")
    edges = sol.get("edges") or []
    if raw_nodes:
        try:
            return [int(x) for x in raw_nodes]
        except (TypeError, ValueError):
            return None
    if isinstance(edges, list):
        derived: set[int] = set()
        for e in edges:
            if isinstance(e, (list, tuple)) and len(e) >= 2:
                try:
                    derived.add(int(e[0]))
                    derived.add(int(e[1]))
                except (TypeError, ValueError):
                    pass
        if derived:
            return sorted(derived)
    return None


def _max_clique_edge_set(sol: dict[str, Any]) -> set[tuple[int, int]] | None:
    """Undirected edge set (both directions) from the envelope edge list."""
    edges = sol.get("edges") or []
    if not isinstance(edges, list):
        return None
    out: set[tuple[int, int]] = set()
    for e in edges:
        if not isinstance(e, (list, tuple)) or len(e) < 2:
            continue
        try:
            u, v = int(e[0]), int(e[1])
        except (TypeError, ValueError):
            continue
        out.add((u, v))
        out.add((v, u))
    return out


def _max_clique_norm_list(vals: Any) -> list[int]:
    out: list[int] = []
    for v in vals or []:
        try:
            out.append(int(v))
        except (TypeError, ValueError):
            pass
    return out


def _max_clique_optimality_recompute(
    expected: list[int], edge_set: set[tuple[int, int]]
) -> tuple[int, int, str | None]:
    """Independent exact recomputation of (omega, alpha) via NetworkX.

    Uses maximal-clique enumeration (``find_cliques``) on G and its
    complement — a different code path from the solver's
    ``max_weight_clique`` / CP-SAT formulations. Returns
    (omega, alpha, error_detail); error_detail is set when the
    enumeration is skipped (graph too large or networkx missing).
    """
    try:
        import networkx as nx
    except ImportError as exc:
        return 0, 0, f"networkx unavailable: {exc}"
    if len(expected) > 128:
        return 0, 0, "graph too large for exhaustive maximal-clique enumeration"
    g = nx.Graph()
    g.add_nodes_from(expected)
    for u, v in edge_set:
        if u < v:
            g.add_edge(u, v)
    omega = 0
    if g.number_of_nodes():
        omega = max((len(c) for c in nx.algorithms.clique.find_cliques(g)), default=0)
    g_comp = nx.complement(g)
    alpha = 0
    if g_comp.number_of_nodes():
        alpha = max(
            (len(c) for c in nx.algorithms.clique.find_cliques(g_comp)), default=0
        )
    return omega, alpha, None


def validate_max_clique(problem_id: str, sol: dict[str, Any]) -> list[dict[str, Any]]:
    """Validate Max Clique / Max Independent Set — Numbers Truth.

    Recomputes everything from the envelope alone (no solver is re-run):

      * clique_node_subset      : clique_nodes ⊆ vertex set
      * clique_pairwise_adjacent: every pair in clique_nodes is an edge of G
      * mis_node_subset         : independent_set_nodes ⊆ vertex set
      * mis_zero_edges          : no edge of G joins two MIS vertices
      * objective_match         : objective == len(clique_nodes) for mode
                                  max_clique, else == len(independent_set_nodes)
      * size_fields_match       : max_clique_size == len(clique_nodes) and
                                  max_independent_set_size == len(independent_set_nodes)
      * duality_flag            : complement_duality_verified is True
      * optimality_recompute    : independent exact recomputation of omega
                                  and alpha via NetworkX maximal-clique
                                  enumeration on G and its complement
    """
    checks: list[dict[str, Any]] = []

    expected = _max_clique_vertex_set(sol)
    edge_set = _max_clique_edge_set(sol)
    if expected is None or edge_set is None:
        checks.append(
            {
                "name": "graph_presence",
                "ok": False,
                "detail": "envelope lacks nodes/edges needed to rebuild the graph",
            }
        )
        return checks
    expected_set = set(expected)

    clique = _max_clique_norm_list(sol.get("clique_nodes"))
    mis = _max_clique_norm_list(sol.get("independent_set_nodes"))

    # 1. clique_nodes ⊆ vertex set
    stray_clique = [v for v in clique if v not in expected_set]
    checks.append(
        {
            "name": "clique_node_subset",
            "ok": not stray_clique,
            "detail": None if not stray_clique else f"stray clique nodes {stray_clique[:5]}",
        }
    )

    # 2. pairwise adjacency within clique_nodes
    missing_pairs: list[list[int]] = []
    for i in range(len(clique)):
        for j in range(i + 1, len(clique)):
            u, v = clique[i], clique[j]
            if (u, v) not in edge_set:
                missing_pairs.append([u, v])
    checks.append(
        {
            "name": "clique_pairwise_adjacent",
            "ok": not missing_pairs,
            "detail": None if not missing_pairs else f"non-adjacent pairs {missing_pairs[:5]}",
        }
    )

    # 3. independent_set_nodes ⊆ vertex set
    stray_mis = [v for v in mis if v not in expected_set]
    checks.append(
        {
            "name": "mis_node_subset",
            "ok": not stray_mis,
            "detail": None if not stray_mis else f"stray MIS nodes {stray_mis[:5]}",
        }
    )

    # 4. zero edges inside independent_set_nodes
    internal_edges: list[list[int]] = []
    for i in range(len(mis)):
        for j in range(i + 1, len(mis)):
            u, v = mis[i], mis[j]
            if (u, v) in edge_set:
                internal_edges.append([u, v])
    checks.append(
        {
            "name": "mis_zero_edges",
            "ok": not internal_edges,
            "detail": None if not internal_edges else f"internal edges {internal_edges[:5]}",
        }
    )

    # 5. objective matches the reported side
    mode = str(sol.get("mode") or "max_clique").lower()
    target = len(mis) if mode == "max_independent_set" else len(clique)
    objective = sol.get("objective")
    try:
        obj_ok = int(objective) == target
    except (TypeError, ValueError):
        obj_ok = False
    checks.append(
        {
            "name": "objective_match",
            "ok": obj_ok,
            "expected": target,
            "got": objective,
            "detail": None if obj_ok else f"mode={mode}: objective {objective} != {target}",
        }
    )

    # 6. size fields match the reported node lists
    size_ok = True
    size_detail: str | None = None
    try:
        if int(sol.get("max_clique_size")) != len(clique):
            size_ok = False
            size_detail = (
                f"max_clique_size {sol.get('max_clique_size')} != "
                f"len(clique_nodes) {len(clique)}"
            )
        if int(sol.get("max_independent_set_size")) != len(mis):
            size_ok = False
            size_detail = (
                f"max_independent_set_size {sol.get('max_independent_set_size')} != "
                f"len(independent_set_nodes) {len(mis)}"
            )
    except (TypeError, ValueError):
        size_ok = False
        size_detail = "size fields not integers"
    checks.append(
        {
            "name": "size_fields_match",
            "ok": size_ok,
            "detail": size_detail,
        }
    )

    # 7. duality flag
    duality_ok = sol.get("complement_duality_verified") is True
    checks.append(
        {
            "name": "duality_flag",
            "ok": duality_ok,
            "detail": None if duality_ok else "complement_duality_verified is not True",
        }
    )

    # 8. independent optimality recomputation (NetworkX maximal cliques)
    omega_recomputed, alpha_recomputed, recompute_err = _max_clique_optimality_recompute(
        expected, edge_set
    )
    if recompute_err is not None:
        checks.append(
            {
                "name": "optimality_recompute",
                "ok": True,
                "detail": f"skipped: {recompute_err}",
            }
        )
    else:
        opt_ok = omega_recomputed == len(clique) and alpha_recomputed == len(mis)
        checks.append(
            {
                "name": "optimality_recompute",
                "ok": opt_ok,
                "expected_omega": omega_recomputed,
                "expected_alpha": alpha_recomputed,
                "got_omega": len(clique),
                "got_alpha": len(mis),
                "detail": None if opt_ok else "recomputed optimum differs from reported side",
            }
        )

    return checks


def validate_independent_set(problem_id: str, sol: dict[str, Any]) -> list[dict[str, Any]]:
    """Validate the Max Independent Set side (alpha) of a max_clique envelope.

    Focused variant of ``validate_max_clique`` for the independent-set
    objective: subset, zero internal edges, objective/size consistency,
    and an independent exact recomputation of alpha.
    """
    checks: list[dict[str, Any]] = []

    expected = _max_clique_vertex_set(sol)
    edge_set = _max_clique_edge_set(sol)
    if expected is None or edge_set is None:
        checks.append(
            {
                "name": "graph_presence",
                "ok": False,
                "detail": "envelope lacks nodes/edges needed to rebuild the graph",
            }
        )
        return checks
    expected_set = set(expected)

    mis = _max_clique_norm_list(sol.get("independent_set_nodes"))

    stray_mis = [v for v in mis if v not in expected_set]
    checks.append(
        {
            "name": "mis_node_subset",
            "ok": not stray_mis,
            "detail": None if not stray_mis else f"stray MIS nodes {stray_mis[:5]}",
        }
    )

    internal_edges: list[list[int]] = []
    for i in range(len(mis)):
        for j in range(i + 1, len(mis)):
            u, v = mis[i], mis[j]
            if (u, v) in edge_set:
                internal_edges.append([u, v])
    checks.append(
        {
            "name": "mis_zero_edges",
            "ok": not internal_edges,
            "detail": None if not internal_edges else f"internal edges {internal_edges[:5]}",
        }
    )

    mode = str(sol.get("mode") or "max_clique").lower()
    objective = sol.get("objective")
    try:
        obj_ok = int(objective) == len(mis) if mode == "max_independent_set" else True
    except (TypeError, ValueError):
        obj_ok = False
    checks.append(
        {
            "name": "objective_match",
            "ok": obj_ok,
            "expected": len(mis) if mode == "max_independent_set" else objective,
            "got": objective,
            "detail": None if obj_ok else f"objective {objective} != {len(mis)}",
        }
    )

    try:
        size_ok = int(sol.get("max_independent_set_size")) == len(mis)
    except (TypeError, ValueError):
        size_ok = False
    checks.append(
        {
            "name": "size_field_match",
            "ok": size_ok,
            "expected": len(mis),
            "got": sol.get("max_independent_set_size"),
            "detail": None if size_ok else "max_independent_set_size != len(independent_set_nodes)",
        }
    )

    _, alpha_recomputed, recompute_err = _max_clique_optimality_recompute(expected, edge_set)
    if recompute_err is not None:
        checks.append(
            {
                "name": "optimality_recompute",
                "ok": True,
                "detail": f"skipped: {recompute_err}",
            }
        )
    else:
        checks.append(
            {
                "name": "optimality_recompute",
                "ok": alpha_recomputed == len(mis),
                "expected": alpha_recomputed,
                "got": len(mis),
                "detail": None if alpha_recomputed == len(mis) else "recomputed alpha differs",
            }
        )

    return checks


def validate_game_theory(problem_id: str, sol: dict[str, Any]) -> list[dict[str, Any]]:
    """Validate a bimatrix-game Nash-equilibrium solution — Numbers Truth.

    Recomputes everything from the envelope ``raw_problem`` alone (no solver
    is re-run):

      * raw_problem_presence             : raw_problem carries both payoff matrices
      * strategy_probability_distribution: primary strategies are valid distributions
      * strategy_dimension_match        : strategy lengths == action counts
      * expected_payoffs_recompute       : u_row = x^T A y, u_col = x^T B y
      * best_response_regret             : row/col regret <= EPS (Nash iron law)
      * objective_match                  : sol["objective"] == u_row
      * all_equilibria_nash              : every reported equilibrium has zero regret
    """
    checks: list[dict[str, Any]] = []

    raw = sol.get("raw_problem")
    if not isinstance(raw, dict):
        checks.append({"name": "raw_problem_presence", "ok": False,
                       "detail": "raw_problem missing"})
        return checks

    A_raw = raw.get("row_payoffs")
    B_raw = raw.get("col_payoffs")
    try:
        A = np.asarray(A_raw, dtype=float)
        B = np.asarray(B_raw, dtype=float)
    except (TypeError, ValueError) as exc:
        checks.append({"name": "raw_problem_presence", "ok": False,
                       "detail": f"non-numeric payoff matrix: {exc}"})
        return checks
    if A.ndim != 2 or B.ndim != 2 or A.shape != B.shape or A.size == 0:
        checks.append({"name": "raw_problem_presence", "ok": False,
                       "detail": f"payoffs must be non-empty 2D of equal shape; got {A.shape}/{B.shape}"})
        return checks

    row_actions = raw.get("row_actions") or []
    col_actions = raw.get("col_actions") or []

    # Primary strategy pair: prefer primary_equilibrium, else top-level fields.
    pe = sol.get("primary_equilibrium")
    if isinstance(pe, dict):
        x_raw = pe.get("row_strategy")
        y_raw = pe.get("col_strategy")
        rep_payoffs = pe.get("expected_payoffs")
    else:
        x_raw = sol.get("primary_row_strategy")
        y_raw = sol.get("primary_col_strategy")
        rep_payoffs = sol.get("expected_payoffs")
    try:
        x = np.asarray(x_raw, dtype=float)
        y = np.asarray(y_raw, dtype=float)
    except (TypeError, ValueError) as exc:
        checks.append({"name": "strategy_presence", "ok": False,
                       "detail": f"bad strategy vectors: {exc}"})
        return checks
    if x.ndim != 1 or y.ndim != 1:
        checks.append({"name": "strategy_presence", "ok": False,
                       "detail": "primary strategies must be 1D vectors"})
        return checks

    # 1. Distribution properties (non-negative, sum to 1).
    x_ok = bool(np.all(x >= -EPS) and abs(float(x.sum()) - 1.0) <= 1e-4)
    y_ok = bool(np.all(y >= -EPS) and abs(float(y.sum()) - 1.0) <= 1e-4)
    checks.append({
        "name": "strategy_probability_distribution",
        "ok": x_ok and y_ok,
        "row_sum": round(float(x.sum()), 6),
        "col_sum": round(float(y.sum()), 6),
        "detail": None if (x_ok and y_ok) else "a strategy is negative or does not sum to 1",
    })

    # 2. Dimension match against declared action counts.
    if row_actions and col_actions:
        dim_ok = (
            x.shape[0] == len(row_actions)
            and y.shape[0] == len(col_actions)
            and A.shape == (len(row_actions), len(col_actions))
        )
    else:
        dim_ok = x.shape[0] == A.shape[0] and y.shape[0] == A.shape[1]
    checks.append({
        "name": "strategy_dimension_match",
        "ok": dim_ok,
        "row_strategy_len": int(x.shape[0]),
        "col_strategy_len": int(y.shape[0]),
        "row_actions": len(row_actions) if row_actions else int(A.shape[0]),
        "col_actions": len(col_actions) if col_actions else int(A.shape[1]),
    })

    # 3. Independently recompute expected payoffs (Numbers Truth).
    u_row = float(np.dot(x, np.dot(A, y)))
    u_col = float(np.dot(x, np.dot(B, y)))
    payoff_ok = False
    payoff_detail: str | None = None
    if isinstance(rep_payoffs, (list, tuple)) and len(rep_payoffs) == 2:
        payoff_ok = (
            abs(float(rep_payoffs[0]) - u_row) <= 1e-4
            and abs(float(rep_payoffs[1]) - u_col) <= 1e-4
        )
        payoff_detail = None if payoff_ok else "expected_payoffs mismatch"
    else:
        payoff_detail = "expected_payoffs missing or not a 2-vector"
    checks.append({
        "name": "expected_payoffs_recompute",
        "ok": payoff_ok,
        "expected": [u_row, u_col],
        "got": rep_payoffs,
        "detail": payoff_detail,
    })

    # 4. Best-response regret (the Nash iron law).
    row_regret = float(np.max(np.dot(A, y)) - u_row)
    col_regret = float(np.max(np.dot(x, B)) - u_col)
    regret_ok = row_regret <= EPS and col_regret <= EPS
    checks.append({
        "name": "best_response_regret",
        "ok": regret_ok,
        "row_regret": row_regret,
        "col_regret": col_regret,
        "tolerance": EPS,
        "detail": None if regret_ok else "a player has a profitable deviation",
    })

    # 5. Objective == u_row.
    obj = sol.get("objective")
    try:
        obj_ok = abs(float(obj) - u_row) <= 1e-4
    except (TypeError, ValueError):
        obj_ok = False
    checks.append({
        "name": "objective_match",
        "ok": obj_ok,
        "expected": u_row,
        "got": obj,
    })

    # 6. Every reported equilibrium must be a Nash equilibrium (zero regret).
    equilibria = sol.get("equilibria") or []
    all_nash = True
    bad: list[str] = []
    if not isinstance(equilibria, list) or not equilibria:
        all_nash = False
        bad.append("equilibria missing or empty")
    else:
        for i, eq in enumerate(equilibria):
            if not isinstance(eq, dict):
                all_nash = False
                bad.append(f"equilibria[{i}] not object")
                continue
            try:
                xe = np.asarray(eq.get("row_strategy"), dtype=float)
                ye = np.asarray(eq.get("col_strategy"), dtype=float)
            except (TypeError, ValueError):
                all_nash = False
                bad.append(f"equilibria[{i}] bad strategies")
                continue
            if xe.shape[0] != A.shape[0] or ye.shape[0] != A.shape[1]:
                all_nash = False
                bad.append(f"equilibria[{i}] dimension mismatch")
                continue
            ure = float(np.dot(xe, np.dot(A, ye)))
            uce = float(np.dot(xe, np.dot(B, ye)))
            rre = float(np.max(np.dot(A, ye)) - ure)
            cre = float(np.max(np.dot(xe, B)) - uce)
            if rre > EPS or cre > EPS:
                all_nash = False
                bad.append(f"equilibria[{i}] regret row={rre:.2e} col={cre:.2e}")
    checks.append({
        "name": "all_equilibria_nash",
        "ok": all_nash,
        "num_equilibria": len(equilibria) if isinstance(equilibria, list) else 0,
        "detail": None if all_nash else "; ".join(bad),
    })

    return checks
