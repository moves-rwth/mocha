"""Fair CTL model checking following Principles of Model Checking, Section 6.5."""

from collections.abc import Callable, Hashable
from dataclasses import dataclass
from typing import Generic, Literal, TypeVar

from mocha.logic import ctl
from mocha.logic.fairness import (
    FairnessAssumption,
    FairnessConstraint,
    StrongFairness,
    UnconditionalFairness,
    WeakFairness,
)
from mocha.models.transition_system import TransitionSystem

from ._scc import strongly_connected_components
from .ctl_model_checking import (
    CTLFixedPointStep,
    CTLModelCheckingResult,
    CTLModelCheckingStep,
    CTLSubformulaStep,
    Detail,
    _require_enf,
    model_check_ctl,
)
from .ctl_transformations import CTLRewriteStep, to_existential_normal_form
from .reachability import _reachability_closure
from .trace import AlgorithmTrace

State = TypeVar("State", bound=Hashable)
Action = TypeVar("Action", bound=Hashable)
_Operation = Literal[
    "restrict", "scc", "check", "prune", "component_result", "backward",
]


@dataclass(frozen=True, slots=True)
class FairnessConstraintSets(Generic[State]):
    """Ordinary CTL satisfaction sets of the fairness operands.

    ``phi_states`` is None for an unconditional constraint. Otherwise, the sets
    range over all system states, including unreachable states.
    """

    constraint: FairnessConstraint[ctl.CTLStateFormula]
    phi_states: frozenset[State] | None
    psi_states: frozenset[State]


@dataclass(frozen=True, slots=True)
class FairCTLSCCStep(Generic[State]):
    """An event in the SCC search for fair EG.

    ``states`` is the set relevant to the operation, usually a component.
    ``accepted_states`` is the outer algorithm's accumulated T.
    ``recursion_depth`` starts at zero for the outer SCCs and increases after
    pruning. At recursion depth zero,
    ``component_result`` records the component decision and T AFTER that result,
    even on rejection. Deeper events describe recursive calls. Constraint
    indices are zero-based in the input assumption. SCC order is arbitrary.
    ``accepted`` is the decision explained by the event: cyclicity for ``scc``,
    the initial witness test for ``check``, and the fairness decision for
    ``component_result``. For strong fairness, the initial test asks whether
    psi occurs in C; a missing witness triggers pruning, not immediate rejection.
    Unconditional and weak checks record their direct SCC criteria.
    ``constraint_set`` retains the original constraint and its ordinary
    CTL operand satisfaction sets.
    """

    iteration: int
    operation: _Operation
    states: frozenset[State]
    message: str
    recursion_depth: int = 0
    constraint_index: int | None = None
    constraint_set: FairnessConstraintSets[State] | None = None
    removed_states: frozenset[State] = frozenset()
    accepted_states: frozenset[State] = frozenset()
    accepted: bool | None = None


@dataclass(slots=True)
class _FairCTLSCCTrace(Generic[State]):
    """Share trace numbering and original constraint indices across recursion.

    ``accepted_states`` refers to Algorithm 18's T, owned by its outer loop.
    Recursive component checks only read T when making immutable snapshots.
    Keeping this bookkeeping here leaves the mathematical steps explicit.
    """

    constraint_sets: tuple[FairnessConstraintSets[State], ...]
    on_step: Callable[[FairCTLSCCStep[State]], None] | None
    accepted_states: set[State]
    iteration: int = 0

    def original_constraint_index(self, constraint_set: FairnessConstraintSets[State]) -> int | None:
        """Keep input indices when recursive calls pass a shorter constraint tuple.

        The checker creates a distinct immutable record for each input
        occurrence, even for equal constraints. Recursive slices keep those
        same records, so identity preserves duplicate occurrences correctly.
        This lookup serves only trace output, not the fairness algorithm.
        """
        if self.on_step is None:
            return None
        return next(constraint_index for constraint_index, original_constraint_set in enumerate(self.constraint_sets)
                    if original_constraint_set is constraint_set)

    def report(
        self, operation: _Operation, states: frozenset[State], message: str,
        recursion_depth: int = 0, constraint_index: int | None = None,
        removed_states: frozenset[State] = frozenset(), accepted: bool | None = None,
    ) -> None:
        if self.on_step is not None:
            self.on_step(FairCTLSCCStep(
                self.iteration, operation, states, message, recursion_depth, constraint_index,
                self.constraint_sets[constraint_index] if constraint_index is not None else None,
                removed_states, frozenset(self.accepted_states), accepted,
            ))
        self.iteration += 1


