"""Stationary harmonic Bellman evaluation and discrete policy improvement."""

from __future__ import annotations

import hashlib
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from time import perf_counter
from typing import Any, Literal

import numpy as np
from scipy.sparse import csr_matrix

from control_lab.core.optimal_control import OptimalControlProblem
from control_lab.diagnostics import CancelledError, ValidationError

from .transport import Transport

_BATCH = 4096
_TIE_REL = 8 * np.finfo(float).eps


@dataclass(frozen=True, slots=True)
class PolicyEvaluation:
    values: np.ndarray
    residual: float
    iterations: int
    converged: bool
    value_span: float


@dataclass(frozen=True, slots=True)
class PolicyProgress:
    iteration: int
    value_iterations: int
    fixed_residual: float
    value_span: float
    bellman_residual: float
    mean_value: float
    saturated_fraction: float
    changed_actions: int
    elapsed_seconds: float


@dataclass(frozen=True, slots=True)
class PolicySolution:
    values: np.ndarray
    policy: np.ndarray
    status: Literal["converged", "value_iteration_limit", "policy_iteration_limit", "policy_cycle"]
    history: tuple[PolicyProgress, ...]
    cycle_period: int | None

    @property
    def converged(self) -> bool:
        return self.status == "converged"

    @property
    def policy_stable(self) -> bool:
        return self.history[-1].changed_actions == 0


def harmonic_update(z: float | np.ndarray, g: float | np.ndarray) -> np.ndarray:
    """Advance a harmonic value z in [0,1] by nonnegative integrated step cost g."""
    z = np.asarray(z, dtype=float)
    product = (1 - z) * np.asarray(g, dtype=float)
    # Algebraically equivalent to 1-(1-z)/(1+product), without loss near zero.
    return np.asarray((z + product) / (1 + product))


def _cancel(check: Callable[[], bool] | None) -> None:
    if check is not None and check():
        raise CancelledError("Iteração de política cancelada.")


def _readonly(values: np.ndarray) -> np.ndarray:
    values.flags.writeable = False
    return values


def _initial_values(transport: Transport, initial_values: np.ndarray) -> np.ndarray:
    v = np.array(initial_values, dtype=float, copy=True)
    if v.shape != transport.mesh.target_mask.shape or not np.all(
        np.isfinite(v) & (v >= 0) & (v <= 1)
    ):
        raise ValidationError(
            "Os valores iniciais devem pertencer a [0,1], um por nó.",
            parameters={"field": "initial_values"},
        )
    v[transport.mesh.target_mask] = transport.boundary_values()[transport.mesh.target_mask]
    return v


def _support(
    transport: Transport,
    policy: np.ndarray | None,
    check: Callable[[], bool] | None,
) -> tuple[np.ndarray, np.ndarray]:
    """Find positive-weight paths to the target and one proper witness policy.

    In the reverse graph a source column uniquely identifies a node/action pair.
    A newly discovered node gets an action leading to an earlier discovered
    node with positive weight. All states in this witness's reachable class have
    such a finite path; outside the class, harmonic value is exactly one.
    """
    n, a = transport.admissible.shape
    if policy is None:
        mask = (transport.weights > 0) & transport.admissible[..., None]
        dest = transport.indices[mask]
        pairs = np.floor_divide(np.flatnonzero(mask), mask.shape[-1]).astype(np.int32)
    else:
        selected = np.flatnonzero(policy >= 0)
        actions = policy[selected]
        mask = transport.weights[selected, actions] > 0
        dest = transport.indices[selected, actions][mask]
        ii, _ = np.nonzero(mask)
        pairs = selected[ii] * a + actions[ii]
    _cancel(check)
    reverse = csr_matrix((np.ones(len(dest), dtype=bool), (dest, pairs)), shape=(n, n * a))
    del dest, pairs, mask
    target = transport.mesh.target_mask
    reachable = target.copy()
    witness = np.full(n, -1, dtype=np.int32)
    if policy is None:
        any_action = transport.admissible.any(axis=1) & ~target
        witness[any_action] = transport.admissible[any_action].argmax(axis=1)
    if transport.terminal_successors is not None:
        direct = np.isfinite(transport.terminal_successors)
        if policy is None:
            seeds = np.flatnonzero(direct.any(axis=1))
            witness[seeds] = direct[seeds].argmax(axis=1)
        else:
            candidates = np.flatnonzero(policy >= 0)
            seeds = candidates[direct[candidates, policy[candidates]]]
            witness[seeds] = policy[seeds]
        reachable[seeds] = True
    frontier = deque(map(int, np.flatnonzero(reachable)))
    visits = 0
    while frontier:
        if visits % _BATCH == 0:
            _cancel(check)
        i = frontier.popleft()
        start, stop = reverse.indptr[i : i + 2]
        for pair in reverse.indices[start:stop]:
            source, action = divmod(int(pair), a)
            if not reachable[source]:
                reachable[source] = True
                witness[source] = action
                frontier.append(source)
        visits += 1
    return reachable, witness


