"""Independent streamed C/RBC audit. No witness values return to the Worker."""

from __future__ import annotations

import hashlib
import importlib.util
from pathlib import Path

import numpy as np

from control_lab.optimization.optimal_control.actor_loss_terms import (
    combine,
    one_step_terms,
    visited_states,
)
from control_lab.optimization.optimal_control.meshless_gpi import Network, _network_from_weights
from control_lab.optimization.optimal_control.meshless_model import MeshlessModel
from control_lab.optimization.optimal_control.reverse_objective import adjoint_problem_score
from control_lab.optimization.optimal_control.webgpu_rva_c_reference import c_snapshot_oracles
from control_lab.optimization.optimal_control.webgpu_rva_rb_reference import (
    _forward,
    _vjp,
    hold_scores,
    rb_snapshot_oracles,
)
from control_lab.optimization.optimal_control.webgpu_rva_reference import actor_r_adam
from control_lab.optimization.optimal_control.webgpu_rvi_reference import reference_model
from control_lab.optimization.optimal_control.webgpu_rvi_selective_precision import (
    masked_evaluate,
    represented64,
)

SPEC = importlib.util.spec_from_file_location(
    "_rvc_historical_rb_numeric",
    Path(__file__).resolve().parents[1] / "webgpu_rva_rb_short/rb_numeric.py",
)
assert SPEC and SPEC.loader
rb = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(rb)
need, eligible, close = rb.need, rb.eligible, rb.close
GateError, ReferenceND = rb.r2.GateError, rb.ReferenceND
words, bits, sha, flat = rb.r2.words, rb.bits, rb.sha, rb.r2.flatten
P, B, K = 338, 64, 24
ROW, VW, BLOCK = 168, 189, 207716
PACK_WORDS = 7 * P + 56
PACK_BYTES = PACK_WORDS * 4
AUDIT_BYTES = 2 * BLOCK * 4
MODE = {"C": 3, "RBC": 4}
GUARD = np.float32(1e-4)


def equal(a, b, label):
    need(np.array_equal(a, b), label)


def pack_header(pack, prior, clock, n, profile):
    w = words(pack, PACK_WORDS, "pack")
    f = w.view("<f4")
    p, m = w[7 * P :], f[7 * P :]
    equal(
        p[[0, 1, 3, 4, 5, 12, 31, 38, 39, 51]],
        [n, n, clock, 0, K, 0, 0, MODE[profile], 0, 0],
        "pack_fixed",
    )
    need(p[2] == clock + p[6] and p[6] + p[7] == K and p[2] <= 48, "pack_clock")
    need(np.isfinite(f[: 7 * P]).all() and (f[2 * P : 3 * P] >= 0).all(), "pack_finite")
    metrics = m[[8, 9, 10, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 40, 41, 42, 43]]
    need(np.isfinite(metrics).all() and (metrics >= 0).all(), "pack_metrics")
    need(0 < p[45] <= p[47] <= p[46] <= 1024 and p[47] <= 16 * (n % B), "pack_visit_extrema")
    need(sum(int(z) for z in p[52:56]) == n and p[48] == p[53] and p[49] == p[54], "pack_stops")
    need(
        n - int(p[52]) + 15 * int(p[55]) <= p[44] <= 16 * (n - int(p[52]))
        and sum(int(z) for z in p[48:51]) <= p[44]
        and K * int(p[45]) <= p[44] <= K * int(p[46]),
        "pack_counts",
    )
    if profile == "C":
        need(not np.any(w[4 * P : 6 * P]) and not np.any(p[15:38]), "pack_C_only")
    else:
        need(p[23] + p[24] == n and sum(int(z) for z in p[27:30]) == n, "pack_rb_counts")
    equal(
        bits((f[4 * P : 5 * P] + f[5 * P : 6 * P]) + f[6 * P : 7 * P]),
        w[3 * P : 4 * P],
        "pack_combination",
    )
    equal(bits(np.float32(np.float32(m[19] + m[21]) + m[42])), p[13], "pack_tail_loss")
    close(m[8], m[15] + m[17] + m[40], "pack_epoch_loss", {})
    for j, k in ((3, 14), (4, 20), (5, 22), (6, 43)):
        norm = np.linalg.norm(f[j * P : (j + 1) * P].astype("<f8"))
        need((norm == 0) == (m[k] == 0), "pack_zero_norm")
        close(m[k], norm, "pack_norm", {})
    need((p[6] == 0) == (m[9] == 0), "pack_zero_clock")
    if p[6] == 0:
        need(pack[: 12 * P] == prior and not np.any(f[3 * P : 4 * P]), "pack_zero_preserve")
    return w, p, f


