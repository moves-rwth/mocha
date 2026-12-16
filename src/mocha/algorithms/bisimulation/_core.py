"""State-labelled bisimulation by partition refinement and quotienting."""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
import logging
from typing import Generic, Hashable, TypeVar

from mocha.algorithms._disjoint_union import COMPONENT_ONE, COMPONENT_TWO, disjoint_union
from mocha.algorithms.trace import AlgorithmTrace
from mocha.models.transition_system import Action, AtomicProposition, State, TransitionSystem

logger = logging.getLogger(__package__)

# Both the partition and its blocks are sets. State values only need to be hashable.
_Partition = frozenset[frozenset[State]]
_BinarySplitterChooser = Callable[[_Partition[State], _Partition[State]], Iterable[State]]

# The two systems can use different state, action, and proposition types.
_StateOne = TypeVar("_StateOne", bound=Hashable)
_StateTwo = TypeVar("_StateTwo", bound=Hashable)
_ActionOne = TypeVar("_ActionOne", bound=Hashable)
_ActionTwo = TypeVar("_ActionTwo", bound=Hashable)
_AtomicPropositionTwo = TypeVar("_AtomicPropositionTwo", bound=Hashable)


@dataclass(frozen=True)
class BisimulationComparisonResult(Generic[_StateOne, _StateTwo]):
    """Initial states without a bisimilar initial state on the other side.

    Both sets contain the original state values from their respective inputs.
    """

    unmatched_initial_states_one: frozenset[_StateOne]
    unmatched_initial_states_two: frozenset[_StateTwo]

    @property
    def bisimilar(self) -> bool:
        """Return whether every initial state on each side has a match."""
        return not (self.unmatched_initial_states_one or self.unmatched_initial_states_two)


@dataclass(frozen=True)
class BisimulationRefinement(Generic[State]):
    """One application of Refine(Π, C).

    `candidate` is C, and `predecessors` is Pre(C). Each block B in
    `split_blocks` is replaced by B ∩ Pre(C) and B ∖ Pre(C).
    `partition` is Π after applying this refinement, including when no
    block splits.
    """

    candidate: frozenset[State]
    predecessors: frozenset[State]
    split_blocks: _Partition[State]
    partition: _Partition[State]


@dataclass(frozen=True)
class BisimulationStep(Generic[State]):
    """One round of Algorithm 31, starting at iteration 1.

    `partition_before` is Π_old. The first round starts from Π_AP, the
    partition by state labels. `refinements` lists the attempts in execution
    order, one for each block of Π_old. `partition_after` is the resulting Π.
    The final round records Π = Π_old, including for the empty system.
    """

    iteration: int
    partition_before: _Partition[State]
    refinements: tuple[BisimulationRefinement[State], ...]
    partition_after: _Partition[State]


def compute_bisimulation_partition(
    transition_system: TransitionSystem[State, Action, AtomicProposition],
    *,
    on_step: Callable[[BisimulationStep[State]], None] | None = None,
    choose_splitter: _BinarySplitterChooser[State] | None = None,
) -> _Partition[State]:
    """Compute the bisimulation classes of a finite transition system.

    Follow [BK08, Algorithm 31]. States in a class agree on their atomic
    propositions and can match each other's transitions into every class.
    Predecessor queries use all actions. The classes cover every state,
    irrespective of reachability or initial-state membership.

    The result is a frozenset of nonempty frozenset blocks. If supplied,
    `on_step` receives every round, including the final stable round.
    By default, candidate order within a round is unspecified. Supply
    `choose_splitter(partition, remaining_candidates)` to choose each
    candidate. Both arguments are immutable snapshots. A candidate must
    come from the round's starting partition and can be chosen once per
    round. Raise ValueError if the chooser returns an unavailable candidate.
    The input system must stay fixed during refinement, including during
    callbacks.

    [BK08] Christel Baier, Joost-Pieter Katoen. Principles of Model Checking.
    MIT Press, 2008.
    """
    # Algorithm 31 starts with Π := Π_AP.
    partition = _partition_by_labels(transition_system)

    iteration = 0
    while True:
        iteration += 1
        partition_before = partition
        remaining_candidates = partition_before
        refinements: list[BisimulationRefinement[State]] = []
        # partition_before represents Π_old. Algorithm 31 visits each
        # candidate C ∈ Π_old and applies Π := Refine(Π, C) to the current Π.
        for candidate in partition_before:
            if choose_splitter is not None:
                candidate = frozenset(choose_splitter(partition, remaining_candidates))
                if candidate not in remaining_candidates:
                    raise ValueError(f"Splitter is not an available candidate in this round: {candidate!r}")
                remaining_candidates = remaining_candidates - {candidate}
            refinement = _refine(transition_system, partition, candidate)
            partition = refinement.partition
            if on_step is not None:
                refinements.append(refinement)

        if on_step is not None:
            on_step(BisimulationStep(
                iteration=iteration,
                partition_before=partition_before,
                refinements=tuple(refinements),
                partition_after=partition,
            ))

        # Algorithm 31 stops when Π = Π_old. Every block is then stable with
        # respect to every candidate, and Π is the quotient space S/∼.
        if partition == partition_before:
            return partition


