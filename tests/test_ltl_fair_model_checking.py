"""Fair LTL checking and independent validation of its counterexample lassos."""

import unittest
from itertools import pairwise

from test_ltl import _evaluate
from test_ltl_model_checking import system

from mocha import (
    FairLTLModelCheckingResult,
    FairnessAssumption,
    StrongFairness,
    UnconditionalFairness,
    WeakFairness,
    check_ltl,
    check_ltl_fair,
    parse_ctl,
    parse_ltl,
)
from mocha.algorithms import check_ltl_fair as algorithm_check_ltl_fair
from mocha.logic import ltl


class FairLTLModelCheckingTests(unittest.TestCase):
    def assert_fair_counterexample(self, ts, result):
        self.assertFalse(result.satisfies)
        path, loop = result.counterexample, result.loop_start
        self.assertIsNotNone(path)
        self.assertIsNotNone(loop)
        self.assertIn(path[0], ts.initial_states)
        self.assertEqual(path[-1], path[loop])
        self.assertGreater(len(path) - 1, loop)
        for source, target in pairwise(path):
            self.assertIn(target, ts.post(source))
        word = tuple(ts.labels(s) for s in path[:-1])
        self.assertTrue(_evaluate(result.fairness_formula, word, loop, 0))
        self.assertFalse(_evaluate(result.property, word, loop, 0))
        self.assertFalse(_evaluate(result.checked_formula, word, loop, 0))
        product_path = result.checking.product_counterexample
        self.assertEqual(tuple(s for s, _ in product_path), path)
        self.assertEqual(product_path[-1], product_path[loop])

    def test_unconditional_fairness_excludes_an_ordinary_counterexample(self):
        ts = system({"s0": set(), "grant": {"p"}},
                    {("s0", "s0"), ("s0", "grant"), ("grant", "grant")})
        formula = parse_ltl('F "p"')
        fairness = FairnessAssumption([UnconditionalFairness(psi=parse_ltl('"p"'))])
        self.assertFalse(check_ltl(ts, formula).satisfies)
        result = check_ltl_fair(ts, formula, fairness)
        self.assertIsInstance(result, FairLTLModelCheckingResult)
        self.assertTrue(result.satisfies)
        self.assertIsNone(result.counterexample)
        self.assertIsNone(result.loop_start)
        self.assertEqual(result.property, formula)
        self.assertEqual(result.fairness, fairness)
        self.assertEqual(result.fairness_formula, parse_ltl('GF "p"'))
        self.assertEqual(result.checked_formula, ltl.Implies(result.fairness_formula, formula))
        self.assertEqual(result.checking.negated_formula, ltl.Not(result.checked_formula))

    def test_fairness_only_propositions_and_initial_label_alignment(self):
        ts = system({"s0": {"p"}, "grant": {"q"}},
                    {("s0", "s0"), ("s0", "grant"), ("grant", "grant")})
        fairness = FairnessAssumption([UnconditionalFairness(psi=parse_ltl('"q"'))])
        result = check_ltl_fair(ts, parse_ltl('G "p"'), fairness)
        self.assert_fair_counterexample(ts, result)
        self.assertEqual(result.checking.nba.alphabet,
                         {frozenset(), frozenset({"p"}), frozenset({"q"}), frozenset({"p", "q"})})
        self.assertTrue(check_ltl_fair(ts, parse_ltl('"p"'), fairness).satisfies)
        self.assert_fair_counterexample(ts, check_ltl_fair(ts, parse_ltl('"q"'), fairness))

    def test_strong_fairness_excludes_a_run_that_weak_fairness_allows(self):
        ts = system({"s0": set(), "enabled": {"p"}, "taken": {"q"}},
                    {("s0", "enabled"), ("enabled", "s0"),
                     ("s0", "taken"), ("taken", "taken")})
        phi, psi = parse_ltl('"p"'), parse_ltl('"q"')
        formula = parse_ltl('GF "q"')
        strong = FairnessAssumption([StrongFairness(phi=phi, psi=psi)])
        weak = FairnessAssumption([WeakFairness(phi=phi, psi=psi)])
        self.assertTrue(check_ltl_fair(ts, formula, strong).satisfies)
        self.assert_fair_counterexample(ts, check_ltl_fair(ts, formula, weak))

    def test_mixed_constraints_can_leave_a_fair_counterexample(self):
        ts = system({"s0": {"p"}}, {("s0", "s0")})
        fairness = FairnessAssumption([
            UnconditionalFairness(psi=parse_ltl('"p"')),
            StrongFairness(phi=parse_ltl('"q"'), psi=parse_ltl('false')),
            WeakFairness(phi=parse_ltl('"p"'), psi=parse_ltl('"p"')),
        ])
        self.assert_fair_counterexample(ts, check_ltl_fair(ts, parse_ltl('false'), fairness))

    def test_empty_fairness_agrees_with_ordinary_checking(self):
        ts = system({"s0": {"p"}}, {("s0", "s0")})
        for source in ('true', 'false', '"p"', 'F "q"'):
            with self.subTest(source=source):
                formula = parse_ltl(source)
                result = check_ltl_fair(ts, formula, FairnessAssumption())
                self.assertEqual(result.satisfies, check_ltl(ts, formula).satisfies)
                self.assertEqual(result.checked_formula, ltl.Implies(ltl.BooleanConstant(True), formula))
                if not result.satisfies:
                    self.assert_fair_counterexample(ts, result)

    def test_impossible_fairness_and_no_initial_runs_hold_vacuously(self):
        ts = system({"s0": set()}, {("s0", "s0")})
        impossible = FairnessAssumption([UnconditionalFairness(psi=parse_ltl('false'))])
        result = check_ltl_fair(ts, parse_ltl('false'), impossible)
        self.assertTrue(result.satisfies)
        self.assertIsNone(result.counterexample)
        self.assertIsNone(result.loop_start)
        ts.set_initial("s0", False)
        self.assertTrue(check_ltl_fair(ts, parse_ltl('false'), FairnessAssumption()).satisfies)
        empty = system({}, set(), initial=())
        self.assertTrue(check_ltl_fair(empty, parse_ltl('false'), FairnessAssumption()).satisfies)

    def test_checks_every_initial_state_and_preserves_input(self):
        ts = system({"s0": {"p"}, "bad": set()},
                    {("s0", "s0"), ("bad", "bad")}, initial=("s0", "bad"))
        before = (ts.states, ts.actions, ts.initial_states, ts.atomic_propositions,
                  frozenset(ts.transitions()), {s: ts.labels(s) for s in ts.states})
        result = check_ltl_fair(ts, parse_ltl('"p"'), FairnessAssumption())
        self.assert_fair_counterexample(ts, result)
        self.assertEqual(result.counterexample[0], "bad")
        after = (ts.states, ts.actions, ts.initial_states, ts.atomic_propositions,
                 frozenset(ts.transitions()), {s: ts.labels(s) for s in ts.states})
        self.assertEqual(before, after)

    def test_validation_from_expansion_and_ordinary_checker(self):
        ts = system({"s0": set()}, {("s0", "s0")})
        with self.assertRaisesRegex(ValueError, "Unknown"):
            check_ltl_fair(ts, parse_ltl('true'),
                           FairnessAssumption([UnconditionalFairness(parse_ltl('"missing"'))]))
        with self.assertRaisesRegex(ValueError, "Unknown"):
            check_ltl_fair(ts, parse_ltl('"missing"'), FairnessAssumption())
        with self.assertRaisesRegex(ValueError, "propositional"):
            check_ltl_fair(ts, parse_ltl('true'),
                           FairnessAssumption([UnconditionalFairness(parse_ltl('F "p"'))]))
        with self.assertRaises(TypeError):
            check_ltl_fair(ts, parse_ltl('true'),
                           FairnessAssumption([UnconditionalFairness(parse_ctl('"p"'))]))
        with self.assertRaisesRegex(ValueError, "terminal"):
            check_ltl_fair(system({"s0": set()}, set()), parse_ltl('true'), FairnessAssumption())
        with self.assertRaises(TypeError):
            check_ltl_fair(system({"s0": {1}}, {("s0", "s0")}, propositions=(1,)),
                           parse_ltl('true'), FairnessAssumption())

    def test_public_export(self):
        self.assertIs(check_ltl_fair, algorithm_check_ltl_fair)


if __name__ == "__main__":
    unittest.main()
