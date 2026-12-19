"""Damped Gauss–Newton for the native two-residual VI teacher only."""

import numpy as np


def propose(batch, states, incumbents):
    """One proposal per state, matching meshless_greedy.greedy_action.

    Numerical exceptions are handled by the caller using the scalar oracle.
    Keep the half-log-odds scale fixed throughout the finite differences.
    """
    model = batch.model
    lo, hi = model.action_lower, model.action_upper
    center, half = lo / 2 + hi / 2, hi / 2 - lo / 2
    z = (incumbents - center) / half
    tol = 64 * np.finfo(float).eps

    def physical(v):
        return np.clip(center + half * np.clip(v, -1, 1), lo, hi)

    def evaluate(x, u):
        y, g, ok, _ = batch.hold(x, u)
        w = batch.network.forward(model.normalize_state(y))[0][:, 0]
        w = np.where(batch.target(y), 0.0, w)
        ok &= (w >= 0) & (w <= 1)
        increment = g * (1 - w)
        return (w + increment) / (1 + increment), g, w, ok

    def log_tail(w):
        safe = np.where((w > 0) & (w < 1), w, 0.5)
        return 0.5 * (np.log(safe) - np.log1p(-safe))

    original, g, w, active = evaluate(states, incumbents)
    terminal = w == 0
    active &= w < 1
    reference = np.maximum(0, log_tail(w))

    def residual(cost, value):
        stage = np.exp(-reference) * np.sqrt(np.maximum(0, cost))
        tail = np.where(terminal, 0.0, np.exp(log_tail(value) - reference))
        return np.column_stack((stage, tail))

    r = residual(g, w)
    m = len(lo)
    jac = np.empty((len(z), 2, m))
    for i in range(m):
        sides = []
        for step in (-2e-5, 2e-5):
            v = z.copy()
            v[:, i] += step
            v = np.clip(v, -1, 1)
            _, gs, ws, ok = evaluate(states, physical(v))
            ok &= (v[:, i] != z[:, i]) & ((ws == 0) == terminal)
            active &= ~(ok & (ws == 1))
            sides.append(
                (np.where(ok, v[:, i], z[:, i]), np.where(ok[:, None], residual(gs, ws), r))
            )
        (left, a), (right, b) = sides
        width = right - left
        active &= width > 0
        jac[:, :, i] = (b - a) / np.where(width > 0, width, 1)[:, None]

    jt = jac.transpose(0, 2, 1)
    gradient = jt @ r[:, :, None]
    scale = np.linalg.norm(jac, axis=(1, 2)) ** 2
    active &= np.max(np.abs(gradient[:, :, 0]), axis=1) > tol * np.maximum(1, scale)
    damping = np.maximum(1e-12, 1e-6 * scale)
    # Explicit singleton RHS keeps numpy 1.x and 2.x solve semantics aligned.
    normal = jt @ jac + damping[:, None, None] * np.eye(m)
    d = np.linalg.solve(normal, -gradient)[:, :, 0]
    d *= 0.5 / np.maximum(0.5, np.max(np.abs(d), axis=1, keepdims=True))
    result = incumbents.copy()
    for k in range(8):
        batch.check()
        ids = np.flatnonzero(active)
        if not len(ids):
            break
        u = physical(z[ids] + (0.5**k) * d[ids])
        changed = (u != incumbents[ids]).any(1)
        ids, u = ids[changed], u[changed]
        if not len(ids):
            continue
        trial, _, _, ok = evaluate(states[ids], u)
        accepted = ok & (trial < original[ids] - tol)
        result[ids[accepted]] = u[accepted]
        active[ids[accepted]] = False
    return result
