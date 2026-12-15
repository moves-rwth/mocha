# Changelog

## Unreleased

### Added

- Immutable fairness assumptions with unconditional, strong, and weak constraints.
  Their formula operands support later LTL and CTL fairness checking.
- `fairness_to_ltl` expands fairness assumptions into ordinary LTL, validating
  that their operands are propositional LTL formulas.
- `check_ltl_fair` checks LTL properties under fairness by checking the
  implication from fairness to the property. `FairLTLModelCheckingResult`
  retains the original inputs, expanded assumption, ordinary checking result,
  and any fair counterexample lasso.
- `trace_ltl_fair` and `check_ltl_fair(..., on_step=...)` expose the fairness
  expansion, implication reduction, nested ordinary LTL checking events,
  and final verdict as globally numbered `FairLTLModelCheckingStep` events.
- Failed fair LTL traces explain each fairness constraint on the returned
  lasso using `LTLFairnessConstraintExplanation`: matching loop positions,
  recurrence and persistence of `phi`, recurrence of `psi`, and the reason
  the constraint holds.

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
