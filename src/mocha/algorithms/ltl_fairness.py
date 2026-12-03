"""Expand fairness assumptions and reduce fair LTL checking to ordinary LTL."""

import builtins
from collections.abc import Hashable
from dataclasses import dataclass
from typing import Generic, TypeVar

from mocha.logic import ltl
from mocha.logic.fairness import (
    FairnessAssumption,
    StrongFairness,
    UnconditionalFairness,
)
from mocha.models.transition_system import TransitionSystem

from .ltl_model_checking import LTLModelCheckingResult, check_ltl

State = TypeVar("State", bound=Hashable)
Action = TypeVar("Action", bound=Hashable)


def _require_propositional(formula: ltl.LTLFormula) -> None:
    """Require a propositional LTL operand, including inside Boolean operations."""
    if not isinstance(formula, ltl.LTLFormula):
        raise TypeError("LTL fairness operands must be LTL formulas")
    if isinstance(formula, (ltl.BooleanConstant, ltl.Proposition)):
        return
    if isinstance(formula, ltl.Not):
        _require_propositional(formula.operand)
        return
    if isinstance(formula, (ltl.And, ltl.Or, ltl.Implies, ltl.Equiv)):
        _require_propositional(formula.left)
        _require_propositional(formula.right)
        return
    raise ValueError("LTL fairness operands must be propositional formulas")


def fairness_to_ltl(fairness: FairnessAssumption[ltl.LTLFormula]) -> ltl.LTLFormula:
    """Expand fairness constraints as in *Principles of Model Checking*.

    See Definition 5.25 (LTL Fairness Constraints and Assumptions).

    Unconditional fairness becomes ``GF psi``, strong fairness becomes
    ``GF phi -> GF psi``, and weak fairness becomes ``FG phi -> GF psi``.
    Constraints are conjoined in their input order; an empty assumption is true.

    Operands must be propositional LTL formulas: temporal operators raise
    ValueError and operands from other logics raise TypeError. No transition
    system is needed, so declared proposition names are not checked here.
    The assumption and its immutable operands are not modified.
    """
    if not isinstance(fairness, FairnessAssumption):
        raise TypeError("Expected a FairnessAssumption")

    expanded: list[ltl.LTLFormula] = []
    for constraint in fairness.constraints:
        _require_propositional(constraint.psi)
        recurrent_psi = ltl.Always(ltl.Eventually(constraint.psi))
        if isinstance(constraint, UnconditionalFairness):
            expanded.append(recurrent_psi)
        else:
            _require_propositional(constraint.phi)
            condition: ltl.LTLFormula
            if isinstance(constraint, StrongFairness):
                condition = ltl.Always(ltl.Eventually(constraint.phi))
            else:
                condition = ltl.Eventually(ltl.Always(constraint.phi))
            expanded.append(ltl.Implies(condition, recurrent_psi))

    if not expanded:
        return ltl.BooleanConstant(True)
    result = expanded[0]
    for formula in expanded[1:]:
        result = ltl.And(result, formula)
    return result


@dataclass(frozen=True, slots=True)
class FairLTLModelCheckingResult(Generic[State]):
    """The original property, fairness assumption, and ordinary LTL proof.

    ``fairness_formula`` is the expanded assumption; ``checked_formula`` is
    its implication to the original ``property``. ``checking`` retains the
    existing automata, product, and emptiness results for that implication.
    A counterexample satisfies fairness and violates the original property.
    Its final state repeats the state at ``loop_start``, as with ``check_ltl``.
    The nested automaton and transition-system models remain mutable.
    """

    property: ltl.LTLFormula
    fairness: FairnessAssumption[ltl.LTLFormula]
    fairness_formula: ltl.LTLFormula
    checking: LTLModelCheckingResult[State]

    @builtins.property
    def checked_formula(self) -> ltl.LTLFormula:
        return self.checking.property

    @builtins.property
    def satisfies(self) -> bool:
        return self.checking.satisfies

    @builtins.property
    def counterexample(self) -> tuple[State, ...] | None:
        return self.checking.counterexample

    @builtins.property
    def loop_start(self) -> int | None:
        return self.checking.loop_start


def check_ltl_fair(
    transition_system: TransitionSystem[State, Action, str],
    property: ltl.LTLFormula,
    fairness: FairnessAssumption[ltl.LTLFormula],
) -> FairLTLModelCheckingResult[State]:
    """Check whether every fair initial run satisfies ``property``.

    TS satisfies property under fairness iff TS satisfies fairness → property.
    Negating this implication searches for a run satisfying fairness ∧ ¬property,
    so an ordinary LTL counterexample is also a fair counterexample.

    Fairness operands must be propositional LTL formulas. The system must be
    non-blocking with string proposition names, and all names in the property
    and fairness must be declared, as required by ``check_ltl``. Inputs are
    not modified. No initial states, or no fair initial runs, makes the verdict
    vacuously true. This function does not check fairness realizability.
    """
    fairness_formula = fairness_to_ltl(fairness)
    # Keep the implication explicit, including true → property for empty
    # fairness, so the construction follows the mathematical reduction.
    checked_formula = ltl.Implies(fairness_formula, property)
    checking = check_ltl(transition_system, checked_formula)
    return FairLTLModelCheckingResult(property, fairness, fairness_formula, checking)


__all__ = ["FairLTLModelCheckingResult", "check_ltl_fair", "fairness_to_ltl"]
