"""Zero-LLM deterministic Chinese-English OR query expansion and FTS5 tokenization."""

from __future__ import annotations

import re

__all__ = [
    "expand_query",
    "extract_fts_terms",
]

_ASCII_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+")
_HYPHEN_COMPOUND_RE = re.compile(r"[A-Za-z0-9]+(?:-[A-Za-z0-9]+)+")
_CJK_RUN_RE = re.compile(r"[\u4e00-\u9fff]+")

# Longest-first matching avoids subsumed fragments overriding specific compound terms.
_ZH_TO_EN_TERMS: dict[str, tuple[str, ...]] = {
    # Routing & Graph
    "最短路径": ("shortest", "path", "dijkstra"),
    "最短路": ("shortest", "path", "dijkstra"),
    "迪杰斯特拉": ("dijkstra", "shortest", "path"),
    "旅行商": ("tsp", "traveling", "salesman", "subtour"),
    "带时间窗车辆路径": ("vrptw", "vehicle", "routing", "time", "window"),
    "车辆路径": ("cvrp", "vehicle", "routing"),
    "车队路径": ("cvrp", "vehicle", "routing"),
    "路径优化": ("routing", "vehicle", "vrp"),
    "冷链配送": ("vrptw", "vehicle", "routing", "time", "window"),
    "配送": ("delivery", "routing", "vrp"),
    "冷链": ("vrptw", "time", "window", "routing"),
    "软时间窗": ("vrptw", "soft", "time", "window", "penalty"),
    "时间窗": ("vrptw", "time", "window"),
    "超时罚款": ("soft", "time", "window", "penalty", "vrptw"),
    "载重约束": ("capacity", "constraint", "cvrp"),
    "容量约束": ("capacity", "constraint", "cvrp"),
    "子回路": ("subtour", "elimination", "mtz", "circuit"),
    "最大流": ("max", "flow", "network", "ford"),
    "最小费用流": ("min", "cost", "network", "flow"),
    "网络流": ("network", "flow", "max"),
    # Industrial & Project Scheduling
    "柔性作业车间": ("fjssp", "flexible", "job", "shop", "scheduling"),
    "柔性车间": ("fjssp", "flexible", "job", "shop", "scheduling"),
    "作业车间": ("jssp", "job", "shop", "scheduling", "makespan"),
    "车间调度": ("jssp", "job", "shop", "scheduling", "makespan"),
    "流水车间": ("flow", "shop", "scheduling", "makespan"),
    "最小完工时间": ("makespan", "scheduling", "jssp"),
    "最大完工时间": ("makespan", "scheduling", "jssp"),
    "完工时间": ("makespan", "scheduling"),
    "换模时间": ("sequence", "dependent", "setup", "time", "scheduling"),
    "准备时间": ("setup", "time", "scheduling"),
    "切换时间": ("setup", "time", "sequence", "dependent"),
    "换模": ("setup", "time", "sequence", "dependent", "scheduling"),
    "关键路径": ("cpm", "critical", "path", "rcpsp"),
    "紧前约束": ("precedence", "constraint", "rcpsp"),
    "项目调度": ("rcpsp", "project", "scheduling", "cumulative"),
    "人员调度": ("staff", "rostering", "shift", "scheduling"),
    "排班": ("staff", "rostering", "shift", "scheduling"),
    "轮班": ("shift", "rostering", "scheduling"),
    "区间覆盖": ("interval", "coverage", "scheduling"),
    "机器调度": ("machine", "scheduling", "makespan"),
    "调度": ("scheduling", "makespan"),
    # Cutting, Packing & Polyomino
    "管材切割": ("tube", "cutting", "stock", "column", "generation"),
    "二维装箱": ("bin", "packing", "two", "dimensional"),
    "三维装箱": ("bin", "packing", "three", "dimensional"),
    "下料": ("cutting", "stock", "column", "generation"),
    "切割": ("cutting", "stock", "column", "generation"),
    "套料": ("cutting", "stock", "nesting", "packing"),
    "装箱": ("bin", "packing", "knapsack"),
    "多联骨牌": ("polyomino", "exact", "cover", "cpsat"),
    "精确覆盖": ("exact", "cover", "polyomino", "cpsat"),
    # Facility & Supply Chain
    "仓库选址": ("facility", "location", "cflp"),
    "设施选址": ("facility", "location", "cflp"),
    "枢纽选址": ("hub", "location", "network"),
    "二次指派": ("qap", "quadratic", "assignment"),
    "指派问题": ("assignment", "problem", "bipartite"),
    "选址": ("facility", "location", "cflp"),
    "供应链": ("supply", "chain", "network", "design"),
    # Energy & Microgrid
    "微电网": ("microgrid", "energy", "dispatch", "battery"),
    "光储充": ("microgrid", "photovoltaic", "battery", "energy"),
    "微网": ("microgrid", "energy", "dispatch"),
    "削峰填谷": ("peak", "shaving", "energy", "battery", "dispatch"),
    "分时电价": ("tou", "time", "tariff", "energy"),
    "荷电状态": ("soc", "battery", "energy", "charge"),
    "充放电": ("charge", "discharge", "battery", "energy"),
    "光伏储能": ("photovoltaic", "battery", "energy", "dispatch"),
    "储能": ("battery", "storage", "energy", "dispatch"),
    "光伏": ("photovoltaic", "solar", "energy"),
    "滚动时域": ("rolling", "horizon", "mpc"),
    # Inventory, Finance, Stochastic & Game
    "安全库存": ("safety", "stock", "inventory"),
    "库存优化": ("inventory", "lot", "sizing", "newsvendor"),
    "批量决策": ("lot", "sizing", "wagner", "whitin", "clsp"),
    "库存": ("inventory", "lot", "sizing"),
    "报童": ("newsvendor", "stochastic", "inventory"),
    "投资组合": ("portfolio", "optimization", "markowitz"),
    "均值方差": ("markowitz", "mean", "variance", "portfolio"),
    "风险平价": ("risk", "parity", "portfolio"),
    "随机规划": ("stochastic", "programming", "two", "stage"),
    "两阶段": ("two", "stage", "stochastic"),
    "鲁棒优化": ("robust", "optimization", "uncertainty"),
    "收益管理": ("revenue", "management", "pricing"),
    "定价": ("pricing", "revenue", "optimization"),
    "纳什均衡": ("nash", "equilibrium", "game", "theory"),
    "博弈论": ("game", "theory", "nash", "equilibrium"),
    "博弈": ("game", "theory", "equilibrium"),
    # Formulations, Solvers & Validation
    "混合整数规划": ("milp", "mixed", "integer", "programming"),
    "整数规划": ("integer", "programming", "milp", "branch"),
    "线性规划": ("linear", "programming", "simplex", "highs"),
    "非线性规划": ("nonlinear", "programming", "minlp", "convex"),
    "凸优化": ("convex", "optimization", "qp", "portfolio"),
    "约束规划": ("constraint", "programming", "cpsat", "circuit"),
    "列生成": ("column", "generation", "pricing", "master"),
    "割平面": ("cutting", "plane", "lazy", "constraint"),
    "本德尔斯": ("benders", "decomposition", "subproblem"),
    "拉格朗日": ("lagrangian", "relaxation", "dual"),
    "动态规划": ("dynamic", "programming", "bellman"),
    "大邻域搜索": ("alns", "large", "neighborhood", "search"),
    "模拟退火": ("simulated", "annealing", "metaheuristic"),
    "禁忌搜索": ("tabu", "search", "metaheuristic"),
    "遗传算法": ("genetic", "algorithm", "metaheuristic"),
    "启发式": ("heuristic", "metaheuristic"),
    "图着色": ("graph", "coloring", "cpsat"),
    "最大团": ("max", "clique", "graph"),
    "量子退火": ("qubo", "ising", "annealing"),
    "不可行": ("infeasible", "iis", "constraint"),
    "目标值": ("objective", "recompute", "validate"),
}

