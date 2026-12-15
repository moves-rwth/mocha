"""SCC decomposition on induced state sets, including graphs with dead ends."""

from collections.abc import Callable, Hashable, Iterator
from typing import TypeVar

State = TypeVar("State", bound=Hashable)


def strongly_connected_components(
    states: frozenset[State],
    post: Callable[[State], frozenset[State]],
    pre: Callable[[State], frozenset[State]],
) -> tuple[frozenset[State], ...]:
    """Use Kosaraju–Sharir's two-pass algorithm on the graph induced by ``states``.

    For the two-pass procedure used here, see [CLRS09, Section 22.5].

    The first pass uses ``post`` (edges of G) to record DFS finishing order.
    The second uses ``pre`` (edges of the transpose G^T), starting roots in
    decreasing finishing order. Both passes restrict edges to ``states``.
    Explicit stacks replace recursion, allowing long paths and arbitrary
    hashable states, including None, without requiring sortable values.

    References:
        [CLRS09] Thomas H. Cormen, Charles E. Leiserson, Ronald L. Rivest,
        Clifford Stein: Introduction to Algorithms, 3rd Edition.
        MIT Press 2009.
    """
    visited_states: set[State] = set()
    dfs_finishing_order: list[State] = []
    for root_state in states:
        if root_state in visited_states:
            continue
        visited_states.add(root_state)
        dfs_stack: list[tuple[State, Iterator[State]]] = [(root_state, iter(post(root_state) & states))]
        while dfs_stack:
            state, successor_iterator = dfs_stack[-1]
            try:
                successor = next(successor_iterator)
            except StopIteration:
                dfs_finishing_order.append(state)
                dfs_stack.pop()
                continue
            if successor not in visited_states:
                visited_states.add(successor)
                dfs_stack.append((successor, iter(post(successor) & states)))
    visited_states.clear()
    sccs: list[frozenset[State]] = []
    for root_state in reversed(dfs_finishing_order):
        if root_state in visited_states:
            continue
        visited_states.add(root_state)
        scc_states = {root_state}
        reverse_dfs_stack = [root_state]
        while reverse_dfs_stack:
            for predecessor in pre(reverse_dfs_stack.pop()) & states:
                if predecessor not in visited_states:
                    visited_states.add(predecessor)
                    scc_states.add(predecessor)
                    reverse_dfs_stack.append(predecessor)
        sccs.append(frozenset(scc_states))
    return tuple(sccs)