def _check_unconditional_fair(
    scc: frozenset[State],
    constraint_sets: tuple[FairnessConstraintSets[State], ...],
    trace: _FairCTLSCCTrace[State],
    recursion_depth: int,
) -> bool:
    """Apply C ∩ Sat(psi) ≠ ∅ for every unconditional constraint [BK08, §6.5]."""
    all_constraints_satisfied = True
    for constraint_set in constraint_sets:
        if not isinstance(constraint_set.constraint, UnconditionalFairness):
            continue
        constraint_satisfied = bool(scc & constraint_set.psi_states)
        trace.report("check", scc,
                     f"Unconditional fairness requires C ∩ Sat(psi) ≠ ∅: {constraint_satisfied}.",
                     recursion_depth, trace.original_constraint_index(constraint_set), accepted=constraint_satisfied)
        all_constraints_satisfied = all_constraints_satisfied and constraint_satisfied
    return all_constraints_satisfied


def _check_weak_fair(
    scc: frozenset[State],
    constraint_sets: tuple[FairnessConstraintSets[State], ...],
    trace: _FairCTLSCCTrace[State],
    recursion_depth: int,
) -> bool:
    """Apply C ⊈ Sat(phi) or C ∩ Sat(psi) ≠ ∅ for weak fairness [BK08, §6.5]."""
    all_constraints_satisfied = True
    for constraint_set in constraint_sets:
        if not isinstance(constraint_set.constraint, WeakFairness):
            continue
        assert constraint_set.phi_states is not None
        phi_holds_everywhere = scc <= constraint_set.phi_states
        has_psi_witness = bool(scc & constraint_set.psi_states)
        constraint_satisfied = not phi_holds_everywhere or has_psi_witness
        trace.report("check", scc,
                     f"Weak fairness: all of C satisfies phi: {phi_holds_everywhere}; psi occurs in C: {has_psi_witness}.",
                     recursion_depth, trace.original_constraint_index(constraint_set), accepted=constraint_satisfied)
        all_constraints_satisfied = all_constraints_satisfied and constraint_satisfied
    return all_constraints_satisfied


def _compute_nontrivial_sccs(
    transition_system: TransitionSystem[State, Action, str],
    states: frozenset[State],
    trace: _FairCTLSCCTrace[State],
    recursion_depth: int,
) -> tuple[frozenset[State], ...]:
    """Find nontrivial SCCs, also exposing discarded acyclic singletons."""
    nontrivial_sccs: list[frozenset[State]] = []
    for scc in strongly_connected_components(states, transition_system.post, transition_system.pre):
        is_cyclic = len(scc) > 1 or any(state in transition_system.post(state) for state in scc)
        trace.report("scc", scc, "Cyclic SCC." if is_cyclic else "Acyclic singleton: no infinite run.",
                     recursion_depth, accepted=is_cyclic)
        if is_cyclic:
            nontrivial_sccs.append(scc)
    return tuple(nontrivial_sccs)