_SORTED_ZH_KEYS: tuple[str, ...] = tuple(
    sorted(_ZH_TO_EN_TERMS.keys(), key=len, reverse=True)
)

_ACRONYM_EXPANSIONS: dict[str, tuple[str, ...]] = {
    "tsp": ("traveling", "salesman", "subtour"),
    "vrp": ("vehicle", "routing", "capacity"),
    "jssp": ("job", "shop", "scheduling", "makespan"),
    "fjssp": ("flexible", "job", "shop", "scheduling"),
    "cvrp": ("capacitated", "vehicle", "routing"),
    "vrptw": ("vehicle", "routing", "time", "window"),
    "rcpsp": ("project", "scheduling", "cumulative", "precedence"),
    "cflp": ("capacitated", "facility", "location"),
    "clsp": ("capacitated", "lot", "sizing"),
    "qap": ("quadratic", "assignment"),
    "soc": ("battery", "state", "charge", "energy"),
    "tou": ("time", "use", "tariff", "energy"),
    "mtz": ("subtour", "elimination", "tsp"),
    "dfj": ("subtour", "elimination", "cutting", "plane"),
    "cpsat": ("constraint", "programming", "circuit"),
    "ortools": ("routing", "cpsat", "solver"),
    "branchandprice": ("column", "generation", "pricing", "branch"),
    "branchandbound": ("milp", "integer", "programming", "branch"),
    "branchandcut": ("cutting", "plane", "milp", "branch"),
    "qubo": ("quadratic", "binary", "ising"),
    "mpc": ("rolling", "horizon", "control"),
    "milp": ("mixed", "integer", "linear", "programming"),
    "minlp": ("mixed", "integer", "nonlinear", "programming"),
    "alns": ("large", "neighborhood", "search"),
    "forbid": ("forbidden",),
}

