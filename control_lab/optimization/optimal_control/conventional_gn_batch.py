"""Scheduling and full-proposal drivers for conventional GPI Gauss-Newton."""

from __future__ import annotations

import math
from collections import Counter
from time import perf_counter_ns
from typing import Any

import numpy as np

from .meshless_greedy import GreedyResult

_TOL = 64 * np.finfo(float).eps
_STATUS_LOGIT_FAILURE = 7


def _record_disjoint_callback_ns(
    trace: dict[str, int] | None, t0: int, rk4_before: int, cls_before: int
) -> None:
    if trace is None:
        return
    elapsed = perf_counter_ns() - t0
    inner = (trace.get("rust_kernel_ns", 0) - rk4_before) + (
        trace.get("classification_cost_ns", 0) - cls_before
    )
    trace["callbacks_ns"] = trace.get("callbacks_ns", 0) + max(0, elapsed - inner)
    trace["gn_callback_wall_ns"] = trace.get("gn_callback_wall_ns", 0) + elapsed


def drive_gn_requests(origins, sessions, transitions, check, *, record=None, trace=None):
    """Run one original scalar continuation per row, advancing only live rows."""
    results = [None] * len(sessions)
    live = {}

    def resume(i, response, first=False):
        check()
        t0 = perf_counter_ns() if trace is not None else 0
        try:
            live[i] = next(sessions[i]) if first else sessions[i].send(response)
        except StopIteration as done:
            results[i] = done.value
            live.pop(i, None)
        finally:
            if trace is not None:
                trace["host_gn_j_solve_ns"] = (
                    trace.get("host_gn_j_solve_ns", 0) + perf_counter_ns() - t0
                )

    try:
        for i in range(len(sessions)):
            resume(i, None, first=True)
        while live:
            check()
            ids = list(live)
            if record is not None:
                stencil = sum(live[i][0] == "stencil" for i in ids)
                if stencil:
                    record("gn_stencil_requests", stencil)
                if stencil < len(ids):
                    record("gn_trial_requests", len(ids) - stencil)
            commands = np.asarray([live[i][1] for i in ids])
            t_cb = perf_counter_ns() if trace is not None else 0
            rk4_b = trace.get("rust_kernel_ns", 0) if trace is not None else 0
            cls_b = trace.get("classification_cost_ns", 0) if trace is not None else 0
            returned = transitions(origins[ids], commands)
            _record_disjoint_callback_ns(trace, t_cb, rk4_b, cls_b)
            check()
            for i, response in zip(ids, returned, strict=True):
                resume(i, response)
    finally:
        for session in sessions:
            session.close()
    return results


def _evaluate_incumbent_candidate(lo, hi, u, step, value, rejected):
    if u.shape != lo.shape or not np.all(np.isfinite(u)) or np.any(u < lo) or np.any(u > hi):
        rejected["invalid_action"] += 1
        return None
    try:
        t = step(u)
        if t is None:
            rejected["inadmissible_transition"] += 1
            return None
        x, g = t[:2]
        g = float(g)
        if not math.isfinite(g) or g < 0:
            rejected["invalid_cost"] += 1
            return None
        if not np.all(np.isfinite(x)):
            rejected["nonfinite_transition"] += 1
            return None
        terminal = bool(t[-1]) if len(t) == 3 else False
        w = 0.0 if terminal else float(value(x))
        if not math.isfinite(w) or not 0 <= w <= 1:
            rejected["invalid_critic"] += 1
            return None
        z = g * (1.0 - w)
        score = (w + z) / (1.0 + z)
        return score, np.asarray(x, dtype=float), g, terminal or (len(t) == 2 and w == 0), w
    except (ArithmeticError, np.linalg.LinAlgError):
        rejected["numerical_failure"] += 1
        return None