def check_fair(
    transition_system: TransitionSystem[State, Action, str],
    scc: frozenset[State],
    k: int,
    constraint_sets: tuple[FairnessConstraintSets[State], ...],
    *,
    _recursion_depth: int = 0,
    _trace: _FairCTLSCCTrace[State] | None = None,
) -> bool:
    """Check a nontrivial SCC following [BK08, Algorithm 19, p. 372].

    First test whether every psi has a witness in C.
    Otherwise choose a missing witness j, form C[not phi_j], and recursively
    check its nontrivial SCCs with constraint j removed and k decreased by one.
    ``k`` is the number of supplied constraints, so the invariant is
    ``k == len(constraint_sets)``. ``remaining_constraint_sets`` omits constraint j
    for the recursive call. All other constraints must be rechecked after
    pruning. Original input indices are retained by the trace helper.

    This is an internal algorithm helper: the caller supplies a cyclic,
    strongly connected component and strong fairness-operand sets. Other
    fairness kinds are handled separately by the other component checks.
    Private keyword arguments carry only the recursion depth and trace context.
    ``_recursion_depth`` starts at zero and increases for nested trace events;
    it is distinct from k, which decreases. Algorithm 18 records depth-zero
    results after updating T.

    References:
        [BK08] Christel Baier, Joost-Pieter Katoen:
        Principles of model checking. MIT Press 2008.
    """
    if any(not isinstance(constraint_set.constraint, StrongFairness) for constraint_set in constraint_sets):
        raise TypeError("check_fair requires strong fairness constraint sets")
    assert k == len(constraint_sets)
    trace = _FairCTLSCCTrace(constraint_sets, None, set()) if _trace is None else _trace

    def finish_component_check(accepted: bool) -> bool:
        if _recursion_depth > 0:
            trace.report("component_result", scc, f"CheckFair returns {accepted}.",
                         _recursion_depth, accepted=accepted)
        return accepted

    # Algorithm 19: test all psi witnesses before selecting a missing one.
    missing_psi_indices: list[int] = []
    for constraint_index, constraint_set in enumerate(constraint_sets):
        has_psi_witness = bool(scc & constraint_set.psi_states)
        trace.report("check", scc,
                     f"Strong fairness initial witness test C ∩ Sat(psi) ≠ ∅: {has_psi_witness}.",
                     _recursion_depth, trace.original_constraint_index(constraint_set), accepted=has_psi_witness)
        if not has_psi_witness:
            missing_psi_indices.append(constraint_index)
    if not missing_psi_indices:
        return finish_component_check(True)

    # Choose j with no psi witness. The first such constraint is one of the
    # arbitrary choices permitted by the pseudocode.
    j = missing_psi_indices[0]
    constraint_set = constraint_sets[j]

    # Form C[not phi_j], even when phi_j is absent and C stays unchanged.
    # Constraint j is still removed, so recursion always decreases k.
    assert constraint_set.phi_states is not None
    removed_states = scc & constraint_set.phi_states
    pruned_states = scc - removed_states
    trace.report("prune", pruned_states, "psi is absent; remove phi states and search cyclic subcomponents.",
                 _recursion_depth, trace.original_constraint_index(constraint_set), removed_states)
    sccs_after_pruning = _compute_nontrivial_sccs(transition_system, pruned_states, trace, _recursion_depth + 1)
    if not sccs_after_pruning:  # C[not phi_j] is acyclic or empty.
        return finish_component_check(False)

    remaining_constraint_sets = constraint_sets[:j] + constraint_sets[j + 1:]
    for candidate_scc in sccs_after_pruning:
        if check_fair(transition_system, candidate_scc, k - 1, remaining_constraint_sets,
                      _recursion_depth=_recursion_depth + 1, _trace=trace):
            return finish_component_check(True)
    return finish_component_check(False)


def _check_mixed_fair(
    transition_system: TransitionSystem[State, Action, str],
    scc: frozenset[State],
    constraint_sets: tuple[FairnessConstraintSets[State], ...],
    trace: _FairCTLSCCTrace[State],
    *,
    recursion_depth: int = 0,
) -> bool:
    """Combine the separate fairness criteria as described in [BK08, §6.5].

    Algorithm 19 itself handles only strong constraints. This mixed-case
    extension adds the direct unconditional and weak criteria before its
    strong-fairness pruning steps. A failed direct criterion cannot become
    true in a smaller node set: no missing psi can be gained, and a set wholly
    inside Sat(phi) cannot escape it by pruning.

    Passing criteria must be rechecked after every pruning step, since a
    witness may disappear. Checking the kinds independently only on the
    original SCC would not guarantee one node set satisfying all constraints.
    See the reference in ``check_fair`` for [BK08].
    """
    def finish_component_check(accepted: bool) -> bool:
        if recursion_depth > 0:
            trace.report("component_result", scc, f"Combined fairness check returns {accepted}.",
                         recursion_depth, accepted=accepted)
        return accepted

    unconditional_fairness_holds = _check_unconditional_fair(scc, constraint_sets, trace, recursion_depth)
    weak_fairness_holds = _check_weak_fair(scc, constraint_sets, trace, recursion_depth)
    if not unconditional_fairness_holds or not weak_fairness_holds:
        return finish_component_check(False)

    # Combine the direct criteria above with Algorithm 19's search for a
    # strongly connected node set satisfying the remaining strong constraints.
    missing_psi_indices: list[int] = []
    for constraint_index, constraint_set in enumerate(constraint_sets):
        if not isinstance(constraint_set.constraint, StrongFairness):
            continue
        has_psi_witness = bool(scc & constraint_set.psi_states)
        trace.report("check", scc,
                     f"Strong fairness initial witness test C ∩ Sat(psi) ≠ ∅: {has_psi_witness}.",
                     recursion_depth, trace.original_constraint_index(constraint_set), accepted=has_psi_witness)
        if not has_psi_witness:
            missing_psi_indices.append(constraint_index)
    if not missing_psi_indices:
        return finish_component_check(True)

    j = missing_psi_indices[0]
    constraint_set = constraint_sets[j]
    phi_states = constraint_set.phi_states
    assert phi_states is not None
    removed_states = scc & phi_states
    pruned_states = scc - removed_states
    trace.report("prune", pruned_states, "psi is absent; remove phi states and search cyclic subcomponents.",
                 recursion_depth, trace.original_constraint_index(constraint_set), removed_states)
    sccs_after_pruning = _compute_nontrivial_sccs(transition_system, pruned_states, trace, recursion_depth + 1)
    if not sccs_after_pruning:
        return finish_component_check(False)

    remaining_constraint_sets = constraint_sets[:j] + constraint_sets[j + 1:]
    for candidate_scc in sccs_after_pruning:
        if _check_mixed_fair(transition_system, candidate_scc, remaining_constraint_sets, trace,
                             recursion_depth=recursion_depth + 1):
            return finish_component_check(True)
    return finish_component_check(False)