_CLASS_ANCHORS: dict[str, tuple[str, ...]] = {
    "shortest_path": ("shortest", "path", "dijkstra"),
    "network_flow": ("network", "flow", "max"),
    "tsp": ("tsp", "subtour", "circuit"),
    "vrp": ("vrp", "vehicle", "routing"),
    "cvrp": ("cvrp", "capacity", "routing"),
    "vrptw": ("vrptw", "time", "window"),
    "pyvrp": ("pyvrp", "vehicle", "routing"),
    "routing": ("vehicle", "routing", "vrp"),
    "jssp": ("jssp", "scheduling", "makespan"),
    "fjssp": ("fjssp", "flexible", "scheduling"),
    "job_shop": ("job", "shop", "scheduling"),
    "rcpsp": ("rcpsp", "precedence", "cumulative"),
    "staff_rostering": ("rostering", "shift", "scheduling"),
    "tube_cut": ("cutting", "stock", "column"),
    "polyomino_cover": ("polyomino", "exact", "cover"),
    "bin_packing": ("bin", "packing", "knapsack"),
    "facility_location": ("facility", "location", "cflp"),
    "hub_location": ("hub", "location"),
    "qap": ("quadratic", "assignment"),
    "lot_sizing": ("lot", "sizing", "wagner"),
    "portfolio_opt": ("portfolio", "markowitz", "convex"),
    "stochastic_lp": ("stochastic", "two", "stage"),
    "microgrid_dispatch": ("energy", "battery", "dispatch"),
    "nlp_minlp": ("nonlinear", "convex", "minlp"),
    "interval_coverage": ("interval", "coverage", "scheduling"),
    "qubo_ising": ("qubo", "ising"),
    "graph_coloring": ("graph", "coloring"),
    "max_clique": ("max", "clique"),
    "game_theory": ("game", "theory", "equilibrium"),
}

_GENERIC_CLASSES: frozenset[str] = frozenset(
    {"", "unknown", "unregistered", "general_or", "general_optimization"}
)


