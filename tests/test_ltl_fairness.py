"""LTL fairness expansion, validated independently on ultimately periodic words."""

import unittest
from itertools import product

from test_ltl import _evaluate

from mocha import (
    FairnessAssumption,
    StrongFairness,
    UnconditionalFairness,
    WeakFairness,
    fairness_to_ltl,
    parse_ctl,
    parse_ltl,
)
from mocha.algorithms import fairness_to_ltl as algorithm_fairness_to_ltl


class LTLFairnessExpansionTests(unittest.TestCase):
    def test_expansion_matches_definition_5_25(self):
        phi, psi = parse_ltl('"a"'), parse_ltl('"b"')
        for constraint, source in (
            (UnconditionalFairness(psi=psi), 'GF "b"'),
            (StrongFairness(phi=phi, psi=psi), 'GF "a" -> GF "b"'),
            (WeakFairness(phi=phi, psi=psi), 'FG "a" -> GF "b"'),
        ):
            with self.subTest(constraint=constraint):
                self.assertEqual(fairness_to_ltl(FairnessAssumption([constraint])), parse_ltl(source))

    def test_empty_and_mixed_conjunctions(self):
        self.assertEqual(fairness_to_ltl(FairnessAssumption()), parse_ltl('true'))
        a, b = parse_ltl('"a"'), parse_ltl('"b"')
        fairness = FairnessAssumption([
            UnconditionalFairness(psi=a),
            StrongFairness(phi=a, psi=b),
            WeakFairness(phi=b, psi=a),
        ])
        self.assertEqual(fairness_to_ltl(fairness),
                         parse_ltl('GF "a" & (GF "a" -> GF "b") & (FG "b" -> GF "a")'))

    def test_semantics_against_recurrent_states_of_small_lassos(self):
        phi, psi = parse_ltl('"a"'), parse_ltl('"b"')
        formulas = [fairness_to_ltl(FairnessAssumption([constraint])) for constraint in (
            UnconditionalFairness(psi), StrongFairness(phi, psi), WeakFairness(phi, psi),
        )]
        valuations = (frozenset(), frozenset({"a"}), frozenset({"b"}), frozenset({"a", "b"}))
        for length in range(1, 4):
            for word in product(valuations, repeat=length):
                for loop_start in range(length):
                    recurrent = word[loop_start:]
                    psi_recurs = any("b" in state for state in recurrent)
                    phi_recurs = any("a" in state for state in recurrent)
                    phi_persists = all("a" in state for state in recurrent)
                    expected = (psi_recurs, not phi_recurs or psi_recurs,
                                not phi_persists or psi_recurs)
                    with self.subTest(word=word, loop_start=loop_start):
                        self.assertEqual(tuple(_evaluate(f, word, loop_start, 0) for f in formulas), expected)

    def test_propositional_operands_support_boolean_operators_and_constants(self):
        for source in ('true', 'false', '!"a"', '"a" & "b"', '"a" | "b"',
                       '"a" -> "b"', '"a" <-> "b"'):
            operand = parse_ltl(source)
            with self.subTest(source=source):
                formula = fairness_to_ltl(FairnessAssumption([UnconditionalFairness(psi=operand)]))
                self.assertEqual(formula, parse_ltl('GF (' + source + ')'))

    def test_rejects_temporal_operators_in_either_operand(self):
        for source in ('X "a"', 'F "a"', 'G "a"', '"a" U "b"', '"a" W "b"',
                       '"a" R "b"', '!("a" & F "b")', '"a" | X "b"',
                       '"a" -> G "b"', '"a" <-> F "b"'):
            temporal = parse_ltl(source)
            for constraint in (
                UnconditionalFairness(psi=temporal),
                StrongFairness(phi=temporal, psi=parse_ltl('"b"')),
                WeakFairness(phi=parse_ltl('"a"'), psi=temporal),
            ):
                with self.subTest(source=source, constraint=constraint), self.assertRaisesRegex(ValueError, "propositional"):
                    fairness_to_ltl(FairnessAssumption([constraint]))

    def test_rejects_ctl_operands_and_wrong_argument_type(self):
        for constraint in (
            UnconditionalFairness(psi=parse_ctl('"a"')),
            StrongFairness(phi=parse_ctl('"a"'), psi=parse_ltl('"b"')),
        ):
            with self.subTest(constraint=constraint), self.assertRaises(TypeError):
                fairness_to_ltl(FairnessAssumption([constraint]))
        with self.assertRaises(TypeError):
            fairness_to_ltl([])

    def test_public_export(self):
        self.assertIs(fairness_to_ltl, algorithm_fairness_to_ltl)


if __name__ == "__main__":
    unittest.main()