def pack_critic_mlp(
    critic: Any, model: Any
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Pack a Network critic and MeshlessModel state bounds into contiguous Rust ABI buffers."""
    widths = np.asarray(
        [critic.params[0].shape[0], *(p.shape[0] for p in critic.params[1::2])], dtype=np.int32
    )
    params = np.concatenate([np.asarray(p, dtype=np.float64).ravel() for p in critic.params])
    return (
        widths,
        np.ascontiguousarray(params, dtype=np.float64),
        np.ascontiguousarray(model.state_lower, dtype=np.float64),
        np.ascontiguousarray(model.state_upper, dtype=np.float64),
    )


def run_full_gpi_gn_batch(
    *,
    lo: np.ndarray,
    hi: np.ndarray,
    chunk: list[tuple[np.ndarray, np.ndarray, list[np.ndarray], Any]],
    transitions: Any,
    value: Any,
    logit: Any,
    gn_propose_fn: Any,
    check: Any,
    quad_stage: tuple[float, float, np.ndarray, np.ndarray, np.ndarray, np.ndarray] | None = None,
    critic_mlp: tuple[np.ndarray, np.ndarray, np.ndarray | None, np.ndarray | None] | None = None,
    terminal_override: Any = None,
    record: Any = None,
    trace: dict[str, Any] | None = None,
) -> list[GreedyResult]:
    """Evaluate discrete incumbents, then run the full GPI Gauss-Newton batch in Rust."""
    lo_a = np.asarray(lo, dtype=float)
    hi_a = np.asarray(hi, dtype=float)
    n = len(chunk)
    d = len(chunk[0][0])
    m = len(lo_a)

    origins = np.empty((n, d), dtype=np.float64)
    inc_actions = np.zeros((n, m), dtype=np.float64)
    inc_y = np.zeros((n, d), dtype=np.float64)
    inc_g = np.zeros(n, dtype=np.float64)
    inc_w = np.full(n, np.nan, dtype=np.float64)
    inc_logit = np.full(n, np.nan, dtype=np.float64)
    inc_terminal = np.zeros(n, dtype=np.int32)
    inc_valid = np.zeros(n, dtype=np.int32)
    base_evals = np.zeros(n, dtype=np.int32)
    base_rejects: list[dict[str, int]] = []

    for r, (xi, old, candidates, score_step) in enumerate(chunk):
        check()
        origins[r] = xi
        rejected: Counter[str] = Counter()
        count = 0
        best = None
        action = None
        for row in (old, *candidates):
            u = np.asarray(row, dtype=float)
            if (
                u.shape == lo_a.shape
                and np.all(np.isfinite(u))
                and np.all(lo_a <= u)
                and np.all(u <= hi_a)
            ):
                count += 1
            outcome = _evaluate_incumbent_candidate(lo_a, hi_a, u, score_step, value, rejected)
            if outcome is not None and (best is None or outcome[0] < best[0] - _TOL):
                best, action = outcome, u.copy()
        base_evals[r] = count
        base_rejects.append(dict(rejected))
        if best is not None and action is not None:
            inc_valid[r] = 1
            inc_actions[r] = action
            inc_y[r] = best[1]
            inc_g[r] = best[2]
            inc_terminal[r] = 1 if best[3] else 0
            inc_w[r] = best[4]
            if not best[3] and logit is not None:
                try:
                    if terminal_override is not None:
                        ov = terminal_override(best[1])
                        if ov is not None:
                            inc_w[r], inc_logit[r] = ov
                        elif critic_mlp is None:
                            inc_logit[r] = float(logit(best[1]))
                    elif critic_mlp is None:
                        inc_logit[r] = float(logit(best[1]))
                except (ArithmeticError, ValueError, np.linalg.LinAlgError):
                    # Signal incumbent logit failure cleanly via NaN -> numerical_refinement_failure
                    inc_logit[r] = float("nan")

    def eval_transitions_cb(phase, ids, cmds, y_buf, g_buf, term_buf, w_buf, l_buf, st_buf):
        t_cb = perf_counter_ns() if trace is not None else 0
        rk4_b = trace.get("rust_kernel_ns", 0) if trace is not None else 0
        cls_b = trace.get("classification_cost_ns", 0) if trace is not None else 0
        try:
            check()
            if record is not None:
                record("gn_stencil_requests" if phase == 0 else "gn_trial_requests", len(ids))
            returned = transitions(origins[ids], cmds)
            check()
            for k, tr in enumerate(returned):
                if tr is None:
                    st_buf[k] = 1  # inadmissible_transition
                    continue
                yk, gk = tr[0], float(tr[1])
                if not math.isfinite(gk) or gk < 0.0:
                    st_buf[k] = 2  # invalid_cost
                    continue
                if not np.all(np.isfinite(yk)):
                    st_buf[k] = 3  # nonfinite_transition
                    continue
                explicit_term = len(tr) == 3
                term = bool(tr[2]) if explicit_term else False
                y_buf[k] = yk
                g_buf[k] = gk
                term_buf[k] = 1 if term else 0
                st_buf[k] = 0
                ov = terminal_override(yk) if terminal_override is not None else None
                if not term:
                    if ov is not None:
                        w_buf[k] = ov[0]
                    elif critic_mlp is None:
                        try:
                            wk = float(value(yk))
                            w_buf[k] = wk
                        except (ArithmeticError, np.linalg.LinAlgError):
                            st_buf[k] = 5  # numerical_failure
                            continue
                        if not explicit_term and wk == 0.0:
                            term = True
                            term_buf[k] = 1
                # On stencil (phase == 0) with logit, meshless_greedy evaluates logit(y)
                # even if a probe crosses into a terminal target (e.g. box or LQR zero).
                # On trial (phase == 1), meshless_greedy never calls logit(y).
                if phase == 0 and logit is not None:
                    if ov is not None:
                        l_buf[k] = ov[1]
                    elif critic_mlp is None:
                        try:
                            l_buf[k] = float(logit(yk))
                        except (ArithmeticError, ValueError, np.linalg.LinAlgError):
                            st_buf[k] = _STATUS_LOGIT_FAILURE
        finally:
            _record_disjoint_callback_ns(trace, t_cb, rk4_b, cls_b)

    t_rust = perf_counter_ns() if trace is not None else 0
    cb_wall_before = trace.get("gn_callback_wall_ns", 0) if trace is not None else 0
    outcomes, telemetry = gn_propose_fn(
        lo=lo_a,
        hi=hi_a,
        origins=origins,
        inc_actions=inc_actions,
        inc_y=inc_y,
        inc_g=inc_g,
        inc_w=inc_w,
        inc_logit=inc_logit,
        inc_terminal=inc_terminal,
        inc_valid=inc_valid,
        has_logit=logit is not None,
        eval_transitions=eval_transitions_cb,
        quad_stage=quad_stage,
        critic_mlp=critic_mlp,
        cancel=check,
        base_evals=base_evals,
        base_rejects=base_rejects,
    )
    if trace is not None:
        total_ns = perf_counter_ns() - t_rust
        cb_wall_delta = trace.get("gn_callback_wall_ns", 0) - cb_wall_before
        trace["rust_gn_proposal_only_ns"] = trace.get("rust_gn_proposal_only_ns", 0) + max(
            0, total_ns - cb_wall_delta
        )

    if record is not None:
        record("gn_full_proposal_batches", 1)
        record("gn_full_proposal_rows", n)
        for key, val in telemetry.items():
            if val:
                record(key, val)
    return outcomes
