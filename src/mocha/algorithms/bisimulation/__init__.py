"""State-labelled bisimulation algorithms and teaching traces."""

from ._core import (
    BisimulationComparisonResult,
    BisimulationRefinement,
    BisimulationStep,
    bisimulation_quotient,
    check_bisimilarity,
    compute_bisimulation_partition,
    refine_bisimulation_partition,
    trace_bisimulation,
)
from .paige_tarjan import (
    PaigeTarjanRefinement,
    PaigeTarjanSplit,
    PaigeTarjanStep,
    compute_paige_tarjan_partition,
    refine_ternary_bisimulation_partition,
    trace_paige_tarjan,
)

__all__ = [
    "BisimulationComparisonResult",
    "BisimulationRefinement",
    "BisimulationStep",
    "PaigeTarjanRefinement",
    "PaigeTarjanSplit",
    "PaigeTarjanStep",
    "bisimulation_quotient",
    "check_bisimilarity",
    "compute_bisimulation_partition",
    "compute_paige_tarjan_partition",
    "refine_bisimulation_partition",
    "refine_ternary_bisimulation_partition",
    "trace_bisimulation",
    "trace_paige_tarjan",
]
