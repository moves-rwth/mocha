"""Teaching traces for the fair LTL reduction and nested ordinary checking."""

import unittest
from dataclasses import FrozenInstanceError
from unittest.mock import patch

from test_ltl import _evaluate
from test_ltl_model_checking import system

from mocha import (
    AlgorithmTrace,
    FairLTLModelCheckingStep,
    FairnessAssumption,
    LTLModelCheckingStep,
    LTLToGNBAStep,
    PersistenceStep,
    UnconditionalFairness,
    check_ltl_fair,
    parse_ltl,
    trace_ltl,
    trace_ltl_fair,
)
from mocha.algorithms import FairLTLModelCheckingStep as AlgorithmStep
from mocha.algorithms import trace_ltl_fair as algorithm_trace_ltl_fair


class FairLTLTraceTests(unittest.TestCase):
    def test_trace_explains_reduction_and_retains_accepting_cycle_details(self):
        ts = system({"s0": {"p"}, "grant": {"q"}},
                    {("s0", "s0"), ("s0", "grant"), ("grant", "grant")})
        formula = parse_ltl('G "p"')
        fairness = FairnessAssumption([UnconditionalFairness(psi=parse_ltl('"q"'))])
        trace = trace_ltl_fair(transition_system=ts, property=formula, fairness=fairness)
        self.assertIsInstance(trace, AlgorithmTrace)
        self.assertEqual(trace.steps[0].stage, "fairness")
        self.assertEqual(trace.steps[0].detail, trace.result.fairness_formula)
        self.assertEqual(trace.steps[1].stage, "reduction")
        self.assertEqual(trace.steps[1].detail, trace.result.checked_formula)
        self.assertEqual(trace.steps[-1].stage, "verdict")
        self.assertIn("counterexample", trace.steps[-1].message)
        self.assertEqual([s.iteration for s in trace.steps], list(range(len(trace.steps))))
        nested = [s.detail for s in trace.steps if s.stage == "checking"]
        self.assertTrue(all(isinstance(s, LTLModelCheckingStep) for s in nested))
        self.assertEqual([s.iteration for s in nested], list(range(len(nested))))
        self.assertEqual({s.stage for s in nested},
                         {"negation", "translation", "nba_conversion", "product", "emptiness", "verdict"})
        self.assertEqual(nested[0].detail, trace.result.checking.negated_formula)
        self.assertTrue(any(isinstance(s.detail, LTLToGNBAStep) for s in nested))
        self.assertTrue(any(isinstance(s.detail, PersistenceStep) and s.detail.operation == "cycle_found"
                            for s in nested))
        path, loop = trace.result.counterexample, trace.result.loop_start
        word = tuple(ts.labels(s) for s in path[:-1])
        self.assertTrue(_evaluate(trace.result.fairness_formula, word, loop, 0))
        self.assertFalse(_evaluate(formula, word, loop, 0))
        with self.assertRaises(FrozenInstanceError):
            trace.steps[0].iteration = 1

    def test_callback_matches_collected_trace_and_preserves_ordinary_events(self):
        ts = system({"s0": {"p"}}, {("s0", "s0")})
        formula = parse_ltl('F "p"')
        fairness = FairnessAssumption([UnconditionalFairness(parse_ltl('"p"'))])
        streamed = []
        result = check_ltl_fair(ts, formula, fairness, on_step=streamed.append)
        trace = trace_ltl_fair(ts, formula, fairness)
        self.assertEqual(tuple(streamed), trace.steps)
        self.assertEqual(result.satisfies, trace.result.satisfies)
        self.assertEqual(result.checked_formula, trace.result.checked_formula)
        self.assertEqual(result.counterexample, trace.result.counterexample)
        ordinary = trace_ltl(ts, trace.result.checked_formula)
        self.assertEqual(tuple(s.detail for s in trace.steps if s.stage == "checking"), ordinary.steps)
        self.assertIn("holds", trace.steps[-1].message)

    def test_empty_and_impossible_fairness_keep_explicit_reduction(self):
        ts = system({"s0": set()}, {("s0", "s0")})
        for fairness, expected, holds in (
            (FairnessAssumption(), 'true', False),
            (FairnessAssumption([UnconditionalFairness(parse_ltl('false'))]), 'GF false', True),
        ):
            with self.subTest(fairness=fairness):
                trace = trace_ltl_fair(ts, parse_ltl('false'), fairness)
                self.assertEqual(trace.steps[0].detail, parse_ltl(expected))
                self.assertEqual(trace.steps[1].detail, parse_ltl(f'({expected}) -> false'))
                self.assertEqual(trace.result.satisfies, holds)
                self.assertEqual(trace.steps[-1].stage, "verdict")

    def test_direct_check_does_not_request_tracing(self):
        ts = system({"s0": {"p"}}, {("s0", "s0")})
        with (
            patch("mocha.algorithms.ltl_fairness.FairLTLModelCheckingStep",
                  side_effect=AssertionError("Wrapper snapshots require a callback")),
            patch("mocha.algorithms.ltl_model_checking.LTLModelCheckingStep",
                  side_effect=AssertionError("Ordinary LTL tracing must remain disabled")),
            patch("mocha.algorithms.persistence.PersistenceStep",
                  side_effect=AssertionError("Persistence tracing must remain disabled")),
        ):
            for source, expected in (('"p"', True), ('false', False)):
                self.assertEqual(check_ltl_fair(ts, parse_ltl(source), FairnessAssumption()).satisfies, expected)

    def test_callback_exceptions_propagate_before_ordinary_check(self):
        ts = system({"s0": {"p"}}, {("s0", "s0")})

        def stop_at_reduction(step):
            if step.stage == "reduction":
                raise RuntimeError("stop at reduction")

        with patch("mocha.algorithms.ltl_fairness.check_ltl") as ordinary:
            with self.assertRaisesRegex(RuntimeError, "stop at reduction"):
                check_ltl_fair(ts, parse_ltl('true'), FairnessAssumption(), on_step=stop_at_reduction)
            ordinary.assert_not_called()

    def test_validation_is_preserved_by_trace_helper(self):
        ts = system({"s0": set()}, {("s0", "s0")})
        with self.assertRaisesRegex(ValueError, "propositional"):
            trace_ltl_fair(ts, parse_ltl('true'),
                           FairnessAssumption([UnconditionalFairness(parse_ltl('F "p"'))]))
        with self.assertRaisesRegex(ValueError, "Unknown"):
            trace_ltl_fair(ts, parse_ltl('"missing"'), FairnessAssumption())

    def test_public_exports(self):
        self.assertIs(FairLTLModelCheckingStep, AlgorithmStep)
        self.assertIs(trace_ltl_fair, algorithm_trace_ltl_fair)


if __name__ == "__main__":
    unittest.main()