def stops(v, n):
    count = np.bincount(v["origin"].astype(int), minlength=n)
    reason = np.ones(n, dtype="<u4")
    per = np.zeros(len(v["origin"]), dtype="<u4")
    for j in np.flatnonzero(count):
        where = np.flatnonzero(v["origin"] == j)
        k = where[-1]
        reason[j] = 2 if not v["valid"][k] else 3 if v["terminal"][k] else 4
        need(reason[j] != 4 or count[j] == 16, "reference_horizon")
        per[k] = reason[j]
    return reason, per


def check_trajectory(visits, refs, n, stats):
    w = visits[:, :21]
    f = w.view("<f4")
    raw = refs["raw64"]["visits"]
    reason, stop = stops(raw, n)
    flags = np.where(stop == 2, 0, np.where(stop == 3, 3, 1))
    need(len(raw["origin"]) == len(w), "visit_count")
    for label, r in refs.items():
        v = r["visits"]
        why, ends = stops(v, n)
        for key in ("origin", "step", "valid", "terminal"):
            eligible(np.array_equal(v[key], raw[key]), label + "_visit_reference_" + key)
        eligible(np.array_equal(why, reason), label + "_stop_reference")
        equal(
            w[:, 14:18],
            np.column_stack((v["origin"], v["step"], ends, flags)),
            label + "_visit_identity",
        )
        for key, sl in (
            ("states", slice(0, 6)),
            ("successor", slice(6, 12)),
            ("commands", slice(12, 14)),
            ("domain_margin", 18),
            ("target_margin", 19),
            ("kink", 20),
        ):
            close(f[:, sl], v[key], label + "_visit_" + key, stats)
    same = w[1:, 14] == w[:-1, 14]
    equal(w[1:, :6][same], w[:-1, 6:12][same], "visit_bitwise_continuity")
    equal(w[stop == 2, :6], w[stop == 2, 6:12], "visit_invalid_sentinel")
    return np.bincount(reason, minlength=5)[1:].astype("<u4")


def masks(m):
    need(np.isfinite(m) and m == int(m) and 0 <= m < 16384, "mask_word")
    return (int(m) & (1 << np.arange(14))) != 0


