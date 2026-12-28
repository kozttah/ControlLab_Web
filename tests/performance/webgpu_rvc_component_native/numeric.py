"""Independent physical trajectories, detached local C and finite diagnostics."""

from __future__ import annotations

import base64
import numpy as np
from fixtures import refs, flat, discrete, sha
from control_lab.optimization.optimal_control.webgpu_rva_c_reference import c_detached_term, c_batch
from control_lab.optimization.optimal_control.webgpu_rva_rb_reference import (
    hold_scores,
    _forward,
    _vjp,
)
from control_lab.optimization.optimal_control.webgpu_rvi_selective_precision import (
    masked_evaluate,
    represented64,
)
from control_lab.optimization.optimal_control.actor_loss_terms import (
    one_step_terms,
    visited_states,
    combine,
)
from control_lab.optimization.optimal_control.meshless_gpi import Network, _network_from_weights
from control_lab.optimization.optimal_control.meshless_model import MeshlessModel
from control_lab.optimization.optimal_control.reverse_objective import adjoint_problem_score

TOL64 = dict(atol=1e-10, rtol=1e-8)
TOL32 = dict(atol=1e-5, rtol=1e-4)
# Fixed layout, independent of TS implementation.
P = 338
BLOCK = 207716
AUDIT = 2 * BLOCK * 4
RAW = 86016 + 272 + 224 + 5408 + 4056 + AUDIT + 6144 + 25600


class GateError(ValueError):
    pass


def need(ok, label):
    if not bool(ok):
        raise GateError(label)


def equal(a, b, label):
    need(np.array_equal(a, b), label)


def close(a, b, label, tol=TOL32):
    need(
        np.shape(a) == np.shape(b)
        and np.all(np.isfinite(a))
        and np.all(np.isfinite(b))
        and np.allclose(a, b, **tol),
        label,
    )


def mask(w):
    need(w == int(w) and 0 <= w < 16384, "mask_word")
    return (int(w) & (1 << np.arange(14))) != 0


def stock(c):
    x = c["x"][c["order"]]
    p = tuple(a.astype("<f8") for a in c["p"])
    cp = c["raw"]["params"]
    model = MeshlessModel.from_problem(c["problem"])
    actor = Network(6, 2, np.random.default_rng(0), True, hidden_layers=(14, 14))
    actor.params = [a.copy() for a in p]
    critic = _network_from_weights(
        c["problem"],
        model,
        "critic",
        dict(weights=[a.tolist() for a in cp[::2]], biases=[a.tolist() for a in cp[1::2]]),
    )
    objective = adjoint_problem_score(c["problem"], model, critic, batched=False)
    v = refs(c)[0][3]
    expected = visited_states(c["problem"], model, actor, x, 16)
    close(v["states"], expected, "stock_visits", TOL64)
    if not len(expected):
        return dict(fd_components=0, fd_max_error=0.0, nonhinge=False, rb_terms=False)
    targets = c["targets"][c["order"]].astype("<f8")
    scores = c["scores"][c["order"]].astype("<f8")
    r = c_batch(c["raw"], x, targets, scores, p, "RBC")
    terms = one_step_terms(actor, model, objective, x, targets, scores, {"R", "B"})
    terms.update(one_step_terms(actor, model, objective, expected, None, None, {"C"}))
    grad, report = combine(terms, dict.fromkeys("RBC", 1.0), actor)
    for k in "RBC":
        close(flat(r["terms"][k]["grads"]), flat(terms[k].gradients), "stock_term_gradient", TOL64)
        close(r["terms"][k]["value"], report[k]["value"], "stock_term_value", TOL64)
    close(flat(r["grads"]), flat(grad), "stock_combined_gradient", TOL64)
    nonhinge = False
    fd_components = 0
    fd_max_error = 0.0
    if c["name"] == "asymmetric_RBC":
        alt = c_batch(c["raw"], x, targets, 1.0 - scores, p, "RBC")
        equal(flat(r["terms"]["C"]["grads"]), flat(alt["terms"]["C"]["grads"]), "nonhinge_gradient")
        equal(r["terms"]["C"]["value"], alt["terms"]["C"]["value"], "nonhinge_value")
        q = r["rb"]["hold"]["value"]
        # Synthetic scores deliberately bracket q, check strictly both signs.
        need(np.any(q - scores > 0) and np.any(q - scores < 0), "nonhinge_gap")
        nonhinge = True
        g = r["terms"]["C"]
        for j in (0, 1):
            hi = tuple(a.copy() for a in p)
            lo = tuple(a.copy() for a in p)
            hi[-1][j] += 1e-6
            lo[-1][j] -= 1e-6
            a = c_detached_term(c["raw"], expected, hi)
            b = c_detached_term(c["raw"], expected, lo)
            for k in ("h", "z"):
                equal(a[k] > 0, b[k] > 0, "fd_actor_mask")
            for k in ("valid", "terminal"):
                equal(a["hold"][k], b["hold"][k], "fd_branch")
            fd = (a["value"] - b["value"]) / 2e-6
            close(fd, g["grads"][-1][j], "fd_actor_channel", dict(atol=1e-8, rtol=1e-5))
            fd_components += 1
            fd_max_error = max(fd_max_error, abs(fd - g["grads"][-1][j]))
    return dict(
        fd_components=fd_components, fd_max_error=fd_max_error, nonhinge=nonhinge, rb_terms=True
    )


