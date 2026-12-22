"""Bounded training-only greedy improvement of harmonic Bellman scores."""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from itertools import chain

import numpy as np

Array = np.ndarray
Step = Callable[[Array], tuple[Array, float] | tuple[Array, float, bool] | None]


@dataclass(frozen=True)
class GreedyResult:
    action: Array | None
    score: float
    evaluations: int
    gn_attempted: bool
    gn_reason: str
    gn_gain: float
    rejections: dict[str, int]

    @property
    def gn_accepted(self) -> bool:
        return self.gn_reason == "accepted"


def greedy_action(
    lower: Array,
    upper: Array,
    base_action: Array,
    candidates: Iterable[Array],
    step: Step,
    value: Callable[[Array], float],
    *,
    use_gauss_newton: bool = False,
    logit: Callable[[Array], float] | None = None,
    stage_residual: Callable[[Array, Array, float], Array] | None = None,
) -> GreedyResult:
    """Run the conventional greedy teacher against scalar transitions."""
    run = greedy_action_requests(
        lower,
        upper,
        base_action,
        candidates,
        step,
        value,
        use_gauss_newton=use_gauss_newton,
        logit=logit,
        stage_residual=stage_residual,
    )
    try:
        _, u = next(run)
        while True:
            try:
                transition = step(u)
            except (ArithmeticError, np.linalg.LinAlgError) as exc:
                _, u = run.throw(exc)
            else:
                _, u = run.send(transition)
    except StopIteration as done:
        return done.value