def refine_bisimulation_partition(
    transition_system: TransitionSystem[State, Action, AtomicProposition],
    partition: Iterable[Iterable[State]],
    splitter: Iterable[State],
) -> _Partition[State]:
    """Apply one refinement Refine(Π, C) from [BK08], Definition 7.35.

    The partition Π must cover all states with nonempty, disjoint blocks.
    The splitter C must be a superblock of Π, a union of whole blocks.
    For each block B, keep the nonempty parts B ∩ Pre(C) and B ∖ Pre(C).
    If all blocks are stable with respect to C, the resulting partition
    has the same blocks as Π.

    Return an immutable partition. Raise ValueError if Π or C fails the
    conditions above.
    """
    states = transition_system.states
    blocks = _validated_partition(partition, states)
    candidate = frozenset(splitter)
    if not _is_superblock(candidate, blocks, states):
        raise ValueError("Splitter must be a union of partition blocks")

    return _refine(transition_system, blocks, candidate).partition


def _validated_partition(
    partition: Iterable[Iterable[State]],
    states: frozenset[State],
) -> _Partition[State]:
    """Freeze a partition after checking its blocks cover exactly S."""
    blocks = frozenset(frozenset(block) for block in partition)
    covered_states: set[State] = set()
    for block in blocks:
        if not block or covered_states & block:
            raise ValueError("Partition blocks must be nonempty and disjoint")
        covered_states.update(block)
    if covered_states != states:
        raise ValueError("Partition must cover exactly the transition system states")
    return blocks


def _is_superblock(
    candidate: frozenset[State],
    partition: _Partition[State],
    states: frozenset[State],
) -> bool:
    """Check that the candidate is a union of whole blocks of Π."""
    return candidate <= states and all(not (block & candidate) or block <= candidate for block in partition)


def _partition_by_labels(
    transition_system: TransitionSystem[State, Action, AtomicProposition],
) -> _Partition[State]:
    """Build Π_AP by grouping states on L(s), as in [BK08, Section 7.3.1]."""
    blocks_by_label: dict[frozenset[AtomicProposition], set[State]] = {}
    for state in transition_system.states:
        label = transition_system.labels(state)
        if label not in blocks_by_label:
            blocks_by_label[label] = set()
        blocks_by_label[label].add(state)

    return frozenset(frozenset(block) for block in blocks_by_label.values())


def _refine(
    transition_system: TransitionSystem[State, Action, AtomicProposition],
    partition: _Partition[State],
    candidate: frozenset[State],
) -> BisimulationRefinement[State]:
    """Apply Refine(Π, C) from [BK08, Definition 7.35], and record its splits.

    The candidate C is a union of blocks of the current partition Π. In
    Algorithm 31 it comes from Π_old, so it may already have been split.
    """
    predecessors = transition_system.pre_set(candidate)
    refined_blocks: set[frozenset[State]] = set()
    split_blocks: set[frozenset[State]] = set()
    for block in partition:
        # Refine tries B ∩ Pre(C) and B ∖ Pre(C) for each block B.
        # C is a splitter for B exactly when both parts are nonempty.
        reaches_candidate = block & predecessors
        misses_candidate = block - predecessors
        if reaches_candidate and misses_candidate:
            refined_blocks.update((reaches_candidate, misses_candidate))
            split_blocks.add(block)
        else:
            refined_blocks.add(block)

    return BisimulationRefinement(
        candidate=candidate,
        predecessors=predecessors,
        split_blocks=frozenset(split_blocks),
        partition=frozenset(refined_blocks),
    )


