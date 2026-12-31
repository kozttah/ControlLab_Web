"""Prospective private C-only reference eligibility; no GPU decision is changed."""

from fractions import Fraction as Q

import numpy as np

from control_lab.optimization.optimal_control.webgpu_rvi_selective_precision import (
    masked_evaluate,
)

CAP = Q(1, 10000)
NAMES = ("A_B", "A_T", "A_O")


class Ineligible(ValueError):
    """Insufficient reference evidence, rather than a kernel mismatch."""


def require(condition, label):
    if not condition:
        raise Ineligible(label)


def rational(x):
    require(np.isfinite(x), "a7_nonfinite")
    return Q(float(x))


def normal(value, dtype):
    q = rational(value)
    require(q == 0 or abs(q) >= Q(float(np.finfo(dtype).tiny)), "a7_subnormal")
    return q


def check_round(exact, rounded, dtype):
    q = normal(rounded, dtype)
    tiny = Q(float(np.finfo(dtype).tiny))
    unit = Q(1, 2 ** (np.finfo(dtype).nmant + 1))
    require(exact == 0 or tiny <= abs(exact) <= Q(float(np.finfo(dtype).max)), "a7_range")
    require(abs(exact - q) <= unit * abs(exact), "a7_rounding")
    return q


def op(a, b, dtype, action):
    qa, qb = normal(a, dtype), normal(b, dtype)
    if action == "div":
        require(qb != 0, "a7_division")
        exact, actual = qa / qb, dtype(a / b)
    elif action == "sub":
        exact, actual = qa - qb, dtype(a - b)
    elif action == "mul":
        exact, actual = qa * qb, dtype(a * b)
    else:
        require(action == "add", "a7_operation")
        exact, actual = qa + qb, dtype(a + b)
    check_round(exact, actual, dtype)
    return actual


def dense(a, w, b, dtype):
    out = []
    for j in range(len(b)):
        s = b[j]
        normal(s, dtype)
        for i in range(len(a)):
            t = op(a[i], w[i, j], dtype, "mul")
            s = op(s, t, dtype, "add")
        out.append(s)
    return np.asarray(out, dtype=dtype)


def exact_dense(a, w, b):
    return [
        rational(b[j]) + sum((a[i] * rational(w[i, j]) for i in range(len(a))), Q())
        for j in range(len(b))
    ]


def abs_weight(a, w):
    return [
        sum((a[i] * abs(rational(w[i, j])) for i in range(len(a))), Q()) for j in range(w.shape[1])
    ]


def round_bound(a, w, b, dtype):
    u = Q(1, 2 ** (np.finfo(dtype).nmant + 1))
    m = 2 * len(a)
    gamma = m * u / (1 - m * u)
    return [
        gamma
        * (
            abs(rational(b[j]))
            + sum((abs(rational(a[i]) * rational(w[i, j])) for i in range(len(a))), Q())
        )
        for j in range(len(b))
    ]


def replay(model, endpoint, h, k):
    dtype = endpoint.dtype.type
    require(dtype in (np.float32, np.float64), "a7_dtype")
    w0, b0, w1, b1, _, _ = model["params"]
    require(w0.shape == (6, 14) and w1.shape == (14, 14), "a7_shape")
    require(
        all(a.dtype.type is dtype for a in (w0, b0, w1, b1, model["center"], model["scale"], h, k)),
        "a7_dtype",
    )
    z, zhat = [], []
    for y, c, s in zip(endpoint, model["center"], model["scale"], strict=True):
        require(s > 0, "a7_scale")
        z.append((rational(y) - rational(c)) / rational(s))
        zhat.append(op(op(y, c, dtype, "sub"), s, dtype, "div"))
    zhat = np.asarray(zhat, dtype=dtype)
    hp = dense(zhat, w0, b0, dtype)
    active = np.maximum(dtype(0), hp)
    kp = dense(active, w1, b1, dtype)
    require(np.array_equal(hp, h) and np.array_equal(kp, k), "a7_dense_replay")
    return z, zhat, hp, kp


def centre(model, z):
    w0, b0, w1, b1, _, _ = model["params"]
    h = exact_dense(z, w0, b0)
    k = exact_dense([max(Q(), q) for q in h], w1, b1)
    return h + k


def envelope(model, replayed, central_z, central):
    z, zhat, h, k = replayed
    dtype = zhat.dtype.type
    w0, b0, w1, b1, _, _ = model["params"]
    dz = [abs(a - b) + abs(rational(c) - a) for a, b, c in zip(z, central_z, zhat, strict=True)]
    e1 = [a + b for a, b in zip(abs_weight(dz, w0), round_bound(zhat, w0, b0, dtype), strict=True)]
    e2 = [
        a + b
        for a, b in zip(
            abs_weight(e1, w1),
            round_bound(np.maximum(dtype(0), h), w1, b1, dtype),
            strict=True,
        )
    ]
    error = e1 + e2
    observed = [rational(v) for v in np.r_[h, k]]
    require(
        all(abs(v - c) <= e for v, c, e in zip(observed, central, error, strict=True)),
        "a7_inclusion",
    )
    return error


