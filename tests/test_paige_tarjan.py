from itertools import product
import unittest

from mocha import (
    BisimulationRefinement,
    PaigeTarjanRefinement,
    PaigeTarjanSplit,
    PaigeTarjanStep,
    TransitionSystem,
    compute_bisimulation_partition,
    compute_paige_tarjan_partition,
    refine_bisimulation_partition,
    refine_ternary_bisimulation_partition,
    trace_paige_tarjan,
)


class PaigeTarjanTests(unittest.TestCase):
    def test_trace_shows_three_way_split_in_a_nondeterministic_system(self) -> None:
        # A smaller version of the lecture example. State v is green, u both
        # goes to v and cycles through w2, and x and y go only to v.
        system = TransitionSystem.from_edges(
            states={"v", "u", "x", "y", "w1", "w2", "w3"},
            edges={
                ("v", "v"), ("u", "v"), ("u", "w2"), ("x", "v"), ("y", "v"),
                ("w1", "x"), ("w2", "u"), ("w3", "u"), ("w3", "x"),
            },
            action="step", atomic_propositions={"green"}, labels={"v": {"green"}},
        )
        trace = trace_paige_tarjan(system)
        steps: list[PaigeTarjanStep[str]] = []
        self.assertEqual(compute_paige_tarjan_partition(system, on_step=steps.append), trace.result)
        self.assertEqual(tuple(steps), trace.steps)

        white = frozenset({"u", "x", "y", "w1", "w2", "w3"})
        first = trace.steps[1].refinement
        self.assertIsInstance(first, PaigeTarjanRefinement)
        self.assertEqual(first.superblock, system.states)
        self.assertEqual(first.candidate, {"v"})
        self.assertEqual(first.remainder, white)
        self.assertEqual(first.splits, (PaigeTarjanSplit(
            white, frozenset({"u"}), frozenset({"x", "y"}), frozenset({"w1", "w2", "w3"}),
        ),))

        second = trace.steps[2].refinement
        self.assertIsInstance(second, PaigeTarjanRefinement)
        self.assertEqual(second.superblock, white)
        self.assertEqual(second.candidate, {"u"})
        self.assertEqual(second.candidate_predecessors, {"w2", "w3"})
        self.assertEqual(second.remainder_predecessors, {"u", "w1", "w3"})
        self.assertEqual(second.splits, (PaigeTarjanSplit(
            frozenset({"w1", "w2", "w3"}), frozenset({"w3"}),
            frozenset({"w2"}), frozenset({"w1"}),
        ),))
        partition_before = trace.steps[2].partition_before
        self.assertEqual(
            refine_ternary_bisimulation_partition(
                system, partition_before, candidate={"u"}, superblock=white,
            ),
            trace.steps[2].partition_after,
        )
        self.assertEqual(trace.result, {
            frozenset({"x", "y"}),
            *(frozenset({state}) for state in system.states - {"x", "y"}),
        })

        for before, after in zip(trace.steps, trace.steps[1:]):
            refinement = after.refinement
            self.assertIsInstance(refinement, PaigeTarjanRefinement)
            self.assertIn(refinement.superblock, before.coarse_partition_after)
            self.assertIn(refinement.candidate, after.partition_before)
            self.assertLessEqual(len(refinement.candidate), len(refinement.remainder))
            self.assertEqual(
                after.coarse_partition_after,
                (before.coarse_partition_after - {refinement.superblock})
                | {refinement.candidate, refinement.remainder},
            )
        self.assertEqual(trace.steps[-1].coarse_partition_after, trace.result)

    def test_ternary_refinement_equals_nested_binary_refinement(self) -> None:
        system = TransitionSystem.from_edges(
            states={"only_c", "only_rest", "both", "neither", "deadlock_1", "deadlock_2", "c", "rest"},
            edges={("only_c", "c"), ("only_rest", "rest"), ("both", "c"), ("both", "rest")},
            action="step",
        )
        unaffected = [{"deadlock_1", "deadlock_2"}, {"c"}, {"rest"}]
        partition = [{"only_c", "only_rest", "both", "neither"}, *unaffected]
        expected = frozenset(frozenset(block) for block in [
            {"only_c"}, {"only_rest"}, {"both"}, {"neither"}, *unaffected,
        ])
        superblock = {"c", "rest"}

        # Refine(Π, C, C′ ∖ C) = Refine(Refine(Π, C), C′ ∖ C).
        # The first block contains all four cases, including B₄.
        for candidate in ({"c"}, {"rest"}):
            with self.subTest(candidate=candidate):
                ternary = refine_ternary_bisimulation_partition(system, partition, candidate, superblock)
                first_binary = refine_bisimulation_partition(system, partition, candidate)
                nested_binary = refine_bisimulation_partition(system, first_binary, superblock - candidate)

                self.assertEqual(ternary, nested_binary)
                self.assertEqual(ternary, expected)

    def test_standalone_ternary_refinement_validates_the_preconditions(self) -> None:
        system = TransitionSystem.from_edges(
            states={0, 1, 2, 3}, edges={(0, 2), (1, 3)}, action="step",
        )
        partition = [{0, 1}, {2}, {3}]

        for candidate, superblock in ((set(), {2, 3}), ({2}, {2}), ({2, 3}, {0, 1, 2})):
            with self.subTest(candidate=candidate, superblock=superblock):
                with self.assertRaisesRegex(ValueError, "nonempty proper subset"):
                    refine_ternary_bisimulation_partition(system, partition, candidate, superblock)
        for candidate, superblock in (({0}, {0, 1, 2}), ({2}, {0, 2})):
            with self.subTest(candidate=candidate, superblock=superblock):
                with self.assertRaisesRegex(ValueError, "union of partition blocks"):
                    refine_ternary_bisimulation_partition(system, partition, candidate, superblock)
        with self.assertRaisesRegex(ValueError, "cover exactly"):
            refine_ternary_bisimulation_partition(system, [{0}, {2}, {3}], {2}, {2, 3})

    def test_initial_refinement_separates_deadlocks_before_ternary_steps(self) -> None:
        system = TransitionSystem.from_edges(states={0, 1, 2}, edges={(0, 1), (1, 2)}, action="step")

        trace = trace_paige_tarjan(system)

        initial = trace.steps[0]
        whole = frozenset({0, 1, 2})
        initial_partition = frozenset({frozenset({0, 1}), frozenset({2})})
        self.assertEqual(initial.iteration, 0)
        self.assertEqual(initial.partition_before, {whole})
        self.assertEqual(initial.coarse_partition_after, {whole})
        self.assertEqual(initial.refinement, BisimulationRefinement(
            whole, frozenset({0, 1}), frozenset({whole}), initial_partition,
        ))
        self.assertEqual(initial.partition_after, initial_partition)
        self.assertEqual(trace.result, {frozenset({0}), frozenset({1}), frozenset({2})})

    def test_keeps_refining_the_coarse_partition_when_no_fine_block_splits(self) -> None:
        system = TransitionSystem.from_edges(
            states={0, 1, 2}, edges=(), action="step",
            atomic_propositions={"p", "q"}, labels={0: {"p"}, 1: {"q"}},
        )

        trace = trace_paige_tarjan(system)

        self.assertEqual([step.iteration for step in trace.steps], [0, 1, 2])
        self.assertEqual([len(step.coarse_partition_after) for step in trace.steps], [1, 2, 3])
        self.assertTrue(all(step.partition_after == trace.result for step in trace.steps))
        self.assertNotEqual(trace.steps[1].coarse_partition_after, trace.result)

    def test_empty_system_stops_after_initialization(self) -> None:
        empty: TransitionSystem[int, str, str] = TransitionSystem()

        trace = trace_paige_tarjan(empty)

        self.assertEqual(trace.result, frozenset())
        self.assertEqual(len(trace.steps), 1)
        self.assertEqual(trace.steps[0].coarse_partition_after, frozenset())

    def test_splitter_chooser_can_select_any_block_at_most_half_the_superblock(self) -> None:
        system = TransitionSystem.from_edges(
            states=range(6), edges=(), action="step",
            atomic_propositions={"p", "q"}, labels={0: {"p"}, 1: {"q"}, 2: {"q"}},
        )
        whole = system.states
        half = frozenset({3, 4, 5})

        # Choose the largest eligible block. The default chooses a smallest one.
        trace = trace_paige_tarjan(
            system, choose_splitter=lambda partition, choices: max(choices, key=lambda pair: len(pair[1])),
        )

        chosen = trace.steps[1].refinement
        self.assertIsInstance(chosen, PaigeTarjanRefinement)
        self.assertEqual(chosen.superblock, whole)
        self.assertEqual(chosen.candidate, half)
        default = trace_paige_tarjan(system)
        self.assertIsInstance(default.steps[1].refinement, PaigeTarjanRefinement)
        self.assertEqual(default.steps[1].refinement.candidate, {0})
        self.assertEqual(trace.result, default.result)

    def test_splitter_chooser_rejects_an_oversized_candidate(self) -> None:
        system = TransitionSystem.from_edges(
            states=range(4), edges=(), action="step",
            atomic_propositions={"p"}, labels={0: {"p"}},
        )

        with self.assertRaisesRegex(ValueError, "Splitter pair is not available"):
            trace_paige_tarjan(
                system, choose_splitter=lambda partition, choices: (system.states, {1, 2, 3}),
            )

    def test_agrees_with_algorithm_31_on_all_three_state_graphs(self) -> None:
        states = range(3)
        pairs = tuple(product(states, repeat=2))
        for edge_flags in product((False, True), repeat=len(pairs)):
            edges = {edge for edge, present in zip(pairs, edge_flags) if present}
            for labels in ({}, {0: {"p"}}, {0: {"p"}, 1: {"q"}}):
                system = TransitionSystem.from_edges(
                    states=states, edges=edges, action="step",
                    atomic_propositions={"p", "q"}, labels=labels,
                )
                self.assertEqual(
                    compute_paige_tarjan_partition(system),
                    compute_bisimulation_partition(system),
                    f"edges={edges!r}, labels={labels!r}",
                )
