"""Expand fairness assumptions and reduce fair LTL checking to ordinary LTL."""

import builtins
from collections.abc import Callable, Hashable
from dataclasses import dataclass
from typing import Generic, Literal, TypeVar

from mocha.logic import ltl
from mocha.logic.fairness import (
    FairnessAssumption,
    FairnessConstraint,
    StrongFairness,
    UnconditionalFairness,
)
from mocha.models.transition_system import TransitionSystem

from .ltl_model_checking import LTLModelCheckingResult, LTLModelCheckingStep, check_ltl
from .trace import AlgorithmTrace

State = TypeVar("State", bound=Hashable)
Action = TypeVar("Action", bound=Hashable)
_FairModelCheckingStage = Literal[
    "fairness", "reduction", "checking", "counterexample_fairness", "verdict",
]


def _require_propositional_formula(formula: ltl.LTLFormula) -> None:
    """Require a propositional LTL operand, including inside Boolean operations."""
    if not isinstance(formula, ltl.LTLFormula):
        raise TypeError("LTL fairness operands must be LTL formulas")
    if isinstance(formula, (ltl.BooleanConstant, ltl.Proposition)):
        return
    if isinstance(formula, ltl.Not):
        _require_propositional_formula(formula.operand)
        return
    if isinstance(formula, (ltl.And, ltl.Or, ltl.Implies, ltl.Equiv)):
        _require_propositional_formula(formula.left)
        _require_propositional_formula(formula.right)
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

    expanded_constraints: list[ltl.LTLFormula] = []
    for constraint in fairness.constraints:
        _require_propositional_formula(constraint.psi)
        psi_recurrence_formula = ltl.Always(ltl.Eventually(constraint.psi))
        if isinstance(constraint, UnconditionalFairness):
            expanded_constraints.append(psi_recurrence_formula)
        else:
            _require_propositional_formula(constraint.phi)
            antecedent_formula: ltl.LTLFormula
            if isinstance(constraint, StrongFairness):
                antecedent_formula = ltl.Always(ltl.Eventually(constraint.phi))
            else:
                antecedent_formula = ltl.Eventually(ltl.Always(constraint.phi))
            expanded_constraints.append(ltl.Implies(antecedent_formula, psi_recurrence_formula))

    if not expanded_constraints:
        return ltl.BooleanConstant(True)
    fairness_formula = expanded_constraints[0]
    for constraint_formula in expanded_constraints[1:]:
        fairness_formula = ltl.And(fairness_formula, constraint_formula)
    return fairness_formula