def greedy_action_requests(
    lower: Array,
    upper: Array,
    base_action: Array,
    candidates: Iterable[Array],
    step: Step,
    value: Callable[[Array], float],
    *,
    use_gauss_newton: bool = False,
    logit: Callable[[Array], float] | None = None,
    stage_residual: Callable[[Array, Array, float], Array] | None = None,
):
    """Yield only GN transition requests; the original greedy math remains local."""
    lo, hi = np.asarray(lower, float), np.asarray(upper, float)
    if (
        lo.ndim != 1
        or hi.shape != lo.shape
        or not lo.size
        or not np.all(np.isfinite(lo))
        or not np.all(np.isfinite(hi))
        or np.any(lo > hi)
    ):
        raise ValueError("Invalid action bounds")
    if type(use_gauss_newton) is not bool:
        raise ValueError("use_gauss_newton must be Boolean")
    count = 0
    rejected: Counter[str] = Counter()
    tol = 64 * np.finfo(float).eps

    def evaluate(u: Array, *, phase: str | None = None):
        nonlocal count
        if u.shape != lo.shape or not np.all(np.isfinite(u)) or np.any(u < lo) or np.any(u > hi):
            rejected["invalid_action"] += 1
            return None
        count += 1
        try:
            t = (yield (phase, u)) if phase is not None else step(u)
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
            return score, x, g, terminal or (len(t) == 2 and w == 0), w
        except (ArithmeticError, np.linalg.LinAlgError):
            rejected["numerical_failure"] += 1
            return None

    best = None
    action = None
    for row in chain((base_action,), candidates):
        u = np.asarray(row, float)
        outcome = yield from evaluate(u)
        if outcome is not None and (best is None or outcome[0] < best[0] - tol):
            best, action = outcome, u.copy()
    if best is None or action is None:
        return GreedyResult(None, 1.0, count, False, "no_admissible", 0.0, dict(rejected))
    if not use_gauss_newton:
        return GreedyResult(action, best[0], count, False, "disabled", 0.0, dict(rejected))

    original, terminal = best[0], best[3]
    free = np.flatnonzero(hi > lo)
    center = 0.5 * lo + 0.5 * hi
    half = 0.5 * hi - 0.5 * lo
    v = (action[free] - center[free]) / half[free]

    def finish(reason: str) -> GreedyResult:
        return GreedyResult(action, original, count, True, reason, 0.0, dict(rejected))

    if not free.size:
        return finish("no_free_coordinate")

    def physical(z: Array) -> Array:
        u = action.copy()
        u[free] = center[free] + half[free] * np.clip(z, -1.0, 1.0)
        return np.clip(u, lo, hi)

    def actor_log_value(row: tuple[float, Array, float, bool, float]) -> float:
        if logit is not None:
            return float(logit(row[1]))
        w = row[4]
        if not 0 < w < 1:
            raise ValueError("Saturated critic without logit")
        return math.log(w) - math.log1p(-w)

    try:
        reference = 0.0 if terminal else max(0.0, 0.5 * actor_log_value(best))
        if not math.isfinite(reference):
            return finish("nonfinite_residual")
        stage_scale: float | None = None

        def residual(u: Array, row: tuple[float, Array, float, bool, float]) -> Array:
            nonlocal stage_scale
            stage = (
                np.array([math.sqrt(row[2])])
                if stage_residual is None
                else np.ravel(np.asarray(stage_residual(u, row[1], row[2]), float))
            )
            tail = 0.0 if terminal else math.exp(0.5 * actor_log_value(row) - reference)
            if stage_scale is None:
                stage_scale = math.exp(-reference)
            return np.r_[stage_scale * stage, tail]

        r = residual(action, best)
        j = np.empty((r.size, free.size))
        for i in range(free.size):
            h = np.zeros_like(v)
            h[i] = 2e-5
            va, vb = np.clip(v - h, -1, 1), np.clip(v + h, -1, 1)
            ua, ub = physical(va), physical(vb)
            ra = best if va[i] == v[i] else (yield from evaluate(ua, phase="stencil"))
            rb = best if vb[i] == v[i] else (yield from evaluate(ub, phase="stencil"))
            # Prefer a central stencil; one-sided if the other side is
            # inadmissible. A crossed target without raw logits is skipped.
            if ra is not None and ra[3] != terminal and logit is None:
                ra = None
            if rb is not None and rb[3] != terminal and logit is None:
                rb = None
            if ra is None:
                va, ua, ra = v, action, best
            if rb is None:
                vb, ub, rb = v, action, best
            width = vb[i] - va[i]
            if width <= 0:
                return finish("stencil_inadmissible")
            column = j[:, i]
            np.subtract(residual(ub, rb), residual(ua, ra), out=column)
            np.divide(column, width, out=column)
        if not np.all(np.isfinite(j)) or not np.all(np.isfinite(r)):
            return finish("nonfinite_residual")
        normal = j.T @ j
        gradient = j.T @ r
        scale = float(np.linalg.norm(j, ord="fro")) ** 2
        if not math.isfinite(scale) or np.linalg.norm(gradient, np.inf) <= tol * max(1.0, scale):
            return finish("flat_derivative")
        d = np.linalg.solve(normal + max(1e-12, 1e-6 * scale) * np.eye(free.size), -gradient)
        if not np.all(np.isfinite(d)):
            return finish("nonfinite_step")
    except (ArithmeticError, ValueError, np.linalg.LinAlgError):
        return finish("numerical_refinement_failure")

    d *= min(1.0, 0.5 / max(0.5, float(np.linalg.norm(d, np.inf))))
    for k in range(8):
        u = physical(v + (0.5**k) * d)
        if np.array_equal(u, action):
            continue
        improved = yield from evaluate(u, phase="trial")
        if improved is not None and improved[0] < original - tol:
            return GreedyResult(
                u, improved[0], count, True, "accepted", original - improved[0], dict(rejected)
            )
        if improved is not None:
            rejected["no_q_improvement"] += 1
    return finish("backtracking_rejected")


def quadratic_stage_factors(
    q: Array,
    r: Array,
) -> tuple[Array, Array]:
    """Factor symmetric PSD stage matrices; tiny eigenvalue noise is clipped."""

    def factor(m: Array) -> Array:
        eig, vec = np.linalg.eigh(m)
        if np.min(eig, initial=0.0) < -1e-12 * max(1.0, np.max(np.abs(eig), initial=0.0)):
            raise ValueError("Quadratic stage weights must be positive semidefinite")
        return np.sqrt(np.maximum(eig, 0.0))[:, None] * vec.T

    return factor(q), factor(r)


def quadratic_stage_residual(
    x: Array,
    u: Array,
    y: Array,
    *,
    dt: float,
    floor: float,
    lx: Array,
    lu: Array,
    x_ref: Array,
    u_ref: Array,
) -> Array:
    """Trapezoidal integrated quadratic stage residual, excluding the tail."""
    return np.r_[
        math.sqrt(dt * floor),
        math.sqrt(dt / 2.0) * (lx @ (x - x_ref)),
        math.sqrt(dt / 2.0) * (lx @ (y - x_ref)),
        math.sqrt(dt) * (lu @ (u - u_ref)),
    ]