def trace_bisimulation(
    transition_system: TransitionSystem[State, Action, AtomicProposition],
    *,
    choose_splitter: _BinarySplitterChooser[State] | None = None,
) -> AlgorithmTrace[_Partition[State], BisimulationStep[State]]:
    """Retain every round of Algorithm 31, with optional splitter choices."""
    steps: list[BisimulationStep[State]] = []
    result = compute_bisimulation_partition(
        transition_system, on_step=steps.append, choose_splitter=choose_splitter,
    )
    return AlgorithmTrace(result=result, steps=tuple(steps))


def bisimulation_quotient(
    transition_system: TransitionSystem[State, Action, AtomicProposition],
) -> TransitionSystem[frozenset[State], str, AtomicProposition]:
    """Construct TS/∼ as in [BK08, Definition 7.11].

    The quotient states are the frozenset blocks of the coarsest bisimulation
    partition. A block is initial if it contains an initial state. Each
    original transition induces an edge between its endpoint classes.
    State-labelled bisimulation ignores actions, so the quotient uses an
    empty string in the transition system's action field. Each class
    inherits its members' common label, and the original atomic proposition
    set is retained.
    """
    # S/∼ contains all classes. class_of[s] represents [s]∼.
    classes = compute_bisimulation_partition(transition_system)
    class_of = {state: block for block in classes for state in block}

    # I' = { [s]∼ | s ∈ I }.
    initial_classes = {class_of[state] for state in transition_system.initial_states}

    # s → t induces [s]∼ → [t]∼, including when both classes coincide.
    edges = {
        (class_of[source], class_of[target])
        for source, _, target in transition_system.transitions()
    }

    # L'([s]∼) = L(s). Any member gives the same label by bisimulation.
    labels = {block: transition_system.labels(next(iter(block))) for block in classes}

    logger.info("State-labelled bisimulation ignores action labels. Quotient edges have blank labels.")
    return TransitionSystem.from_edges(
        states=classes,
        action="",
        edges=edges,
        initial_states=initial_classes,
        atomic_propositions=transition_system.atomic_propositions,
        labels=labels,
    )


def check_bisimilarity(
    one: TransitionSystem[_StateOne, _ActionOne, AtomicProposition],
    two: TransitionSystem[_StateTwo, _ActionTwo, _AtomicPropositionTwo],
) -> BisimulationComparisonResult[_StateOne, _StateTwo]:
    """Compare two systems by partitioning their disjoint union.

    Follow [BK08, Definition 7.1 and Section 7.3.5]. In each class of the
    disjoint union, check that either both systems have initial states or
    neither does. Several initial states can share a match in the other
    system. If both systems have no initial states, the condition holds
    vacuously.

    Use the union of the declared atomic propositions as the common
    vocabulary. Each state retains its original label.
    """
    composite = disjoint_union(one, two)
    initial_states_one = frozenset((COMPONENT_ONE, state) for state in one.initial_states)
    initial_states_two = frozenset((COMPONENT_TWO, state) for state in two.initial_states)

    # For every class C, I₁ ∩ C is empty if and only if I₂ ∩ C is empty.
    unmatched_one: set[_StateOne] = set()
    unmatched_two: set[_StateTwo] = set()
    for block in compute_bisimulation_partition(composite):
        initials_one_in_class = initial_states_one & block
        initials_two_in_class = initial_states_two & block
        if not initials_two_in_class:
            unmatched_one.update(state for _, state in initials_one_in_class)
        if not initials_one_in_class:
            unmatched_two.update(state for _, state in initials_two_in_class)

    return BisimulationComparisonResult(frozenset(unmatched_one), frozenset(unmatched_two))