def _match_zh_phrases_in_text(text: str) -> list[str]:
    """Return longest-first non-overlapping Chinese glossary matches found in ``text``."""
    matched: list[str] = []
    occupied: list[tuple[int, int]] = []
    for phrase in _SORTED_ZH_KEYS:
        start = 0
        while True:
            idx = text.find(phrase, start)
            if idx < 0:
                break
            end = idx + len(phrase)
            if not any(idx >= s and end <= e for s, e in occupied):
                matched.append(phrase)
                occupied.append((idx, end))
            start = idx + 1
    return matched


def expand_query(
    query: str,
    problem_class: str | None = None,
    *,
    max_added_terms: int = 14,
) -> tuple[str, list[str]]:
    """Expand a query deterministically with English OR terms without dropping raw tokens."""
    raw = (query or "").strip()
    if not raw and not problem_class:
        return "", []

    ascii_ordered = [t.lower() for t in _ASCII_TOKEN_RE.findall(raw)]
    existing_ascii = set(ascii_ordered)
    added: list[str] = []
    added_seen: set[str] = set()

    def _append_terms(terms: tuple[str, ...]) -> None:
        for term in terms:
            tl = term.lower()
            if tl in existing_ascii or tl in added_seen:
                continue
            added_seen.add(tl)
            added.append(tl)
            if len(added) >= max_added_terms:
                return

    for zh_phrase in _match_zh_phrases_in_text(raw):
        _append_terms(_ZH_TO_EN_TERMS[zh_phrase])
        if len(added) >= max_added_terms:
            break

    if len(added) < max_added_terms:
        compound_keys = [
            c.replace("-", "").lower() for c in _HYPHEN_COMPOUND_RE.findall(raw)
        ]
        for tok in [*compound_keys, *ascii_ordered]:
            if tok in _ACRONYM_EXPANSIONS:
                _append_terms(_ACRONYM_EXPANSIONS[tok])
                if len(added) >= max_added_terms:
                    break

    if len(added) < max_added_terms and problem_class:
        pc = problem_class.strip().lower()
        if pc not in _GENERIC_CLASSES and pc in _CLASS_ANCHORS:
            _append_terms(_CLASS_ANCHORS[pc][:3])

    if not added:
        return raw, []
    expanded = f"{raw} {' '.join(added)}".strip() if raw else " ".join(added)
    return expanded, added[:max_added_terms]


def extract_fts_terms(query: str, *, max_terms: int = 24) -> list[str]:
    """Extract FTS5-safe ASCII words and CJK phrases/bigrams from ``query``."""
    raw = (query or "").strip()
    if not raw:
        return []

    terms: list[str] = []
    seen_lower: set[str] = set()

    def _push(term: str) -> None:
        key = term.lower()
        if not key or key in seen_lower:
            return
        seen_lower.add(key)
        terms.append(term)

    ascii_tokens = _ASCII_TOKEN_RE.findall(raw)
    multi_ascii = [t for t in ascii_tokens if len(t) >= 2]
    chosen_ascii = multi_ascii if multi_ascii else ascii_tokens
    for tok in chosen_ascii:
        _push(tok)
        if len(terms) >= max_terms:
            return terms[:max_terms]

    for run in _CJK_RUN_RE.findall(raw):
        matched_zh = _match_zh_phrases_in_text(run)
        for ph in matched_zh:
            _push(ph)
            if len(terms) >= max_terms:
                return terms[:max_terms]
        if len(run) <= 4:
            if len(run) >= 2:
                _push(run)
        elif not matched_zh:
            for i in range(0, len(run) - 1):
                _push(run[i : i + 2])
                if len(terms) >= max_terms:
                    return terms[:max_terms]
        if len(terms) >= max_terms:
            return terms[:max_terms]

    if not terms:
        for ch_tok in ascii_tokens:
            _push(ch_tok)
    return terms[:max_terms]
