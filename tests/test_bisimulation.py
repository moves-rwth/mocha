import unittest

from mocha import (
    BisimulationRefinement,
    BisimulationStep,
    TransitionSystem,
    bisimulation_quotient,
    check_bisimilarity,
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

    def test_splitter_chooser_changes_the_order_within_a_round(self) -> None:
        system = TransitionSystem.from_edges(
            states={0, 1, 2}, edges={(0, 1), (1, 2)}, action="step",
        )

        smaller_first = trace_bisimulation(
            system, choose_splitter=lambda partition, candidates: min(candidates, key=len),
        )
        larger_first = trace_bisimulation(
            system, choose_splitter=lambda partition, candidates: max(candidates, key=len),
        )

        smaller_first_round = smaller_first.steps[1].refinements
        larger_first_round = larger_first.steps[1].refinements
        self.assertEqual([step.candidate for step in smaller_first_round], [{2}, {0, 1}])
        self.assertEqual([step.candidate for step in larger_first_round], [{0, 1}, {2}])
        self.assertEqual(smaller_first.result, larger_first.result)
        self.assertEqual(smaller_first.result, compute_bisimulation_partition(system))

    def test_splitter_chooser_cannot_repeat_a_candidate_in_the_same_round(self) -> None:
        system = TransitionSystem.from_edges(
            states={0, 1, 2}, edges={(0, 1), (1, 2)}, action="step",
        )
        selections = iter(({0, 1, 2}, {2}, {2}))

        with self.assertRaisesRegex(ValueError, "not an available candidate"):
            trace_bisimulation(system, choose_splitter=lambda partition, candidates: next(selections))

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


class BisimulationQuotientTests(unittest.TestCase):
    def test_quotient_projects_classes_labels_initial_states_and_transitions(self) -> None:
        system = TransitionSystem.from_components(
            states={"left", "right", "running", "terminal"},
            actions={"start_left", "start_right", "finish", "switch", "unused"},
            transitions={
                ("left", "start_left", "running"),
                ("right", "start_right", "running"),
                ("running", "finish", "left"),
                ("running", "finish", "right"),
                ("left", "switch", "right"),
                ("right", "switch", "left"),
            },
            initial_states={"left"},
            atomic_propositions={"ready", "unused"},
            labels={"left": {"ready"}, "right": {"ready"}},
        )
        original_transitions = set(system.transitions())

        with self.assertLogs("mocha.algorithms.bisimulation", level="INFO") as logs:
            quotient = bisimulation_quotient(system)
        self.assertIn("bisimulation ignores action labels", logs.records[0].getMessage())

        idle = frozenset({"left", "right"})
        running = frozenset({"running"})
        terminal = frozenset({"terminal"})
        self.assertEqual(quotient.states, {idle, running, terminal})
        self.assertEqual(quotient.initial_states, {idle})
        self.assertEqual(quotient.atomic_propositions, {"ready", "unused"})
        self.assertEqual(quotient.actions, {""})
        self.assertEqual(set(quotient.transitions()), {
            (idle, "", running), (running, "", idle), (idle, "", idle),
        })

        # Relating each state to its class matches labels and transitions in
        # both directions, as in the proof of [BK08, Theorem 7.14].
        class_of = {state: block for block in quotient.states for state in block}
        for state in system.states:
            with self.subTest(state=state):
                block = class_of[state]
                self.assertEqual(quotient.labels(block), system.labels(state))
                expected_successors = {class_of[target] for target in system.post(state)}
                self.assertEqual(quotient.post(block), expected_successors)

        self.assertEqual(set(system.transitions()), original_transitions)
        quotient.add_label(idle, "quotient_only")
        self.assertEqual(system.labels("left"), {"ready"})

    def test_quotient_with_no_initial_states_or_transitions(self) -> None:
        for states in (set(), {0, 1}):
            with self.subTest(states=states):
                system = TransitionSystem.from_edges(
                    states=states, edges=(), action="unused", atomic_propositions={"p"},
                )

                quotient = bisimulation_quotient(system)

                self.assertEqual(quotient.states, {frozenset(states)} if states else set())
                self.assertEqual(quotient.initial_states, set())
                self.assertEqual(set(quotient.transitions()), set())
                self.assertEqual(quotient.actions, {""})
                self.assertEqual(quotient.atomic_propositions, {"p"})


class BisimilarityTests(unittest.TestCase):
    def test_several_initial_states_can_share_one_match(self) -> None:
        one = TransitionSystem.from_edges(
            states={0, 1, 2}, edges={(0, 2), (1, 2)},
            action="start", initial_states={0, 1},
            atomic_propositions={"done"}, labels={2: {"done"}},
        )
        two = TransitionSystem.from_edges(
            states={"idle", "done"}, edges={("idle", "done")},
            action=42, initial_states={"idle"},
            atomic_propositions={"done"}, labels={"done": {"done"}},
        )

        result = check_bisimilarity(one=one, two=two)

        self.assertTrue(result.bisimilar)
        self.assertEqual(result.unmatched_initial_states_one, frozenset())
        self.assertEqual(result.unmatched_initial_states_two, frozenset())

    def test_identical_state_names_remain_distinct_in_the_union(self) -> None:
        one = TransitionSystem.from_edges(
            states={"start", "end"}, edges={("start", "end")},
            action="step", initial_states={"start"},
        )
        two = TransitionSystem.from_edges(
            states={"start", "end"}, edges={("end", "start")},
            action="step", initial_states={"start"},
        )

        result = check_bisimilarity(one, two)

        self.assertFalse(result.bisimilar)
        self.assertEqual(result.unmatched_initial_states_one, {"start"})
        self.assertEqual(result.unmatched_initial_states_two, {"start"})

    def test_requires_initial_matches_in_both_directions(self) -> None:
        one = TransitionSystem.from_edges(
            states={0, 1}, edges={(0, 0)}, action="tick", initial_states={0, 1},
        )
        two = TransitionSystem.from_edges(
            states={0, 1}, edges={(0, 0)}, action="wait", initial_states={0},
        )

        result = check_bisimilarity(one, two)
        reversed_result = check_bisimilarity(two, one)

        self.assertFalse(result.bisimilar)
        self.assertEqual(result.unmatched_initial_states_one, {1})
        self.assertEqual(result.unmatched_initial_states_two, set())
        self.assertFalse(reversed_result.bisimilar)
        self.assertEqual(reversed_result.unmatched_initial_states_one, set())
        self.assertEqual(reversed_result.unmatched_initial_states_two, {1})

    def test_checks_empty_initial_sets(self) -> None:
        one = TransitionSystem.from_edges(states={0}, edges=(), action="step")
        two = TransitionSystem.from_edges(states=(), edges=(), action="step")

        self.assertTrue(check_bisimilarity(one, two).bisimilar)

        one.set_initial(0)
        result = check_bisimilarity(one, two)
        self.assertFalse(result.bisimilar)
        self.assertEqual(result.unmatched_initial_states_one, {0})
        self.assertEqual(result.unmatched_initial_states_two, set())

    def test_unused_proposition_declarations_do_not_affect_bisimilarity(self) -> None:
        one = TransitionSystem.from_edges(
            states={0}, edges=(), action="step", initial_states={0},
            atomic_propositions={"unused"},
        )
        two = TransitionSystem.from_edges(
            states={0}, edges=(), action="step", initial_states={0},
            atomic_propositions={42},
        )

        self.assertTrue(check_bisimilarity(one, two).bisimilar)

    def test_a_proposition_labelling_only_one_initial_state_prevents_a_match(self) -> None:
        one = TransitionSystem.from_edges(
            states={0}, edges=(), action="step", initial_states={0},
        )
        two = TransitionSystem.from_edges(
            states={0}, edges=(), action="step", initial_states={0},
            atomic_propositions={"ready"}, labels={0: {"ready"}},
        )

        result = check_bisimilarity(one, two)

        self.assertFalse(result.bisimilar)
        self.assertEqual(result.unmatched_initial_states_one, {0})
        self.assertEqual(result.unmatched_initial_states_two, {0})
