# Bisimulation Guide

[Back to the README](../README.md#bisimulation)

This guide covers state-labelled bisimulation for finite transition systems.
Run the Python snippets in order in the same session so later examples can
reuse the models. See the [installation instructions](../README.md#install).

## Binary refinement

State-labelled bisimulation compares state labels and one-step successors
while ignoring actions. `compute_bisimulation_partition` returns the coarsest
partition of all states. Algorithm 31 groups states by label, then refines
the partition with each candidate from the start of the round. The trace
records the predecessor sets, splits, and final stable round. [BK08, §7.3]

```python
from mocha import TransitionSystem, refine_bisimulation_partition, trace_bisimulation

system = TransitionSystem.from_edges(
    states={0, 1, 2, 3}, edges={(0, 1), (0, 2), (1, 3), (2, 3)},
    action="step", initial_states={0},
    atomic_propositions={"done"}, labels={3: {"done"}},
)
system.add_transition(2, "fast", 3)
trace = trace_bisimulation(system)

# Refine by {3}: both 1 and 2 can reach it in one step.
refined = refine_bisimulation_partition(system, [{0, 1, 2}, {3}], splitter={3})
assert refined == trace.result == {frozenset({0}), frozenset({1, 2}), frozenset({3})}
```

The standalone binary operator accepts any union of whole blocks as its
candidate. To inspect a full calculation, read `trace.steps` or pass `on_step` to
`compute_bisimulation_partition`. [BK08, Definition 7.35]

## Quotients and comparison

`bisimulation_quotient` uses each class as a state with its members' common
label. A class is initial if it contains an initial state. Each edge projects
to its endpoint classes with a blank action label, represented by `""`.
`check_bisimilarity` partitions the disjoint union and reports initial states
on either side that lack an initial-state match. The union combines both
atomic-proposition sets and preserves state labels. [BK08, Definition 7.11 and §7.3.5]

```python
from mocha import bisimulation_quotient, check_bisimilarity

quotient = bisimulation_quotient(system)
start, middle, done = frozenset({0}), frozenset({1, 2}), frozenset({3})
assert quotient.initial_states == {start}
assert quotient.post(start) == {middle}
assert quotient.post(middle) == {done}
assert quotient.labels(done) == {"done"}
assert check_bisimilarity(system, quotient).bisimilar

quotient.set_initial(done)
result = check_bisimilarity(system, quotient)
assert result.bisimilar is False
assert result.unmatched_initial_states_two == {done}
```

## Paige–Tarjan refinement

`compute_paige_tarjan_partition` computes the same classes by maintaining
fine and coarse partitions. First it separates deadlocks within each label
block. Then it picks a fine block $C$ at most half the size of its coarse
superblock $C'$ and refines by $C$ and $C' \setminus C$. The trace shows both
partitions and the resulting splits. The implementation computes predecessor
sets directly. The book's running-time bound uses additional counters.
[BK08, Algorithm 32 and Example 7.42]

In the lecture example, the first step selects `{v1, v2}`. The second
selects `{u7}`, splitting the `w` block by which side each state reaches.

```python
from mocha import refine_ternary_bisimulation_partition, trace_paige_tarjan

first_six = {f"u{i}" for i in range(1, 7)}
u_states = first_six | {"u7", "u8"}
v_states = {"v1", "v2"}
w_states = {"w1", "w2", "w3"}
branching = TransitionSystem.from_edges(
    states=u_states | v_states | w_states,
    edges={("w1", state) for state in first_six}
    | {(state, "v1") for state in first_six}
    | {
        ("w2", "u7"), ("w3", "u7"), ("w3", "u8"),
        ("u7", "v2"), ("u7", "w2"), ("u8", "v2"), ("v1", "v1"), ("v2", "v2"),
    },
    action="step", initial_states=w_states,
    atomic_propositions={"green"}, labels={state: {"green"} for state in v_states},
)

trace = trace_paige_tarjan(branching)
partition_before = [v_states, u_states - {"u7"}, {"u7"}, w_states]
refined = refine_ternary_bisimulation_partition(
    branching, partition_before, candidate={"u7"}, superblock=u_states | w_states,
)
assert refined == trace.steps[2].partition_after == trace.result
assert all(frozenset({state}) in refined for state in w_states)
```

Here `w3` reaches both sides, `w2` reaches only $C$, and `w1` reaches only
$C' \setminus C$. The standalone operator takes $C$ and $C'$ directly. It also
separates states that reach neither side, the lecture's fourth part $B_4$.

## Choosing splitters

Pass `choose_splitter(partition, choices)` to either compute or trace function.
Binary refinement offers the unused candidates from the start of the round.
Paige–Tarjan offers eligible `(superblock, candidate)` pairs. An unavailable
choice raises `ValueError`.

```python
def choose_splitter(partition, choices):
    print("Current partition:", partition)
    options = list(choices)
    for index, option in enumerate(options, start=1):
        print(index, option)
    while True:
        answer = input("Choose a splitter: ")
        if answer.isdecimal() and 1 <= int(answer) <= len(options):
            return options[int(answer) - 1]

trace = trace_paige_tarjan(branching, choose_splitter=choose_splitter)
```

[BK08] Christel Baier, Joost-Pieter Katoen. *Principles of Model Checking*.
MIT Press, 2008.
