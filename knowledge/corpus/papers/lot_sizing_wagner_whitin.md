# Lot Sizing: Wagner–Whitin DP and Capacitated CLSP

- kind: paper-note
- title: Lot Sizing: Wagner–Whitin DP and Capacitated CLSP
- source: curated
- domain: inventory_supply_chain

## Problem class

**Dynamic lot sizing** determines production/order quantities $x_t$ and setup binaries $y_t \in \{0,1\}$ over periods $t = 1, \dots, T$ to meet deterministic demand $d_t$ while minimizing setup costs $K_t y_t$, unit production costs $p_t x_t$, and inventory holding costs $h_t I_t$.

## Mathematical formulations

- **Inventory balance**: $I_t = I_{t-1} + x_t - d_t, \quad I_t \ge 0, \quad x_t \le M_t y_t$.
- **Uncapacitated Wagner–Whitin (WW)**: satisfies the **Zero-Inventory Ordering (ZIO)** property ($I_{t-1} x_t = 0$). Exact $O(T^2)$ dynamic programming (or $O(T \log T)$ with Wagelmans–Van Hoesel–Kolen):
  $$F(t) = \min_{1 \le j \le t} \left\{ F(j-1) + K_j + \sum_{k=j}^{t} d_k \left(p_j + \sum_{r=j}^{k-1} h_r\right) \right\}$$
- **Capacitated Lot Sizing Problem (CLSP)**: adds capacity constraint $x_t \le C_t y_t$ (or multi-item shared resource $\sum_i (a_i x_{it} + s_i y_{it}) \le C_t$). Solved via MIP (HiGHS) with tight facility-location / shortest-path reformulation ($w_{ijt}$ = demand of period $j$ produced in period $i$) for strong LP relaxations.

## OptDesk solver stack

- Product solver: `tools/solve_lotsizing.py` (exact Wagner–Whitin DP for uncapacitated instances + HiGHS MILP for CLSP).
- Numbers Truth: never estimate lot-sizing costs in prose; verify inventory balance and setup costs via `tools/validate_solution.py`.