def classify(c, ea, ev, a, v):
    """Both values must already have individually valid enclosures."""
    require(ea >= 0 and ev >= 0 and abs(a - c) <= ea and abs(v - c) <= ev, "a7_inclusion")
    require((a > 0) != (v > 0), "a7_not_discrepant")
    require(c != 0, "a7_exact_kink")
    radius = max(ea, ev)
    require(abs(c) <= radius, "a7_zero_outside")
    require(2 * radius <= CAP and abs(a) <= CAP and abs(v) <= CAP, "a7_wide")
    return radius


def new_summary():
    return {
        "batches_verified": 0,
        "counts": dict.fromkeys(NAMES, 0),
        "certified": dict.fromkeys(NAMES[:2], 0),
        "max_width": dict.fromkeys(NAMES[:2], 0.0),
        "max_observed_margin": dict.fromkeys(NAMES, 0.0),
        "first": {},
        "failure": None,
    }


def record(summary, name, idx, a, b, identity, epoch, batch):
    summary["counts"][name] += 1
    summary["max_observed_margin"][name] = max(
        summary["max_observed_margin"][name], abs(float(a)), abs(float(b))
    )
    summary["first"].setdefault(
        name,
        {
            "epoch": epoch,
            "batch": batch,
            "origin": int(identity[0]),
            "step": int(identity[1]),
            "layer": 0 if idx < 14 else 1,
            "unit": idx % 14,
        },
    )


def verify(models, inputs, expected, identity, summary, epoch, batch):
    """Only reference signs; never use GPU activations, never choose masks."""
    raw, rep, ordered = models
    all_models = (raw, rep, ordered, raw)
    require(
        all(
            np.array_equal(raw["params"][i], m["params"][i].astype(np.float64))
            for m in all_models
            for i in range(6)
        )
        and all(np.array_equal(a, a.astype(np.float32).astype(np.float64)) for a in raw["params"]),
        "a7_critic_bits",
    )
    data = [masked_evaluate(m, x, u) for m, (x, u) in zip(all_models, inputs, strict=True)]
    for d in data:
        require(np.all(d["valid"] & ~d["terminal"]), "a7_branch")
    vals = [np.column_stack((d["hidden_h"], d["hidden_k"])) for d in data]
    require(
        all(np.isfinite(z).all() for z in vals)
        and all(
            np.array_equal(vals[i], witness) for i, witness in zip((0, 1, 3), expected, strict=True)
        ),
        "a7_reference_replay",
    )
    diff = [(vals[0] > 0) != (vals[i] > 0) for i in (1, 3, 2)]
    # Count all signs, but rational work only for discrepant A/B or A/T rows.
    for name, ds, i in zip(NAMES, diff, (1, 3, 2), strict=True):
        for row, col in np.argwhere(ds):
            record(
                summary,
                name,
                int(col),
                vals[0][row, col],
                vals[i][row, col],
                identity[row],
                epoch,
                batch,
            )
    for row in np.flatnonzero(np.any(diff[0] | diff[1], axis=1)):
        active_comparisons = [i for i in range(2) if np.any(diff[i][row])]
        a_replay = replay(
            raw, data[0]["y"][row], *[data[0][q][row] for q in ("hidden_h", "hidden_k")]
        )
        c = centre(raw, a_replay[0])
        ea = envelope(raw, a_replay, a_replay[0], c)
        ro = replay(
            ordered,
            data[2]["y"][row],
            *[data[2][q][row] for q in ("hidden_h", "hidden_k")],
        )
        envelope(ordered, ro, a_replay[0], c)  # diagnostic only, not in pair bounds
        for d_idx in active_comparisons:
            i = (1, 3)[d_idx]
            rv = replay(
                all_models[i],
                data[i]["y"][row],
                *[data[i][q][row] for q in ("hidden_h", "hidden_k")],
            )
            ev = envelope(all_models[i], rv, a_replay[0], c)
            name = NAMES[d_idx]
            for col in np.flatnonzero(diff[d_idx][row]):
                radius = classify(
                    c[col],
                    ea[col],
                    ev[col],
                    rational(vals[0][row, col]),
                    rational(vals[i][row, col]),
                )
                summary["certified"][name] += 1
                summary["max_width"][name] = max(summary["max_width"][name], float(2 * radius))
