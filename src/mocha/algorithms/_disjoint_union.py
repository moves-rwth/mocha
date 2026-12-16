"""Disjoint union of two transition systems."""

from typing import Hashable, TypeVar

from mocha.models.transition_system import Action, AtomicProposition, State, TransitionSystem

# Each operand can have its own state, action, and proposition types.
_StateTwo = TypeVar("_StateTwo", bound=Hashable)
_ActionTwo = TypeVar("_ActionTwo", bound=Hashable)
_AtomicPropositionTwo = TypeVar("_AtomicPropositionTwo", bound=Hashable)

COMPONENT_ONE = 1
COMPONENT_TWO = 2


def disjoint_union(
    one: TransitionSystem[State, Action, AtomicProposition],
    two: TransitionSystem[_StateTwo, _ActionTwo, _AtomicPropositionTwo],
) -> TransitionSystem[
    tuple[int, State | _StateTwo], Action | _ActionTwo, AtomicProposition | _AtomicPropositionTwo,
]:
    """Construct TS₁ ⊕ TS₂ using the union of the proposition vocabularies.

    [BK08, Section 7.1] defines the construction over a common AP.
    Take AP = AP₁ ∪ AP₂ and keep each state's label L(s) as supplied.
    Tag states by component (1 or 2) so their copies stay distinct and
    each edge stays within its component.
    """
    states_one = {(COMPONENT_ONE, state) for state in one.states}
    states_two = {(COMPONENT_TWO, state) for state in two.states}
    return TransitionSystem.from_components(
        states=states_one | states_two,
        actions=one.actions | two.actions,
        transitions={
            ((COMPONENT_ONE, source), action, (COMPONENT_ONE, target))
            for source, action, target in one.transitions()
        } | {
            ((COMPONENT_TWO, source), action, (COMPONENT_TWO, target))
            for source, action, target in two.transitions()
        },
        initial_states={
            (COMPONENT_ONE, state) for state in one.initial_states
        } | {
            (COMPONENT_TWO, state) for state in two.initial_states
        },
        atomic_propositions=one.atomic_propositions | two.atomic_propositions,
        labels={
            (COMPONENT_ONE, state): one.labels(state) for state in one.states
        } | {
            (COMPONENT_TWO, state): two.labels(state) for state in two.states
        },
    )
