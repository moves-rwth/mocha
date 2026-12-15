"""Fair CTL semantics, Algorithms 17–19, and Sheet 9 worked examples."""

import random
import unittest
from itertools import combinations
from unittest.mock import patch

from test_ltl_model_checking import system

from mocha import (
    CTLFixedPointStep,
    CTLPredecessorStep,
    FairCTLSCCStep,
    FairnessAssumption,
    FairnessConstraintSets,
    StrongFairness,
    UnconditionalFairness,
    WeakFairness,
    model_check_ctl,
    model_check_ctl_fair,
    parse_ctl,
    parse_ltl,
    to_existential_normal_form,
    trace_ctl_model_checking_fair,
)
from mocha.algorithms._scc import strongly_connected_components
from mocha.algorithms.ctl_fairness import _compute_sat_fair_eg, check_fair
from mocha.logic import ctl


def enf(source):
    return to_existential_normal_form(parse_ctl(source))


def sat_fair_eg_oracle(ts, constraint_sets, phi_states):
    """Compute Sat_fair(EG phi) by enumerating strongly connected node sets."""
    def transitive_closure(node_set):
        reachable_from = {state: {state} | (set(ts.post(state)) & node_set) for state in node_set}
        for middle in node_set:
            for source in node_set:
                if middle in reachable_from[source]:
                    reachable_from[source].update(reachable_from[middle])
        return reachable_from

    fair_witness_states = set()
    for size in range(1, len(phi_states) + 1):
        for subset in combinations(phi_states, size):
            node_set = set(subset)
            if size == 1 and subset[0] not in ts.post(subset[0]):
                continue
            internal_reachability = transitive_closure(node_set)
            if any(internal_reachability[state] != node_set for state in node_set):
                continue
            constraints_satisfied = True
            for kind, constraint_phi_states, constraint_psi_states in constraint_sets:
                if kind == "unconditional":
                    constraints_satisfied &= bool(node_set & constraint_psi_states)
                elif kind == "strong":
                    constraints_satisfied &= not bool(node_set & constraint_phi_states) or bool(node_set & constraint_psi_states)
                else:
                    constraints_satisfied &= not node_set <= constraint_phi_states or bool(node_set & constraint_psi_states)
            if constraints_satisfied:
                fair_witness_states.update(node_set)
    reachable_from = transitive_closure(phi_states)
    return frozenset(state for state in phi_states if reachable_from[state] & fair_witness_states)


