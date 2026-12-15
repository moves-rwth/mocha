# CTL Guide

[Back to the README](../README.md)

This guide covers parsing and transforming CTL formulas, checking a transition
system, and interpreting satisfaction sets and algorithm traces. Install MoChA
using the [README installation instructions](../README.md#install).
Run the Python snippets in order in the same session; later snippets reuse
earlier variables.

- [Formulas](#formulas)
- [Existential normal form](#existential-normal-form)
- [Transformation traces](#transformation-traces)
- [Model checking](#model-checking)
- [Satisfaction sets](#satisfaction-sets)
- [Model-checking traces](#model-checking-traces)
- [Model checking under fairness](#model-checking-under-fairness)

## Formulas

CTL formulas are immutable syntax trees defined in `mocha.logic.ctl`.
Parse them with `mocha.io.parse_ctl`; normal forms, model checking, and trace
helpers live in `mocha.algorithms`. These helpers are also available directly
from `mocha`.

Atomic proposition names require double quotes and use JSON string escaping.
The unquoted constants `true` and `false` are Boolean values; `"true"` and
`"false"` are proposition names. An optional vocabulary checks which names
are allowed:

```python
from mocha import parse_ctl
from mocha.logic.ctl import Exists, Next, Proposition, is_ctl_formula

formula = parse_ctl('EX "ready"', atomic_propositions={"ready"})
assert formula == Exists(Next(Proposition("ready")))
assert is_ctl_formula(formula)
assert not is_ctl_formula(formula.operand)  # A bare path is not a state formula.
assert parse_ctl(formula.to_source()) == formula
```

Malformed syntax raises `CTLParseError` with a one-based line and column;
names outside the supplied vocabulary raise `ValueError`.
`str(formula)` uses textbook display notation and may omit proposition
quotes. Use `formula.to_source()` for text that can be parsed again.

`CTLStateFormula` represents propositions, Boolean operations, and path
quantifiers. `CTLPathFormula` represents one temporal operator with state
formulas as operands. Both inherit from `CTLFormula` and the corresponding
`mocha.logic.StateFormula` or `mocha.logic.PathFormula` base.
`Exists` (`E`) and `ForAll` (`A`) quantify each of these path operators:

| Path constructor | Meaning | Example source |
| --- | --- | --- |
| `Next(p)` | The next state satisfies `p`. | `EX "p"` |
| `Eventually(p)` | Some state, possibly the current one, satisfies `p`. | `AF "p"` |
| `Always(p)` | Every state, including the current one, satisfies `p`. | `EG "p"` |
| `Until(p, q)` | `q` eventually holds, and `p` holds at every earlier state. | `A("p" U "q")` |
| `WeakUntil(p, q)` | Until, also allowing `p` to hold forever without `q`. | `E("p" W "q")` |

Boolean syntax supports `!` (not) and `&`/`&&` (and). Negation and quantified
temporal operators bind more tightly than conjunction; parentheses group
state formulas. The parser also accepts `¬`, `∧`, `∃`, `∀`, `◯`/`○`, `◇`,
and `□`. Adjacent quantifier and temporal symbols are accepted: `EX "p"`
and `E X "p"` mean the same thing.

Temporal nesting passes through another path quantifier: `AG AF "p"` is
valid CTL. Constructors require state-formula operands, so an unquantified
nesting such as `Always(Next(p))` is rejected. `is_ctl_formula` checks the
supported fragment recursively, independently of normal form.

## Existential Normal Form

`to_existential_normal_form` rewrites a CTL state formula using only `true`,
propositions, `Not`, `And`, and `Exists` wrapping `Next`, `Until`, or `Always`.
Negation may apply to any state formula. The transformation eliminates
`false`, universal quantifiers, existential eventually, and existential weak
until. For example, `AF p` becomes `!EG !p`, and `EF p` becomes `E(true U p)`.

```python
from mocha import to_existential_normal_form

ctl_formula = parse_ctl('AF "done"')
ctl_enf = to_existential_normal_form(ctl_formula)
assert ctl_enf == parse_ctl('!EG !"done"')
```

These rewrites preserve meaning under infinite-path semantics. Parsing and
transforming a formula do not check a transition system. `model_check_ctl`
requires the ENF input explicitly; passing a non-ENF formula raises `ValueError`.

## Transformation Traces

`trace_existential_normal_form` returns an `AlgorithmTrace` with the
transformed formula in `result` and immutable `CTLRewriteStep` snapshots in
`steps`:

```python
from mocha import trace_existential_normal_form

rewrite_trace = trace_existential_normal_form(ctl_formula)
assert rewrite_trace.result == ctl_enf
for step in rewrite_trace.steps:
    print(step.iteration, step.rule, step.formula)
```

The first step records the input formula. Each later step records one named
rewrite, the whole formula after that rewrite, and the changed subformula
in `before` and `after`. Its `path` identifies the location using `operand`,
`left`, and `right`. Paths include both the quantifier and temporal levels:
the proposition in `Exists(Next(p))` is at `("operand", "operand")`.
`to_existential_normal_form` also accepts an `on_step` callback to stream the
same snapshots.

## Model Checking

`model_check_ctl` computes satisfaction sets bottom-up for the ENF formula.
The transition system must have no terminal states, including unreachable
ones, and every proposition in the formula must be declared in the system's
`atomic_propositions`. Either violation raises `ValueError`.

```python
from mocha import TransitionSystem, model_check_ctl

ctl_system = TransitionSystem.from_edges(
    states={"waiting", "done"},
    edges={("waiting", "done"), ("done", "done")},
    action="step", initial_states={"waiting"},
    atomic_propositions={"done"}, labels={"done": {"done"}},
)
ctl_result = model_check_ctl(transition_system=ctl_system, formula=ctl_enf)
assert ctl_result.satisfies
assert ctl_result.satisfying_states == {"waiting", "done"}
assert not ctl_result.violating_initial_states
```

The self-loop at `done` ensures that paths continue infinitely.
`CTLModelCheckingResult.satisfies` is true when **every initial state** belongs
to `satisfying_states`; with no initial states, it is true vacuously.
`violating_initial_states` contains the initial states where the property
fails. Satisfaction sets cover all states, including unreachable ones.
The result's `formula` is the ENF formula passed to the checker.

## Satisfaction Sets

`subformula_sets` contains one `CTLSubformulaStep` per structurally distinct
state subformula of the ENF input, ordered with operands before their parents.
Each row includes its evaluation `rule`, operand sets in `premises`, and a
set-theoretic `explanation`:

```python
assert ctl_result.set_for(parse_ctl('"done"')) == {"done"}
for row in ctl_result.subformula_sets:
    print(row.formula, row.satisfying_states, row.explanation)
```

`set_for(formula)` looks up one of these sets and raises `KeyError` if the
formula has no row. Rewritten-away source formulas and bare path formulas
have no separate rows: the quantifier and its temporal operand form one
evaluation rule.

## Model-Checking Traces

`trace_ctl_model_checking` returns an `AlgorithmTrace` with the final `result`
and an immutable tuple of `steps`. Both it and `model_check_ctl` accept
`detail="sets"` (the default) or `detail="reasoning"`:

| Detail | Trace steps |
| --- | --- |
| `"sets"` | One `CTLSubformulaStep` for each distinct state subformula; these are also the result's `subformula_sets`. |
| `"reasoning"` | The same summary rows, plus `CTLPredecessorStep` successor checks for `EX` and `CTLFixedPointStep` search snapshots for `EU` and `EG`. |

```python
from mocha import CTLFixedPointStep, trace_ctl_model_checking

ctl_trace = trace_ctl_model_checking(
    transition_system=ctl_system, formula=ctl_enf, detail="reasoning",
)
assert ctl_trace.result == ctl_result
for step in ctl_trace.steps:
    if isinstance(step, CTLFixedPointStep):
        print(step.iteration, step.approximation, step.pending_states)
```

For `EX`, each `CTLSuccessorCheck.matching_successors` contains the successors
satisfying the operand; an empty set explains why that state fails the check.
The `EU` and `EG` searches follow Algorithms 15 and 16 in *Principles of
Model Checking*. Their snapshots record `approximation` (`T`),
`pending_states` (`E`), `processed_state`, and added or removed states.
Iteration zero records initialization with `processed_state=None`; each later
snapshot follows processing one pending state. Pending states are selected
in arbitrary order, so intermediate snapshots can vary between runs.

For `EG`, `successor_counts` stores `(state, count)` pairs with
`count[s] = |Post(s) ∩ (T ∪ E)|` for every operand state. Its `checks` instead
show matching successors in the current `T`, so their sizes can differ from
the counters. For `EU`, `checks` records the processed successor witnessing
each newly added state.

To stream the same events without collecting a trace, pass an `on_step`
callback to `model_check_ctl`. Trace helpers retain all snapshots in memory.
Result and step types are exported from both `mocha` and `mocha.algorithms`.

## Model checking under fairness

`model_check_ctl_fair` checks an ENF property over fair paths, following
Algorithms 17–19 in [BK08, Section 6.5]. Its `FairnessAssumption` accepts CTL
**state formulas**, including temporal formulas; these operands are evaluated
once with **ordinary CTL semantics**. The system must be non-blocking, with
string proposition names and all referenced propositions declared. The checker
asserts that `a_fair` is absent from the input atomic propositions.

```python
from mocha import (
    FairnessAssumption, TransitionSystem, UnconditionalFairness,
    model_check_ctl, model_check_ctl_fair, parse_ctl,
    to_existential_normal_form, trace_ctl_model_checking_fair,
)

fair_system = TransitionSystem.from_edges(
    states={"waiting", "granted"}, action="step",
    edges={("waiting", "waiting"), ("waiting", "granted"), ("granted", "granted")},
    initial_states={"waiting"}, atomic_propositions={"grant"},
    labels={"granted": {"grant"}},
)
fairness = FairnessAssumption([UnconditionalFairness(psi=parse_ctl('"grant"'))])
formula = to_existential_normal_form(parse_ctl('AF "grant"'))
assert not model_check_ctl(fair_system, formula).satisfies
result = model_check_ctl_fair(fair_system, formula, fairness)
assert result.satisfies
assert result.satisfying_states == {"waiting", "granted"}
assert result.states_with_fair_paths == {"waiting", "granted"}
```

The result exposes the usual CTL satisfaction sets and verdict directly and
through `checking`. It also retains `fairness`, the ordinary operand results
in `operand_results`, and their `constraint_sets`: ordinary `Sat(phi_i)` and
`Sat(psi_i)` as `phi_states` and `psi_states` (`phi_states=None` for
unconditional fairness). Sets are computed over all states, including
unreachable ones.

Algorithm 17 first computes `Fair = Sat_fair(EG true)`, available as
`states_with_fair_paths`, and labels it with the fresh proposition `a_fair`.
It then processes distinct subformulas in increasing size order, labelling each
completed set with a fresh proposition (`a_0`, `a_1`, …) and replacing every
occurrence of that subformula in the remaining formulas. Labels are added to
a private system copy, avoiding existing names. Each rule then reads atomic
operand labels; `a_phi` and `a_psi` represent completed operand sets:

| Formula | Fair computation |
|---|---|
| `EX psi` | Ordinary `Sat(EX (a_psi ∧ a_fair))` |
| `E(phi U psi)` | Ordinary `Sat(E(a_phi U (a_psi ∧ a_fair)))` |
| `EG phi` | Algorithms 18–19 on the graph induced by states labelled with `a_phi` |

EX and EU call ordinary `model_check_ctl` on the reduced formulas. For EU,
Algorithm 15 starts with `Sat(a_psi ∧ a_fair) = Sat_fair(psi) ∩ Fair`.
The ordinary checker contains no fairness rules.

Propositions and Boolean operators keep their usual rules. Without fair paths,
existential path formulas fail and universal ones hold vacuously. Empty
fairness agrees with ordinary CTL; no initial states makes the verdict vacuous.

### Fair EG

Algorithm 18 searches the graph induced by `Sat_fair(phi)`. It collects in `T`
the SCCs containing a nontrivial strongly connected node set satisfying
fairness, then computes backward reachability within that graph. SCCs are
maximal; a witnessing node set need not be. A singleton needs a self-loop to
support an infinite path. Having a fair infinite path from a state does not
guarantee one that stays inside `Sat_fair(phi)`.

For strong fairness, `check_fair` follows Algorithm 19. If every `psi` has a
witness in the current SCC, it accepts. Otherwise it selects a constraint `j`
without a `psi` witness, removes its `phi` states, and recursively checks the
resulting nontrivial SCCs with constraint `j` removed. Remaining constraints
are rechecked because pruning may remove their witnesses. Each call decreases
`k = len(constraint_sets)`, even when no states were removed; an empty or
acyclic pruned graph is rejected.

Unconditional and weak fairness use their direct criteria from Section 6.5:

| Kind | Criterion for every constraint on C |
|---|---|
| Unconditional | `C ∩ Sat(psi) ≠ ∅` |
| Weak | `C ⊈ Sat(phi)` or `C ∩ Sat(psi) ≠ ∅` |

Mixed assumptions combine these criteria with strong-fairness pruning and
recheck them on every recursive SCC. This ensures one strongly connected node
set satisfies all constraints together. Algorithm 19 itself remains strong-only.

### Fair CTL traces

```python
from mocha import FairCTLSCCStep

trace = trace_ctl_model_checking_fair(fair_system, formula, fairness, detail="reasoning")
assert trace.result == result
for step in trace.steps:
    if step.stage == "continuation" and isinstance(step.detail, FairCTLSCCStep):
        print(step.detail.operation, step.detail.states, step.detail.accepted_states)
```

`FairCTLModelCheckingStep` events are globally numbered:

| Stage | Content |
|---|---|
| `operands` | Ordinary normalization and evaluation of fairness operands |
| `continuation` | SCC search for `Sat_fair(EG true)` and the `a_fair` label |
| `evaluation` | Fair subformula sets, fresh labels, reduced ordinary Sat calls, and fair EG searches |
| `verdict` | Verdict over all initial states |

The outer `formula` identifies the original operand or fair subformula;
evaluation messages show the rewritten formula with atomic operands.
During ordinary calls, `detail.formula` shows the reduced formula or one of
its subformulas. Label assignments have no nested `detail`. Evaluating
`EG true` records reuse of the set computed during `continuation`.

`FairCTLSCCStep` details expose restriction, SCCs, per-constraint checks,
pruning, component decisions, and backward reachability. For strong fairness,
`check` tests `C ∩ Sat(psi) ≠ ∅`; failure triggers pruning, while
`component_result` gives the fairness decision. Unconditional and weak checks
use the criteria above. `constraint_set` retains the ordinary operand sets;
`constraint_index` identifies the zero-based input occurrence, even for equal
constraints. SCC order may vary.

`accepted_states` is Algorithm 18's accumulated `T`. An outer
`component_result` records it **after** the decision, including rejection.
`recursion_depth` starts at zero and increases for nested calls, independently
of the decreasing constraint count `k`.

`detail="reasoning"` adds ordinary EX successor checks and Algorithm 15's EU
worklist snapshots. Pass `on_step=callback` to `model_check_ctl_fair` to stream
the same events without collecting a trace.

### Fairness realisability

`check_fairness_realisability` checks that **every reachable state** has a fair
infinite path starting from it [BK08, Definition 3.54]. It computes
`F = Sat_fair(EG true)` with fair CTL and `R = Reach(I)` with ordinary
reachability, then checks `R ⊆ F`.
A fair path from each initial state alone is insufficient:

```python
from mocha import (
    FairnessAssumption, TransitionSystem, UnconditionalFairness,
    check_fairness_realisability, parse_ctl, trace_fairness_realisability,
)

branching_system = TransitionSystem.from_edges(
    states={"start", "granted", "trap"}, action="step",
    edges={
        ("start", "granted"), ("start", "trap"),
        ("granted", "granted"), ("trap", "trap"),
    },
    initial_states={"start"}, atomic_propositions={"grant"},
    labels={"granted": {"grant"}},
)
grant_fairness = FairnessAssumption([
    UnconditionalFairness(psi=parse_ctl('"grant"')),
])
realisability = check_fairness_realisability(branching_system, grant_fairness)
assert realisability.checking.satisfies  # A fair path exists from the initial state.
assert realisability.reachable_states == {"start", "granted", "trap"}
assert realisability.states_with_fair_paths == {"start", "granted"}
assert realisability.unrealisable_states == {"trap"}
assert not realisability.realisable

realisability_trace = trace_fairness_realisability(
    branching_system, grant_fairness, detail="reasoning",
)
assert realisability_trace.result == realisability
assert realisability_trace.steps[-1].detail == realisability
```

The result retains the fair CTL result as `checking` and exposes
`unrealisable_states = R - F`. The set `F` is computed once and reused
for `EG true`. Unreachable states do not affect realisability; no initial states
makes it vacuous. Empty fairness is realisable on every supported system. The
same input requirements as fair CTL apply, even when no states are reachable.

`trace_fairness_realisability` produces globally numbered events with stages
`fair_ctl`, `reachability`, and `verdict`. Their `detail` retains the nested
fair CTL event, reachability snapshot, or complete result, respectively.
The verdict explains `R ⊆ F` and `R - F`. An `on_step` callback on
`check_fairness_realisability` streams the same events.

[BK08] Christel Baier, Joost-Pieter Katoen: Principles of model checking.
MIT Press 2008.