def _compute_sat_fair_eg(
    transition_system: TransitionSystem[State, Action, str],
    phi_states: frozenset[State],
    constraint_sets: tuple[FairnessConstraintSets[State], ...],
    on_step: Callable[[FairCTLSCCStep[State]], None] | None = None,
) -> frozenset[State]:
    """Compute Sat_fair(EG phi) using [BK08, Algorithm 18].

    ``phi_states`` is Sat_fair(phi); using S computes Sat_fair(EG true).
    The component checks may find a nontrivial strongly connected node set
    satisfying fairness that is smaller than a maximal SCC. The finite prefix
    may visit any state in the graph induced by ``phi_states``. See the reference in
    ``check_fair`` for Principles of Model Checking.
    """
    accepted_states: set[State] = set()  # T
    trace = _FairCTLSCCTrace(constraint_sets, on_step, accepted_states)
    only_strong_constraints = all(isinstance(constraint_set.constraint, StrongFairness) for constraint_set in constraint_sets)
    has_strong_constraints = any(isinstance(constraint_set.constraint, StrongFairness) for constraint_set in constraint_sets)
    trace.report("restrict", phi_states, "Restrict the graph to the EG operand satisfaction set.")
    for scc in _compute_nontrivial_sccs(transition_system, phi_states, trace, 0):
        if only_strong_constraints:
            contains_fair_node_set = check_fair(transition_system, scc, len(constraint_sets), constraint_sets, _trace=trace)
        elif has_strong_constraints:
            contains_fair_node_set = _check_mixed_fair(transition_system, scc, constraint_sets, trace)
        else:
            unconditional_fairness_holds = _check_unconditional_fair(scc, constraint_sets, trace, 0)
            weak_fairness_holds = _check_weak_fair(scc, constraint_sets, trace, 0)
            contains_fair_node_set = unconditional_fairness_holds and weak_fairness_holds
        if contains_fair_node_set:
            # Every state in the enclosing SCC can reach the strongly connected
            # node set satisfying fairness, so the whole SCC can be included in T.
            accepted_states.update(scc)
        component_check_name = "CheckFair" if only_strong_constraints else "Combined fairness check"
        trace.report("component_result", scc, f"{component_check_name} returns {contains_fair_node_set}; record T after the call.",
                     accepted=contains_fair_node_set)
    satisfying_states = _reachability_closure(
        frozenset(accepted_states) & phi_states, lambda state: transition_system.pre(state) & phi_states,
    )
    trace.report("backward", satisfying_states,
                 "Backward reachability from T gives all states with fair continuations.")
    return satisfying_states


@dataclass(frozen=True, slots=True)
class FairCTLModelCheckingStep(Generic[State]):
    """One globally numbered event in Algorithm 17's preparation and evaluation.

    ``formula`` supplies context: the original fairness operand in ``operands``
    events, or the evaluated EG/subformula in ``continuation`` and ``evaluation``.
    Nested details keep their own local iteration numbers.
    """

    iteration: int
    stage: Literal["operands", "continuation", "evaluation", "verdict"]
    message: str
    detail: CTLRewriteStep | CTLModelCheckingStep[State] | FairCTLSCCStep[State] | None = None
    formula: ctl.CTLStateFormula | None = None


@dataclass(frozen=True, slots=True)
class FairCTLModelCheckingResult(Generic[State]):
    """Fair satisfaction sets and ordinary-semantics fairness operand results.

    ``checking`` contains the bottom-up fair CTL sets in the standard CTL result
    shape. ``operand_results`` pairs each distinct original fairness operand
    with its ordinary CTL result on the operand's ENF. ``constraint_sets`` fixes
    those ordinary sets for every subsequent fair EG search.
    ``states_with_fair_paths`` is Sat_fair(EG true): states from which at least
    one fair infinite path starts, including unreachable states.
    """

    fairness: FairnessAssumption[ctl.CTLStateFormula]
    constraint_sets: tuple[FairnessConstraintSets[State], ...]
    operand_results: tuple[tuple[ctl.CTLStateFormula, CTLModelCheckingResult[State]], ...]
    states_with_fair_paths: frozenset[State]
    checking: CTLModelCheckingResult[State]

    @property
    def formula(self) -> ctl.CTLStateFormula:
        return self.checking.formula

    @property
    def satisfies(self) -> bool:
        return self.checking.satisfies

    @property
    def satisfying_states(self) -> frozenset[State]:
        return self.checking.satisfying_states

    @property
    def initial_states(self) -> frozenset[State]:
        return self.checking.initial_states

    @property
    def violating_initial_states(self) -> frozenset[State]:
        return self.checking.violating_initial_states

    @property
    def subformula_sets(self) -> tuple[CTLSubformulaStep[State], ...]:
        return self.checking.subformula_sets

    def set_for(self, formula: ctl.CTLStateFormula) -> frozenset[State]:
        return self.checking.set_for(formula)