@dataclass(frozen=True, slots=True)
class LTLFairnessConstraintExplanation:
    """Evidence for one fairness constraint on a counterexample's repeating loop.

    Position indices refer to the original-state ``counterexample`` tuple and
    exclude its duplicated closing endpoint. The loop occupies ``loop_start``
    through ``loop_start + loop_length - 1``. ``phi_positions`` is None for an
    unconditional constraint, and an empty tuple when phi never holds on the
    loop. Each matching position is visited infinitely often.
    ``constraint_index`` is zero-based in the input assumption; explanatory
    messages number constraints from one.
    """

    constraint_index: int
    constraint: FairnessConstraint[ltl.LTLFormula]
    loop_start: int
    loop_length: int
    phi_positions: tuple[int, ...] | None
    psi_positions: tuple[int, ...]

    @property
    def phi_infinitely_often(self) -> bool | None:
        return None if self.phi_positions is None else bool(self.phi_positions)

    @property
    def phi_eventually_always(self) -> bool | None:
        return None if self.phi_positions is None else len(self.phi_positions) == self.loop_length

    @property
    def psi_infinitely_often(self) -> bool:
        return bool(self.psi_positions)

    @property
    def satisfies(self) -> bool:
        if isinstance(self.constraint, UnconditionalFairness):
            return self.psi_infinitely_often
        if isinstance(self.constraint, StrongFairness):
            return not self.phi_infinitely_often or self.psi_infinitely_often
        return not self.phi_eventually_always or self.psi_infinitely_often

    @property
    def explanation(self) -> str:
        """Explain the recurrence observations and their Boolean consequence."""
        psi_explanation = (f"psi holds at loop positions {self.psi_positions}, "
                           f"so GF psi is {self.psi_infinitely_often}.")
        if isinstance(self.constraint, UnconditionalFairness):
            constraint_explanation = f"Unconditional fairness requires GF psi. {psi_explanation}"
        elif isinstance(self.constraint, StrongFairness):
            constraint_explanation = (f"phi holds at loop positions {self.phi_positions}, "
                      f"so GF phi is {self.phi_infinitely_often}. {psi_explanation} "
                      "Strong fairness requires GF phi → GF psi.")
        else:
            phi_false_positions = tuple(path_position for path_position in range(self.loop_start, self.loop_start + self.loop_length)
                            if self.phi_positions is not None and path_position not in self.phi_positions)
            constraint_explanation = (f"phi holds at loop positions {self.phi_positions} and fails at {phi_false_positions}, "
                      f"so FG phi is {self.phi_eventually_always}. {psi_explanation} "
                      "Weak fairness requires FG phi → GF psi.")
        if not isinstance(self.constraint, UnconditionalFairness):
            antecedent_holds = (self.phi_infinitely_often if isinstance(self.constraint, StrongFairness)
                          else self.phi_eventually_always)
            constraint_explanation += (" The antecedent is True, so recurring psi is required." if antecedent_holds else
                       " The antecedent is False, so recurring psi is not required.")
        constraint_verdict = "satisfied" if self.satisfies else "violated"
        return f"Constraint {self.constraint_index + 1}: {constraint_explanation} The constraint is {constraint_verdict}."


def _evaluate_propositional_formula(formula: ltl.LTLFormula, labels: frozenset[str]) -> bool:
    """Evaluate a previously validated propositional fairness operand."""
    if isinstance(formula, ltl.BooleanConstant):
        return formula.value
    if isinstance(formula, ltl.Proposition):
        return formula.name in labels
    if isinstance(formula, ltl.Not):
        return not _evaluate_propositional_formula(formula.operand, labels)
    if isinstance(formula, (ltl.And, ltl.Or, ltl.Implies, ltl.Equiv)):
        left_holds, right_holds = (
            _evaluate_propositional_formula(formula.left, labels),
            _evaluate_propositional_formula(formula.right, labels),
        )
        if isinstance(formula, ltl.And):
            return left_holds and right_holds
        if isinstance(formula, ltl.Or):
            return left_holds or right_holds
        if isinstance(formula, ltl.Implies):
            return not left_holds or right_holds
        return left_holds == right_holds
    raise ValueError("Expected a propositional LTL fairness operand")


def _explain_counterexample_fairness(
    transition_system: TransitionSystem[State, Action, str],
    fairness: FairnessAssumption[ltl.LTLFormula],
    counterexample: tuple[State, ...],
    loop_start: int,
) -> tuple[LTLFairnessConstraintExplanation, ...]:
    # GF and FG depend only on the repeating loop: finite prefixes do not
    # change the fairness constraints of Definition 5.25 in Principles of
    # Model Checking. Omit the final endpoint, which only closes the loop.
    loop_labels = tuple(transition_system.labels(state) for state in counterexample[loop_start:-1])
    explanations: list[LTLFairnessConstraintExplanation] = []
    for constraint_index, constraint in enumerate(fairness.constraints):
        phi_positions = None if isinstance(constraint, UnconditionalFairness) else tuple(
            path_position for path_position, labels in enumerate(loop_labels, start=loop_start) if _evaluate_propositional_formula(constraint.phi, labels)
        )
        psi_positions = tuple(path_position for path_position, labels in enumerate(loop_labels, start=loop_start)
                              if _evaluate_propositional_formula(constraint.psi, labels))
        explanations.append(LTLFairnessConstraintExplanation(
            constraint_index, constraint, loop_start, len(loop_labels), phi_positions, psi_positions,
        ))
    return tuple(explanations)


