"""Facade re-exporting independent validators for extended OptDesk solvers.

Implementations live in cohesive domain modules under ``tools/validators/``:
- ``scheduling.py``: JSSP, RCPSP, Staff Rostering
- ``routing_location.py``: PyVRP, Facility Location, Hub Location, QAP, Network Flow
- ``packing_inventory.py``: 1D/2D/3D Bin Packing, Lot Sizing
- ``finance_stochastic.py``: Portfolio Optimization, Stochastic LP
- ``graph_discrete.py``: Graph Coloring, Max Clique, Independent Set, QUBO/Ising, Game Theory
"""
from __future__ import annotations

from .finance_stochastic import validate_portfolio, validate_stochastic_lp
from .graph_discrete import (
    validate_game_theory,
    validate_graph_coloring,
    validate_independent_set,
    validate_max_clique,
    validate_qubo_ising,
)
from .packing_inventory import validate_bin_packing, validate_lot_sizing
from .routing_location import (
    validate_facility_location,
    validate_hub_location,
    validate_network_flow,
    validate_pyvrp,
    validate_qap,
)
from .scheduling import validate_jssp, validate_rcpsp, validate_staff_rostering

__all__ = [
    "validate_bin_packing",
    "validate_facility_location",
    "validate_game_theory",
    "validate_graph_coloring",
    "validate_hub_location",
    "validate_independent_set",
    "validate_jssp",
    "validate_lot_sizing",
    "validate_max_clique",
    "validate_network_flow",
    "validate_portfolio",
    "validate_pyvrp",
    "validate_qap",
    "validate_qubo_ising",
    "validate_rcpsp",
    "validate_staff_rostering",
    "validate_stochastic_lp",
]