def _scores(
    v: np.ndarray,
    inds: np.ndarray,
    weights: np.ndarray,
    g: np.ndarray,
    terminal: np.ndarray | None = None,
) -> np.ndarray:
    picked = v[inds]
    z = np.sum(picked * weights, axis=-1)
    # Enforce the saturated fixed point exactly despite rounding in the weights;
    # interpolate directly near zero rather than subtract two almost equal values.
    z = np.where(z > 0.5, 1 - np.sum((1 - picked) * weights, axis=-1), z)
    if terminal is not None:
        z = np.where(np.isfinite(terminal), terminal, z)
    return harmonic_update(z, g)


def _evaluate(
    problem: OptimalControlProblem,
    transport: Transport,
    policy: np.ndarray,
    check: Callable[[], bool] | None,
) -> PolicyEvaluation:
    support, _ = _support(transport, policy, check)
    # Lower start on the supported graph avoids false convergence of a nearly
    # saturated warm start. Clamp genuinely improper classes to one exactly.
    target = transport.mesh.target_mask
    active = np.flatnonzero(support & ~target)
    v = np.where(support, 0.0, 1.0)
    boundary = transport.boundary_values()
    v[target] = boundary[target]
    upper = np.where(target, boundary, 1.0)
    actions = policy[active]
    inds = transport.indices[active, actions]
    weights = transport.weights[active, actions]
    costs = transport.costs[active, actions]
    direct = (
        None
        if transport.terminal_successors is None
        else transport.terminal_successors[active, actions]
    )

    for i in range(problem.max_value_iterations + 1):
        residual = 0.0
        span = float(np.max(upper - v, initial=0.0))
        next_v, next_upper = v.copy(), upper.copy()
        for lo in range(0, len(active), _BATCH):
            _cancel(check)
            s = slice(lo, lo + _BATCH)
            nxt = _scores(v, inds[s], weights[s], costs[s], None if direct is None else direct[s])
            residual = max(residual, float(np.max(np.abs(nxt - v[active[s]]))))
            next_v[active[s]] = nxt
            next_upper[active[s]] = _scores(
                upper, inds[s], weights[s], costs[s], None if direct is None else direct[s]
            )
        converged = residual <= problem.tolerance and span <= problem.tolerance
        if converged or i == problem.max_value_iterations:
            return PolicyEvaluation(_readonly(v), residual, i, converged, span)
        v, upper = next_v, next_upper
    raise AssertionError("value iteration bounds")


def evaluate_policy(
    problem: OptimalControlProblem,
    transport: Transport,
    policy: np.ndarray,
    *,
    initial_values: np.ndarray | None = None,
    cancel_check: Callable[[], bool] | None = None,
) -> PolicyEvaluation:
    """Evaluate a fixed policy from both ends of its interval on reachable nodes.

    Supplied values are validated but do not replace either end:
    nearly stationary maps can have a tiny residual even far from the solution.
    Span is the maximum gap between numeric envelopes on the discrete map,
    not a rigorously rounded or continuous-HJB error certificate.
    """
    _cancel(cancel_check)
    if initial_values is not None:
        _initial_values(transport, initial_values)
    p = np.asarray(policy)
    choose = transport.admissible.any(axis=1) & ~transport.mesh.target_mask
    n, a = transport.admissible.shape
    if (
        p.shape != (n,)
        or p.dtype.kind not in "iu"
        or np.any(p[~choose] != -1)
        or np.any(p[choose] < 0)
        or np.any(p[choose] >= a)
        or not np.all(transport.admissible[np.flatnonzero(choose), p[choose]])
    ):
        raise ValidationError(
            "Política incompatível com as transições.", parameters={"field": "policy"}
        )
    return _evaluate(problem, transport, p, cancel_check)


def _greedy(
    transport: Transport,
    v: np.ndarray,
    incumbent: np.ndarray,
    check: Callable[[], bool] | None,
) -> tuple[np.ndarray, float]:
    """Select exact discrete minima, retaining incumbent on roundoff-sized ties."""
    out = incumbent.copy()
    active = np.flatnonzero(transport.admissible.any(axis=1) & ~transport.mesh.target_mask)
    residual = float(
        np.max(
            np.abs(
                np.where(transport.mesh.target_mask, transport.boundary_values(), 1.0)[
                    incumbent < 0
                ]
                - v[incumbent < 0]
            ),
            initial=0,
        )
    )
    for lo in range(0, len(active), _BATCH):
        _cancel(check)
        rows = active[lo : lo + _BATCH]
        scores = _scores(
            v,
            transport.indices[rows],
            transport.weights[rows],
            transport.costs[rows],
            None if transport.terminal_successors is None else transport.terminal_successors[rows],
        )
        scores[~transport.admissible[rows]] = np.inf
        choices = scores.argmin(axis=1)
        m = np.arange(len(rows))
        best = scores[m, choices]
        prev = scores[m, incumbent[rows]]
        keep = (prev - best) <= (_TIE_REL * np.maximum(prev, best))
        out[rows] = np.where(keep, incumbent[rows], choices)
        residual = max(residual, float(np.max(np.abs(best - v[rows]))))
    return out, residual


