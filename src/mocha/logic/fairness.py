"""Immutable state-predicate fairness constraints,

LTL checkers require propositional LTL operands; CTL checkers allow CTL state
formulas. The operand names ``phi`` (Φ) and ``psi`` (Ψ) follow Principles of
Model Checking. Constraints do not refer directly to action occurrences.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Generic, TypeAlias, TypeVar

from .formula import Formula

# The predicate type records which kind of formula the operands contain;
# bound=Formula restricts it to Formula subclasses such as LTLFormula.
# Covariance preserves that subtype relationship: StrongFairness[LTLFormula]
# can be used wherever StrongFairness[Formula] is expected. This is safe because
# the frozen declarations prevent replacing an LTL operand with another formula
# type through that more general reference. The _co suffix denotes covariance.
Predicate_co = TypeVar("Predicate_co", bound=Formula, covariant=True)


@dataclass(frozen=True, slots=True)
class UnconditionalFairness(Generic[Predicate_co]):
    """Require ``GF psi`` (infinitely many states satisfying psi)."""

    psi: Predicate_co


@dataclass(frozen=True, slots=True)
class StrongFairness(Generic[Predicate_co]):
    """Require ``GF phi -> GF psi``."""

    phi: Predicate_co
    psi: Predicate_co


@dataclass(frozen=True, slots=True)
class WeakFairness(Generic[Predicate_co]):
    """Require ``FG phi -> GF psi``."""

    phi: Predicate_co
    psi: Predicate_co


FairnessConstraint: TypeAlias = (
    UnconditionalFairness[Predicate_co] | StrongFairness[Predicate_co] | WeakFairness[Predicate_co]
)


@dataclass(frozen=True, slots=True, init=False)
class FairnessAssumption(Generic[Predicate_co]):
    """A conjunction of constraints; the empty conjunction is true.

    The constructor snapshots an iterable into a tuple. Operand logic and
    declared proposition names are validated by the relevant checker.
    """

    constraints: tuple[FairnessConstraint[Predicate_co], ...]

    def __init__(self, constraints: Iterable[FairnessConstraint[Predicate_co]] = ()) -> None:
        constraint_tuple = tuple(constraints)
        for constraint in constraint_tuple:
            if not isinstance(constraint, (UnconditionalFairness, StrongFairness, WeakFairness)):
                raise TypeError("Expected an unconditional, strong, or weak fairness constraint")
            operands: tuple[Formula, ...] = (constraint.psi,)
            if isinstance(constraint, (StrongFairness, WeakFairness)):
                operands += (constraint.phi,)
            if any(not isinstance(operand, Formula) for operand in operands):
                raise TypeError("Fairness operands must be formulas")
        object.__setattr__(self, "constraints", constraint_tuple)


__all__ = [
    "FairnessAssumption", "FairnessConstraint", "StrongFairness",
    "UnconditionalFairness", "WeakFairness",
]
