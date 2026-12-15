"""Check fairness realisability using fair CTL and ordinary reachability."""

from collections.abc import Callable, Hashable
from dataclasses import dataclass
from typing import Generic, Literal, TypeVar

from mocha.logic import ctl
from mocha.logic.fairness import FairnessAssumption
from mocha.models.transition_system import TransitionSystem

from .ctl_fairness import (
    FairCTLModelCheckingResult,
    FairCTLModelCheckingStep,
    model_check_ctl_fair,
)
from .ctl_model_checking import Detail
from .reachability import ReachabilityStep, compute_reachable_states
from .trace import AlgorithmTrace

State = TypeVar("State", bound=Hashable)
Action = TypeVar("Action", bound=Hashable)


@dataclass(frozen=True, slots=True)
class FairnessRealisabilityResult(Generic[State]):
    """The sets witnessing whether every reachable state has a fair path.

    ``checking`` retains the fair CTL result for EG true, including ordinary
    fairness-operand sets and satisfaction sets for all system states.
    Only reachable states affect the realisability verdict.
    """

    checking: FairCTLModelCheckingResult[State]
    reachable_states: frozenset[State]

    @property
    def fairness(self) -> FairnessAssumption[ctl.CTLStateFormula]:
        return self.checking.fairness

    @property
    def states_with_fair_paths(self) -> frozenset[State]:
        """States from which a fair infinite path starts: Sat_fair(EG true).

        Includes unreachable states with such a path.
        """
        return self.checking.satisfying_states

    @property
    def unrealisable_states(self) -> frozenset[State]:
        """Reachable states from which no fair infinite path exists."""
        return self.reachable_states - self.states_with_fair_paths

    @property
    def realisable(self) -> bool:
        return not self.unrealisable_states


@dataclass(frozen=True, slots=True)
class FairnessRealisabilityStep(Generic[State]):
    """A globally numbered event explaining the realisability check.

    ``detail`` retains the nested event during fair CTL or reachability, and
    the complete result at the verdict. Nested iteration numbers are local.
    """

    iteration: int
    stage: Literal["fair_ctl", "reachability", "verdict"]
    message: str
    detail: FairCTLModelCheckingStep[State] | ReachabilityStep[State] | FairnessRealisabilityResult[State]


def check_fairness_realisability(
    transition_system: TransitionSystem[State, Action, str],
    fairness: FairnessAssumption[ctl.CTLStateFormula],
    *,
    detail: Detail = "sets",
    on_step: Callable[[FairnessRealisabilityStep[State]], None] | None = None,
) -> FairnessRealisabilityResult[State]:
    """Check realisable fairness as in Principles of Model Checking, Definition 3.54.

    A fair infinite path must start from every reachable state. Compute
    F = Sat_fair(EG true) with fair CTL and R = Reach(I) with ordinary
    reachability, then check R ⊆ F. Checking only initial states would miss
    reachable states without a fair infinite path.
    Fair CTL reuses its prepared F when evaluating EG true, so the SCC search
    is performed once.

    Fairness operands use ordinary CTL semantics, with the same requirements
    as ``model_check_ctl_fair``: non-blocking systems, string propositions,
    declared formula names, and CTL state formula operands. Validation also
    applies when no states are reachable. Inputs are never changed.

    With no initial states, realisability is vacuous. Empty fairness is
    realisable on every supported system. ``detail`` selects the nested fair
    CTL trace detail; ``on_step`` adds reachability rounds and the set comparison.
    """
    iteration = 0

    def report(
        stage: Literal["fair_ctl", "reachability", "verdict"], message: str,
        event: FairCTLModelCheckingStep[State] | ReachabilityStep[State] | FairnessRealisabilityResult[State],
    ) -> None:
        nonlocal iteration
        if on_step is not None:
            on_step(FairnessRealisabilityStep(iteration, stage, message, event))
        iteration += 1

    # Use the public fair CTL algorithm rather than duplicating its SCC search.
    fair_ctl_result = model_check_ctl_fair(
        transition_system, ctl.Exists(ctl.Always(ctl.BooleanConstant(True))), fairness,
        detail=detail,
        on_step=(lambda step: report("fair_ctl", step.message, step)) if on_step is not None else None,
    )
    reachable_states = compute_reachable_states(
        transition_system,
        on_step=(lambda step: report(
            "reachability", "Initialize R = I." if step.iteration == 0 else "Expand R along all transitions.", step,
        )) if on_step is not None else None,
    )
    result = FairnessRealisabilityResult(fair_ctl_result, reachable_states)
    report(
        "verdict",
        f"R ⊆ Sat_fair(EG true): {result.realisable}. "
        "R \\ Sat_fair(EG true) is the set of unrealisable states.",
        result,
    )
    return result


def trace_fairness_realisability(
    transition_system: TransitionSystem[State, Action, str],
    fairness: FairnessAssumption[ctl.CTLStateFormula],
    *,
    detail: Detail = "sets",
) -> AlgorithmTrace[FairnessRealisabilityResult[State], FairnessRealisabilityStep[State]]:
    """Collect fair CTL, reachability, and the final inclusion check."""
    steps: list[FairnessRealisabilityStep[State]] = []
    result = check_fairness_realisability(transition_system, fairness, detail=detail, on_step=steps.append)
    return AlgorithmTrace(result, tuple(steps))


__all__ = [
    "FairnessRealisabilityResult", "FairnessRealisabilityStep",
    "check_fairness_realisability", "trace_fairness_realisability",
]
