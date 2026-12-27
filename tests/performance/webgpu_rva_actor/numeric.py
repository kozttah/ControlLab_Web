"""F9 independent verifier of actual resident R2 epoch witness bytes.

No GPU oracle is called here, and none of the follow-on numbers are fed into
the training Worker. Inputs are reconstructed by independent stock CPU teacher
and exact stock RNG data. Audit bytes are bounded and deleted by the caller.
On failure only labels and numeric aggregates may appear, no private arrays.
"""

from __future__ import annotations

import hashlib
import math

import numpy as np

N, B, P, K, W = 1534, 64, 338, 24, 16
ROW, CELL = 36, 7 * P + 8
PACK_WORDS = 4 * P + W
AUDIT_WORDS = N * ROW + K * CELL
ATOL, RTOL = 1e-5, 1e-4
SHAPES = ((6, 14), (14,), (14, 14), (14,), (14, 2), (2,))


class GateError(ValueError):
    """Typed audit rejection without raw numeric data."""

    def __init__(self, label, metrics=None):
        super().__init__(label)
        self.metrics = metrics


def need(ok, label):
    if not bool(ok):
        raise GateError(label)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def bits(a):
    return np.asarray(a, dtype="<f4", order="C").view("<u4")


def array(v, shape, dtype, label):
    need(
        type(v) is np.ndarray
        and v.shape == shape
        and v.dtype == np.dtype(dtype)
        and v.flags.c_contiguous,
        label + "_shape",
    )
    need(np.isfinite(v).all(), label + "_finite")
    return v


def words(v, n, label):
    need(type(v) is bytes and len(v) == n * 4, label + "_length")
    return np.frombuffer(v, dtype="<u4")


def unflat(flat):
    need(flat.shape == (P,), "parameter_count")
    at, arrays = 0, []
    for shape in SHAPES:
        n = math.prod(shape)
        arrays.append(flat[at : at + n].reshape(shape))
        at += n
    need(at == P, "parameter_layout")
    return arrays


def flatten(arrays):
    return np.concatenate([x.ravel(order="C") for x in arrays])


def direct(x, u, prior, clock, *, dtype):
    """Independent matrix formulas, not F6 ordered-dense/VJP/Adam code."""
    xx, targets = (a.astype(dtype, order="C") for a in (x, u))
    p, m, v = (unflat(prior[i * P : (i + 1) * P].astype(dtype, order="C")) for i in range(3))
    w0, b0, w1, b1, w2, b2 = p
    h = xx @ w0 + b0
    hh = np.maximum(h, 0)
    z = hh @ w1 + b1
    zz = np.maximum(z, 0)
    y = np.tanh(zz @ w2 + b2)
    err = y - targets
    per_row = np.mean(err * err, axis=1)
    loss = np.mean(per_row)
    d2 = (2 * err / dtype.type(err.size)) * (1 - y * y)
    d1 = (d2 @ w2.T) * (z > 0)
    d0 = (d1 @ w1.T) * (h > 0)
    g = (
        xx.T @ d0,
        d0.sum(axis=0),
        hh.T @ d1,
        d1.sum(axis=0),
        zz.T @ d2,
        d2.sum(axis=0),
    )
    nonzero = int(any(np.any(a) for a in g))
    next_clock = clock + nonzero
    if nonzero:
        mm = [0.9 * a + 0.1 * b for a, b in zip(m, g, strict=True)]
        vv = [0.999 * a + 0.001 * b * b for a, b in zip(v, g, strict=True)]
        pp = [
            a - 0.001 * (b / (1 - 0.9**next_clock)) / (np.sqrt(c / (1 - 0.999**next_clock)) + 1e-8)
            for a, b, c in zip(p, mm, vv, strict=True)
        ]
    else:
        pp, mm, vv = p, m, v
    return {
        "y": y,
        "h": h,
        "z": z,
        "row_loss": per_row,
        "loss": loss,
        "gradient": flatten(g),
        "post": flatten((*pp, *mm, *vv)),
        "clock": next_clock,
        "nonzero": nonzero,
    }


