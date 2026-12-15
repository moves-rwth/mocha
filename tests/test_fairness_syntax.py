"""Step 1: immutable fairness declarations, without model-checking algorithms."""

import unittest
from dataclasses import FrozenInstanceError

import mocha
from mocha import (
    FairnessAssumption,
    StrongFairness,
    UnconditionalFairness,
    WeakFairness,
    parse_ctl,
    parse_ltl,
)
from mocha.logic import fairness


class FairnessSyntaxTests(unittest.TestCase):
    def test_constraints_retain_their_formula_operands(self):
        phi = parse_ltl('"enabled"')
        psi = parse_ltl('"taken"')
        unconditional = UnconditionalFairness(psi=psi)
        strong = StrongFairness(phi=phi, psi=psi)
        weak = WeakFairness(phi=phi, psi=psi)
        self.assertEqual(unconditional.psi, psi)
        for constraint in (strong, weak):
            self.assertEqual(constraint.phi, phi)
            self.assertEqual(constraint.psi, psi)
        self.assertNotEqual(strong, weak)

    def test_empty_assumption_is_an_empty_conjunction(self):
        self.assertEqual(FairnessAssumption().constraints, ())
        self.assertEqual(FairnessAssumption(), FairnessAssumption([]))

    def test_assumption_snapshots_an_iterable_in_order(self):
        phi, psi = parse_ltl('"enabled"'), parse_ltl('"taken"')
        constraints = [UnconditionalFairness(psi), StrongFairness(phi, psi)]
        assumption = FairnessAssumption(iter(constraints))
        expected = tuple(constraints)
        constraints.clear()
        self.assertEqual(assumption.constraints, expected)
        self.assertIsInstance(assumption.constraints, tuple)

    def test_equal_declarations_are_hashable(self):
        left = FairnessAssumption([UnconditionalFairness(parse_ltl('"taken"'))])
        right = FairnessAssumption([UnconditionalFairness(parse_ltl('"taken"'))])
        self.assertEqual(left, right)
        self.assertEqual(hash(left), hash(right))
        self.assertEqual({left, right}, {left})

    def test_constraints_and_assumptions_are_frozen(self):
        phi, psi = parse_ltl('"enabled"'), parse_ltl('"taken"')
        for constraint in (
            UnconditionalFairness(psi), StrongFairness(phi, psi),
            WeakFairness(phi, psi),
        ):
            with self.subTest(constraint=constraint), self.assertRaises(FrozenInstanceError):
                constraint.psi = phi
        assumption = FairnessAssumption([UnconditionalFairness(psi)])
        with self.assertRaises(FrozenInstanceError):
            assumption.constraints = ()

    def test_ctl_state_operands_can_contain_path_quantifiers(self):
        phi, psi = parse_ctl('AX "enabled"'), parse_ctl('EF "taken"')
        assumption = FairnessAssumption([StrongFairness(phi, psi)])
        self.assertEqual(assumption.constraints, (StrongFairness(phi, psi),))

    def test_assumption_rejects_nonconstraints_and_nonformula_operands(self):
        with self.assertRaises(TypeError):
            FairnessAssumption(["not a constraint"])
        with self.assertRaises(TypeError):
            FairnessAssumption([UnconditionalFairness("taken")])
        with self.assertRaises(TypeError):
            FairnessAssumption([StrongFairness("enabled", parse_ltl('"taken"'))])

    def test_public_exports(self):
        for name in fairness.__all__:
            with self.subTest(name=name):
                self.assertIs(getattr(mocha, name), getattr(fairness, name))
                self.assertIs(getattr(mocha.logic, name), getattr(fairness, name))


if __name__ == "__main__":
    unittest.main()