def compare(c, r):
    need(r["name"] == c["name"], "cell_identity")
    need(type(r["raw"]) is str and len(r["raw"]) <= ((RAW + 2) // 3) * 4, "readback_encoded_size")
    raw = base64.b64decode(r["raw"], validate=True)
    need(len(raw) == RAW and sha(raw) == r["raw_sha256"], "readback_hash")
    w = np.frombuffer(raw, "<u4")
    f = w.view("<f4")
    at = 21504
    slots = w[:at].reshape(64, 16, 21)
    ctl = w[at : at + 68]
    at += 68
    pr = w[at : at + 56]
    pf = pr.view("<f4")
    at += 56
    reduced = f[at : at + 4 * P]
    at += 4 * P
    net = f[at : at + 3 * P]
    at += 3 * P
    audit = w[at : at + AUDIT // 4]
    lastq = f[at + AUDIT // 4 : at + AUDIT // 4 + 64 * 24].reshape(64, 24)
    lastmeta = f[at + AUDIT // 4 + 64 * 24 :].reshape(64, 100)
    n = len(c["x"])
    rr = refs(c)
    v = rr[0][3]
    N = len(v["states"])
    codes = discrete(v, n)
    equal(ctl[:n], codes, "rollout_control")
    need(np.all(ctl[n:64] == 0) and ctl[64] == N, "rollout_count")
    got = []
    for j, code in enumerate(codes):
        k = int(code & 255)
        stop = int(code >> 8)
        need(np.all(slots[j, k:] == 0), "rollout_padding")
        for t in range(k):
            row = slots[j, t]
            s = stop if t == k - 1 else 0
            flag = 0 if s == 2 else 3 if s == 3 else 1
            equal(row[14:18], [j, t, s, flag], "rollout_identity_flags")
            if t:
                equal(row[:6], slots[j, t - 1, 6:12], "rollout_continuity")
            if s == 2:
                equal(row[:6], row[6:12], "rollout_invalid_sentinel")
            got.append(row)
    need(np.all(slots[n:] == 0), "rollout_tail")
    g = np.asarray(got, dtype="<u4").reshape(N, 21)
    gf = g.view("<f4")
    errors = {}
    for key, m, p, ref in rr:
        equal(discrete(ref, n), codes, "fixture_discrete")
        for lab, sl in (
            ("states", slice(0, 6)),
            ("successor", slice(6, 12)),
            ("commands", slice(12, 14)),
            ("domain_margin", 18),
            ("target_margin", 19),
            ("kink", 20),
        ):
            close(gf[:, sl], ref[lab], "rollout_" + lab)
        errors[key] = float(np.max(abs(gf[:, :6] - ref["states"]), initial=0))
    # No optimizer: whole p/m/v snapshot and counters are immutable even on refusal.
    equal(net.view("<u4"), c["net"].view("<u4"), "network_immutable")
    clock = 3 if c["name"] == "zero_moments" else 0
    need(
        pr[0] == n
        and pr[1] == 0
        and pr[2] == pr[3] == clock
        and np.all(pr[5:10] == 0)
        and pr[38] == (4 if c["name"].endswith("RBC") else 3),
        "clock_immutable",
    )
    need(np.all(reduced[: 3 * P] == 0) and np.all(pr[12:38] == 0) and pr[39] == 0, "untouched_RB")
    need(np.all(audit[: 64 * 168] == 0) and np.all(audit[BLOCK:] == 0), "audit_unowned")
    if N == 0:
        need(
            pr[4] == 256
            and np.all(ctl[65:] == 0)
            and np.all(reduced == 0)
            and np.all(audit == 0)
            and np.all(lastq == 0)
            and np.all(lastmeta == 0),
            "empty_refusal",
        )
        return dict(
            name=c["name"],
            visits=N,
            errors=errors,
            reason="empty",
            guard=0,
            ds_error=0.0,
            gradient_error=0.0,
        )
    if c["kind"] == "uncertain":
        # All 16 repeated guard witness states have uncertain DS; sticky error
        # stops before any completed accumulation or clock. Counter may be 1..16
        # (parallel lanes see the first sticky bit at nondeterministic order).
        need(
            pr[4] == 128 and 1 <= pr[51] <= N and np.all(reduced == 0) and ctl[67] == 0,
            "uncertain_refusal",
        )
        need(
            np.all(lastmeta[:N, 0] == 4)
            and np.all(lastq[:N, 23] == 1)
            and np.all(lastq[:N, 0] == 1)
            and np.all(lastq[:N, 1:3] == 0)
            and np.all(lastq[:N, 3] == 1)
            and np.all(lastq[:N, 10:18] == 0),
            "uncertain_native_sentinel",
        )
        equal(lastq[:N, 4:10], gf[:, :6], "uncertain_native_state")
        equal(lastq[:N, 21:23], gf[:, 12:14], "uncertain_native_action")
        return dict(
            name=c["name"],
            visits=N,
            errors=errors,
            reason="numerically_uncertain",
            guard=int(pr[51]),
            ds_error=0.0,
            gradient_error=0.0,
        )
    need(
        pr[4] == 0
        and ctl[65] == 16
        and ctl[67] == N
        and pr[44] == pr[45] == pr[46] == pr[47] == N
        and pr[51] == 0,
        "c_complete",
    )
    counts = [int(np.sum((codes >> 8) == s)) for s in range(1, 5)]
    equal(pr[52:56], counts, "stop_partition")
    visits = audit[64 * 168 : 64 * 168 + N * 189].reshape(N, 189)
    equal(visits[:, :21], g, "audit_rollout")
    need(np.all(audit[64 * 168 + N * 189 : BLOCK] == 0), "audit_padding")
    a = visits[:, 21:]
    af = a.view("<f4")
    q = af[:, 42:66]
    meta = af[:, 66:166]
    need(
        np.all(np.isfinite(af)) and np.all(a[:, 10:14] == 0) and np.all(a[:, 166:] == 0),
        "audit_finite_padding",
    )
    equal(a[:, 0], np.arange(N), "audit_rank")
    equal(a[:, 7], g[:, 20], "actor_margin_bits")
    equal(a[:, 8], np.sum(abs(af[:, 14:42]) <= np.float32(1e-4), axis=1), "actor_kink_count")
    need(
        pr[11] == np.sum(a[:, 8], dtype=np.uint64) and pf[10] == np.min(af[:, 7]),
        "actor_kink_progress",
    )
    qsum = np.float32(0)
    for qv in q[:, 0]:
        qsum = np.float32(qsum + qv)
    equal(ctl[66], qsum.view("<u4"), "ordered_loss_sum")
    close(pf[42], np.float32(qsum / np.float32(N)), "ordered_loss_divisor")
    close(af[:, 9], q[:, 0], "audit_score_duplicate")
    x = gf[:, :6].copy()
    u = gf[:, 12:14].copy()
    flags = g[:, 17]
    equal(q[:, 1], (flags & 1) != 0, "score_valid")
    equal(q[:, 2], (flags & 2) != 0, "score_terminal")
    equal(q[:, 21:23], u, "score_action")
    need(np.all(q[:, 23] == 0), "score_success")
    invalid = flags == 0
    terminal = flags == 3
    active = flags == 1
    need(
        np.all(q[invalid, 0] == 1)
        and np.all(q[invalid | terminal, 10:18] == 0)
        and np.all(meta[invalid] == 0),
        "score_sentinel",
    )
    equal(q[invalid, 4:10].view("<u4"), x[invalid].view("<u4"), "score_invalid_state")
    need(
        np.all(meta[:, 97:100] == 0)
        and np.all(np.isin(q[:, [1, 2, 3, 23]], (0.0, 1.0)))
        and np.all(q[:, 18:21] >= 0),
        "score_meta_shape",
    )
    equal(meta[:, 0] == 0, invalid, "score_invalid_status")
    equal(meta[:, 0] == 1, terminal, "score_terminal_status")
    equal(np.isin(meta[:, 0], [2, 3]), active, "score_active_status")
    need(
        pr[48] == np.sum(invalid)
        and pr[49] == np.sum(terminal)
        and pr[50] == np.sum(meta[:, 0] == 3),
        "score_counter",
    )
    ds_max = 0.0
    conditional_du = np.zeros((N, 2), "<f4")
    rawm = c["raw"]
    rep = represented64(c["model32"])
    p64 = tuple(z.astype("<f8") for z in c["p"])
    # Local detached oracle independent of trajectory, not replacement for above.
    for label, m, p, xx, uu in (
        ("raw", rawm, p64, x.astype("<f8"), u.astype("<f8")),
        ("rep", rep, p64, x.astype("<f8"), u.astype("<f8")),
        ("ordered", c["model32"], c["p"], x, u),
    ):
        local = c_detached_term(m, xx, p)
        hold = hold_scores(m, xx, uu)
        equal(hold["valid"], ~invalid, "local_valid")
        equal(hold["terminal"], terminal, "local_terminal")
        close(af[:, 1:3], local["y"], "local_actor_y")
        close(af[:, 3:5], local["raw"], "local_actor_raw")
        close(af[:, 14:28], local["h"], "local_actor_h")
        close(af[:, 28:42], local["z"], "local_actor_z")
        for j in range(N):
            equal(mask(a[j, 5]), local["h"][j] > 0, "actor_mask_h")
            equal(mask(a[j, 6]), local["z"][j] > 0, "actor_mask_z")
        close(q[:, 0], hold["value"], "local_score")
        close(q[~invalid, 4:10], hold["y"][~invalid], "local_endpoint")
        grad_rows = ~invalid if label != "ordered" else (~invalid) & (meta[:, 0] != 3)
        close(q[grad_rows, 10:18], np.column_stack((hold["dx"], hold["du"]))[grad_rows], "local_du")
        if label != "ordered":
            close(reduced[3 * P :], flat(local["grads"]), "local_gradient")
        close(pf[42], local["value"], "local_loss")
    if active.any():
        rawh = masked_evaluate(rawm, x[active].astype("<f8"), u[active].astype("<f8"))
        reph = masked_evaluate(rep, x[active].astype("<f8"), u[active].astype("<f8"))

        # A5 DS comparator uses raw physical descriptor at actual FP32 x/u.
        def hidden(d):
            return np.column_stack((d["hidden_h"], d["hidden_k"]))

        hh = hidden(rawh)
        rh = hidden(reph)
        equal(hh > 0, rh > 0, "raw_rep_mask")
        raw_reference = rr[0][3]
        initial_h = hidden(
            masked_evaluate(
                rawm, raw_reference["states"][active], raw_reference["commands"][active]
            )
        )
        equal(initial_h > 0, hh > 0, "raw_hybrid_mask")
        fixed = masked_evaluate(
            c["model32"], x[active], u[active], masks=(hh[:, :14] > 0, hh[:, 14:] > 0)
        )
        close(q[active, 10:18], np.column_stack((fixed["dx"], fixed["du"])), "conditional_du")
        conditional_du[active] = fixed["du"]
        for k, i in enumerate(np.flatnonzero(active)):
            m = meta[i]
            used = np.r_[mask(m[11]), mask(m[12])]
            orig = np.r_[mask(m[9]), mask(m[10])]
            equal(used, hh[k] > 0, "used_mask")
            equal(orig, m[13:41] > 0, "ordinary_mask")
            need(
                m[1] == np.min(abs(m[13:41])) and ((m[0] == 3) == (m[1] <= np.float32(1e-4))),
                "guard_margin",
            )
            ordinary = masked_evaluate(
                c["model32"],
                x[i : i + 1],
                u[i : i + 1],
                masks=(orig[:14][None, :], orig[14:][None, :]),
            )
            close(m[5:7], ordinary["du"][0], "ordinary_du")
            equal(m[3:5], u[i], "metadata_action")
            close(m[7:9], q[i, 16:18], "metadata_du")
            close(m[2], q[i, 0], "metadata_score")
            if m[0] == 3:
                ds = m[41:69].astype("<f8") + m[69:97].astype("<f8")
                equal(ds > 0, used, "ds_sign")
                err = float(np.max(abs(ds - hh[k])))
                need(err <= 1e-9, "ds_magnitude")
                ds_max = max(ds_max, err)
            else:
                equal(used, orig, "far_mask")
                need(np.all(m[41:97] == 0), "far_ds_zero")
    # Full parameter VJP conditional on independent strict hybrid masks;
    # no native score, derivative, or mask is used as an expected value.
    m32 = c["model32"]
    p32 = c["p"]
    y, raw_y, h, z, act = _forward((x - m32["center"]) / m32["scale"], p32)
    scale = (m32["action_upper"] - m32["action_lower"]) / np.float32(2)
    conditional_grad = _vjp(y, h, z, act, p32, conditional_du * scale / np.float32(N))
    close(reduced[3 * P :], flat(conditional_grad), "conditional_parameter_gradient")
    # For independent original trajectory compare gradient/loss as well.
    for label, m, p, ref in rr[:2]:
        term = c_detached_term(m, ref["states"], p)
        close(reduced[3 * P :], flat(term["grads"]), "trajectory_gradient")
        close(pf[42], term["value"], "trajectory_loss")
    grad = c_detached_term(rawm, x.astype("<f8"), p64)
    close(pf[43], float(np.linalg.norm(reduced[3 * P :].astype("<f8"))), "gradient_norm")
    need(pf[40] == pf[42] and pf[41] == pf[43], "epoch_single_batch")
    if c["name"] == "zero_moments":
        need(np.all(reduced[3 * P :] == 0) and pf[43] == 0, "zero_gradient")
    if c["kind"] == "guard":
        need(int(pr[50]) > 0, "guard_executed")
    return dict(
        name=c["name"],
        visits=N,
        errors=errors,
        reason=None,
        guard=int(pr[50]),
        ds_error=ds_max,
        gradient_error=float(np.max(abs(reduced[3 * P :] - flat(grad["grads"])))),
    )
