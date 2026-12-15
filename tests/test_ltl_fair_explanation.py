"""Per-constraint recurrence evidence on closed counterexample lassos."""

import unittest
from dataclasses import FrozenInstanceError
from unittest.mock import patch

from test_ltl import _evaluate
from test_ltl_model_checking import system

from mocha import (
    FairnessAssumption,
    LTLFairnessConstraintExplanation,
    StrongFairness,
    UnconditionalFairness,
    WeakFairness,
    check_ltl_fair,
    fairness_to_ltl,
    parse_ltl,
    trace_ltl_fair,
)
from mocha.algorithms import LTLFairnessConstraintExplanation as AlgorithmExplanation
from mocha.algorithms.ltl_fairness import _explain_counterexample_fairness


class LTLFairnessExplanationTests(unittest.TestCase):
    def test_prefix_occurrences_and_intermittent_phi_are_distinguished(self):
        ts = system({"s0": {"p", "q"}, "a": {"p"}, "b": set()},
                    {("s0", "a"), ("a", "b"), ("b", "a")})
        path, loop = ("s0", "a", "b", "a"), 1
        p, q, true, false = (parse_ltl(s) for s in ('"p"', '"q"', 'true', 'false'))
        cases = (
            (UnconditionalFairness(true), None, (1, 2), None, None, True),
            (StrongFairness(q, false), (), (), False, False, True),
            (StrongFairness(p, p), (1,), (1,), True, False, True),
            (WeakFairness(p, false), (1,), (), True, False, True),
            (WeakFairness(true, p), (1, 2), (1,), True, True, True),
            (StrongFairness(true, q), (1, 2), (), True, True, False),
            (UnconditionalFairness(q), None, (), None, None, False),
            (WeakFairness(true, false), (1, 2), (), True, True, False),
        )
        for constraint, phi_positions, psi_positions, phi_recurs, phi_persists, expected in cases:
            with self.subTest(constraint=constraint):
                assumption = FairnessAssumption([constraint])
                explanation, = _explain_counterexample_fairness(ts, assumption, path, loop)
                self.assertEqual(explanation.constraint, constraint)
                self.assertEqual(explanation.phi_positions, phi_positions)
                self.assertEqual(explanation.psi_positions, psi_positions)
                self.assertEqual(explanation.phi_infinitely_often, phi_recurs)
                self.assertEqual(explanation.phi_eventually_always, phi_persists)
                self.assertEqual(explanation.psi_infinitely_often, bool(psi_positions))
                self.assertEqual(explanation.satisfies, expected)
                self.assertEqual(explanation.loop_start, 1)
                self.assertEqual(explanation.loop_length, 2)
                word = tuple(ts.labels(s) for s in path[:-1])
                self.assertEqual(explanation.satisfies, _evaluate(fairness_to_ltl(assumption), word, loop, 0))
                self.assertIn("satisfied" if expected else "violated", explanation.explanation)
                with self.assertRaises(FrozenInstanceError):
                    explanation.psi_positions = ()

    def test_eventually_always_ignores_prefix_and_duplicate_endpoint(self):
        ts = system({"s0": set(), "a": {"p"}}, {("s0", "a"), ("a", "a")})
        assumption = FairnessAssumption([WeakFairness(parse_ltl('"p"'), parse_ltl('"p"'))])
        explanation, = _explain_counterexample_fairness(ts, assumption, ("s0", "a", "a"), 1)
        self.assertEqual(explanation.phi_positions, (1,))
        self.assertEqual(explanation.psi_positions, (1,))
        self.assertEqual(explanation.loop_length, 1)
        self.assertTrue(explanation.phi_eventually_always)
        self.assertIn("FG phi is True", explanation.explanation)

    def test_propositional_boolean_operands_are_evaluated_on_original_labels(self):
        ts = system({"s0": {"p"}, "b": {"q"}}, {("s0", "b"), ("b", "s0")})
        path, word = ("s0", "b", "s0"), (frozenset({"p"}), frozenset({"q"}))
        for source in ('true', 'false', '!"p"', '"p" & "q"', '"p" | "q"',
                       '"p" -> "q"', '"p" <-> "q"'):
            with self.subTest(source=source):
                formula = parse_ltl(source)
                assumption = FairnessAssumption([StrongFairness(phi=formula, psi=formula)])
                explanation, = _explain_counterexample_fairness(ts, assumption, path, 0)
                expected = tuple(i for i in range(2) if _evaluate(formula, word, 0, i))
                self.assertEqual(explanation.phi_positions, expected)
                self.assertEqual(explanation.psi_positions, expected)
                self.assertTrue(explanation.satisfies)

    def test_trace_explains_every_constraint_before_the_final_verdict(self):
        ts = system({"s0": {"p"}, "b": set()}, {("s0", "b"), ("b", "s0")})
        assumption = FairnessAssumption([
            UnconditionalFairness(parse_ltl('"p"')),
            StrongFairness(parse_ltl('"q"'), parse_ltl('false')),
            WeakFairness(parse_ltl('"p"'), parse_ltl('false')),
        ])
        trace = trace_ltl_fair(ts, parse_ltl('false'), assumption)
        events = [s for s in trace.steps if s.stage == "counterexample_fairness"]
        self.assertEqual(len(events), 3)
        self.assertEqual([s.detail.constraint_index for s in events], [0, 1, 2])
        self.assertEqual(trace.steps[-4:-1], tuple(events))
        self.assertEqual(trace.steps[-1].stage, "verdict")
        self.assertEqual([s.iteration for s in trace.steps], list(range(len(trace.steps))))
        path, loop = trace.result.counterexample, trace.result.loop_start
        word = tuple(ts.labels(s) for s in path[:-1])
        for event, constraint in zip(events, assumption.constraints, strict=True):
            evidence = event.detail
            self.assertIsInstance(evidence, LTLFairnessConstraintExplanation)
            self.assertTrue(evidence.satisfies)
            self.assertEqual(evidence.constraint, constraint)
            self.assertEqual(evidence.loop_start, loop)
            self.assertEqual(evidence.loop_length, len(path) - 1 - loop)
            self.assertEqual(event.message, evidence.explanation)
            self.assertTrue(_evaluate(fairness_to_ltl(FairnessAssumption([constraint])), word, loop, 0))
        self.assertIn("GF phi is False", events[1].message)
        self.assertIn("FG phi is False", events[2].message)
        self.assertIn("antecedent is False", events[1].message)
        self.assertIn("antecedent is False", events[2].message)
        streamed = []
        check_ltl_fair(ts, parse_ltl('false'), assumption, on_step=streamed.append)
        self.assertEqual(tuple(streamed), trace.steps)

    def test_no_constraint_events_without_a_counterexample_or_constraints(self):
        ts = system({"s0": {"p"}}, {("s0", "s0")})
        assumption = FairnessAssumption([UnconditionalFairness(parse_ltl('"p"'))])
        for formula, fairness in ((parse_ltl('true'), assumption), (parse_ltl('false'), FairnessAssumption())):
            trace = trace_ltl_fair(ts, formula, fairness)
            self.assertFalse(any(s.stage == "counterexample_fairness" for s in trace.steps))
        with patch("mocha.algorithms.ltl_fairness._explain_counterexample_fairness") as explain:
            self.assertFalse(check_ltl_fair(ts, parse_ltl('false'), assumption).satisfies)
            explain.assert_not_called()

    def test_public_export(self):
        self.assertIs(LTLFairnessConstraintExplanation, AlgorithmExplanation)


if __name__ == "__main__":
    unittest.main()