def _enf_subformulas_by_size(formula: ctl.CTLStateFormula) -> tuple[ctl.CTLStateFormula, ...]:
    """List distinct state subformulas in Algorithm 17's increasing size order.

    Count syntax-tree nodes, including the path operator inside Exists. Equal
    subformulas are processed once; ties retain left-to-right traversal order.
    The caller has already checked existential normal form.
    """
    subformula_sizes: dict[ctl.CTLStateFormula, int] = {}

    def collect_subformulas(node: ctl.CTLStateFormula) -> int:
        if node in subformula_sizes:
            return subformula_sizes[node]
        if isinstance(node, (ctl.BooleanConstant, ctl.Proposition)):
            size = 1
        elif isinstance(node, ctl.Not):
            size = 1 + collect_subformulas(node.operand)
        elif isinstance(node, ctl.And):
            size = 1 + collect_subformulas(node.left) + collect_subformulas(node.right)
        elif isinstance(node, ctl.Exists):
            path = node.operand
            if isinstance(path, (ctl.Next, ctl.Always)):
                size = 2 + collect_subformulas(path.operand)
            elif isinstance(path, ctl.Until):
                size = 2 + collect_subformulas(path.left) + collect_subformulas(path.right)
            else:
                raise TypeError(f"Unexpected ENF path formula: {type(path).__name__}")
        else:
            raise TypeError(f"Unexpected ENF state formula: {type(node).__name__}")
        subformula_sizes[node] = size
        return size

    collect_subformulas(formula)
    return tuple(sorted(subformula_sizes, key=lambda node: subformula_sizes[node]))


def _replace_enf_subformula(
    formula: ctl.CTLStateFormula,
    subformula: ctl.CTLStateFormula,
    proposition: ctl.Proposition,
) -> ctl.CTLStateFormula:
    """Replace every occurrence of a completed subformula (Algorithm 17).

    Syntax trees are immutable, so construct the rewritten tree. Matching a
    whole subformula first also replaces equal occurrences in different branches.
    """
    if formula == subformula:
        return proposition
    if isinstance(formula, (ctl.BooleanConstant, ctl.Proposition)):
        return formula
    if isinstance(formula, ctl.Not):
        return ctl.Not(_replace_enf_subformula(formula.operand, subformula, proposition))
    if isinstance(formula, ctl.And):
        return ctl.And(_replace_enf_subformula(formula.left, subformula, proposition),
                       _replace_enf_subformula(formula.right, subformula, proposition))
    if isinstance(formula, ctl.Exists):
        path = formula.operand
        if isinstance(path, ctl.Next):
            return ctl.Exists(ctl.Next(_replace_enf_subformula(path.operand, subformula, proposition)))
        if isinstance(path, ctl.Always):
            return ctl.Exists(ctl.Always(_replace_enf_subformula(path.operand, subformula, proposition)))
        if isinstance(path, ctl.Until):
            return ctl.Exists(ctl.Until(_replace_enf_subformula(path.left, subformula, proposition),
                                        _replace_enf_subformula(path.right, subformula, proposition)))
    raise TypeError(f"Unexpected ENF formula: {type(formula).__name__}")


