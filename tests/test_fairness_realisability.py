"""Realisability requires fair continuations from every reachable state."""

import unittest
from unittest.mock import patch

from test_ltl_model_checking import system

from mocha import (
    FairnessAssumption,
    FairnessRealisabilityResult,
    StrongFairness,
    UnconditionalFairness,
    WeakFairness,
    check_fairness_realisability,
    parse_ctl,
    parse_ltl,
    trace_ctl_model_checking_fair,
    trace_fairness_realisability,
    trace_reachability,
)
from mocha.algorithms.ctl_fairness import _compute_sat_fair_eg


class FairnessRealisabilityTests(unittest.TestCase):
    def test_eg_true_is_computed_once_with_and_without_tracing(self):
        ts = system({"s0": set(), "good": {"p"}, "bad": set()},
                    {("s0", "good"), ("s0", "bad"), ("good", "good"), ("bad", "bad")})
        cases = (
            (FairnessAssumption(), ts.states),
            (FairnessAssumption([UnconditionalFairness(parse_ctl('"p"'))]), frozenset({"s0", "good"})),
            (FairnessAssumption([UnconditionalFairness(parse_ctl('false'))]), frozenset()),
        )
        eg_true_formula = parse_ctl('EG true')
        for fairness, expected_states in cases:
            for tracing in (False, True):
                with self.subTest(fairness=fairness, tracing=tracing):
                    with patch("mocha.algorithms.ctl_fairness._compute_sat_fair_eg", wraps=_compute_sat_fair_eg) as computation:
                        if tracing:
                            trace = trace_fairness_realisability(ts, fairness)
                            result = trace.result
                        else:
                            result = check_fairness_realisability(ts, fairness)
                    self.assertEqual(computation.call_count, 1)
                    self.assertEqual(result.checking.formula, eg_true_formula)
                    self.assertEqual(result.checking.set_for(eg_true_formula), expected_states)
                    self.assertEqual(result.checking.satisfies, ts.initial_states <= expected_states)
                    self.assertEqual(result.states_with_fair_paths, expected_states)
                    self.assertEqual(result.unrealisable_states, ts.states - expected_states)
                    self.assertEqual(result.realisable, ts.states <= expected_states)
                    if tracing:
                        nested_steps = [step.detail for step in trace.steps if step.stage == "fair_ctl"]
                        reuse = [step for step in nested_steps if step.message.startswith("Reuse Sat_fair(EG true)")]
                        self.assertEqual(len(reuse), 1)
                        self.assertEqual(reuse[0].stage, "evaluation")
                        self.assertEqual(reuse[0].formula, eg_true_formula)

    def test_initial_fair_path_does_not_make_every_reachable_branch_realisable(self):
        ts = system(
            {"s0": set(), "good": {"p"}, "bad": set()},
            {("s0", "good"), ("s0", "bad"), ("good", "good"), ("bad", "bad")},
        )
        fairness = FairnessAssumption([UnconditionalFairness(parse_ctl('"p"'))])
        result = check_fairness_realisability(ts, fairness)
        self.assertIs(result.fairness, fairness)
        self.assertEqual(result.checking.formula, parse_ctl('EG true'))
        self.assertTrue(result.checking.satisfies)
        self.assertEqual(result.reachable_states, ts.states)
        self.assertEqual(result.states_with_fair_paths, {"s0", "good"})
        self.assertEqual(result.unrealisable_states, {"bad"})
        self.assertFalse(result.realisable)

    def test_unreachable_states_without_fair_paths_do_not_affect_realisability(self):
        ts = system({"s0": {"p"}, "unreachable": set()},
                    {("s0", "s0"), ("unreachable", "unreachable")})
        result = check_fairness_realisability(ts, FairnessAssumption([
            UnconditionalFairness(parse_ctl('"p"')),
        ]))
        self.assertTrue(result.realisable)
        self.assertEqual(result.reachable_states, {"s0"})
        self.assertEqual(result.states_with_fair_paths, {"s0"})
        self.assertFalse(result.unrealisable_states)

    def test_empty_fairness_and_arbitrary_hashable_states(self):
        ts = system({None: set(), (1, "x"): set(), 7: set()},
                    {(None, (1, "x")), ((1, "x"), (1, "x")), (7, 7)}, initial=(None,))
        result = check_fairness_realisability(ts, FairnessAssumption())
        self.assertTrue(result.realisable)
        self.assertEqual(result.reachable_states, {None, (1, "x")})
        self.assertEqual(result.states_with_fair_paths, ts.states)
        self.assertFalse(result.unrealisable_states)

    def test_no_initial_states_or_empty_system_is_vacuously_realisable(self):
        impossible = FairnessAssumption([UnconditionalFairness(parse_ctl('false'))])
        for ts in (system({"s0": set()}, {("s0", "s0")}, initial=()),
                   system({}, set(), initial=())):
            with self.subTest(states=ts.states):
                result = check_fairness_realisability(ts, impossible)
                self.assertTrue(result.realisable)
                self.assertFalse(result.reachable_states)
                self.assertFalse(result.states_with_fair_paths)
                self.assertFalse(result.unrealisable_states)

    def test_temporal_fairness_operands_retain_ordinary_ctl_results(self):
        ts = system({"s0": set(), "good": {"p"}, "bad": set()},
                    {("s0", "good"), ("s0", "bad"), ("good", "good"), ("bad", "bad")})
        psi = parse_ctl('EF "p"')
        result = check_fairness_realisability(ts, FairnessAssumption([UnconditionalFairness(psi)]))
        self.assertFalse(result.realisable)
        self.assertEqual(result.unrealisable_states, {"bad"})
        self.assertEqual(result.checking.constraint_sets[0].psi_states, {"s0", "good"})
        self.assertEqual(dict(result.checking.operand_results)[psi].satisfying_states, {"s0", "good"})

    def test_strong_and_weak_constraints_use_the_same_fair_ctl_semantics(self):
        ts = system({"s0": {"p"}, "other": set()}, {("s0", "other"), ("other", "s0")})
        for kind, expected in ((StrongFairness, False), (WeakFairness, True)):
            with self.subTest(kind=kind):
                result = check_fairness_realisability(ts, FairnessAssumption([
                    kind(parse_ctl('"p"'), parse_ctl('false')),
                ]))
                self.assertEqual(result.realisable, expected)
                self.assertEqual(result.unrealisable_states, set() if expected else ts.states)

    def test_trace_preserves_nested_steps_and_records_the_final_comparison(self):
        ts = system({"s0": set(), "good": {"p"}, "bad": set()},
                    {("s0", "good"), ("s0", "bad"), ("good", "good"), ("bad", "bad")})
        fairness = FairnessAssumption([UnconditionalFairness(parse_ctl('EF "p"'))])
        events = []
        result = check_fairness_realisability(ts, fairness, detail="reasoning", on_step=events.append)
        trace = trace_fairness_realisability(ts, fairness, detail="reasoning")
        self.assertEqual(result, check_fairness_realisability(ts, fairness))
        self.assertEqual(trace.result, result)
        self.assertEqual(trace.steps, tuple(events))
        self.assertEqual([s.iteration for s in trace.steps], list(range(len(trace.steps))))
        ctl_trace = trace_ctl_model_checking_fair(ts, parse_ctl('EG true'), fairness, detail="reasoning")
        self.assertEqual(tuple(s.detail for s in trace.steps if s.stage == "fair_ctl"), ctl_trace.steps)
        self.assertEqual(result.checking, ctl_trace.result)
        self.assertEqual(tuple(s.detail for s in trace.steps if s.stage == "reachability"), trace_reachability(ts).steps)
        self.assertEqual(trace.steps[-1].stage, "verdict")
        self.assertIsInstance(trace.steps[-1].detail, FairnessRealisabilityResult)
        self.assertEqual(trace.steps[-1].detail, result)
        self.assertIn("R ⊆ Sat_fair(EG true): False", trace.steps[-1].message)

    def test_fair_ctl_validation_is_not_bypassed_without_reachable_states(self):
        ts = system({"s0": set()}, {("s0", "s0")}, initial=())
        events = []
        invalid = FairnessAssumption([UnconditionalFairness(parse_ctl('"missing"'))])
        with self.assertRaisesRegex(ValueError, "Unknown atomic"):
            check_fairness_realisability(ts, invalid, on_step=events.append)
        self.assertFalse(events)
        with self.assertRaises(TypeError):
            check_fairness_realisability(ts, FairnessAssumption([UnconditionalFairness(parse_ltl('true'))]))
        with self.assertRaises(ValueError):
            check_fairness_realisability(ts, FairnessAssumption(), detail="verbose")
        with self.assertRaisesRegex(ValueError, "terminal"):
            check_fairness_realisability(system({"s0": set()}, set(), initial=()), FairnessAssumption())


if __name__ == "__main__":
    unittest.main()
