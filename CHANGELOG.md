# Changelog

## Unreleased

## 0.3.0

### Added

- State-labelled bisimulation via binary partition refinement and
  Paige–Tarjan, with teaching traces, standalone refinement operators, and
  interactive or scripted splitter selection.
- `bisimulation_quotient` builds a quotient with blank edge labels.
  `check_bisimilarity` compares two systems and reports unmatched initial states.
- `TransitionSystem.pre_set` finds predecessors of a set of states, with an
  optional action filter.
- Immutable fairness assumptions with unconditional, strong, and weak constraints.
- `fairness_to_ltl` and `check_ltl_fair` support LTL checking under fairness.
  `trace_ltl_fair` exposes the reduction and explains each fairness constraint
  on a counterexample's repeating loop.
- `model_check_ctl_fair` supports fair CTL checking with CTL state-formula
  fairness operands, following Algorithms 17–19 in *Principles of Model Checking*.
  `trace_ctl_model_checking_fair` exposes satisfaction sets, fresh propositions,
  SCCs, constraint checks, pruning, and the accumulated set T.
- `check_fairness_realisability` checks that every reachable state has a fair
  infinite path and reports states without one. `trace_fairness_realisability`
  exposes the fair CTL computation, reachability, and final set comparison.
- `TransitionSystem.copy()`, `states_with_label(proposition)`, and
  `add_label_to_states(states, proposition)` provide independent model copies,
  label queries, and bulk labelling.

## 0.2.0

### Added

- CTL parsing with `parse_ctl`, transformation to existential normal form
  with `to_existential_normal_form`, and model checking of ENF formulas with
  `model_check_ctl`. Results include satisfaction sets for each state
  subformula and a verdict over all initial states. Rewrite traces and
  model-checking traces expose normalization steps, successor checks, and
  fixed-point search snapshots through `trace_existential_normal_form` and
  `trace_ctl_model_checking`.
- Transition-system rendering supports arbitrary hashable states, actions,
  and propositions, including product-state tuples. `to_graphviz`,
  `visualise_overlay`, `visualise_reachability_step`, `visualise_invariant_step`,
  and `visualise_invariant_result` accept `format_state`, `format_action`, and
  `format_proposition` callbacks. Defaults use `str` and preserve existing
  string-valued calls. Formatting preserves state identities and highlighting.

### Changed

- Renamed `TransitionRelationStep.input` to `valuation`, including its
  constructor keyword. Markdown explanations now label it as "Valuation".
- Standardized transition-system parameters as `transition_system` across
  algorithms, I/O, and rendering helpers. Replace keyword arguments `ts=`
  and `system=` with `transition_system=`. Positional calls are unchanged.
- Renamed `trace_check_ltl` to `trace_ltl` in `mocha`, `mocha.algorithms`, and
  `mocha.algorithms.ltl_model_checking`.
- Renamed `visualise_step` to `visualise_overlay` in `mocha.visualisation`
  and `mocha.visualisation.transition_system`. Its `step` keyword argument
  is now `overlay`. The old function names have been removed; update imports
  and keyword arguments to the new names.
- `compute_reachable_states` now returns `frozenset[State]` directly, and
  `trace_reachability(...).result` contains that same reachable set.
- Removed `ReachabilityResult` from the public API. Replace
  `compute_reachable_states(system).reachable_states` with
  `compute_reachable_states(system)`. `ReachabilityStep` still exposes
  `iteration` and `reachable_states` for progress snapshots.

## 0.1.0

First stable release of MoChA, a teaching library for model checking.

- Labelled transition systems and finite, Büchi, and generalized Büchi automata.
- Reachability, invariant, persistence, and LTL model checking.
- LTL parsing, normal-form transformations, and automata construction.
- Algorithm traces exposing intermediate steps for teaching.
- Validated JSON import and export for string-valued transition systems.
- Optional Graphviz visualisation for transition systems, automata, and counterexamples.
- Docker images with JupyterLab, a Python notebook kernel, and Graphviz for
  `linux/amd64` and `linux/arm64`.

Requires Python 3.11 or later. Image rendering additionally requires the Graphviz
executables, which are included in the Docker images.

## 0.1.0rc1

First release candidate of MoChA, a teaching library for model checking.

- Labelled transition systems and finite, Büchi, and generalized Büchi automata.
- Reachability, invariant, persistence, and LTL model checking.
- LTL parsing, normal-form transformations, and automata construction.
- Algorithm traces exposing intermediate steps for teaching.
- Validated JSON import and export for string-valued transition systems.
- Optional Graphviz visualisation.

Requires Python 3.11 or later. Image rendering additionally requires the Graphviz executables.
