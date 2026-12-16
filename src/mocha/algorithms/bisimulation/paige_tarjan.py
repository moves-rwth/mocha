"""Paige–Tarjan refinement for state-labelled bisimulation."""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Generic

from ._core import (
    BisimulationRefinement,
    _Partition,
    _is_superblock,
    _partition_by_labels,
    _refine,
    _validated_partition,
)
from mocha.algorithms.trace import AlgorithmTrace
from mocha.models.transition_system import Action, AtomicProposition, State, TransitionSystem

__all__ = [
    "PaigeTarjanRefinement",
    "PaigeTarjanSplit",
    "PaigeTarjanStep",
    "compute_paige_tarjan_partition",
    "refine_ternary_bisimulation_partition",
    "trace_paige_tarjan",
]

# Each choice is an ordered pair (C′, C).
_SplitterPairs = frozenset[tuple[frozenset[State], frozenset[State]]]
_PaigeTarjanSplitterChooser = Callable[
    [_Partition[State], _SplitterPairs[State]], tuple[Iterable[State], Iterable[State]],
]


@dataclass(frozen=True)
class PaigeTarjanSplit(Generic[State]):
    """A block B that splits into two or three nonempty parts.

    The three parts are B₁ (reaches both), B₂ (reaches only C), and
    B₃ (reaches only C′ ∖ C), as in [BK08, Figure 7.14]. An empty part
    is recorded as an empty frozenset and contributes no new block.
    """

    block: frozenset[State]
    reaches_both: frozenset[State]
    reaches_only_candidate: frozenset[State]
    reaches_only_remainder: frozenset[State]


@dataclass(frozen=True)
class PaigeTarjanRefinement(Generic[State]):
    """One application of Refine(Π, C, C′ ∖ C) from [BK08, Section 7.3.4].

    The superblock is C′, the candidate is C, and the remainder is C′ ∖ C.
    The two predecessor sets determine the three parts of each split.
    The returned partition is Π after all the splits.
    """

    superblock: frozenset[State]
    candidate: frozenset[State]
    remainder: frozenset[State]
    candidate_predecessors: frozenset[State]
    remainder_predecessors: frozenset[State]
    splits: tuple[PaigeTarjanSplit[State], ...]
    partition: _Partition[State]


@dataclass(frozen=True)
class PaigeTarjanStep(Generic[State]):
    """A snapshot of Algorithm 32 with Π and Π_old.

    Iteration zero starts from Π_AP and records the binary Refine(Π_AP, S).
    Later iterations record a ternary refinement. The coarse partition
    `coarse_partition_after` is Π_old after the step. The final snapshot
    has the same fine and coarse partitions.
    """

    iteration: int
    partition_before: _Partition[State]
    refinement: BisimulationRefinement[State] | PaigeTarjanRefinement[State]
    coarse_partition_after: _Partition[State]

    @property
    def partition_after(self) -> _Partition[State]:
        """Return Π after the step."""
        return self.refinement.partition


def compute_paige_tarjan_partition(
    transition_system: TransitionSystem[State, Action, AtomicProposition],
    *,
    on_step: Callable[[PaigeTarjanStep[State]], None] | None = None,
    choose_splitter: _PaigeTarjanSplitterChooser[State] | None = None,
) -> _Partition[State]:
    """Compute the coarsest bisimulation partition using [BK08, Algorithm 32].

    Follow the coarse partition updates of Example 7.42. By default, select
    a smallest fine block within a chosen coarse superblock. Supply
    `choose_splitter(partition, choices)` to choose any eligible
    (superblock, candidate) pair. Both arguments are immutable snapshots.
    A candidate is a fine block of at most half the size of its coarse
    superblock. Raise ValueError if the chooser returns an unavailable pair.

    This implementation evaluates the two predecessor sets directly, as in
    the definition of ternary refinement. The counter-based implementation
    used for the complexity bound in [BK08, Theorem 7.44] needs additional
    data structures. Callbacks receive initialization and each iteration.
    The transition system must stay fixed during refinement.
    """
    states = transition_system.states
    # Start with Π_old = {S} (or the empty partition when S is empty),
    # then make Π stable with respect to S by separating deadlocks.
    coarse_partition = frozenset({states}) if states else frozenset()
    label_partition = _partition_by_labels(transition_system)
    initialization = _refine(transition_system, label_partition, states)
    partition = initialization.partition

    iteration = 0
    if on_step is not None:
        on_step(PaigeTarjanStep(iteration, label_partition, initialization, coarse_partition))

    while partition != coarse_partition:
        partition_before = partition
        # Choose C′ ∈ Π_old ∖ Π, then C ∈ Π within C′. Because C′ contains
        # at least two fine blocks, a smallest block has |C| ≤ |C′| / 2.
        superblocks = coarse_partition - partition
        if choose_splitter is None:
            superblock = next(iter(superblocks))
            candidate = min((block for block in partition if block <= superblock), key=len)
        else:
            choices = frozenset(
                (block, subblock)
                for block in superblocks
                for subblock in partition
                if subblock <= block and 2 * len(subblock) <= len(block)
            )
            chosen_superblock, chosen_candidate = choose_splitter(partition, choices)
            superblock = frozenset(chosen_superblock)
            candidate = frozenset(chosen_candidate)
            if (superblock, candidate) not in choices:
                raise ValueError(
                    f"Splitter pair is not available: superblock={superblock!r}, candidate={candidate!r}"
                )
        refinement = _refine_ternary(transition_system, partition, candidate, superblock)
        partition = refinement.partition

        # Π is now stable with respect to C and C′ ∖ C. Replace C′ in
        # Π_old even when the ternary refinement did not split any fine block.
        coarse_partition = (coarse_partition - {superblock}) | {candidate, refinement.remainder}
        iteration += 1
        if on_step is not None:
            on_step(PaigeTarjanStep(iteration, partition_before, refinement, coarse_partition))

    return partition