def close(actual, expected, label, stats):
    a, b = np.asarray(actual, dtype="<f8"), np.asarray(expected, dtype="<f8")
    need(a.shape == b.shape, label + "_shape")
    need(np.isfinite(a).all() and np.isfinite(b).all(), label + "_finite")
    error = np.abs(a - b)
    denom = np.maximum(np.abs(b), ATOL)
    limit = ATOL + RTOL * np.abs(b)
    ans = {
        "max_abs": float(np.max(error, initial=0)),
        "rel95": float(np.percentile(error / denom, 95)) if error.size else 0.0,
    }
    slot = stats.setdefault(label, {"max_abs": 0.0, "rel95": 0.0})
    for k, val in ans.items():
        slot[k] = max(slot[k], val)
    if not np.all(error <= limit):
        raise GateError(label + "_tolerance", ans)


def _flags(h):
    return np.sum((h > 0).astype("<u4") * (1 << np.arange(14, dtype="<u4")), axis=1, dtype="<u4")


def verify_epoch(raw_states, raw_actions, raw_scores, order, prior, pack, audit, *, epoch):
    """Validate one real audit epoch, exact native LE bytes and own prior state.

    prior is 3P native f32 bits from initial payload / preceding commit, and
    all source arrays are independently reconstructed original raw64 values.
    No result from F6 actor_r_snapshot_oracles is used as the expected values.
    """
    need(type(epoch) is int and epoch in (1, 2), "epoch")
    x = array(raw_states, (N, 6), "<f8", "teacher_x")
    u = array(raw_actions, (N, 2), "<f8", "teacher_u")
    q = array(raw_scores, (N,), "<f8", "teacher_q")
    idx = array(order, (N,), "<u4", "order")
    need(np.array_equal(np.sort(idx), np.arange(N, dtype="<u4")), "order_permutation")
    need(
        np.max(abs(x)) <= 1 and np.max(abs(u)) <= 1 and np.all((q >= 0) & (q <= 1)),
        "bounds",
    )
    prior_bits = words(prior, 3 * P, "prior")
    pbits, abits = words(pack, PACK_WORDS, "pack"), words(audit, AUDIT_WORDS, "audit")
    pr = pbits[4 * P :]
    pf = pbits.view("<f4")
    start_clock = (epoch - 1) * K
    # Natural stock Q01 R2 all48 nonzero independently witnessed.
    need(
        np.array_equal(pr[:8], [N, N, start_clock + K, start_clock, 0, K, K, 0])
        and int(pr[11]) <= 28 * N
        and pr[12] == pr[15] == 0,
        "pack_progress",
    )
    need(
        np.isfinite(pf[: 4 * P]).all() and np.all(pf[2 * P : 3 * P] >= 0),
        "pack_finite_variance",
    )
    rows = abits[: N * ROW].reshape(N, ROW)
    fs = rows.view("<f4")
    need(np.array_equal(rows[:, 0], idx), "native_row_order")
    need(np.array_equal(rows[:, 7], bits(q[idx])), "teacher_score_bits")
    actual_y, h, z = fs[:, 1:3], fs[:, 8:22], fs[:, 22:36]
    need(
        np.isfinite(fs[:, [1, 2, 5, 6, 7]]).all() and np.isfinite(h).all() and np.isfinite(z).all(),
        "row_finite",
    )
    need(np.max(abs(actual_y)) <= 1 and np.all(fs[:, 6] >= 0), "row_bounds")
    need(
        np.array_equal(rows[:, 3], _flags(h)) and np.array_equal(rows[:, 4], _flags(z)),
        "native_masks",
    )
    native_margin = np.minimum(np.min(np.abs(h), axis=1), np.min(np.abs(z), axis=1))
    need(np.array_equal(bits(native_margin), rows[:, 5]), "row_margin_bits")
    near = int(
        np.count_nonzero(np.abs(h) <= np.float32(1e-4))
        + np.count_nonzero(np.abs(z) <= np.float32(1e-4))
    )
    need(pr[11] == near, "epoch_near_count")
    need(bits(np.array([native_margin.min()]))[0] == pr[10], "epoch_min_margin_bits")
    reference = {
        k: {"sign_disagreements": 0, "sign_far_disagreements": 0}
        for k in ("raw64", "represented64", "ordered32")
    }
    stats = {}
    loss_sum, norm_sum = 0.0, 0.0
    previous = prior_bits
    last_gradient = None
    for b in range(K):
        at, end = b * B, min((b + 1) * B, N)
        n = end - at
        cell = abits[N * ROW + b * CELL : N * ROW + (b + 1) * CELL]
        pre = cell[8 : 8 + 3 * P]
        post = cell[8 + 3 * P : 8 + 6 * P]
        gradbits = cell[8 + 6 * P :]
        grad = gradbits.view("<f4")
        need(np.array_equal(pre, previous), "batch_pre_state")
        need(
            np.array_equal(
                cell[[0, 1, 2, 3, 4, 7]],
                [start_clock + b, start_clock + b + 1, n, at, 1, 0],
            ),
            "batch_clock_count_status",
        )
        need(np.isfinite(grad).all() and np.any(grad != 0), "actual_nonzero_gradient")
        p_after = post.view("<f4")
        need(
            np.isfinite(p_after).all() and np.all(p_after[2 * P :] >= 0),
            "actual_post_state",
        )
        batch_x, batch_u = x[idx[at:end]], u[idx[at:end]]
        native_loss, native_norm = cell.view("<f4")[5:7]
        need(
            np.isfinite(native_loss)
            and np.isfinite(native_norm)
            and native_loss >= 0
            and native_norm >= 0,
            "batch_loss_norm",
        )
        close(native_norm, np.linalg.norm(grad.astype("<f8")), "actual_grad_norm", stats)
        close(
            native_loss,
            np.mean(fs[at:end, 6].astype("<f8")),
            "actual_batch_loss",
            stats,
        )
        close(
            fs[at:end, 6],
            np.mean(
                (actual_y[at:end].astype("<f8") - batch_u.astype("<f4").astype("<f8")) ** 2,
                axis=1,
            ),
            "actual_row_loss",
            stats,
        )
        for name, xx, uu, dtype in (
            ("raw64", batch_x, batch_u, np.dtype("<f8")),
            (
                "represented64",
                batch_x.astype("<f4"),
                batch_u.astype("<f4"),
                np.dtype("<f8"),
            ),
            (
                "ordered32",
                batch_x.astype("<f4"),
                batch_u.astype("<f4"),
                np.dtype("<f4"),
            ),
        ):
            ref = direct(xx, uu, pre.view("<f4"), start_clock + b, dtype=dtype)
            need(
                ref["nonzero"] == 1 and ref["clock"] == start_clock + b + 1,
                name + "_clock",
            )
            for label, actual, want in (
                ("y", actual_y[at:end], ref["y"]),
                ("h", h[at:end], ref["h"]),
                ("z", z[at:end], ref["z"]),
                ("row_loss", fs[at:end, 6], ref["row_loss"]),
                ("loss", native_loss, ref["loss"]),
                ("gradient", grad, ref["gradient"]),
                ("p", p_after[:P], ref["post"][:P]),
                ("m", p_after[P : 2 * P], ref["post"][P : 2 * P]),
                ("v", p_after[2 * P :], ref["post"][2 * P :]),
            ):
                close(actual, want, name + "_" + label, stats)
            for actual, want in ((h[at:end], ref["h"]), (z[at:end], ref["z"])):
                mismatch = (actual > 0) != (want > 0)
                far = mismatch & (np.maximum(abs(actual), abs(want)) > 1e-4)
                reference[name]["sign_disagreements"] += int(mismatch.sum())
                reference[name]["sign_far_disagreements"] += int(far.sum())
                need(not np.any(far), name + "_mask_far")
                # Near-zero disagreements explicitly reported; no exclusion from
                # any of the above action/loss/gradient/Adam comparisons.
        loss_sum += float(native_loss) * n / N
        norm_sum += float(native_norm) * n / N
        previous, last_gradient = post, gradbits
    need(np.array_equal(previous, pbits[: 3 * P]), "epoch_final_pack")
    need(np.array_equal(last_gradient, pbits[3 * P : 4 * P]), "epoch_last_gradient")
    need(pr[13] == cell[5] and pr[14] == cell[6], "epoch_last_loss_norm_bits")
    close(pf[4 * P + 8], loss_sum, "epoch_loss", stats)
    close(pf[4 * P + 9], norm_sum, "epoch_norm", stats)
    return {
        "epoch": epoch,
        "clock": int(pr[2]),
        "rows": N,
        "batches": K,
        "loss": float(pf[4 * P + 8]),
        "gradient_norm": float(pf[4 * P + 9]),
        "near_kinks": near,
        "min_margin": float(native_margin.min()),
        "pack_sha256": sha(pack),
        "audit_sha256": sha(audit),
        "metrics": stats,
        "reference_masks": reference,
    }