class FairCTLTests(unittest.TestCase):
    def test_ex_and_eu_call_ordinary_sat_with_substituted_fair_operands(self):
        ts = system({"s0": {"p"}, "good": {"q", "extra"}, "bad": {"q"}},
                    {("s0", "good"), ("s0", "bad"), ("good", "good"), ("bad", "bad")})
        fairness = FairnessAssumption([UnconditionalFairness(parse_ctl('"extra"'))])
        formula = enf('EX EX "q" & E("p" U EX "q")')
        with patch("mocha.algorithms.ctl_fairness.model_check_ctl", wraps=model_check_ctl) as ordinary_sat:
            trace = trace_ctl_model_checking_fair(ts, formula, fairness, detail="reasoning")

        self.assertEqual(trace.result.satisfying_states, {"s0", "good"})
        self.assertEqual(trace.result.set_for(enf('EX "q"')), {"s0", "good"})
        self.assertEqual(ordinary_sat.call_args_list[0].args, (ts, parse_ctl('"extra"')))
        reduced_calls = ordinary_sat.call_args_list[1:]
        self.assertEqual(len(reduced_calls), 3)  # Two distinct EX cases and one EU.
        for call in reduced_calls:
            labelled_system, reduced_formula = call.args
            self.assertIsNot(labelled_system, ts)
            self.assertIsInstance(reduced_formula, ctl.Exists)
            path = reduced_formula.operand
            if isinstance(path, ctl.Next):
                target = path.operand
            else:
                self.assertIsInstance(path, ctl.Until)
                self.assertIsInstance(path.left, ctl.Proposition)
                target = path.right
            self.assertIsInstance(target, ctl.And)
            self.assertIsInstance(target.left, ctl.Proposition)
            self.assertEqual(target.right, ctl.Proposition("a_fair"))
            self.assertEqual({state for state in ts.states if "a_fair" in labelled_system.labels(state)}, {"s0", "good"})

        # Ordinary search events retain their reduced formula. The outer event
        # identifies the original fair subformula whose set is being computed.
        search_events = [step for step in trace.steps if step.stage == "evaluation"
                         and isinstance(step.detail, (CTLPredecessorStep, CTLFixedPointStep))]
        self.assertTrue(search_events)
        for step in search_events:
            self.assertIn(step.formula, {enf('EX "q"'), enf('EX EX "q"'), enf('E("p" U EX "q")')})
            self.assertNotEqual(step.detail.formula, step.formula)

    def test_fresh_propositions_avoid_existing_names_and_preserve_the_input(self):
        ts = system({"s0": {"a_0"}, "good": {"q"}, "bad": set()},
                    {("s0", "good"), ("s0", "bad"), ("good", "good"), ("bad", "bad")},
                    propositions=("a_0", "a_1", "q"))
        fairness = FairnessAssumption([UnconditionalFairness(parse_ctl('"q"'))])
        formula = enf('EX "a_0" & E(true U "q")')
        original_components = (ts.states, ts.actions, ts.initial_states, ts.atomic_propositions,
                               frozenset(ts.transitions()), {state: ts.labels(state) for state in ts.states})
        with patch("mocha.algorithms.ctl_fairness.model_check_ctl", wraps=model_check_ctl) as ordinary_sat:
            result = model_check_ctl_fair(ts, formula, fairness)
        self.assertFalse(result.satisfying_states)
        self.assertFalse(result.set_for(enf('EX "a_0"')))
        self.assertEqual(result.set_for(enf('E(true U "q")')), {"s0", "good"})
        for call in ordinary_sat.call_args_list[1:]:
            self.assertIn("a_fair", ctl.propositions(call.args[1]))
        self.assertEqual(original_components,
                         (ts.states, ts.actions, ts.initial_states, ts.atomic_propositions,
                          frozenset(ts.transitions()), {state: ts.labels(state) for state in ts.states}))

    def test_a_fair_must_be_absent_from_ap_even_without_a_label(self):
        for labels in (set(), {"a_fair"}):
            with self.subTest(labels=labels):
                ts = system({"s0": labels}, {("s0", "s0")}, propositions=("a_fair",))
                events = []
                with self.assertRaisesRegex(AssertionError, "a_fair must be absent"):
                    model_check_ctl_fair(ts, enf('true'), FairnessAssumption(), on_step=events.append)
                self.assertFalse(events)
                self.assertEqual(ts.atomic_propositions, {"a_fair"})
                self.assertEqual(ts.labels("s0"), labels)

    def test_subformulas_follow_increasing_size_and_equal_occurrences_share_a_label(self):
        ts = system({"s0": {"p", "q"}}, {("s0", "s0")})
        formula = enf('(EX EX "p" & "q") & EX "p"')
        with patch("mocha.algorithms.ctl_fairness.model_check_ctl", wraps=model_check_ctl) as ordinary_sat:
            trace = trace_ctl_model_checking_fair(ts, formula, FairnessAssumption())
        self.assertEqual([step.formula for step in trace.result.subformula_sets],
                         [enf('"p"'), enf('"q"'), enf('EX "p"'), enf('EX EX "p"'),
                          enf('EX EX "p" & "q"'), formula])
        self.assertEqual(ordinary_sat.call_count, 2)
        self.assertEqual(sum(step.formula == enf('EX "p"') and step.message.startswith("Label Sat_fair(")
                             for step in trace.steps), 1)

    def test_substitution_reaches_boolean_and_eg_cases_and_repeated_occurrences(self):
        ts = system({"s0": {"p"}, "good": {"q", "extra"}, "bad": {"q"}},
                    {("s0", "good"), ("s0", "bad"), ("good", "good"), ("bad", "bad")})
        fairness = FairnessAssumption([UnconditionalFairness(parse_ctl('"extra"'))])
        source = '(EX "q" & !EX "p") & EG EX "q"'
        formula = enf(source)
        trace = trace_ctl_model_checking_fair(ts, formula, fairness)
        self.assertEqual(trace.result.satisfying_states, {"s0", "good"})
        self.assertEqual(trace.result.set_for(enf('!EX "p"')), ts.states)
        self.assertEqual(trace.result.set_for(enf('EG EX "q"')), {"s0", "good"})
        self.assertEqual(formula, enf(source))

        # q and p become a_0 and a_1; EX q and EX p become a_2 and a_3.
        # The same EX q occurrence is replaced in both the conjunction and EG.
        expected_rewrites = (
            (enf('!EX "p"'), enf('!"a_3"')),
            (enf('EG EX "q"'), enf('EG "a_2"')),
            (enf('EX "q" & !EX "p"'), enf('"a_2" & "a_4"')),
            (formula, enf('"a_6" & "a_5"')),
        )
        for original, rewritten in expected_rewrites:
            with self.subTest(original=original):
                self.assertEqual(
                    [step.message for step in trace.steps
                     if step.formula == original and step.message.startswith("Evaluate ")],
                    [f"Evaluate {rewritten} after substituting completed subformulas."],
                )

    def test_eg_true_reuse_preserves_a_separate_restricted_eg_search(self):
        ts = system({"s0": {"p"}, "other": {"q"}},
                    {("s0", "s0"), ("s0", "other"), ("other", "other")})
        fairness = FairnessAssumption([UnconditionalFairness(parse_ctl('"q"'))])
        eg_true_formula, eg_p_formula = enf('EG true'), enf('EG "p"')
        for source in ('EG true & EG "p"', 'EG "p" & EG true'):
            with self.subTest(source=source):
                with patch("mocha.algorithms.ctl_fairness._compute_sat_fair_eg", wraps=_compute_sat_fair_eg) as computation:
                    trace = trace_ctl_model_checking_fair(ts, enf(source), fairness)
                self.assertEqual(computation.call_count, 2)
                self.assertEqual(trace.result.states_with_fair_paths, ts.states)
                self.assertEqual(trace.result.set_for(eg_true_formula), ts.states)
                self.assertFalse(trace.result.set_for(eg_p_formula))
                self.assertFalse(trace.result.satisfying_states)
                reuse = [step for step in trace.steps if step.message.startswith("Reuse Sat_fair(EG true)")]
                self.assertEqual(len(reuse), 1)
                self.assertEqual(reuse[0].formula, eg_true_formula)
                eg_searches = [step for step in trace.steps if step.stage == "evaluation"
                               and isinstance(step.detail, FairCTLSCCStep)]
                self.assertTrue(eg_searches)
                self.assertTrue(all(step.formula == eg_p_formula for step in eg_searches))

    def test_check_fair_requires_strong_constraint_sets(self):
        ts = system({"s0": {"p"}}, {("s0", "s0")})
        for constraint in (UnconditionalFairness(parse_ctl('"p"')),
                           WeakFairness(parse_ctl('"p"'), parse_ctl('"q"'))):
            result = model_check_ctl_fair(ts, enf('true'), FairnessAssumption([constraint]))
            with self.assertRaisesRegex(TypeError, "strong fairness"):
                check_fair(ts, ts.states, len(result.constraint_sets), result.constraint_sets)
        malformed = FairnessConstraintSets(
            StrongFairness(parse_ctl('"p"'), parse_ctl('"q"')), None, frozenset(),
        )
        with self.assertRaises(AssertionError):
            check_fair(ts, ts.states, 1, (malformed,))

    def test_separate_component_checks_preserve_original_constraint_sets_and_indices(self):
        ts = system({"s0": {"p"}, "other": {"q"}, "unreachable": set()},
                    {("s0", "other"), ("other", "s0"), ("unreachable", "unreachable")})
        fairness = FairnessAssumption([
            WeakFairness(parse_ctl('"p"'), parse_ctl('"q"')),
            StrongFairness(parse_ctl('"q"'), parse_ctl('"p"')),
            UnconditionalFairness(parse_ctl('"q"')),
        ])
        trace = trace_ctl_model_checking_fair(ts, enf('true'), fairness)
        events = [s.detail for s in trace.steps if isinstance(s.detail, FairCTLSCCStep)]
        checks = [e for e in events if e.operation == "check"]
        self.assertEqual({e.constraint_index for e in checks}, {0, 1, 2})
        for event in events:
            if event.operation == "check":
                self.assertEqual(event.constraint_set, trace.result.constraint_sets[event.constraint_index])
                psi_present = bool(event.states & event.constraint_set.psi_states)
                if isinstance(event.constraint_set.constraint, WeakFairness):
                    expected = not event.states <= event.constraint_set.phi_states or psi_present
                    self.assertIn("Weak fairness", event.message)
                else:
                    expected = psi_present
                self.assertEqual(event.accepted, expected)
        self.assertEqual(trace.result.states_with_fair_paths, {"s0", "other"})

    def test_weak_criterion_uses_ordinary_temporal_sets_in_restricted_eg(self):
        ts = system({"s0": {"p"}, "other": {"q"}},
                    {("s0", "s0"), ("s0", "other"), ("other", "other")})
        fairness = FairnessAssumption([
            WeakFairness(parse_ctl('EG "p"'), parse_ctl('false')),
        ])
        trace = trace_ctl_model_checking_fair(ts, enf('EG "p"'), fairness)
        self.assertEqual(trace.result.constraint_sets[0].phi_states, {"s0"})
        self.assertEqual(trace.result.states_with_fair_paths, ts.states)
        self.assertFalse(trace.result.satisfying_states)
        events = [s.detail for s in trace.steps if isinstance(s.detail, FairCTLSCCStep)]
        self.assertFalse(any(e.operation == "prune" for e in events))
        check = next(s.detail for s in trace.steps if s.stage == "evaluation"
                     and isinstance(s.detail, FairCTLSCCStep) and s.detail.operation == "check")
        self.assertEqual(check.states, {"s0"})
        self.assertIsInstance(check.constraint_set.constraint, WeakFairness)
        self.assertEqual(check.constraint_set.phi_states, {"s0"})
        self.assertFalse(check.accepted)

    def test_unconditional_and_weak_failures_use_direct_criteria_without_pruning(self):
        ts = system({"s0": {"p"}}, {("s0", "s0")})
        for constraint in (UnconditionalFairness(parse_ctl('false')),
                           WeakFairness(parse_ctl('"p"'), parse_ctl('false'))):
            with self.subTest(constraint=constraint):
                trace = trace_ctl_model_checking_fair(ts, enf('true'), FairnessAssumption([constraint]))
                self.assertFalse(trace.result.states_with_fair_paths)
                events = [s.detail for s in trace.steps if isinstance(s.detail, FairCTLSCCStep)]
                self.assertFalse(any(e.operation == "prune" for e in events))
                check = next(e for e in events if e.operation == "check")
                self.assertFalse(check.accepted)
                self.assertEqual(check.constraint_set.constraint, constraint)

    def test_check_fair_separate_function_accepts_all_psi_witnesses(self):
        ts = system({"s0": {"p"}, "other": {"q"}}, {("s0", "other"), ("other", "s0")})
        fairness = FairnessAssumption([
            StrongFairness(parse_ctl('true'), parse_ctl('"p"')),
            StrongFairness(parse_ctl('true'), parse_ctl('"q"')),
        ])
        trace = trace_ctl_model_checking_fair(ts, enf('true'), fairness)
        self.assertTrue(check_fair(ts, ts.states, len(trace.result.constraint_sets), trace.result.constraint_sets))
        events = [s.detail for s in trace.steps if isinstance(s.detail, FairCTLSCCStep)]
        self.assertEqual([e.constraint_index for e in events if e.operation == "check"], [0, 1])
        self.assertTrue(all(e.accepted for e in events if e.operation == "check"))
        self.assertFalse(any(e.operation == "prune" for e in events))

    def test_absent_phi_still_prunes_and_recurses_with_one_fewer_constraint(self):
        ts = system({"s0": set()}, {("s0", "s0")})
        fairness = FairnessAssumption([StrongFairness(parse_ctl('"p"'), parse_ctl('false'))])
        trace = trace_ctl_model_checking_fair(ts, enf('true'), fairness)
        events = [s.detail for s in trace.steps if isinstance(s.detail, FairCTLSCCStep)]
        self.assertEqual([e.iteration for e in events], list(range(len(events))))
        prune = next(e for e in events if e.operation == "prune")
        self.assertEqual(prune.states, ts.states)
        self.assertFalse(prune.removed_states)
        self.assertEqual(prune.constraint_index, 0)
        self.assertTrue(any(e.operation == "component_result" and e.recursion_depth == 1 and e.accepted for e in events))
        # With k = 0 the recursive call accepts without further witness tests.
        self.assertFalse(any(e.operation == "check" and e.recursion_depth > 0 for e in events))
        root = next(e for e in events if e.operation == "component_result" and e.recursion_depth == 0)
        self.assertTrue(root.accepted)
        self.assertEqual(root.accepted_states, ts.states)

    def test_all_witness_tests_precede_pruning_and_original_indices_survive_recursion(self):
        ts = system({"s0": {"p"}, "left": {"q"}, "right": set()},
                    {("s0", "left"), ("left", "s0"), ("s0", "right"),
                     ("right", "s0"), ("right", "right")})
        fairness = FairnessAssumption([
            StrongFairness(parse_ctl('"p"'), parse_ctl('false')),
            StrongFairness(parse_ctl('"q"'), parse_ctl('false')),
        ])
        trace = trace_ctl_model_checking_fair(ts, enf('true'), fairness)
        events = [s.detail for s in trace.steps if isinstance(s.detail, FairCTLSCCStep)]
        first_prune = next(i for i, e in enumerate(events) if e.operation == "prune")
        self.assertEqual([e.constraint_index for e in events[:first_prune] if e.operation == "check"], [0, 1])
        prunes = [e for e in events if e.operation == "prune"]
        self.assertEqual([(e.recursion_depth, e.constraint_index) for e in prunes], [(0, 0), (1, 1)])
        self.assertEqual(prunes[0].removed_states, {"s0"})
        self.assertFalse(prunes[1].removed_states)
        self.assertEqual(prunes[1].constraint_set, trace.result.constraint_sets[1])
        self.assertTrue(any(e.operation == "component_result" and e.recursion_depth == 2 and e.accepted for e in events))
        self.assertEqual(trace.result.states_with_fair_paths, ts.states)

    def test_equal_strong_constraints_keep_distinct_trace_indices_after_slicing(self):
        ts = system({"s0": set()}, {("s0", "s0")})
        constraint = StrongFairness(parse_ctl('"p"'), parse_ctl('false'))
        trace = trace_ctl_model_checking_fair(ts, enf('true'), FairnessAssumption([constraint, constraint]))
        first, second = trace.result.constraint_sets
        self.assertEqual(first, second)
        self.assertIsNot(first, second)
        events = [s.detail for s in trace.steps if isinstance(s.detail, FairCTLSCCStep)]
        checks = [e for e in events if e.operation == "check"]
        self.assertEqual([(e.recursion_depth, e.constraint_index) for e in checks], [(0, 0), (0, 1), (1, 1)])
        self.assertEqual([e.constraint_index for e in events if e.operation == "prune"], [0, 1])
        for event in checks:
            self.assertIs(event.constraint_set, trace.result.constraint_sets[event.constraint_index])
        self.assertEqual(trace.result.states_with_fair_paths, ts.states)

    def test_mixed_constraints_keep_original_trace_indices_after_strong_removal(self):
        ts = system({"s0": set()}, {("s0", "s0")})
        fairness = FairnessAssumption([
            StrongFairness(parse_ctl('"p"'), parse_ctl('false')),
            WeakFairness(parse_ctl('true'), parse_ctl('true')),
            UnconditionalFairness(parse_ctl('true')),
        ])
        trace = trace_ctl_model_checking_fair(ts, enf('true'), fairness)
        events = [s.detail for s in trace.steps if isinstance(s.detail, FairCTLSCCStep)]
        recursive_checks = [e for e in events if e.operation == "check" and e.recursion_depth == 1]
        self.assertEqual({e.constraint_index for e in recursive_checks}, {1, 2})
        for event in recursive_checks:
            self.assertIs(event.constraint_set, trace.result.constraint_sets[event.constraint_index])
        self.assertEqual([e.constraint_index for e in events if e.operation == "prune"], [0])
        self.assertEqual(trace.result.states_with_fair_paths, ts.states)

    def test_recursive_loop_continues_after_a_rejected_child(self):
        saw_rejection_before_success = False
        for left, right in (({"q"}, {"extra"}), ({"extra"}, {"q"})):
            ts = system({"s0": {"p"}, "left": left, "right": right},
                        {("s0", "left"), ("left", "s0"), ("left", "left"),
                         ("s0", "right"), ("right", "s0"), ("right", "right")})
            fairness = FairnessAssumption([
                StrongFairness(parse_ctl('"p"'), parse_ctl('false')),
                StrongFairness(parse_ctl('"q"'), parse_ctl('"extra"')),
            ])
            trace = trace_ctl_model_checking_fair(ts, enf('true'), fairness)
            self.assertTrue(check_fair(ts, ts.states, len(trace.result.constraint_sets), trace.result.constraint_sets))
            self.assertEqual(trace.result.states_with_fair_paths, ts.states)
            children = [s.detail for s in trace.steps if isinstance(s.detail, FairCTLSCCStep)
                        and s.detail.operation == "component_result" and s.detail.recursion_depth == 1]
            if any(not e.accepted for e in children):
                saw_rejection_before_success = True
                self.assertFalse(children[0].accepted)
                self.assertTrue(children[-1].accepted)
        self.assertTrue(saw_rejection_before_success)

    def test_sheet9_exercise1_operands_scc_decisions_and_fair_sets(self):
        ts = system(
            {0: {"a", "b"}, 1: set(), 2: {"b"}, 3: {"b"}, 4: set(), 5: {"a"}},
            {(0, 1), (1, 0), (0, 2), (1, 2), (0, 3), (2, 3), (2, 5), (5, 2),
             (5, 4), (3, 3), (3, 4), (4, 3)}, initial=(0, 2), propositions=("a", "b"),
        )
        phi, psi = parse_ctl('"b" & !"a"'), parse_ctl('E("b" U ("a" & !"b"))')
        fairness = FairnessAssumption([StrongFairness(phi, psi)])
        trace = trace_ctl_model_checking_fair(ts, enf('AG AF "a"'), fairness, detail="reasoning")
        result = trace.result
        self.assertEqual(result.constraint_sets[0].phi_states, {2, 3})
        self.assertEqual(result.constraint_sets[0].psi_states, {0, 2, 5})
        self.assertEqual(result.states_with_fair_paths, {0, 1, 2, 5})
        self.assertEqual(result.satisfying_states, ts.states)
        self.assertTrue(result.satisfies)
        self.assertEqual(result.initial_states, {0, 2})
        self.assertFalse(result.violating_initial_states)
        self.assertEqual(result.set_for(enf('EG !"a"')), set())
        self.assertEqual(result.set_for(enf('EF EG !"a"')), set())
        self.assertEqual(dict(result.operand_results)[psi].satisfying_states, {0, 2, 5})
        t, decisions = set(), {}
        for step in trace.steps:
            event = step.detail
            if step.stage == "continuation" and isinstance(event, FairCTLSCCStep) and event.operation == "component_result" and event.recursion_depth == 0:
                decisions[event.states] = event.accepted
                if event.accepted:
                    t.update(event.states)
                self.assertEqual(event.accepted_states, t)
        self.assertEqual(decisions, {frozenset({0, 1}): True, frozenset({3, 4}): False, frozenset({2, 5}): True})
        self.assertEqual(t, {0, 1, 2, 5})

    def test_sheet9_exercise2_restricted_eg_even_when_every_state_has_a_fair_path(self):
        ts = system(
            {0: set(), 1: {"a"}, 2: {"b"}, 3: {"a"}, 4: {"a", "b"}},
            {(0, 1), (0, 3), (3, 0), (1, 2), (2, 4), (4, 1), (3, 4), (4, 3)},
            initial=(0,), propositions=("a", "b"),
        )
        fairness = FairnessAssumption([
            StrongFairness(parse_ctl('AX ("a" & !"b")'), parse_ctl('AX ("b" & !"a")')),
            StrongFairness(parse_ctl('EF "b"'), parse_ctl('"b"')),
        ])
        formula = enf('!EG !("b" & !"a")')
        result = model_check_ctl_fair(ts, formula, fairness)
        first, second = result.constraint_sets
        self.assertEqual(first.phi_states, {0, 4})
        self.assertEqual(first.psi_states, {1})
        self.assertEqual(second.phi_states, ts.states)
        self.assertEqual(second.psi_states, {2, 4})
        self.assertEqual(result.states_with_fair_paths, ts.states)
        self.assertTrue(result.satisfies)
        self.assertFalse(result.set_for(enf('EG !("b" & !"a")')))
        self.assertTrue(model_check_ctl(ts, enf('EG !("b" & !"a")')).satisfies)

    def test_fairness_operand_uses_ordinary_semantics_even_when_it_is_the_property(self):
        ts = system({"s0": {"p"}, "other": {"q"}}, {("s0", "s0"), ("s0", "other"), ("other", "other")})
        formula = enf('EG "p"')
        fairness = FairnessAssumption([StrongFairness(formula, parse_ctl('false'))])
        result = model_check_ctl_fair(ts, formula, fairness)
        self.assertEqual(result.constraint_sets[0].phi_states, {"s0"})
        self.assertEqual(result.states_with_fair_paths, ts.states)
        self.assertFalse(result.satisfying_states)
        self.assertEqual(dict(result.operand_results)[formula].satisfying_states, {"s0"})

    def test_ex_and_until_require_fair_continuations_at_the_target(self):
        ts = system({"s0": {"p"}, "bad": {"q"}, "good": {"extra"}},
                    {("s0", "bad"), ("s0", "good"), ("bad", "bad"), ("good", "good")})
        fairness = FairnessAssumption([UnconditionalFairness(parse_ctl('"extra"'))])
        for source in ('EX "q"', 'E("p" U "q")', 'EF "q"'):
            with self.subTest(source=source):
                self.assertTrue(model_check_ctl(ts, enf(source)).satisfies)
                self.assertFalse(model_check_ctl_fair(ts, enf(source), fairness).satisfies)
        trace = trace_ctl_model_checking_fair(ts, enf('EX "extra" & E("p" U "extra")'), fairness, detail="reasoning")
        self.assertTrue(trace.result.satisfies)
        successor = next(s.detail for s in trace.steps if isinstance(s.detail, CTLPredecessorStep) and s.stage == "evaluation")
        self.assertEqual(successor.target_states, {"good"})
        until = next(s.detail for s in trace.steps if isinstance(s.detail, CTLFixedPointStep) and s.stage == "evaluation")
        self.assertEqual(until.approximation, {"good"})
        self.assertEqual(until.explanation, "E = Sat(right); T = E")
        self.assertIsInstance(until.formula.operand.right, ctl.And)
        self.assertEqual(until.formula.operand.right.right, ctl.Proposition("a_fair"))
        self.assertFalse(model_check_ctl_fair(ts, enf('EF "q"'), fairness).satisfying_states)

    def test_no_fair_paths_changes_quantifiers_but_not_state_predicates(self):
        ts = system({"s0": {"p"}}, {("s0", "s0")})
        fairness = FairnessAssumption([UnconditionalFairness(parse_ctl('false'))])
        for source in ('AX false', 'AF false', 'AG false', 'A(false U false)', 'A(false W false)', '"p"', 'true'):
            with self.subTest(source=source):
                self.assertTrue(model_check_ctl_fair(ts, enf(source), fairness).satisfies)
        for source in ('EX true', 'EF true', 'EG true', 'E(true U true)', 'E(true W true)', '!"p"', 'false'):
            with self.subTest(source=source):
                self.assertFalse(model_check_ctl_fair(ts, enf(source), fairness).satisfies)

    def test_empty_fairness_matches_every_ordinary_subformula_set(self):
        ts = system({"s0": {"p"}, "other": {"q"}}, {("s0", "s0"), ("s0", "other"), ("other", "other")})
        for source in ('AG AF "p"', 'AX "q"', 'A("p" U "q")', 'E("p" W "q")', 'A("p" W "q")'):
            formula = enf(source)
            ordinary = model_check_ctl(ts, formula)
            fair = model_check_ctl_fair(ts, formula, FairnessAssumption())
            self.assertEqual(fair.satisfies, ordinary.satisfies)
            self.assertEqual({s.formula: s.satisfying_states for s in fair.subformula_sets},
                             {s.formula: s.satisfying_states for s in ordinary.subformula_sets})

    def test_smaller_strongly_connected_node_sets_and_rechecking_after_pruning(self):
        ts = system({"s0": {"p", "extra"}, "other": {"q"}},
                    {("s0", "other"), ("other", "s0"), ("other", "other")})
        avoid_p = StrongFairness(parse_ctl('"p"'), parse_ctl('false'))
        alone = model_check_ctl_fair(ts, enf('EG true'), FairnessAssumption([avoid_p]))
        self.assertEqual(alone.satisfying_states, ts.states)
        for first in (StrongFairness(parse_ctl('"q"'), parse_ctl('"extra"')),
                      WeakFairness(parse_ctl('"q"'), parse_ctl('"extra"')),
                      UnconditionalFairness(parse_ctl('"extra"'))):
            with self.subTest(first=first):
                trace = trace_ctl_model_checking_fair(ts, enf('EG true'), FairnessAssumption([first, avoid_p]))
                self.assertFalse(trace.result.satisfying_states)
                self.assertTrue(any(isinstance(s.detail, FairCTLSCCStep) and s.detail.operation == "check"
                                    and s.detail.recursion_depth > 0 and not s.detail.accepted for s in trace.steps))

    def test_strong_and_weak_fairness_differ_on_an_alternating_loop(self):
        ts = system({"s0": {"p"}, "other": set()}, {("s0", "other"), ("other", "s0")})
        phi, psi = parse_ctl('"p"'), parse_ctl('false')
        self.assertFalse(model_check_ctl_fair(ts, enf('EG true'), FairnessAssumption([StrongFairness(phi, psi)])).satisfies)
        self.assertTrue(model_check_ctl_fair(ts, enf('EG true'), FairnessAssumption([WeakFairness(phi, psi)])).satisfies)

    def test_constraints_must_share_one_fair_continuation(self):
        ts = system({"s0": set(), "left": {"p"}, "right": {"q"}},
                    {("s0", "left"), ("s0", "right"), ("left", "left"), ("right", "right")})
        result = model_check_ctl_fair(ts, enf('EG true'), FairnessAssumption([
            UnconditionalFairness(parse_ctl('"p"')), UnconditionalFairness(parse_ctl('"q"')),
        ]))
        self.assertFalse(result.states_with_fair_paths)

    def test_random_fair_and_restricted_eg_against_strongly_connected_node_set_oracle(self):
        rng = random.Random(391)
        for case in range(50):
            labels = {s: {p for p in ("p", "q", "extra") if rng.randrange(2)} for s in range(4)}
            edges = {(s, t) for s in range(4) for t in range(4) if rng.randrange(3) == 0}
            edges |= {(s, s) for s in range(4) if not any(a == s for a, _ in edges)}
            ts = system(labels, edges, initial=(0,))
            constraints, constraint_sets = [], []
            for _ in range(3):
                kind = rng.choice(("strong", "weak", "unconditional"))
                a, b = rng.choice(("p", "q", "extra")), rng.choice(("p", "q", "extra"))
                constraint_sets.append((kind, {s for s in labels if a in labels[s]}, {s for s in labels if b in labels[s]}))
                phi, psi = parse_ctl('"' + a + '"'), parse_ctl('"' + b + '"')
                constraints.append(UnconditionalFairness(psi) if kind == "unconditional" else
                                   (StrongFairness if kind == "strong" else WeakFairness)(phi, psi))
            with self.subTest(case=case):
                result = model_check_ctl_fair(ts, enf('EG "p"'), FairnessAssumption(constraints))
                self.assertEqual(result.states_with_fair_paths, sat_fair_eg_oracle(ts, constraint_sets, set(ts.states)))
                self.assertEqual(result.satisfying_states, sat_fair_eg_oracle(ts, constraint_sets, {s for s in labels if "p" in labels[s]}))

    def test_unreachable_and_empty_initial_states_still_get_sets(self):
        ts = system({None: {"p"}, (1, "x"): set(), 7: {"p"}},
                    {(None, (1, "x")), ((1, "x"), 7), (7, 7)}, initial=(None,))
        self.assertEqual(len(strongly_connected_components(ts.states, ts.post, ts.pre)), 3)
        result = model_check_ctl_fair(ts, enf('EG true'), FairnessAssumption())
        self.assertEqual(result.satisfying_states, ts.states)
        ts.set_initial(None, False)
        impossible = FairnessAssumption([UnconditionalFairness(parse_ctl('false'))])
        result = model_check_ctl_fair(ts, enf('EG true'), impossible)
        self.assertTrue(result.satisfies)
        self.assertFalse(result.satisfying_states)
        self.assertTrue(model_check_ctl_fair(system({}, set(), initial=()), enf('false'), FairnessAssumption()).satisfies)
        isolated = system({"s0": {"p"}, "unreachable": set()}, {("s0", "s0"), ("unreachable", "unreachable")})
        self.assertEqual(model_check_ctl_fair(isolated, enf('EG true'), FairnessAssumption([
            UnconditionalFairness(parse_ctl('"p"')),
        ])).satisfying_states, {"s0"})

    def test_trace_callbacks_numbering_and_operand_cache(self):
        ts = system({"s0": {"p"}}, {("s0", "s0")})
        fairness = FairnessAssumption([UnconditionalFairness(parse_ctl('EF "p"'))] * 2)
        formula = enf('EX "p" & EG "p"')
        events = []
        result = model_check_ctl_fair(ts, formula, fairness, detail="reasoning", on_step=events.append)
        trace = trace_ctl_model_checking_fair(ts, formula, fairness, detail="reasoning")
        self.assertEqual(trace.result, result)
        self.assertEqual(tuple(events), trace.steps)
        self.assertEqual(len(result.operand_results), 1)
        self.assertEqual([s.iteration for s in trace.steps], list(range(len(trace.steps))))
        self.assertEqual({s.stage for s in trace.steps}, {"operands", "continuation", "evaluation", "verdict"})
        self.assertEqual(trace.steps[-1].stage, "verdict")
        with (
            patch("mocha.algorithms.ctl_fairness.FairCTLSCCStep", side_effect=AssertionError("trace only")),
            patch("mocha.algorithms.ctl_fairness.FairCTLModelCheckingStep", side_effect=AssertionError("trace only")),
        ):
            self.assertEqual(model_check_ctl_fair(ts, formula, fairness), result)

    def test_fair_explanations_preserve_literal_proposition_names(self):
        ts = system({"s0": {"Sat("}}, {("s0", "s0")}, propositions=("Sat(",))
        formula = enf('EX "Sat("')
        result = model_check_ctl_fair(ts, formula, FairnessAssumption())
        atom = result.subformula_sets[0]
        self.assertEqual(atom.explanation, 'Sat_fair("Sat(") = {s ∈ S | \'Sat(\' ∈ L(s)}')
        self.assertTrue(result.satisfies)

    def test_input_preserved_and_validation(self):
        ts = system({"s0": {"p"}}, {("s0", "s0")})
        before = (ts.states, ts.actions, ts.initial_states, ts.atomic_propositions, frozenset(ts.transitions()), ts.labels("s0"))
        model_check_ctl_fair(ts, enf('EG true'), FairnessAssumption())
        self.assertEqual(before, (ts.states, ts.actions, ts.initial_states, ts.atomic_propositions, frozenset(ts.transitions()), ts.labels("s0")))
        for formula, fairness in (
            (parse_ctl('AF "p"'), FairnessAssumption()),
            (enf('"missing"'), FairnessAssumption()),
            (enf('true'), FairnessAssumption([UnconditionalFairness(parse_ctl('"missing"'))])),
        ):
            with self.assertRaises(ValueError):
                model_check_ctl_fair(ts, formula, fairness)
        with self.assertRaises(TypeError):
            model_check_ctl_fair(ts, enf('true'), FairnessAssumption([UnconditionalFairness(parse_ltl('"p"'))]))
        with self.assertRaises(ValueError):
            model_check_ctl_fair(ts, enf('true'), FairnessAssumption(), detail="verbose")
        with self.assertRaisesRegex(ValueError, "terminal"):
            model_check_ctl_fair(system({"s0": set()}, set()), enf('true'), FairnessAssumption())
        with self.assertRaises(TypeError):
            model_check_ctl_fair(system({"s0": {1}}, {("s0", "s0")}, propositions=(1,)), enf('true'), FairnessAssumption())


if __name__ == "__main__":
    unittest.main()