def _validate_howard_adapter(result, problem, transport, cancel_check):
    n = len(transport.mesh.nodes)
    values = np.asarray(result.get("values"))
    policy = np.asarray(result.get("policy"))
    if (
        values.shape != (n,)
        or values.dtype.kind != "f"
        or not np.all(np.isfinite(values) & (values >= 0) & (values <= 1))
        or policy.shape != (n,)
        or policy.dtype.kind != "i"
        or np.any((policy < -1) | (policy >= len(transport.actions)))
        or np.any(policy[transport.mesh.target_mask] != -1)
    ):
        raise ValidationError("Valores ou política inválidos no retorno Howard Rust.")
    target = transport.mesh.target_mask
    expected_active = transport.admissible.any(axis=1) & ~target
    active = np.flatnonzero(policy >= 0)
    if (
        not np.array_equal(policy >= 0, expected_active)
        or not np.all(transport.admissible[active, policy[active]])
        or not np.array_equal(values[target], transport.boundary_values()[target])
        or np.any(values[~(target | expected_active)] != 1.0)
    ):
        raise ValidationError("Máscara, contorno ou comando inadmissível no retorno Howard Rust.")
    status = result.get("status")
    if status not in (
        "converged",
        "policy_cycle",
        "policy_iteration_limit",
        "value_iteration_limit",
    ):
        raise ValidationError("Estado de término inválido no retorno Howard Rust.")
    history = result.get("history")
    if (
        not isinstance(history, (tuple, list))
        or not 1 <= len(history) <= problem.max_policy_iterations
    ):
        raise ValidationError("Histórico ausente ou inválido no retorno Howard Rust.")
    cycle = result.get("cycle_period")
    if (
        status == "policy_cycle" and (type(cycle) is not int or not 1 <= cycle <= len(history))
    ) or (status != "policy_cycle" and cycle is not None):
        raise ValidationError("Período de ciclo inválido no retorno Howard Rust.")
    for i, row in enumerate(history, 1):
        if (
            not isinstance(row, dict)
            or type(row.get("iteration")) is not int
            or row["iteration"] != i
            or type(row.get("value_iterations")) is not int
            or not 0 <= row["value_iterations"] <= problem.max_value_iterations
            or type(row.get("changed_actions")) is not int
            or not 0 <= row["changed_actions"] <= len(active)
            or any(
                type(row.get(key)) not in (int, float)
                or not np.isfinite(row[key])
                or not 0 <= row[key] <= 1
                for key in (
                    "fixed_residual",
                    "value_span",
                    "bellman_residual",
                    "mean_value",
                    "saturated_fraction",
                )
            )
        ):
            raise ValidationError("Diagnósticos inválidos no retorno Howard Rust.")
        # A fixed policy with no nonterminal support already has identical
        # lower/upper envelopes; zero sweeps means exactly zero fixed defect
        # and span. The greedy defect can still differ for another action.
        if row["value_iterations"] == 0 and (row["fixed_residual"] != 0 or row["value_span"] != 0):
            raise ValidationError("Diagnóstico de zero iterações Howard Rust inconsistente.")
    last = history[-1]
    if last["value_iterations"] == 0:
        reachable, _ = _support(transport, policy, cancel_check)
        if np.any(reachable & ~target) or np.any(values[~target] != 1):
            raise ValidationError(
                "Zero iterações Howard Rust incompatível com o suporte da política."
            )
    atol = 32 * np.finfo(float).eps
    if not (
        np.isclose(last["mean_value"], values.mean(), rtol=0, atol=atol)
        and np.isclose(last["saturated_fraction"], np.mean(values == 1), rtol=0, atol=atol)
    ):
        raise ValidationError("Diagnósticos inconsistentes no retorno Howard Rust.")
    if status == "converged":
        improved, residual = _greedy(transport, values, policy, cancel_check)
        chosen = policy[active]
        selected = _scores(
            values,
            transport.indices[active, chosen],
            transport.weights[active, chosen],
            transport.costs[active, chosen],
            None
            if transport.terminal_successors is None
            else transport.terminal_successors[active, chosen],
        )
        fixed = float(np.max(np.abs(selected - values[active]), initial=0))
        if (
            last["changed_actions"] != 0
            or not np.array_equal(improved, policy)
            or last["fixed_residual"] > problem.tolerance
            or last["bellman_residual"] > problem.tolerance
            or max(fixed, residual) > problem.tolerance + atol
        ):
            raise ValidationError("Convergência Howard Rust não confirmada pelo resíduo.")


