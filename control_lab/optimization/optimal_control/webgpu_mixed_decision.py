"""Private I03 certificate for scalar BOX harmonic VI composition only.

A device returns an untrusted index. We independently enclose each possible
reference score from exact host stage/tail inputs, not device arithmetic.
Neither device validity nor floating-point promises are assumed. Host RK4 and
critic evaluation remain necessary. This is not a GPU performance claim.
"""

from dataclasses import dataclass
from math import inf, nextafter

import numpy as np

from control_lab.diagnostics import CancelledError
from .reverse_gpi_rk4 import AdjointResult


def _bracket(value):
    q = np.float32(value)
    lo = max(0.0, float(np.nextafter(q, np.float32(-inf))))
    hi = min(1.0, float(np.nextafter(q, np.float32(inf))))
    return lo, hi


def composition_interval(stage, tail):
    """Enclose the actual binary64 operations, even at a rounding tie.

    Scope 0 < stage <= 1 and 0 <= tail <= 1. The f32 bracket contains
    the exact f64 input (checked); every rounded f64 endpoint operation
    is widened by one adjacent binary64 number. Monotonic endpoint
    selection is valid because all factors are nonnegative and den >= 1.
    No assumption on WGSL float accuracy, FMA or subnormal handling.
    """
    if not (0 < stage <= 1 and 0 <= tail <= 1):
        return None
    g0, g1 = _bracket(stage)
    w0, w1 = _bracket(tail)
    if not (g0 <= stage <= g1 and w0 <= tail <= w1):
        return None
    d0 = max(0.0, nextafter(1 - w1, -inf))
    d1 = nextafter(1 - w0, inf)
    c0 = max(0.0, nextafter(g0 * d0, -inf))
    c1 = nextafter(g1 * d1, inf)
    n0 = max(0.0, nextafter(w0 + c0, -inf))
    n1 = nextafter(w1 + c1, inf)
    den0 = max(1.0, nextafter(1 + c0, -inf))
    den1 = nextafter(1 + c1, inf)
    inv0 = nextafter(1 / den1, -inf)
    inv1 = nextafter(1 / den0, inf)
    return max(0.0, nextafter(n0 * inv0, -inf)), nextafter(n1 * inv1, inf)


@dataclass(frozen=True)
class CertifiedChoice:
    index: int  # -1 denotes the already evaluated incumbent
    result: AdjointResult


def valid_score(result, state, command):
    return (
        result.valid
        and 0 <= result.value <= 1
        and result.dx.shape == state.shape
        and result.du.shape == command.shape
        and np.isfinite(result.dx).all()
        and np.isfinite(result.du).all()
    )


def certify_group(score, state, commands, incumbent, propose, check_cancel):
    """Return exact replay of certified winner, else None for full fallback.

    Commands have already been deduplicated in reference order. A prior
    incumbent wins every tie. Preview invalidity (including terminal
    origins), malformed proposal, unavailable certificate or invalid
    winner all require whole-group replay. A loser with invalid backward
    derivative cannot beat a valid winner, so no loser adjoint is required.
    """
    composition = getattr(score, "composition", None)
    if composition is None or not commands:
        return None
    pairs, bounds = [], []
    for command in commands:
        check_cancel()
        parts = composition(state, command)
        if parts is None:
            return None
        interval = composition_interval(parts.stage, parts.tail)
        if interval is None:
            return None
        pairs.append((parts.stage, parts.tail))
        bounds.append(interval)
    check_cancel()
    try:
        index = propose(np.asarray(pairs, dtype=np.float32), incumbent.value if incumbent else None)
    except CancelledError:
        raise
    except (ArithmeticError, ValueError, TypeError, RuntimeError):
        return None
    check_cancel()
    if type(index) is not int or not -1 <= index < len(commands):
        return None
    if index == -1:
        if incumbent is not None and all(incumbent.value <= lower for lower, _ in bounds):
            return CertifiedChoice(-1, incumbent)
        return None
    # Exact reference score of the candidate, including validity/adjoint.
    result = score(state, commands[index])
    if not valid_score(result, state, commands[index]):
        return None
    lower, upper = bounds[index]
    if not lower <= result.value <= upper:
        return None
    if incumbent is not None and not result.value < incumbent.value:
        return None
    for j, (other_lower, _) in enumerate(bounds):
        if j < index and not result.value < other_lower:
            return None
        if j > index and not result.value <= other_lower:
            return None
    return CertifiedChoice(index, result)