@dataclass(frozen=True, slots=True)
class FairLTLModelCheckingStep(Generic[State]):
    """One event in the fairness reduction and the ordinary LTL check.

    ``iteration`` counts from zero across the complete fair check. ``fairness``
    records the expanded assumption and ``reduction`` its implication to the
    property, each as an LTL formula in ``detail``. ``checking`` wraps an
    unchanged ``LTLModelCheckingStep``: its own stage and iteration identify
    the ordinary check, and its detail retains translation and DFS snapshots.
    ``counterexample_fairness`` explains each constraint on a returned lasso
    with an ``LTLFairnessConstraintExplanation`` in ``detail``.
    ``verdict`` states whether the original property holds on every fair run.
    """

    iteration: int
    stage: _FairModelCheckingStage
    message: str
    detail: ltl.LTLFormula | LTLModelCheckingStep[State] | LTLFairnessConstraintExplanation | None = None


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
    *,
    on_step: Callable[[FairLTLModelCheckingStep[State]], None] | None = None,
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

    ``on_step`` streams the expansion, reduction, nested ordinary LTL events,
    per-constraint counterexample explanations, and final fair verdict synchronously.
    ``trace_ltl_fair`` retains these
    events in an ``AlgorithmTrace``. Wrapper events are created only when a
    callback is supplied.
    """
    iteration = 0

    def report(
        stage: _FairModelCheckingStage,
        message: str,
        detail: ltl.LTLFormula | LTLModelCheckingStep[State] | LTLFairnessConstraintExplanation | None = None,
    ) -> None:
        nonlocal iteration
        if on_step is not None:
            on_step(FairLTLModelCheckingStep(iteration, stage, message, detail))
        iteration += 1

    fairness_formula = fairness_to_ltl(fairness)
    report("fairness", f"Expand the fairness assumption to {fairness_formula}.", fairness_formula)
    # Keep the implication explicit, including true → property for empty
    # fairness, so the construction follows the mathematical reduction.
    checked_formula = ltl.Implies(fairness_formula, property)
    report("reduction", f"Check fairness → property: {checked_formula}.", checked_formula)
    ltl_checking_result = check_ltl(
        transition_system, checked_formula,
        on_step=(lambda step: report("checking", f"Ordinary LTL ({step.stage}): {step.message}", step))
        if on_step is not None else None,
    )
    if on_step is not None and ltl_checking_result.counterexample is not None and ltl_checking_result.loop_start is not None:
        for constraint_explanation in _explain_counterexample_fairness(
            transition_system, fairness, ltl_checking_result.counterexample, ltl_checking_result.loop_start,
        ):
            report("counterexample_fairness", constraint_explanation.explanation, constraint_explanation)
    report("verdict", "The property holds on every fair initial run." if ltl_checking_result.satisfies else
           "The property fails: the counterexample satisfies fairness and violates the property.")
    return FairLTLModelCheckingResult(property, fairness, fairness_formula, ltl_checking_result)


def trace_ltl_fair(
    transition_system: TransitionSystem[State, Action, str],
    property: ltl.LTLFormula,
    fairness: FairnessAssumption[ltl.LTLFormula],
) -> AlgorithmTrace[FairLTLModelCheckingResult[State], FairLTLModelCheckingStep[State]]:
    """Retain the fairness reduction and every nested LTL checking event.

    Inputs and validation match ``check_ltl_fair``. ``result`` contains the
    final verdict and construction results; ``steps`` retains globally numbered
    events, including the underlying translation and persistence snapshots.
    Collecting those snapshots can require substantial memory.
    """
    steps: list[FairLTLModelCheckingStep[State]] = []
    result = check_ltl_fair(transition_system, property, fairness, on_step=steps.append)
    return AlgorithmTrace(result, tuple(steps))


__all__ = [
    "FairLTLModelCheckingResult",
    "FairLTLModelCheckingStep",
    "LTLFairnessConstraintExplanation",
    "check_ltl_fair",
    "fairness_to_ltl",
    "trace_ltl_fair",
]
