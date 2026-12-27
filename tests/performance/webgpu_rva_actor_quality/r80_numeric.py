"""Independent streaming R80 audit, derived from the accepted R2 F9 verifier.

No training feedback: one epoch is validated against its own actual prior state.
The independently written dense/Adam matrix formula is reused byte-exact.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
R2_PATH = ROOT / "tests/performance/webgpu_rva_actor/numeric.py"
SPEC = importlib.util.spec_from_file_location("_f9_r80_r2", R2_PATH)
assert SPEC and SPEC.loader
r2 = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(r2)

P, B, K, ROW, CELL, PACK_WORDS = r2.P, r2.B, r2.K, r2.ROW, r2.CELL, r2.PACK_WORDS
need, sha, close, bits = r2.need, r2.sha, r2.close, r2.bits


def initial(seed, rows):
    """Independently regenerate stock initialization and one order at a time."""
    need(type(seed) is int and seed in (0, 9, 17, 7, 23, 41), "seed")
    need(rows == (1534 if seed in (0, 17, 7) else 1535), "rows")
    rng = np.random.default_rng(np.random.SeedSequence(seed).spawn(2)[1])
    p = []
    sizes = (6, 14, 14, 2)
    for a, b in zip(sizes[:-1], sizes[1:], strict=True):
        p.extend((rng.normal(0, np.sqrt(2 / (a + b)), (a, b)), np.zeros(b)))
    p64 = np.concatenate([x.ravel() for x in p]).astype("<f8")
    net64 = np.concatenate((p64, np.zeros(2 * len(p64), dtype="<f8")))
    need(len(net64) == 3 * P, "network_initial")
    return net64, net64.astype("<f4").tobytes(), rng


def compact_reference(states64, rows, params, moments, variances, count):
    need(
        states64.shape == (1536, 6)
        and states64.dtype == np.dtype("<f8")
        and np.isfinite(states64).all(),
        "raw_split",
    )
    need(
        rows.shape == (1536, 24)
        and rows.dtype == np.dtype("<f4")
        and np.isfinite(rows).all()
        and np.isin(rows[:, 1], (0, 1)).all(),
        "actual_teacher_rows",
    )
    ids = np.flatnonzero(rows[:, 1] == 1).astype("<u4")
    need(ids.shape == (count,) and count in (1534, 1535), "actual_active")
    x = np.ascontiguousarray(states64[ids], dtype="<f8")
    u = np.ascontiguousarray(rows[ids, 21:23].astype("<f8"))
    q = np.ascontiguousarray(rows[ids, 0].astype("<f8"))
    need(
        np.max(abs(x)) <= 1 and np.max(abs(u)) <= 1 and np.all((q >= 0) & (q <= 1)),
        "compact_bounds",
    )
    teacher = (
        np.column_stack((x.astype("<f4"), u.astype("<f4"), q.astype("<f4"))).astype("<f4").tobytes()
    )
    network = b"".join(
        np.asarray(a, dtype="<f4", order="C").tobytes()
        for group in (params, moments, variances)
        for a in group
    )
    need(len(network) == 3876 and len(teacher) == 36 * count, "network_teacher_size")
    status = np.asarray([1536, count, count, 323, 969, 0, 1536 - count, 0], dtype="<u4").tobytes()
    witness = teacher + ids.tobytes() + network + network[:1292] + status
    need(len(witness) == 40 * count + 5200, "witness_size")
    return dict(x=x, u=u, q=q, ids=ids, teacher=teacher, network=network, witness=witness)


def verify_epoch(reference, order, prior, pack, audit, *, epoch, prior_clock):
    """Validate every actual Adam transition and preserve zero-gradient semantics."""
    n = len(reference["x"])
    need(
        n in (1534, 1535)
        and type(epoch) is int
        and 1 <= epoch <= 80
        and type(prior_clock) is int
        and 0 <= prior_clock <= (epoch - 1) * K,
        "epoch_clock",
    )
    x, u, q = (
        r2.array(reference[name], (n, d) if d else (n,), "<f8", name)
        for name, d in (("x", 6), ("u", 2), ("q", 0))
    )
    idx = r2.array(order, (n,), "<u4", "order")
    need(np.array_equal(np.sort(idx), np.arange(n, dtype="<u4")), "order_perm")
    prev = r2.words(prior, 3 * P, "prior")
    pbits = r2.words(pack, PACK_WORDS, "pack")
    pt, pf = pbits[4 * P :], pbits.view("<f4")
    need(
        np.array_equal(pt[[0, 1, 3, 4, 5, 12, 15]], [n, n, prior_clock, 0, K, 0, 0])
        and int(pt[6]) + int(pt[7]) == K
        and int(pt[2]) == prior_clock + int(pt[6])
        and int(pt[2]) <= epoch * K,
        "pack_progress",
    )
    need(
        np.isfinite(pf[: 4 * P]).all()
        and np.all(pf[2 * P : 3 * P] >= 0)
        and np.isfinite(pf[4 * P + np.array([8, 9, 10, 13, 14])]).all(),
        "pack_finite",
    )
    if audit is None:
        return dict(
            epoch=epoch,
            clock=int(pt[2]),
            updates=int(pt[6]),
            skipped=int(pt[7]),
            loss=float(pf[4 * P + 8]),
            pack_sha256=sha(pack),
            network_sha256=sha(pack[: 12 * P]),
            science=None,
        )
    abits = r2.words(audit, n * ROW + K * CELL, "audit")
    rows = abits[: n * ROW].reshape(n, ROW)
    fs = rows.view("<f4")
    need(
        np.array_equal(rows[:, 0], idx) and np.array_equal(rows[:, 7], bits(q[idx])),
        "actual_rows_and_teacher",
    )
    y, h, z = fs[:, 1:3], fs[:, 8:22], fs[:, 22:36]
    need(
        np.isfinite(fs[:, [1, 2, 5, 6, 7]]).all()
        and np.isfinite(h).all()
        and np.isfinite(z).all()
        and np.max(abs(y)) <= 1
        and np.all(fs[:, 6] >= 0),
        "row_finite_bounds",
    )
    need(
        np.array_equal(rows[:, 3], r2._flags(h)) and np.array_equal(rows[:, 4], r2._flags(z)),
        "native_masks",
    )
    margin = np.minimum(np.min(abs(h), axis=1), np.min(abs(z), axis=1))
    near = int(
        np.count_nonzero(abs(h) <= np.float32(1e-4)) + np.count_nonzero(abs(z) <= np.float32(1e-4))
    )
    need(
        np.array_equal(bits(margin), rows[:, 5])
        and pt[11] == near
        and bits(np.array([margin.min()]))[0] == pt[10],
        "margin",
    )
    stats = {}
    masks = {
        k: dict(sign_disagreements=0, sign_far_disagreements=0)
        for k in ("raw64", "represented64", "ordered32")
    }
    clock = prior_clock
    losses = norms = 0.0
    last_gradient = None
    for b in range(K):
        at, end = b * B, min((b + 1) * B, n)
        size = end - at
        cell = abits[n * ROW + b * CELL : n * ROW + (b + 1) * CELL]
        pre, post, gradbits = cell[8 : 8 + 3 * P], cell[8 + 3 * P : 8 + 6 * P], cell[8 + 6 * P :]
        grad = gradbits.view("<f4")
        nonzero = int(np.any(grad != 0))
        need(
            np.isfinite(grad).all()
            and np.array_equal(pre, prev)
            and np.array_equal(
                cell[[0, 1, 2, 3, 4, 7]], [clock, clock + nonzero, size, at, nonzero, 0]
            ),
            "batch_clock_state",
        )
        after = post.view("<f4")
        need(np.isfinite(after).all() and np.all(after[2 * P :] >= 0), "post_finite")
        if not nonzero:
            need(np.array_equal(pre, post), "zero_must_preserve_network")
        bx, bu = x[idx[at:end]], u[idx[at:end]]
        loss, norm = cell.view("<f4")[5:7]
        need(np.isfinite(loss) and np.isfinite(norm) and loss >= 0 and norm >= 0, "loss_norm")
        close(norm, np.linalg.norm(grad.astype("<f8")), "actual_grad_norm", stats)
        close(loss, np.mean(fs[at:end, 6].astype("<f8")), "actual_batch_loss", stats)
        close(
            fs[at:end, 6],
            np.mean((y[at:end].astype("<f8") - bu.astype("<f4").astype("<f8")) ** 2, axis=1),
            "actual_row_loss",
            stats,
        )
        for name, xx, uu, dtype in (
            ("raw64", bx, bu, np.dtype("<f8")),
            ("represented64", bx.astype("<f4"), bu.astype("<f4"), np.dtype("<f8")),
            ("ordered32", bx.astype("<f4"), bu.astype("<f4"), np.dtype("<f4")),
        ):
            ref = r2.direct(xx, uu, pre.view("<f4"), clock, dtype=dtype)
            need(ref["nonzero"] == nonzero and ref["clock"] == clock + nonzero, name + "_clock")
            for label, actual, want in (
                ("y", y[at:end], ref["y"]),
                ("h", h[at:end], ref["h"]),
                ("z", z[at:end], ref["z"]),
                ("row_loss", fs[at:end, 6], ref["row_loss"]),
                ("loss", loss, ref["loss"]),
                ("grad", grad, ref["gradient"]),
                ("p", after[:P], ref["post"][:P]),
                ("m", after[P : 2 * P], ref["post"][P : 2 * P]),
                ("v", after[2 * P :], ref["post"][2 * P :]),
            ):
                close(actual, want, name + "_" + label, stats)
            for a, w in ((h[at:end], ref["h"]), (z[at:end], ref["z"])):
                mismatch = (a > 0) != (w > 0)
                far = mismatch & (np.maximum(abs(a), abs(w)) > 1e-4)
                masks[name]["sign_disagreements"] += int(mismatch.sum())
                masks[name]["sign_far_disagreements"] += int(far.sum())
                need(not np.any(far), name + "_mask_far")
        losses += float(loss) * size / n
        norms += float(norm) * size / n
        prev, last_gradient = post, gradbits
        clock += nonzero
    need(
        clock == int(pt[2])
        and np.array_equal(prev, pbits[: 3 * P])
        and np.array_equal(last_gradient, pbits[3 * P : 4 * P])
        and pt[13] == cell[5]
        and pt[14] == cell[6],
        "final_epoch_pack",
    )
    close(pf[4 * P + 8], losses, "epoch_loss", stats)
    close(pf[4 * P + 9], norms, "epoch_norm", stats)
    return dict(
        epoch=epoch,
        clock=clock,
        updates=clock - prior_clock,
        skipped=K - (clock - prior_clock),
        loss=float(pf[4 * P + 8]),
        pack_sha256=sha(pack),
        network_sha256=sha(pack[: 12 * P]),
        science=dict(
            metrics=stats,
            masks=masks,
            near_kinks=near,
            min_margin=float(margin.min()),
            audit_sha256=sha(audit),
        ),
    )
