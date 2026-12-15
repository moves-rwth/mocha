"""SCC decomposition and restrictions used by fair EG searches."""

import unittest

from mocha import TransitionSystem
from mocha.algorithms._scc import strongly_connected_components


class SCCTests(unittest.TestCase):
    def test_disconnected_components_include_singletons(self):
        ts = TransitionSystem.from_edges(
            states={0, 1, 2, 3}, edges={(0, 1), (1, 0), (1, 2), (2, 2)}, action="step",
        )
        self.assertEqual(set(strongly_connected_components(ts.states, ts.post, ts.pre)),
                         {frozenset({0, 1}), frozenset({2}), frozenset({3})})

    def test_restriction_can_split_a_component(self):
        ts = TransitionSystem.from_edges(
            states={0, 1, 2}, edges={(0, 1), (1, 2), (2, 0)}, action="step",
        )
        self.assertEqual(strongly_connected_components(ts.states, ts.post, ts.pre), (ts.states,))
        self.assertEqual(set(strongly_connected_components(frozenset({0, 2}), ts.post, ts.pre)),
                         {frozenset({0}), frozenset({2})})
        self.assertEqual(strongly_connected_components(frozenset(), ts.post, ts.pre), ())