def refine_ternary_bisimulation_partition(
    transition_system: TransitionSystem[State, Action, AtomicProposition],
    partition: Iterable[Iterable[State]],
    candidate: Iterable[State],
    superblock: Iterable[State],
) -> _Partition[State]:
    """Apply one refinement Refine(Π, C, C′ ∖ C) from [BK08, Section 7.3.4].

    The partition Π must cover all states with nonempty, disjoint blocks.
    The candidate C must be a nonempty proper subset of the superblock C′.
    Both C and C′ must be unions of whole blocks of Π. The remainder is
    computed as C′ ∖ C. For each block B, either every state in B can reach
    C′ in one step or none can. This stability condition is what allows
    a block to split into at most three parts.

    Return an immutable partition. Raise ValueError if any of these
    conditions fail.
    """
    states = transition_system.states
    blocks = _validated_partition(partition, states)
    candidate_states = frozenset(candidate)
    superblock_states = frozenset(superblock)
    if not candidate_states or not candidate_states < superblock_states:
        raise ValueError("Candidate must be a nonempty proper subset of the superblock")
    if not all(_is_superblock(part, blocks, states) for part in (candidate_states, superblock_states)):
        raise ValueError("Candidate and superblock must each be a union of partition blocks")

    return _refine_ternary(transition_system, blocks, candidate_states, superblock_states).partition


def _refine_ternary(
    transition_system: TransitionSystem[State, Action, AtomicProposition],
    partition: _Partition[State],
    candidate: frozenset[State],
    superblock: frozenset[State],
) -> PaigeTarjanRefinement[State]:
    """Apply Refine(Π, C, C′ ∖ C) while Π is stable with respect to C′."""
    remainder = superblock - candidate
    candidate_predecessors = transition_system.pre_set(candidate)
    remainder_predecessors = transition_system.pre_set(remainder)
    refined_blocks: set[frozenset[State]] = set()
    splits: list[PaigeTarjanSplit[State]] = []
    for block in partition:
        reaches_candidate = block & candidate_predecessors
        reaches_remainder = block & remainder_predecessors
        if not (reaches_candidate or reaches_remainder):
            # By stability with respect to C′, either nobody in B can reach
            # C′ or everybody in B can. In the first case B stays intact.
            refined_blocks.add(block)
            continue
        if (reaches_candidate | reaches_remainder) != block:
            raise ValueError("Partition must be stable with respect to the superblock")

        # In the second case, the parts B₁, B₂ and B₃ cover B.
        reaches_both = reaches_candidate & reaches_remainder
        reaches_only_candidate = reaches_candidate - reaches_remainder
        reaches_only_remainder = reaches_remainder - reaches_candidate
        parts = {reaches_both, reaches_only_candidate, reaches_only_remainder} - {frozenset()}
        refined_blocks.update(parts)
        if len(parts) > 1:
            splits.append(PaigeTarjanSplit(
                block, reaches_both, reaches_only_candidate, reaches_only_remainder,
            ))

    return PaigeTarjanRefinement(
        superblock=superblock,
        candidate=candidate,
        remainder=remainder,
        candidate_predecessors=candidate_predecessors,
        remainder_predecessors=remainder_predecessors,
        splits=tuple(splits),
        partition=frozenset(refined_blocks),
    )


def trace_paige_tarjan(
    transition_system: TransitionSystem[State, Action, AtomicProposition],
    *,
    choose_splitter: _PaigeTarjanSplitterChooser[State] | None = None,
) -> AlgorithmTrace[_Partition[State], PaigeTarjanStep[State]]:
    """Retain each step of Paige–Tarjan refinement, with optional splitter choices."""
    steps: list[PaigeTarjanStep[State]] = []
    result = compute_paige_tarjan_partition(
        transition_system, on_step=steps.append, choose_splitter=choose_splitter,
    )
    return AlgorithmTrace(result=result, steps=tuple(steps))