def model_check_ctl_fair(
    transition_system: TransitionSystem[State, Action, str],
    formula: ctl.CTLStateFormula,
    fairness: FairnessAssumption[ctl.CTLStateFormula],
    *,
    detail: Detail = "sets",
    on_step: Callable[[FairCTLModelCheckingStep[State]], None] | None = None,
) -> FairCTLModelCheckingResult[State]:
    """Check an ENF property with fair path quantifiers (Algorithm 17).

    Fairness operands may be arbitrary CTL state formulas: normalize and check
    them once with ORDINARY semantics. Following Algorithm 17, label a private
    system copy with a_fair and fresh propositions for completed subformulas,
    replacing every occurrence in the remaining formulas before evaluating them.
    The EX and EU cases call ordinary Sat on the reduced formulas; the EG case
    uses Algorithms 18–19 on its operand's induced graph. Weak and unconditional
    constraints use the corresponding SCC criteria from Section 6.5.

    Requires a non-blocking system with string proposition names, declared
    formula propositions, an ENF property, and a_fair absent from AP.
    Inputs are never changed.
    Empty fairness agrees with ordinary checking. At a state without any fair
    path, existential path formulas fail and universal path formulas hold
    vacuously; propositions and Boolean connectives keep their usual rules.
    Sat_fair(EG true) is computed once and reused during property evaluation.

    ``on_step`` exposes ordinary operand rewrites and sets, SCC decisions and T,
    fair subformula sets, and a final verdict. ``detail='reasoning'`` adds the
    ordinary and fair EX/EU search details; SCC events are always included when
    a callback is supplied. See Principles of Model Checking, Section 6.5.
    """
    if detail not in {"sets", "reasoning"}:
        raise ValueError("detail must be 'sets' or 'reasoning'")
    if not ctl.is_ctl_formula(formula):
        raise ValueError("CTL model checking requires a state formula in the supported CTL fragment")
    _require_enf(formula)
    if not isinstance(fairness, FairnessAssumption):
        raise TypeError("Expected a FairnessAssumption")
    if any(not isinstance(proposition, str) for proposition in transition_system.atomic_propositions):
        raise TypeError("Fair CTL model checking requires string atomic proposition names")
    if not transition_system.is_non_blocking():
        raise ValueError("Fair CTL model checking requires a transition system without terminal states")
    referenced_propositions = ctl.propositions(formula)
    for constraint in fairness.constraints:
        operands = (constraint.psi,) if isinstance(constraint, UnconditionalFairness) else (constraint.phi, constraint.psi)
        for operand in operands:
            if not isinstance(operand, ctl.CTLStateFormula):
                raise TypeError("CTL fairness requires CTL state formula operands")
            if not ctl.is_ctl_formula(operand):
                raise ValueError("Fairness operand is outside the supported CTL fragment")
            referenced_propositions |= ctl.propositions(operand)
    undeclared_propositions = referenced_propositions - transition_system.atomic_propositions
    if undeclared_propositions:
        raise ValueError(f"Unknown atomic propositions: {sorted(undeclared_propositions)!r}")
    # Algorithm 17 introduces a_fair as a fresh atomic proposition.
    assert "a_fair" not in transition_system.atomic_propositions, "a_fair must be absent from the input AP"

    iteration = 0

    def report(
        stage: Literal["operands", "continuation", "evaluation", "verdict"], message: str,
        event: CTLRewriteStep | CTLModelCheckingStep[State] | FairCTLSCCStep[State] | None = None,
        formula_context: ctl.CTLStateFormula | None = None,
    ) -> None:
        nonlocal iteration
        if on_step is not None:
            on_step(FairCTLModelCheckingStep(iteration, stage, message, event, formula_context))
        iteration += 1

    def describe_ctl_step(event: CTLModelCheckingStep[State]) -> str:
        if isinstance(event, (CTLSubformulaStep, CTLFixedPointStep)):
            return event.explanation
        return "Compute matching successors for EX."

    operand_results_by_formula: dict[ctl.CTLStateFormula, CTLModelCheckingResult[State]] = {}

    def compute_ordinary_operand_states(operand: ctl.CTLStateFormula) -> frozenset[State]:
        """Compute Sat(operand) with ordinary CTL semantics, retaining its proof."""
        if operand not in operand_results_by_formula:
            operand_enf = to_existential_normal_form(
                operand, on_step=(lambda step: report("operands", f"Ordinary operand rewrite: {step.rule}.", step, operand))
                if on_step is not None else None,
            )
            operand_results_by_formula[operand] = model_check_ctl(
                transition_system, operand_enf, detail=detail,
                on_step=(lambda step: report("operands", describe_ctl_step(step), step, operand)) if on_step is not None else None,
            )
        return operand_results_by_formula[operand].satisfying_states

    constraint_sets: list[FairnessConstraintSets[State]] = []
    for constraint in fairness.constraints:
        phi_states = (
            None if isinstance(constraint, UnconditionalFairness)
            else compute_ordinary_operand_states(constraint.phi)
        )
        psi_states = compute_ordinary_operand_states(constraint.psi)
        constraint_sets.append(FairnessConstraintSets(constraint, phi_states, psi_states))
    compiled_constraint_sets = tuple(constraint_sets)
    eg_true_formula = ctl.Exists(ctl.Always(ctl.BooleanConstant(True)))
    states_with_fair_paths = _compute_sat_fair_eg(
        transition_system, transition_system.states, compiled_constraint_sets,
        on_step=(lambda step: report("continuation", step.message, step, eg_true_formula))
        if on_step is not None else None,
    )

    # Algorithm 17 extends L with fresh propositions. Work on an independent
    # copy so the caller's labels, including temporal fairness operands, stay
    # unchanged. Those operands were already evaluated on the original system.
    states = transition_system.states
    labelled_system = transition_system.copy()

    def label_satisfaction_set(name: str, satisfying_states: frozenset[State]) -> ctl.Proposition:
        """Introduce a genuinely fresh proposition, also for an empty set."""
        proposition_name = name
        suffix = 1
        while proposition_name in labelled_system.atomic_propositions:
            proposition_name = f"{name}_{suffix}"
            suffix += 1
        labelled_system.add_label_to_states(satisfying_states, proposition_name)
        return ctl.Proposition(proposition_name)

    a_fair = label_satisfaction_set("a_fair", states_with_fair_paths)
    report("continuation", f"Label Sat_fair(EG true) with fresh proposition {a_fair}.",
           formula_context=eg_true_formula)
    satisfaction_sets: dict[ctl.CTLStateFormula, frozenset[State]] = {}
    subformula_steps: list[CTLSubformulaStep[State]] = []

    def compute_ordinary_sat(
        reduced_formula: ctl.CTLStateFormula, fair_formula: ctl.CTLStateFormula,
    ) -> frozenset[State]:
        """Use ordinary Sat only after substituting completed fair operands."""
        report("evaluation", f"Compute Sat_fair({fair_formula}) using ordinary Sat({reduced_formula}).",
               formula_context=fair_formula)
        ordinary_result = model_check_ctl(
            labelled_system, reduced_formula, detail=detail,
            on_step=(lambda step: report("evaluation", describe_ctl_step(step), step, fair_formula))
            if on_step is not None else None,
        )
        return ordinary_result.satisfying_states

    subformulas = _enf_subformulas_by_size(formula)
    # Keep the original formulas as keys only for the result and trace. The
    # values are rewritten after every completed set, including all occurrences
    # in the input formula itself. Each switch therefore sees atomic operands.
    remaining_subformulas = {subformula: subformula for subformula in subformulas}
    for subformula_index, subformula in enumerate(subformulas):
        rewritten_subformula = remaining_subformulas.pop(subformula)
        report("evaluation", f"Evaluate {rewritten_subformula} after substituting completed subformulas.",
               formula_context=subformula)
        rule: Literal["true", "proposition", "not", "and", "ex", "eu", "eg"]
        premises: tuple[tuple[ctl.CTLStateFormula, frozenset[State]], ...] = ()
        if isinstance(rewritten_subformula, ctl.BooleanConstant):
            satisfying_states = states
            rule = "true"
            explanation = "Sat_fair(true) = S"
        elif isinstance(rewritten_subformula, ctl.Proposition):
            satisfying_states = labelled_system.states_with_label(rewritten_subformula.name)
            rule = "proposition"
            explanation = f"Sat_fair({subformula}) = {{s ∈ S | {rewritten_subformula.name!r} ∈ L(s)}}"
        elif isinstance(rewritten_subformula, ctl.Not):
            a_psi = rewritten_subformula.operand
            assert isinstance(a_psi, ctl.Proposition)
            assert isinstance(subformula, ctl.Not)
            operand_states = labelled_system.states_with_label(a_psi.name)
            satisfying_states = states - operand_states
            rule = "not"
            premises = ((subformula.operand, operand_states),)
            explanation = f"Sat_fair({subformula}) = S \\ Sat_fair({subformula.operand})"
        elif isinstance(rewritten_subformula, ctl.And):
            a_phi, a_psi = rewritten_subformula.left, rewritten_subformula.right
            assert isinstance(a_phi, ctl.Proposition) and isinstance(a_psi, ctl.Proposition)
            assert isinstance(subformula, ctl.And)
            phi_states = labelled_system.states_with_label(a_phi.name)
            psi_states = labelled_system.states_with_label(a_psi.name)
            satisfying_states = phi_states & psi_states
            rule = "and"
            premises = ((subformula.left, phi_states), (subformula.right, psi_states))
            explanation = f"Sat_fair({subformula}) = Sat_fair({subformula.left}) ∩ Sat_fair({subformula.right})"
        elif isinstance(rewritten_subformula, ctl.Exists):
            path = rewritten_subformula.operand
            assert isinstance(subformula, ctl.Exists)
            original_path = subformula.operand
            if isinstance(path, ctl.Next):
                a_psi = path.operand
                assert isinstance(a_psi, ctl.Proposition)
                assert isinstance(original_path, ctl.Next)
                psi_states = labelled_system.states_with_label(a_psi.name)
                reduced_formula = ctl.Exists(ctl.Next(ctl.And(a_psi, a_fair)))
                satisfying_states = compute_ordinary_sat(reduced_formula, subformula)
                rule = "ex"
                premises = ((original_path.operand, psi_states),)
                explanation = f"Sat_fair({subformula}) = Sat({reduced_formula})"
            elif isinstance(path, ctl.Until):
                a_phi, a_psi = path.left, path.right
                assert isinstance(a_phi, ctl.Proposition) and isinstance(a_psi, ctl.Proposition)
                assert isinstance(original_path, ctl.Until)
                phi_states = labelled_system.states_with_label(a_phi.name)
                psi_states = labelled_system.states_with_label(a_psi.name)
                reduced_formula = ctl.Exists(ctl.Until(a_phi, ctl.And(a_psi, a_fair)))
                satisfying_states = compute_ordinary_sat(reduced_formula, subformula)
                rule = "eu"
                premises = ((original_path.left, phi_states), (original_path.right, psi_states))
                explanation = f"Sat_fair({subformula}) = Sat({reduced_formula})"
            elif isinstance(path, ctl.Always):
                a_phi = path.operand
                assert isinstance(a_phi, ctl.Proposition)
                assert isinstance(original_path, ctl.Always)
                phi_states = labelled_system.states_with_label(a_phi.name)
                if subformula == eg_true_formula:
                    # The preparation computed this exact set already.
                    satisfying_states = states_with_fair_paths
                    report("evaluation", "Reuse Sat_fair(EG true) computed during continuation.",
                           formula_context=subformula)
                else:
                    # Bind this search's formula when creating the callback;
                    # it must not follow the loop variable into the next case.
                    def report_eg_step(step: FairCTLSCCStep[State], eg_formula: ctl.Exists = subformula) -> None:
                        report("evaluation", step.message, step, eg_formula)

                    satisfying_states = _compute_sat_fair_eg(
                        labelled_system, phi_states, compiled_constraint_sets,
                        on_step=report_eg_step if on_step is not None else None,
                    )
                rule = "eg"
                premises = ((original_path.operand, phi_states),)
                explanation = "Sat_fair(EG) reaches a fair cyclic component within Sat_fair(operand)"
            else:
                raise TypeError(f"Unexpected ENF path formula: {type(path).__name__}")
        else:
            raise TypeError(f"Unexpected ENF state formula: {type(subformula).__name__}")

        satisfaction_sets[subformula] = satisfying_states
        step = CTLSubformulaStep(subformula, satisfying_states, rule, premises, explanation)
        subformula_steps.append(step)
        report("evaluation", explanation, step, subformula)
        a_psi = label_satisfaction_set(f"a_{subformula_index}", satisfying_states)
        remaining_subformulas = {
            original: _replace_enf_subformula(pending, rewritten_subformula, a_psi)
            for original, pending in remaining_subformulas.items()
        }
        report("evaluation", f"Label Sat_fair({subformula}) with fresh proposition {a_psi}; "
               f"replace every occurrence of {rewritten_subformula} in the remaining formulas.",
               formula_context=subformula)

    property_checking_result = CTLModelCheckingResult(
        formula, satisfaction_sets[formula], transition_system.initial_states, tuple(subformula_steps),
    )
    report("verdict", f"The CTL property {'holds' if property_checking_result.satisfies else 'fails'} under fairness.",
           formula_context=formula)
    return FairCTLModelCheckingResult(
        fairness, compiled_constraint_sets, tuple(operand_results_by_formula.items()),
        states_with_fair_paths, property_checking_result,
    )


def trace_ctl_model_checking_fair(
    transition_system: TransitionSystem[State, Action, str],
    formula: ctl.CTLStateFormula,
    fairness: FairnessAssumption[ctl.CTLStateFormula],
    *,
    detail: Detail = "sets",
) -> AlgorithmTrace[FairCTLModelCheckingResult[State], FairCTLModelCheckingStep[State]]:
    """Retain ordinary operand results, fair SCC searches, and bottom-up sets."""
    steps: list[FairCTLModelCheckingStep[State]] = []
    result = model_check_ctl_fair(transition_system, formula, fairness, detail=detail, on_step=steps.append)
    return AlgorithmTrace(result, tuple(steps))


__all__ = [
    "FairCTLModelCheckingResult", "FairCTLModelCheckingStep", "FairCTLSCCStep",
    "FairnessConstraintSets", "model_check_ctl_fair", "trace_ctl_model_checking_fair",
]