def solve_policy(
    problem: OptimalControlProblem,
    transport: Transport,
    *,
    initial_values: np.ndarray | None = None,
    progress: Callable[[PolicyProgress], None] | None = None,
    cancel_check: Callable[[], bool] | None = None,
    engine: str = "python",
    rust_report: dict[str, Any] | None = None,
    howard_kernel: Callable[..., dict[str, Any]] | None = None,
) -> PolicySolution:
    """Run bounded Howard iteration on the stationary discretized model.

    Optional prolongated values initialize the first greedy action choice,
    never the fixed-policy evaluation. Partial results keep the policy
    corresponding to the returned evaluated values, not the next proposal.
    A converged label means the stated discrete residual and stability gates
    passed, not an error certificate for the continuous HJB.
    """
    start = perf_counter()
    _cancel(cancel_check)
    if engine in ("rust_wasm", "auto"):
        solve_howard = howard_kernel
        if solve_howard is None:
            from .rust_bridge import native_lib_available, solve_howard_native

            if native_lib_available():
                solve_howard = solve_howard_native

        if solve_howard is not None:
            warm_valid = (
                _initial_values(transport, initial_values) if initial_values is not None else None
            )
            rs = solve_howard(
                transport,
                initial_values=warm_valid,
                tol=problem.tolerance,
                max_pi=problem.max_policy_iterations,
                max_vi=problem.max_value_iterations,
            )
            _cancel(cancel_check)
            if howard_kernel is not None:
                _validate_howard_adapter(rs, problem, transport, cancel_check)
            elapsed = perf_counter() - start
            hist = tuple(
                PolicyProgress(
                    h["iteration"],
                    h["value_iterations"],
                    h["fixed_residual"],
                    h["value_span"],
                    h["bellman_residual"],
                    h["mean_value"],
                    h["saturated_fraction"],
                    h["changed_actions"],
                    elapsed,
                )
                for h in rs["history"]
            )
            if progress is not None:
                for entry in hist:
                    progress(entry)
            if rust_report is not None:
                rust_report["rust_howard_solves"] = (
                    int(rust_report.get("rust_howard_solves", 0)) + 1
                )
            return PolicySolution(
                _readonly(rs["values"].copy()),
                _readonly(rs["policy"].copy()),
                rs["status"],
                hist,
                rs["cycle_period"],
            )
        if rust_report is not None:
            rust_report.setdefault("fallback_reason", "rust_native_unavailable")
    if rust_report is not None:
        rust_report["python_howard_solves"] = int(rust_report.get("python_howard_solves", 0)) + 1
    support, policy = _support(transport, None, cancel_check)
    if initial_values is not None:
        warm = _initial_values(transport, initial_values)
        proposed, _ = _greedy(transport, warm, policy, cancel_check)
        proposed_support, _ = _support(transport, proposed, cancel_check)
        if np.array_equal(support, proposed_support):
            policy = proposed

    seen = {hashlib.sha256(policy.tobytes()).digest(): 0}
    history: list[PolicyProgress] = []
    for i in range(1, problem.max_policy_iterations + 1):
        evaluation = _evaluate(problem, transport, policy, cancel_check)
        values = evaluation.values
        improved, residual = _greedy(transport, values, policy, cancel_check)
        changed = int(np.count_nonzero(improved != policy))
        entry = PolicyProgress(
            i,
            evaluation.iterations,
            evaluation.residual,
            evaluation.value_span,
            residual,
            float(values.mean()),
            float(np.mean(values == 1)),
            changed,
            perf_counter() - start,
        )
        history.append(entry)
        if progress is not None:
            progress(entry)

        _cancel(cancel_check)
        result = (values, _readonly(policy), tuple(history))
        if not evaluation.converged:
            return PolicySolution(result[0], result[1], "value_iteration_limit", result[2], None)
        if changed == 0 and residual <= problem.tolerance:
            return PolicySolution(result[0], result[1], "converged", result[2], None)
        digest = hashlib.sha256(improved.tobytes()).digest()
        if digest in seen and changed:
            return PolicySolution(result[0], result[1], "policy_cycle", result[2], i - seen[digest])
        if i == problem.max_policy_iterations:
            return PolicySolution(result[0], result[1], "policy_iteration_limit", result[2], None)
        seen[digest] = i
        policy = improved
    raise AssertionError("policy iteration bounds")