def check_local(visits, refs, models, pp, gc, loss, stats):
    a = visits[:, 21:]
    af = a.view("<f4")
    x = visits[:, :6].view("<f4").copy()
    u = visits[:, 12:14].view("<f4").copy()
    q, meta = af[:, 42:66], af[:, 66:166]
    valid = visits[:, 17] != 0
    terminal = visits[:, 17] == 3
    active = valid & ~terminal
    equal(a[:, 0], np.arange(len(x)), "visit_rank")
    need(
        np.isfinite(af).all() and not np.any(a[:, 10:14]) and not np.any(a[:, 166:]),
        "visit_witness_finite",
    )
    equal(a[:, 7], visits[:, 20], "visit_margin")
    equal(a[:, 8], np.sum(abs(af[:, 14:42]) <= GUARD, axis=1), "visit_kinks")
    equal(q[:, 1], valid, "C_valid")
    equal(q[:, 2], terminal, "C_terminal")
    equal(q[:, 21:23], u, "C_action")
    equal(af[:, 9], q[:, 0], "C_score_duplicate")
    need(
        not np.any(q[:, 23])
        and not np.any(meta[:, 97:])
        and np.isin(q[:, [1, 2, 3, 23]], (0, 1)).all(),
        "C_score_flags",
    )
    need(
        np.all(q[~valid, 0] == 1) and not np.any(q[~active, 10:18]) and not np.any(meta[~valid]),
        "C_score_sentinel",
    )
    equal(q[~valid, 4:10], x[~valid], "C_invalid_state")
    equal(meta[:, 0] == 0, ~valid, "C_invalid_status")
    equal(meta[:, 0] == 1, terminal, "C_terminal_status")
    equal(np.isin(meta[:, 0], [2, 3]), active, "C_active_status")
    n = len(x)
    for label, m in models.items():
        ref = refs[label]["actual_detached"]["terms"]["C"]
        dtype = x.dtype if label == "ordered32" else np.dtype("<f8")
        hold = hold_scores(m, x.astype(dtype), u.astype(dtype))
        eligible(
            np.array_equal(hold["valid"], valid) and np.array_equal(hold["terminal"], terminal),
            label + "_local_branch",
        )
        for lab, sl in (
            ("y", slice(1, 3)),
            ("raw", slice(3, 5)),
            ("h", slice(14, 28)),
            ("z", slice(28, 42)),
        ):
            close(af[:, sl], ref[lab], label + "_local_actor_" + lab, stats)
        equal(a[:, 5], rb.flags(ref["h"]), label + "_mask_h")
        equal(a[:, 6], rb.flags(ref["z"]), label + "_mask_z")
        close(q[:, 0], hold["value"], label + "_local_score", stats)
        close(q[valid, 4:10], hold["y"][valid], label + "_local_endpoint", stats)
        grad_rows = valid if label != "ordered32" else valid & (meta[:, 0] != 3)
        close(
            q[grad_rows, 10:18],
            np.column_stack((hold["dx"], hold["du"]))[grad_rows],
            label + "_local_du",
            stats,
        )
        if label != "ordered32":
            close(gc, flat(ref["grads"]), label + "_local_gradient", stats)
        close(loss, ref["value"], label + "_local_loss", stats)
    raw, rep, m32 = models["raw64"], models["represented64"], models["ordered32"]
    cond = np.zeros((n, 2), "<f4")
    guard = 0
    if active.any():

        def hidden(m, xx, uu):
            d = masked_evaluate(m, xx, uu)
            return np.column_stack((d["hidden_h"], d["hidden_k"]))

        hh = hidden(raw, x[active].astype("<f8"), u[active].astype("<f8"))
        rh = hidden(rep, x[active].astype("<f8"), u[active].astype("<f8"))
        ref = refs["raw64"]["visits"]
        initial = hidden(raw, ref["states"][active], ref["commands"][active])
        eligible(
            np.array_equal(hh > 0, rh > 0) and np.array_equal(hh > 0, initial > 0),
            "C_raw_rep_hybrid_mask",
        )
        fix = masked_evaluate(m32, x[active], u[active], masks=(hh[:, :14] > 0, hh[:, 14:] > 0))
        close(q[active, 10:18], np.column_stack((fix["dx"], fix["du"])), "C_conditional_du", stats)
        cond[active] = fix["du"]
        for j, i in enumerate(np.flatnonzero(active)):
            m = meta[i]
            orig = np.r_[masks(m[9]), masks(m[10])]
            used = np.r_[masks(m[11]), masks(m[12])]
            equal(used, hh[j] > 0, "C_used_mask")
            equal(orig, m[13:41] > 0, "C_ordinary_mask")
            need(
                m[1] == np.min(abs(m[13:41])) and ((m[0] == 3) == (m[1] <= GUARD)), "C_guard_margin"
            )
            ordinary = masked_evaluate(
                m32, x[i : i + 1], u[i : i + 1], masks=(orig[:14][None, :], orig[14:][None, :])
            )
            close(m[5:7], ordinary["du"][0], "C_ordinary_du", stats)
            equal(m[3:5], u[i], "C_metadata_action")
            close(m[7:9], q[i, 16:18], "C_metadata_du", stats)
            close(m[2], q[i, 0], "C_metadata_score", stats)
            if m[0] == 3:
                ds = m[41:69].astype("<f8") + m[69:97].astype("<f8")
                equal(ds > 0, used, "C_DS_sign")
                need(np.max(abs(ds - hh[j])) <= 1e-9, "C_DS_magnitude")
                guard += 1
            else:
                equal(orig, used, "C_far_mask")
                need(not np.any(m[41:97]), "C_far_DS")
    yy, _, h, z, act = _forward((x - m32["center"]) / m32["scale"], pp)
    scale = (m32["action_upper"] - m32["action_lower"]) / np.float32(2)
    cg = _vjp(yy, h, z, act, pp, cond * scale / np.float32(n))
    close(gc, flat(cg), "C_conditional_gradient", stats)
    qsum = np.float32(0)
    for val in q[:, 0]:
        qsum = np.float32(qsum + val)
    close(loss, np.float32(qsum / np.float32(n)), "C_ordered_loss", stats)
    return cg, guard, int((~valid).sum()), int(terminal.sum())


