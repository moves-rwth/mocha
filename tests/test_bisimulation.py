import unittest

from mocha import (
    BisimulationRefinement,
    BisimulationStep,
    TransitionSystem,
    compute_bisimulation_partition,
    refine_bisimulation_partition,
    trace_bisimulation,
)


class BisimulationTests(unittest.TestCase):
    def test_partition_uses_labels_and_successor_classes(self) -> None:
        system = TransitionSystem.from_components(
            states={0, 1, 2, 3, 4, 5},
            actions={"a", "b", "unused"},
            transitions={
                (0, "a", 2),
                (1, "b", 2), (1, "b", 3),
                (5, "a", 2), (5, "a", 4),
            },
            initial_states={0},
            atomic_propositions={"p", "q", "unused"},
            labels={2: {"p"}, 3: {"p"}, 4: {"q"}},
        )
        transitions_before = set(system.transitions())

        result = compute_bisimulation_partition(system)

        # 0 and 1 reach the same class via different actions and different
        # numbers of transitions. State 5 can additionally reach the q class.
        self.assertEqual(result, frozenset({
            frozenset({0, 1}), frozenset({2, 3}), frozenset({4}), frozenset({5}),
        }))
        self.assertIsInstance(result, frozenset)
        self.assertTrue(all(isinstance(block, frozenset) for block in result))
        self.assertEqual(system.states, {0, 1, 2, 3, 4, 5})
        self.assertEqual(system.initial_states, {0})
        self.assertEqual(set(system.transitions()), transitions_before)

    def test_trace_uses_previous_partition_for_candidates_and_current_for_splits(self) -> None:
        system = TransitionSystem.from_edges(
            states={0, 1, 2}, edges={(0, 1), (1, 2)}, action="step",
        )
        whole = frozenset({0, 1, 2})
        first_partition = frozenset({frozenset({0, 1}), frozenset({2})})
        final_partition = frozenset(frozenset({state}) for state in whole)

        trace = trace_bisimulation(system)
        steps: list[BisimulationStep[int]] = []
        result = compute_bisimulation_partition(system, on_step=steps.append)

        self.assertEqual(trace.result, result)
        self.assertEqual(trace.result, final_partition)
        self.assertEqual(trace.steps, tuple(steps))
        self.assertEqual([step.iteration for step in steps], [1, 2, 3])
        self.assertEqual(steps[0], BisimulationStep(
            iteration=1,
            partition_before=frozenset({whole}),
            refinements=(BisimulationRefinement(
                candidate=whole,
                predecessors=frozenset({0, 1}),
                split_blocks=frozenset({whole}),
                partition=first_partition,
            ),),
            partition_after=first_partition,
        ))
        self.assertEqual(steps[1].partition_before, first_partition)
        self.assertEqual(steps[1].partition_after, final_partition)
        self.assertEqual(steps[2].partition_before, steps[2].partition_after)
        self.assertTrue(all(not refinement.split_blocks for refinement in steps[2].refinements))

        for step in steps:
            with self.subTest(iteration=step.iteration):
                candidates = [refinement.candidate for refinement in step.refinements]
                self.assertCountEqual(candidates, step.partition_before)
                partition = step.partition_before
                for refinement in step.refinements:
                    predecessors = frozenset(
                        state for state in system.states
                        if system.post(state) & refinement.candidate
                    )
                    self.assertEqual(refinement.predecessors, predecessors)
                    split_blocks = frozenset(
                        block for block in partition
                        if block & predecessors and block - predecessors
                    )
                    self.assertEqual(refinement.split_blocks, split_blocks)
                    partition = (partition - split_blocks) | frozenset(
                        part
                        for block in split_blocks
                        for part in (block & predecessors, block - predecessors)
                    )
                    self.assertEqual(refinement.partition, partition)
                self.assertEqual(step.partition_after, partition)

    def test_initial_partition_groups_states_by_their_full_label(self) -> None:
        system = TransitionSystem.from_edges(
            states={0, 1, 2, 3}, edges=(), action="step",
            atomic_propositions={"p", "q"},
            labels={0: {"p", "q"}, 1: {"q", "p"}, 2: {"p"}},
        )
        expected = frozenset({frozenset({0, 1}), frozenset({2}), frozenset({3})})

        trace = trace_bisimulation(system)

        self.assertEqual(trace.result, expected)
        self.assertEqual(len(trace.steps), 1)
        self.assertEqual(trace.steps[0].partition_before, expected)
        self.assertEqual(trace.steps[0].partition_after, expected)

    def test_empty_system_has_one_round_without_candidates(self) -> None:
        system = TransitionSystem.from_edges(states=(), edges=(), action="unused")

        trace = trace_bisimulation(system)

        self.assertEqual(trace.result, frozenset())
        self.assertEqual(trace.steps, (BisimulationStep(1, frozenset(), (), frozenset()),))


class BisimulationRefinementTests(unittest.TestCase):
    def setUp(self) -> None:
        self.system = TransitionSystem.from_edges(
            states={0, 1, 2, 3, 4, 5}, edges={(0, 4), (2, 5)}, action="step",
        )

    def test_refine_once_with_splitter_made_from_two_blocks(self) -> None:
        partition = [{0, 1}, {2, 3}, {4}, {5}]

        refined = refine_bisimulation_partition(self.system, partition, splitter={4, 5})

        self.assertEqual(refined, frozenset(frozenset({state}) for state in self.system.states))
        self.assertEqual(partition, [{0, 1}, {2, 3}, {4}, {5}])
        self.assertEqual(
            refine_bisimulation_partition(self.system, refined, splitter={4, 5}),
            refined,
        )

    def test_refine_rejects_invalid_partitions_and_splitters(self) -> None:
        invalid_partitions = [
            [set(), {0, 1, 2, 3, 4, 5}],
            [{0, 1, 2, 3}, {3, 4, 5}],
            [{0, 1, 2, 3, 4}],
            [{0, 1, 2, 3, 4, 5, 6}],
        ]
        for partition in invalid_partitions:
            with self.subTest(partition=partition):
                with self.assertRaisesRegex(ValueError, "Partition"):
                    refine_bisimulation_partition(self.system, partition, splitter={4, 5})

        for splitter in ({4}, {4, 5, 6}):
            with self.subTest(splitter=splitter):
                with self.assertRaisesRegex(ValueError, "Splitter"):
                    refine_bisimulation_partition(
                        self.system, [{0, 1, 2, 3}, {4, 5}], splitter=splitter,
                    )
