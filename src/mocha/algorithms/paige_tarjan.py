"""Compatibility imports for the Paige–Tarjan bisimulation algorithms."""

from .bisimulation.paige_tarjan import (
    PaigeTarjanRefinement,
    PaigeTarjanSplit,
    PaigeTarjanStep,
    compute_paige_tarjan_partition,
    refine_ternary_bisimulation_partition,
    trace_paige_tarjan,
)

__all__ = [
    "PaigeTarjanRefinement",
    "PaigeTarjanSplit",
    "PaigeTarjanStep",
    "compute_paige_tarjan_partition",
    "refine_ternary_bisimulation_partition",
    "trace_paige_tarjan",
]