def check_actor_epoch(
    problem, reference, order, prior, pack, audit_blocks, *, profile, epoch, prior_clock
):
    n = len(reference["x"])
    need(n in (1534, 1535) and epoch in (1, 2) and profile in MODE, "roster")
    w, p, f = pack_header(pack, prior, prior_clock, n, profile)
    idx = rb.r2.array(order, (n,), "<u4", "order")
    equal(np.sort(idx), np.arange(n, dtype="<u4"), "permutation")
    out = dict(
        epoch=epoch,
        clock=int(p[2]),
        updates=int(p[6]),
        skipped=int(p[7]),
        loss=float(f[7 * P + 8]),
        terms={k: float(f[7 * P + i]) for k, i in (("R", 15), ("B", 17), ("C", 40))},
        pack_sha256=sha(pack),
        network_sha256=sha(pack[: 12 * P]),
        visits=int(p[44]),
        visit_min=int(p[45]),
        visit_max=int(p[46]),
        stops=[int(z) for z in p[52:56]],
        science=None,
    )
    if audit_blocks is None:
        return out
    critic = rb.critic_from_witness(reference)
    m32 = reference_model(problem, critic, np.float32)
    models = {
        "raw64": reference_model(problem, tuple(a.astype("<f8") for a in critic), np.float64),
        "represented64": represented64(m32),
        "ordered32": m32,
    }
    stats = {}
    clock = prior_clock
    prev = words(prior, 3 * P, "prior")
    visits = []
    stops_sum = np.zeros(4, dtype="<u4")
    count = np.zeros(3, dtype="<u4")
    hashes = []
    total = hashlib.sha256()
    sums = np.zeros(8)
    rb_counts = np.zeros(9, dtype="<u4")
    rb_near_hinge = 0
    near_kinks = 0
    minimum_margin = float("inf")
    nonzero_c = 0
    rb_guards = 0
    verified_updates = 0
    it = iter(audit_blocks)
    for k in range(12):
        block = next(it, None)
        need(block is not None, "audit_block_missing")
        data = block.read_bytes() if isinstance(block, Path) else block
        a = words(data, 2 * BLOCK, "audit_block")
        hashes.append(sha(data))
        total.update(data)
        for slot in range(2):
            b = 2 * k + slot
            at, end = b * B, min((b + 1) * B, n)
            size = end - at
            cell = a[slot * BLOCK : (slot + 1) * BLOCK]
            offset = B * ROW + 1024 * VW
            head = cell[offset : offset + 48]
            hf = head.view("<f4")
            pre, post = (
                cell[offset + 48 : offset + 48 + 3 * P],
                cell[offset + 48 + 3 * P : offset + 48 + 6 * P],
            )
            g, gr, gb, gc = cell[offset + 48 + 6 * P :].view("<f4").reshape(4, P)
            nv = int(head[38])
            need(0 < nv <= 16 * size and not np.any(head[47:]), "batch_visits")
            equal(pre, prev, "batch_previous")
            nz = int(np.any(g != 0))
            equal(head[:5], [clock, clock + nz, size, at, nz], "batch_clock")
            need(
                head[7] == 0 and np.isfinite(cell[offset + 48 :].view("<f4")).all(), "batch_finite"
            )
            equal(bits((gr + gb) + gc), bits(g), "batch_combination")
            if not nz:
                equal(pre, post, "batch_skip")
            need(
                not np.any(cell[size * ROW : B * ROW])
                and not np.any(cell[B * ROW + nv * VW : offset]),
                "audit_padding",
            )
            if profile == "C":
                need(
                    not np.any(cell[: B * ROW]) and not np.any(bits(gr)) and not np.any(bits(gb)),
                    "C_only",
                )
            ids = idx[at:end]
            x = reference["x"][ids].copy()
            x32 = x.astype("<f4")
            tu = reference["u"][ids].astype("<f4")
            tq = reference["q"][ids].astype("<f4")
            pp, mm, vv = rb.groups(pre.view("<f4"))
            vis = cell[B * ROW : B * ROW + nv * VW].reshape(nv, VW)
            refs = c_snapshot_oracles(
                problem,
                critic,
                x,
                x32,
                tu,
                tq,
                pp,
                mm,
                vv,
                clock,
                profile,
                actual_visits=vis[:, :6].view("<f4").copy(),
            )
            st = check_trajectory(vis, refs, size, stats)
            vf = vis[:, 21:].view("<f4")
            near_kinks += int(vis[:, 21 + 8].sum())
            minimum_margin = min(minimum_margin, float(vf[:, 7].min()))
            nonzero_c += int(np.any(gc != 0))
            verified_updates += nz
            cg, guard, inv, term = check_local(vis, refs, models, pp, gc, hf[33], stats)
            equal(head[43:47], stops_sum + st, "batch_cumulative_stops")
            stops_sum += st
            count += np.array([inv, term, guard], dtype="<u4")
            equal(head[39:42], count, "batch_cumulative_C_counts")
            visits.append(nv)
            equal(
                head[35:39], [sum(visits), min(visits), max(visits), nv], "batch_cumulative_visits"
            )
            need(head[42] == 0, "batch_uncertain")
            for label, ref in refs.items():
                for name, gterm in (("R", gr), ("B", gb), ("C", gc)):
                    if name in ref["terms"] and (name != "C" or label != "ordered32" or guard == 0):
                        close(
                            gterm,
                            flat(ref["terms"][name]["grads"]),
                            label + "_traj_g" + name,
                            stats,
                        )
                close(hf[33], ref["terms"]["C"]["value"], label + "_traj_loss_C", stats)
                if label != "ordered32":
                    close(g, flat(ref["grads"]), label + "_combined", stats)
                    close(
                        post.view("<f4"),
                        flat((*ref["params"], *ref["moments"], *ref["variances"])),
                        label + "_adam",
                        stats,
                    )
                    need(ref["clock"] == clock + nz, label + "_clock")
            # Independent stock term path at raw64 reference trajectory.
            model = MeshlessModel.from_problem(problem)
            actor = Network(6, 2, np.random.default_rng(0), True, hidden_layers=(14, 14))
            actor.params = [a.astype("<f8").copy() for a in pp]
            cp = tuple(a.astype("<f8") for a in critic)
            critic_net = _network_from_weights(
                problem,
                model,
                "critic",
                dict(weights=[a.tolist() for a in cp[::2]], biases=[a.tolist() for a in cp[1::2]]),
            )
            objective = adjoint_problem_score(problem, model, critic_net, batched=True)
            want = refs["raw64"]
            sx = visited_states(problem, model, actor, x, 16)
            need(np.allclose(sx, want["visits"]["states"], atol=1e-10, rtol=1e-8), "stock_visits")
            terms = one_step_terms(actor, model, objective, sx, None, None, {"C"})
            if profile == "RBC":
                origin_rows = cell[: size * ROW].reshape(size, ROW)
                equal(origin_rows[:, 0], ids, "RB_origin_order")
                nr = rb.native_rows(origin_rows, origin_rows.view("<f4"), tq, "RB", m32, x32)
                rb_counts += nr["counts"]
                rb_near_hinge += nr["near_hinge"]
                near_kinks += int(nr["near"].sum())
                minimum_margin = min(minimum_margin, float(nr["margin"].min()))
                rb_guards += int(np.sum(nr["meta"][:, 0] == 3))
                close(
                    hf[12],
                    float(origin_rows.view("<f4")[:, 9].astype("<f8").mean()),
                    "RB_row_R_average",
                    stats,
                )
                close(
                    hf[14],
                    float(origin_rows.view("<f4")[:, 10].astype("<f8").mean()),
                    "RB_row_B_average",
                    stats,
                )
                close(
                    origin_rows.view("<f4")[:, 9],
                    np.mean(
                        (origin_rows.view("<f4")[:, 1:3].astype("<f8") - tu.astype("<f8")) ** 2,
                        axis=1,
                    ),
                    "RB_each_R",
                    stats,
                )
                # RB counters stored in progress words 23..37, copied to header words 16..30.
                equal(head[[16, 17, 18, 19, 20, 21, 22, 24, 23]], rb_counts, "RB_cumulative_counts")
                equal(head[25], rb_near_hinge, "RB_cumulative_near_hinge")
                if b == 23:
                    equal(
                        head[[26, 27, 28, 29, 30]], nr["counts"][[0, 1, 4, 5, 6]], "RB_tail_counts"
                    )
                ros = rb_snapshot_oracles(problem, critic, x, x32, tu, tq, pp, mm, vv, clock, "RB")
                ep = rb.compare_oracle_branches(ros)
                for label, r in ros.items():
                    rb.compare_score_branch(nr, r, label, ep, ros["ordered32"])
                    for lab, gval in (("R", gr), ("B", gb)):
                        if label != "ordered32" or not np.any(nr["meta"][:, 0] == 3):
                            close(gval, flat(r["terms"][lab]["grads"]), label + "_RB_" + lab, stats)
                    close(nr["score"][:, 0], r["hold"]["value"], label + "_RB_score", stats)
                    close(nr["h"], r["h"], label + "_RB_h", stats)
                    close(nr["z"], r["z"], label + "_RB_z", stats)
                    equal(nr["h"] > 0, r["h"] > 0, label + "_RB_actor_h_mask")
                    equal(nr["z"] > 0, r["z"] > 0, label + "_RB_actor_z_mask")
                    close(origin_rows.view("<f4")[:, 1:3], r["y"], label + "_RB_y", stats)
                    close(origin_rows.view("<f4")[:, 3:5], r["raw"], label + "_RB_raw", stats)
                    close(nr["score"][:, 21:23], r["commands"], label + "_RB_command", stats)
                    close(nr["gap"], r["gap"], label + "_RB_gap", stats)
                    close(
                        nr["score"][r["hold"]["valid"], 4:10],
                        r["hold"]["y"][r["hold"]["valid"]],
                        label + "_RB_endpoint",
                        stats,
                    )
                    if label == "ordered32" and np.any(nr["meta"][:, 0] == 3):
                        r = rb.corrected_ordered(
                            r,
                            models["raw64"],
                            models["represented64"],
                            m32,
                            x,
                            x32,
                            pp,
                            mm,
                            vv,
                            clock,
                        )
                    close(
                        nr["score"][:, 10:18],
                        np.column_stack((r["hold"]["dx"], r["hold"]["du"])),
                        label + "_RB_score_grad",
                        stats,
                    )
                    close(gb, flat(r["terms"]["B"]["grads"]), label + "_RB_corrected_B", stats)
                    if label == "ordered32":
                        comb = tuple(
                            (a + b) + c
                            for a, b, c in zip(
                                r["terms"]["R"]["grads"], r["terms"]["B"]["grads"], cg, strict=True
                            )
                        )
                        close(g, flat(comb), "conditional_combined", stats)
                        p1, m1, v1, t1 = actor_r_adam(pp, mm, vv, comb, clock)
                        need(t1 == clock + nz, "conditional_clock")
                        close(post.view("<f4"), flat((*p1, *m1, *v1)), "conditional_adam", stats)
                active = (nr["score"][:, 1] == 1) & (nr["score"][:, 2] == 0)
                if active.any():
                    action = nr["score"][active, 21:23].copy()
                    rraw = masked_evaluate(models["raw64"], x[active], action.astype("<f8"))
                    rrep = masked_evaluate(
                        models["represented64"], x32[active].astype("<f8"), action.astype("<f8")
                    )
                    hh = np.column_stack((rraw["hidden_h"], rraw["hidden_k"])) > 0
                    eligible(
                        np.array_equal(
                            hh, np.column_stack((rrep["hidden_h"], rrep["hidden_k"])) > 0
                        ),
                        "RB_DS_masks",
                    )
                    for j, i in enumerate(np.flatnonzero(active)):
                        meta = nr["meta"][i]
                        orig = np.r_[masks(meta[9]), masks(meta[10])]
                        used = np.r_[masks(meta[11]), masks(meta[12])]
                        equal(used, hh[j], "RB_used_mask")
                        equal(orig, meta[13:41] > 0, "RB_ordinary_mask")
                        need(
                            meta[1] == np.min(abs(meta[13:41]))
                            and ((meta[0] == 3) == (meta[1] <= GUARD)),
                            "RB_margin",
                        )
                        ordinary = masked_evaluate(
                            m32,
                            x32[i : i + 1].copy(),
                            nr["score"][i : i + 1, 21:23].copy(),
                            masks=(orig[:14][None, :], orig[14:][None, :]),
                        )
                        close(meta[5:7], ordinary["du"][0], "RB_ordinary_du", stats)
                        if meta[0] == 3:
                            rb.check_critic_ds(
                                models["raw64"],
                                x32[i : i + 1].copy(),
                                nr["score"][i : i + 1, 21:23].copy(),
                                hh[j],
                                used,
                                meta,
                            )
                        else:
                            equal(orig, used, "RB_far_mask")
                            need(not np.any(meta[41:97]), "RB_far_ds")
                close(hf[12], ros["raw64"]["terms"]["R"]["value"], "RB_batch_loss_R", stats)
                close(hf[14], ros["raw64"]["terms"]["B"]["value"], "RB_batch_loss_B", stats)
                close(hf[13], np.linalg.norm(gr.astype("<f8")), "RB_batch_norm_R", stats)
                close(hf[15], np.linalg.norm(gb.astype("<f8")), "RB_batch_norm_B", stats)
            else:
                close(g, flat(cg), "conditional_combined_C", stats)
                p1, m1, v1, t1 = actor_r_adam(pp, mm, vv, cg, clock)
                need(t1 == clock + nz, "conditional_clock_C")
                close(post.view("<f4"), flat((*p1, *m1, *v1)), "conditional_adam_C", stats)

                terms.update(
                    one_step_terms(
                        actor, model, objective, x, tu.astype("<f8"), tq.astype("<f8"), {"R", "B"}
                    )
                )
            for name, termref in terms.items():
                need(
                    np.allclose(
                        flat(termref.gradients),
                        flat(want["terms"][name]["grads"]),
                        atol=1e-10,
                        rtol=1e-8,
                    ),
                    "stock_gradient_" + name,
                )
            sg, sr = combine(terms, dict.fromkeys(profile, 1.0), actor)
            need(
                np.allclose(flat(sg), flat(want["grads"]), atol=1e-10, rtol=1e-8), "stock_combined"
            )
            for name in profile:
                need(
                    np.isclose(
                        sr[name]["value"], want["terms"][name]["value"], atol=1e-10, rtol=1e-8
                    ),
                    "stock_loss_" + name,
                )
            ps, ms, vs, tc = actor_r_adam(pp, mm, vv, tuple(rb.r2.unflat(g.copy())), clock)
            need(tc == clock + nz, "actual_adam_clock")
            close(post.view("<f4"), flat((*ps, *ms, *vs)), "actual_adam_replay", stats)
            close(hf[6], np.linalg.norm(g.astype("<f8")), "batch_norm", stats)
            close(hf[34], np.linalg.norm(gc.astype("<f8")), "batch_C_norm", stats)
            equal(head[5], bits(np.float32(np.float32(hf[12] + hf[14]) + hf[33])), "batch_loss_sum")
            sums += hf[[5, 6, 12, 13, 14, 15, 33, 34]].astype("<f8") * size / n
            prev = post.copy()
            clock += nz
        # Do not hold a previous raw block across the next spool read.
        head = head.copy()
        g, gr, gb, gc = (z.copy() for z in (g, gr, gb, gc))
        del data, a, cell, hf, pre, post, vis, vf
        if profile == "RBC":
            del origin_rows, nr
            if active.any():
                del meta
        # The iterable may yield bytes directly; release the extra reference.
        del block
    need(next(it, None) is None, "audit_extra_block")
    equal(prev, w[: 3 * P], "epoch_network")
    equal(bits(np.concatenate((g, gr, gb, gc))), w[3 * P : 7 * P], "epoch_gradient")
    need(clock == p[2], "epoch_clock")
    equal(p[44:48], [sum(visits), min(visits), max(visits), visits[-1]], "epoch_visits")
    equal(p[48:51], count, "epoch_C_counts")
    equal(p[52:56], stops_sum, "epoch_stops")
    equal(p[6:8], [verified_updates, K - verified_updates], "epoch_update_count")
    equal(p[11], near_kinks, "epoch_actor_kinks")
    equal(f[7 * P + 10], minimum_margin, "epoch_actor_margin")
    equal(
        p[[13, 14, 19, 20, 21, 22, 42, 43]],
        head[[5, 6, 12, 13, 14, 15, 33, 34]],
        "epoch_tail_metrics",
    )
    if profile == "RBC":
        equal(p[[23, 24, 25, 26, 27, 28, 29, 31, 30]], rb_counts, "epoch_RB_counts")
        equal(p[32], rb_near_hinge, "epoch_RB_near_hinge")
        equal(p[33:38], head[26:31], "epoch_RB_tail_counts")
    else:
        need(not np.any(rb_counts), "C_absent_RB")

    for j, k in enumerate((8, 9, 15, 16, 17, 18, 40, 41)):
        close(f[7 * P + k], sums[j], "epoch_metric_" + str(k), stats)
    out["science"] = dict(
        metrics=stats,
        audit_sha256=total.hexdigest(),
        audit_hashes=hashes,
        batches=K,
        guards=int(count[2]),
        rb_guards=rb_guards,
        nonzero_c=nonzero_c,
        verified_updates=verified_updates,
        near_kinks=near_kinks,
        minimum_margin=minimum_margin,
        rb_counts=[int(z) for z in rb_counts],
        visits=sum(visits),
        visit_counts=visits,
        stops=[int(z) for z in stops_sum],
    )
    return out
