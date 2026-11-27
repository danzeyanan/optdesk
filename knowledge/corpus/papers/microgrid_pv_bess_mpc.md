# Microgrid PV-BESS-EV Dispatch & Rolling-Horizon MPC

- kind: paper-note
- title: Microgrid PV-BESS-EV Dispatch & Rolling-Horizon MPC
- source: curated
- domain: microgrid_energy

## Problem class

Campus or industrial **PV-BESS-EV microgrid** optimal dispatch minimizes total electricity cost (time-of-use TOU tariff arbitrage + peak demand charge shaving / 削峰填谷 + battery degradation cost) subject to power balance, battery state-of-charge (SoC) dynamics, charge/discharge power limits, and EV charging deadlines.

## Mathematical formulation (LP / MILP)

- **Power balance** at each time step $t$:
  $$P^{\text{grid}}_t + P^{\text{pv}}_t + P^{\text{dis}}_t = P^{\text{load}}_t + P^{\text{ev}}_t + P^{\text{ch}}_t + P^{\text{curt}}_t$$
- **Battery SoC dynamics**:
  $$E_{t+1} = E_t + \eta_c P^{\text{ch}}_t \Delta t - \frac{1}{\eta_d} P^{\text{dis}}_t \Delta t, \quad E_{\min} \le E_t \le E_{\max}$$
- **Peak demand shaving**: $P^{\text{peak}} \ge P^{\text{grid}}_t \ \forall t$ with demand charge $c_{\text{peak}} P^{\text{peak}}$.
- **Rolling-horizon MPC**: solve finite-horizon LP/MILP at step $t$ using forecast $(\hat{P}^{\text{pv}}, \hat{P}^{\text{load}})$, execute only the first control action, advance clock, and re-solve with updated SoC and forecasts.
- **No-simultaneous-charging**: in pure LP with positive degradation/efficiency loss ($\eta_c \eta_d < 1$) and non-negative prices, simultaneous charging/discharging is naturally suboptimal; add binary $u_t \in \{0,1\}$ only when negative feed-in prices exist.

## OptDesk solver stack

- Product solver: `tools/solve_microgrid.py` (HiGHS / `scipy.optimize.milp` LP/MILP + rolling-horizon MPC) and `tools/microgrid_reporting.py`.
- Always verify energy balance, SoC bounds, and peak demand metrics via `tools/validate_solution.py`.
