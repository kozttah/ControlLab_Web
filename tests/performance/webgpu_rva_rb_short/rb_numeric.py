"""Independent RB streamed native same-snapshot audit, never training feedback."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import numpy as np

from control_lab.optimization.optimal_control.webgpu_rva_rb_reference import (
    _vjp,
    rb_snapshot_oracles,
    hold_scores,
)
from control_lab.optimization.optimal_control.webgpu_rva_reference import (
    CRITIC_SHAPES,
    actor_r_adam,
)
from control_lab.optimization.optimal_control.webgpu_rvi_reference import reference_model
from control_lab.optimization.optimal_control.webgpu_rvi_selective_precision import (
    represented64,
    masked_evaluate,
)
from control_lab.optimization.optimal_control.actor_loss_terms import one_step_terms, combine
from control_lab.optimization.optimal_control.meshless_gpi import Network, _network_from_weights
from control_lab.optimization.optimal_control.meshless_model import MeshlessModel
from control_lab.optimization.optimal_control.reverse_objective import adjoint_problem_score

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
SPEC = importlib.util.spec_from_file_location(
    "_rb_historical_numeric", ROOT / "tests/performance/webgpu_rva_actor/numeric.py"
)
assert SPEC and SPEC.loader
r2 = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(r2)
need, close, bits, sha = r2.need, r2.close, r2.bits, r2.sha
P, B, K = 338, 64, 24
ROW, CELL, PACK_WORDS = 168, 24 + 9 * P, 6 * P + 40
PACK_BYTES = PACK_WORDS * 4
ACTOR_GUARD = np.float32(1e-4)
MODE = {"B": 1, "RB": 2}


class ReferenceND(ValueError):
    """Prospective branch/precision eligibility not satisfied; no retry."""


def eligible(ok, label):
    if not bool(ok):
        raise ReferenceND(label)


def groups(flat):
    return tuple(tuple(r2.unflat(flat[i * P : (i + 1) * P].copy())) for i in range(3))


def critic_from_witness(reference):
    f = np.frombuffer(reference["network"], "<f4")
    out, at = [], 0
    for shape in CRITIC_SHAPES:
        n = int(np.prod(shape))
        out.append(f[at : at + n].reshape(shape).copy())
        at += n
    need(at == 323, "critic_pin_size")
    return tuple(out)


def pack_header(pack, prior, clock, n, mode):
    w = r2.words(pack, PACK_WORDS, "pack")
    f = w.view("<f4")
    p = w[6 * P :]
    need(np.array_equal(p[[0, 1, 3, 4, 5, 12, 31, 39]], [n, n, clock, 0, K, 0, 0, 0]), "pack_fixed")
    need(p[2] == clock + p[6] and p[6] + p[7] == K and p[38] == MODE[mode], "pack_clock_mode")
    need(np.isfinite(f[: 6 * P]).all() and np.all(f[2 * P : 3 * P] >= 0), "pack_finite")
    need(
        np.isfinite(f[6 * P + np.array([8, 9, 10, 13, 14, *range(15, 23)])]).all()
        and np.all(f[6 * P + np.array([8, 9, 10, 13, 14, *range(15, 23)])] >= 0),
        "metrics",
    )
    need(
        p[23] + p[24] == n
        and sum(p[27:30]) == n
        and p[25] + p[26] <= p[23]
        and p[30] <= p[23] - p[25] - p[26]
        and p[32] <= n,
        "pack_partitions",
    )
    need(p[33] + p[34] == n % B and sum(p[35:38]) == n % B, "pack_tail")
    need(
        (f[4 * P : 5 * P] + f[5 * P : 6 * P]).tobytes() == f[3 * P : 4 * P].tobytes(),
        "combined_gradient_exact",
    )
    q = f[6 * P :]
    need(
        p[11] <= 28 * n
        and ((q[10] <= ACTOR_GUARD) == (p[11] > 0))
        and p[29] <= p[23]
        and p[27] <= n - p[25]
        and p[28] <= p[32],
        "pack_signed_partitions",
    )
    need(
        p[37] <= p[33]
        and all(
            p[a] <= p[b] for a, b in zip((33, 34, 35, 36, 37), (23, 24, 27, 28, 29), strict=True)
        ),
        "tail_partitions",
    )
    need(
        q[13] == np.float32(q[19] + q[21])
        and np.isclose(q[8], q[15] + q[17], atol=1e-5, rtol=1e-4),
        "pack_loss_sum",
    )
    need(q[17] <= p[27] / n + 1e-5 and q[21] <= p[35] / (n % B) + 1e-5, "pack_gap_bound")
    for i, k in ((3, 14), (4, 20), (5, 22)):
        norm = np.linalg.norm(f[i * P : (i + 1) * P].astype("<f8"))
        need(
            (norm == 0) == (q[k] == 0) and np.isclose(norm, q[k], atol=1e-5, rtol=1e-4),
            "pack_last_norm",
        )
    need(
        (p[6] == 0) == (q[9] == 0) and (bool(np.any(f[3 * P : 4 * P] != 0)) or p[7] > 0),
        "pack_combined_zero",
    )
    if p[27] == 0:
        need(q[17] == q[18] == 0, "zero_hinge")
    if mode == "B":
        need(not np.any(w[4 * P : 5 * P]) and not np.any(p[[15, 16, 19, 20]]), "absent_regression")
    if p[6] == 0:
        need(pack[: 12 * P] == prior, "all_zero_no_mutation")
    return w, p, f


def independently_stock(problem, critic, p, x, u, q, profile):
    model = MeshlessModel.from_problem(problem)
    export = dict(
        weights=[a.astype("<f8").tolist() for a in critic[::2]],
        biases=[a.astype("<f8").tolist() for a in critic[1::2]],
    )
    actor = Network(6, 2, np.random.default_rng(0), True, hidden_layers=(14, 14))
    actor.params = [a.astype("<f8").copy() for a in p]
    critic_net = _network_from_weights(problem, model, "critic", export)
    objective = adjoint_problem_score(problem, model, critic_net, batched=True)
    terms = one_step_terms(actor, model, objective, x, u, q, set(profile))
    grad, report = combine(terms, dict.fromkeys(profile, 1.0), actor)
    return terms, grad, report


def flags(raw):
    return np.sum((raw > 0).astype("<u4") * (1 << np.arange(14, dtype="<u4")), axis=1, dtype="<u4")


def native_rows(rows, fs, teacher, profile, model32, x32):
    """Check every raw row and exact signed hinge of the actual native score."""
    need(np.isfinite(fs[:, 1:]).all() and not np.any(rows[:, 166:168]), "row_finite_reserved")
    need(np.all(abs(fs[:, 1:3]) <= 1), "actor_range")
    h, z = fs[:, 14:28], fs[:, 28:42]
    need(
        np.array_equal(rows[:, 5], flags(h)) and np.array_equal(rows[:, 6], flags(z)),
        "actor_masks_native",
    )
    margin = np.minimum(np.min(abs(h), axis=1), np.min(abs(z), axis=1))
    near = (abs(h) <= ACTOR_GUARD).sum(axis=1) + (abs(z) <= ACTOR_GUARD).sum(axis=1)
    need(
        np.array_equal(bits(margin), rows[:, 7]) and np.array_equal(near, rows[:, 8]),
        "actor_margin_native",
    )
    score, meta = fs[:, 42:66], fs[:, 66:166]
    need(
        np.isin(score[:, [1, 2, 3, 23]], (0, 1)).all()
        and np.isin(meta[:, 0], (0, 1, 2, 3, 5)).all(),
        "score_flags",
    )
    need(not np.any(score[:, 23]) and not np.any(meta[:, 97:]), "no_unresolved")
    low, high = model32["action_lower"], model32["action_upper"]
    command = np.where(
        fs[:, 1:3] == -1,
        low,
        np.where(
            fs[:, 1:3] == 1,
            high,
            low / np.float32(2) + high / np.float32(2) + (high - low) / np.float32(2) * fs[:, 1:3],
        ),
    )
    # GPU contraction may differ in nonunit scaling. Q01 is exact identity.
    actual_command = score[:, 21:23].copy()
    if np.array_equal(low, [-1, -1]) and np.array_equal(high, [1, 1]):
        need(np.array_equal(command, actual_command), "physical_command")
    else:
        need(
            np.all(abs(command - actual_command) <= np.float32(1.2e-7)), "nonunit_physical_command"
        )
        need(
            np.all(actual_command >= low) & np.all(actual_command <= high),
            "nonunit_physical_bounds",
        )
        need(
            np.array_equal(
                actual_command[fs[:, 1:3] == -1],
                np.broadcast_to(low, command.shape)[fs[:, 1:3] == -1],
            )
            and np.array_equal(
                actual_command[fs[:, 1:3] == 1],
                np.broadcast_to(high, command.shape)[fs[:, 1:3] == 1],
            ),
            "exact_endpoints",
        )
    expected = hold_scores(model32, x32, actual_command)
    # Actual native masks cannot be substituted by CPU. Compare complete
    # independently reconstructed raw/represented validity below; here exact
    # structural and direct semantic checks isolate impossible packets.
    valid = score[:, 1] == 1
    term = score[:, 2] == 1
    origin = meta[:, 0] == 5
    endpoint = meta[:, 0] == 1
    need(
        np.all(score[valid, 3] == 1)
        and np.array_equal(valid, meta[:, 0] != 0)
        and np.array_equal(term, origin | endpoint),
        "native_branch_flags",
    )
    need(np.array_equal(score[:, 3] == 1, expected["finite"]), "native_finite_flag")
    chosen = meta[:, 0] != 0
    evaluated = chosen & ~origin
    need(
        np.array_equal(meta[evaluated, 2], score[evaluated, 0])
        and np.array_equal(meta[evaluated, 3:5], score[evaluated, 21:23])
        and np.array_equal(meta[evaluated, 7:9], score[evaluated, 16:18]),
        "native_guard_value_du",
    )
    if endpoint.any():
        em = meta[endpoint]
        need(
            np.all(em[:, 5:9] == 0)
            and np.all(em[:, 41:97] == 0)
            and np.array_equal(em[:, 9], flags(em[:, 13:27]))
            and np.array_equal(em[:, 10], flags(em[:, 27:41]))
            and np.array_equal(em[:, 9:11], em[:, 11:13]),
            "endpoint_guard_canonical",
        )
    bad = ~valid
    need(
        np.all(score[bad, 0] == 1) and np.all(score[bad, 10:18] == 0) and np.all(meta[bad] == 0),
        "native_invalid",
    )
    need(
        np.all(score[origin, 0] == 0)
        and np.all(score[term, 10:18] == 0)
        and np.all(meta[origin, 1:] == 0),
        "native_terminal",
    )
    need(np.array_equal(score[bad | origin, 4:10], x32[bad | origin]), "native_held_sentinel")
    need(np.array_equal(rows[:, 11], bits(teacher)), "native_teacher_score")
    gap = score[:, 0] - teacher
    hinge = np.where(gap > 0, 2, np.where(gap < 0, 0, 1)).astype("<u4")
    need(
        np.array_equal(rows[:, 12], bits(gap)) and np.array_equal(rows[:, 13], hinge),
        "strict_hinge",
    )
    need(np.array_equal(rows[:, 10], bits(np.maximum(gap, np.float32(0)))), "b_row_loss")
    if profile == "B":
        need(not np.any(rows[:, 9]), "b_only_row_regression")
    return dict(
        h=h,
        z=z,
        margin=margin,
        near=near,
        score=score,
        meta=meta,
        gap=gap,
        hinge=hinge,
        counts=np.array(
            [
                valid.sum(),
                bad.sum(),
                origin.sum(),
                endpoint.sum(),
                (hinge == 2).sum(),
                (hinge == 1).sum(),
                (hinge == 0).sum(),
                (meta[:, 0] == 4).sum(),
                (meta[:, 0] == 3).sum(),
            ],
            dtype="<u4",
        ),
        near_hinge=int((abs(gap) <= ACTOR_GUARD).sum()),
        expected=expected,
    )


def compare_oracle_branches(oracles):
    raw = oracles["raw64"]
    endpoint = raw["hold"]["terminal"] & ~raw["hold"]["terminal_origin"]
    for name, ref in oracles.items():
        for key in ("valid", "terminal", "terminal_origin", "finite"):
            eligible(
                np.array_equal(raw["hold"][key], ref["hold"][key]), name + "_score_reference_branch"
            )
        # Endpoint q is a structural constant with identically zero VJP.
        # Prospective representation exception is limited to this branch.
        mismatch = np.sign(raw["gap"]) != np.sign(ref["gap"])
        eligible(not np.any(mismatch & ~endpoint), name + "_hinge_reference_branch")
    return endpoint


def compare_score_branch(native, ref, label, endpoint, ordered):
    score, meta = native["score"], native["meta"]
    e = ref["hold"]
    mismatch = (
        (e["valid"] != (score[:, 1] == 1))
        | (e["terminal"] != (score[:, 2] == 1))
        | (e["terminal_origin"] != (meta[:, 0] == 5))
    )
    near = (e["dm"] <= ACTOR_GUARD) | (e["tm"] <= ACTOR_GUARD)
    need(not np.any(mismatch & ~near), label + "_score_branch_far")
    eligible(not mismatch.any(), label + "_score_branch_precision")
    # No epsilon/deadzone. Only terminal endpoint mathematical constant
    # representation exception, with independently computed ordered FP32
    # constant and exact native gap/hinge already checked by native_rows.
    need(
        np.array_equal(score[endpoint, 0], ordered["hold"]["value"][endpoint])
        and np.all(score[endpoint, 10:18] == 0)
        and np.all(e["dx"][endpoint] == 0)
        and np.all(e["du"][endpoint] == 0),
        "endpoint_constant_exact",
    )
    need(np.array_equal(e["finite"], score[:, 3] == 1), label + "_finite_branch")
    same = np.sign(ref["gap"]) == np.sign(native["gap"])
    allowed = endpoint if label != "ordered32" else np.zeros_like(endpoint)
    need(
        np.all(
            same
            | allowed
            | ((np.abs(ref["gap"]) <= ACTOR_GUARD) & (np.abs(native["gap"]) <= ACTOR_GUARD))
        ),
        label + "_gap_far",
    )
    eligible(np.all(same | allowed), label + "_gap_precision")
    return int(np.count_nonzero(~same & allowed))


def check_critic_ds(raw_model, actual_x, actual_u, raw_mask, used, meta):
    """Certify DS against its actual FP32 inputs and original physical constants.

    DS starts from (x32, 0) and (u32, 0), not the original FP64 states. The
    raw64/represented64 branch and sign requirements remain independent.
    """
    hybrid = masked_evaluate(raw_model, actual_x.astype("<f8"), actual_u.astype("<f8"))
    eligible(hybrid["valid"].all() and not hybrid["terminal"].any(), "critic_DS_hybrid_branch")
    expected = np.r_[hybrid["hidden_h"][0], hybrid["hidden_k"][0]]
    eligible(np.array_equal(expected > 0, raw_mask), "critic_DS_hybrid_mask")
    ds = meta[41:69].astype("<f8") + meta[69:97].astype("<f8")
    need(np.array_equal(used, raw_mask) and np.array_equal(ds > 0, used), "critic_DS_mask")
    need(np.max(abs(ds - expected)) <= 1e-9, "critic_DS_magnitude")


def corrected_ordered(reference, raw_model, rep_model, model32, raw_x, x32, pp, mm, vv, clock):
    """Independent conditional ordered32 VJP where DS guard corrected a mask."""
    ref = dict(reference)
    hold = dict(ref["hold"])
    active = hold["valid"] & ~hold["terminal"]
    cmd = ref["commands"][active].copy()
    rawh = masked_evaluate(raw_model, raw_x[active].copy(), cmd.astype("<f8"))
    reph = masked_evaluate(rep_model, x32[active].astype("<f8"), cmd.astype("<f8"))
    masks = (rawh["hidden_h"] > 0, rawh["hidden_k"] > 0)
    eligible(
        all(
            np.array_equal(v, reph[k] > 0)
            for v, k in zip(masks, ("hidden_h", "hidden_k"), strict=True)
        ),
        "conditional_reference_mask",
    )
    c = masked_evaluate(model32, x32[active].copy(), cmd, masks=masks)
    for key in ("dx", "du"):
        hold[key] = hold[key].copy()
        hold[key][active] = c[key]
    scale = (model32["action_upper"] - model32["action_lower"]) / np.float32(2)
    dy = hold["du"] * scale / np.float32(len(x32)) * ref["hinge"][:, None]
    normx = (x32 - model32["center"]) / model32["scale"]
    gb = _vjp(
        ref["y"],
        ref["h"],
        ref["z"],
        (normx, np.maximum(ref["h"], np.float32(0)), np.maximum(ref["z"], np.float32(0))),
        pp,
        dy,
    )
    gs = tuple(
        (a + b).astype("<f4")
        for a, b in zip(
            ref["terms"].get("R", {}).get("grads", tuple(np.zeros_like(a) for a in gb)),
            gb,
            strict=True,
        )
    )
    ps, ms, vs, t = actor_r_adam(pp, mm, vv, gs, clock)
    terms = dict(ref["terms"])
    terms["B"] = dict(terms["B"], grads=gb)
    ref.update(hold=hold, terms=terms, grads=gs, params=ps, moments=ms, variances=vs, clock=t)
    return ref


def check_actor_epoch(
    problem, reference, order, prior, pack, audit, *, profile, epoch, prior_clock
):
    n = len(reference["x"])
    need(n in (1534, 1535) and epoch in (1, 2) and profile in MODE, "roster")
    w, p, f = pack_header(pack, prior, prior_clock, n, profile)
    idx = r2.array(order, (n,), "<u4", "order")
    need(np.array_equal(np.sort(idx), np.arange(n, dtype="<u4")), "permutation")
    result = dict(
        epoch=epoch,
        clock=int(p[2]),
        updates=int(p[6]),
        skipped=int(p[7]),
        loss=float(f[6 * P + 8]),
        terms={"R": float(f[6 * P + 15]), "B": float(f[6 * P + 17])},
        counts=[int(v) for v in p[23:33]],
        pack_sha256=sha(pack),
        network_sha256=sha(pack[:4056]),
        science=None,
    )
    if audit is None:
        return result
    abits = r2.words(audit, n * ROW + K * CELL, "audit")
    rows = abits[: n * ROW].reshape(n, ROW)
    fs = rows.view("<f4")
    need(np.array_equal(rows[:, 0], idx), "audit_order")
    critic = critic_from_witness(reference)
    model32 = reference_model(problem, critic, np.float32)
    raw_model = reference_model(problem, tuple(a.astype("<f8") for a in critic), np.float64)
    rep_model = represented64(model32)
    stats = {}
    masks = {
        k: dict(sign_disagreements=0, sign_far_disagreements=0)
        for k in ("raw64", "represented64", "ordered32")
    }
    clock = prior_clock
    prev = r2.words(prior, 3 * P, "prior")
    sums = np.zeros(6)
    totalcounts = np.zeros(9, dtype="<u4")
    near_hinge = 0
    near_actor = 0
    min_margin = np.inf
    nonzero_b = 0
    guards = 0
    terminal_representation = {"raw64": 0, "represented64": 0, "ordered32": 0}
    for b in range(K):
        at, end = b * B, min((b + 1) * B, n)
        size = end - at
        ids = idx[at:end]
        x = reference["x"][ids].copy()
        x32 = x.astype("<f4")
        u = reference["u"][ids].astype("<f4")
        q = reference["q"][ids].astype("<f4")
        wrow, frow = rows[at:end], fs[at:end]
        nv = native_rows(wrow, frow, q, profile, model32, x32)
        score, meta = nv["score"], nv["meta"]
        cell = abits[n * ROW + b * CELL : n * ROW + (b + 1) * CELL]
        cf = cell.view("<f4")
        pre = cell[24 : 24 + 3 * P]
        post = cell[24 + 3 * P : 24 + 6 * P]
        g = cf[24 + 6 * P : 24 + 7 * P]
        gr = cf[24 + 7 * P : 24 + 8 * P]
        gb = cf[24 + 8 * P :]
        need(np.isfinite(cf[24:]).all() and np.all(post.view("<f4")[2 * P :] >= 0), "batch_finite")
        nz = int(np.any(g != 0))
        need(
            np.array_equal(pre, prev)
            and np.array_equal(cell[[0, 1, 2, 3, 4, 7]], [clock, clock + nz, size, at, nz, 0]),
            "adam_clock",
        )
        need((gr + gb).tobytes() == g.tobytes(), "combined_batch_gradient")
        if not nz:
            need(np.array_equal(pre, post), "adam_skip_retain")
        if profile == "B":
            need(not np.any(bits(gr)) and cell[8] == cell[10] == 0, "canonical_R_zero")
        nonzero_b += int(np.any(gb != 0))
        counts = nv["counts"]
        need(
            np.array_equal(cell[12:21], counts) and cell[23] == nv["near_hinge"],
            "batch_branch_counts",
        )
        need(
            cell[22] == nv["near"].sum() and cell[21] == bits(np.array([nv["margin"].min()]))[0],
            "batch_margin",
        )
        close(cf[8], float(frow[:, 9].astype("<f8").mean()), "batch_R_row_mean", stats)
        close(cf[9], float(frow[:, 10].astype("<f8").mean()), "batch_B_row_mean", stats)
        need(cell[5] == bits(np.array([np.float32(cf[8] + cf[9])]))[0], "batch_loss_sum")
        for k, actual in ((6, g), (10, gr), (11, gb)):
            close(cf[k], np.linalg.norm(actual.astype("<f8")), "batch_norm_" + str(k), stats)
        if profile == "RB":
            close(
                frow[:, 9],
                np.mean((frow[:, 1:3].astype("<f8") - u.astype("<f8")) ** 2, axis=1),
                "r_loss_each",
                stats,
            )
        pp, mm, vv = groups(pre.view("<f4"))
        oracles = rb_snapshot_oracles(problem, critic, x, x32, u, q, pp, mm, vv, clock, profile)
        # Independent stock path uses actual teacher and same actor/critic snapshot.
        stock, sg, sr = independently_stock(
            problem, critic, pp, x, u.astype("<f8"), q.astype("<f8"), profile
        )
        endpoint = compare_oracle_branches(oracles)
        o = oracles["raw64"]
        for key in profile:
            need(
                np.allclose(sr[key]["value"], o["terms"][key]["value"], atol=1e-10, rtol=1e-8),
                "stock_" + key + "_loss_TOL64",
            )
            close(sr[key]["value"], o["terms"][key]["value"], "stock_" + key + "_loss", stats)
            need(
                np.allclose(
                    r2.flatten(stock[key].gradients),
                    r2.flatten(o["terms"][key]["grads"]),
                    atol=1e-10,
                    rtol=1e-8,
                ),
                "stock_" + key + "_grad_TOL64",
            )
            close(
                r2.flatten(stock[key].gradients),
                r2.flatten(o["terms"][key]["grads"]),
                "stock_" + key + "_grad",
                stats,
            )
            need(sr[key]["invalid"] == o["terms"][key]["invalid"], "stock_invalid")
        need(
            np.allclose(r2.flatten(sg), r2.flatten(o["grads"]), atol=1e-10, rtol=1e-8),
            "stock_combined_TOL64",
        )
        close(r2.flatten(sg), r2.flatten(o["grads"]), "stock_combined", stats)
        # Discrete branch equality is an eligibility criterion, not a tolerance.
        for name, ref in oracles.items():
            terminal_representation[name] += compare_score_branch(
                nv, ref, name, endpoint, oracles["ordered32"]
            )
            for raw, want in ((nv["h"], ref["h"]), (nv["z"], ref["z"])):
                mismatch = (raw > 0) != (want > 0)
                far = mismatch & (np.maximum(abs(raw), abs(want)) > ACTOR_GUARD)
                masks[name]["sign_disagreements"] += int(mismatch.sum())
                masks[name]["sign_far_disagreements"] += int(far.sum())
                need(not far.any(), name + "_actor_mask_far")
                eligible(not mismatch.any(), name + "_actor_mask_precision")
            for label, a, v in (
                ("actor_y", frow[:, 1:3], ref["y"]),
                ("actor_raw", frow[:, 3:5], ref["raw"]),
                ("actor_h", nv["h"], ref["h"]),
                ("actor_z", nv["z"], ref["z"]),
                ("command", score[:, 21:23], ref["commands"]),
                ("q", score[:, 0], ref["hold"]["value"]),
                ("gap", nv["gap"], ref["gap"]),
                (
                    "endpoint",
                    score[ref["hold"]["valid"], 4:10],
                    ref["hold"]["y"][ref["hold"]["valid"]],
                ),
            ):
                close(a, v, name + "_" + label, stats)
            # Selective DS comparison uses masks derived independently from
            # raw64/represented64, never from native candidate mask bits.
            if name == "ordered32" and np.any(meta[:, 0] == 3):
                ref = corrected_ordered(
                    ref, raw_model, rep_model, model32, x, x32, pp, mm, vv, clock
                )
            close(
                score[:, 10:18],
                np.column_stack((ref["hold"]["dx"], ref["hold"]["du"])),
                name + "_score_grad",
                stats,
            )
            for label, actual, want in (
                ("g", g, ref["grads"]),
                ("post_p", post.view("<f4")[:P], ref["params"]),
                ("post_m", post.view("<f4")[P : 2 * P], ref["moments"]),
                ("post_v", post.view("<f4")[2 * P :], ref["variances"]),
            ):
                close(actual, r2.flatten(want), name + "_" + label, stats)
            need(ref["clock"] == clock + nz, name + "_adam_clock")
            close(gb, r2.flatten(ref["terms"]["B"]["grads"]), name + "_gB", stats)
            close(cf[9], ref["terms"]["B"]["value"], name + "_loss_B", stats)
            if profile == "RB":
                close(gr, r2.flatten(ref["terms"]["R"]["grads"]), name + "_gR", stats)
                close(cf[8], ref["terms"]["R"]["value"], name + "_loss_R", stats)
        # Independently inspect DS metadata on actual native commanded action;
        # this check is separate from actor-computed expected action.
        active = (score[:, 1] == 1) & (score[:, 2] == 0)
        if active.any():
            command = score[active, 21:23].copy()
            rawh = masked_evaluate(raw_model, x[active].copy(), command.astype("<f8"))
            reph = masked_evaluate(rep_model, x32[active].astype("<f8"), command.astype("<f8"))
            hs = np.column_stack((rawh["hidden_h"], rawh["hidden_k"]))
            rs = np.column_stack((reph["hidden_h"], reph["hidden_k"]))
            eligible(np.array_equal(hs > 0, rs > 0), "critic_reference_mask")
            want = hs > 0
            cond = masked_evaluate(
                model32, x32[active].copy(), command, masks=(want[:, :14], want[:, 14:])
            )
            close(
                score[active, 10:18],
                np.column_stack((cond["dx"], cond["du"])),
                "conditional_score_grad",
                stats,
            )
            for j, i in enumerate(np.flatnonzero(active)):
                m = meta[i]
                orig = np.r_[
                    ((int(m[9]) >> np.arange(14)) & 1) != 0,
                    ((int(m[10]) >> np.arange(14)) & 1) != 0,
                ]
                used = np.r_[
                    ((int(m[11]) >> np.arange(14)) & 1) != 0,
                    ((int(m[12]) >> np.arange(14)) & 1) != 0,
                ]
                need(np.array_equal(orig, m[13:41] > 0), "critic_orig_mask")
                ordinary = masked_evaluate(
                    model32,
                    x32[i : i + 1].copy(),
                    score[i : i + 1, 21:23].copy(),
                    masks=(orig[:14][None, :], orig[14:][None, :]),
                )
                close(m[5:7], ordinary["du"][0], "critic_ordinary_du", stats)
                need(np.array_equal(used, want[j]), "critic_mask_exact")
                need(
                    m[1] == np.min(abs(m[13:41])) and ((m[0] == 3) == (m[1] <= ACTOR_GUARD)),
                    "critic_guard_margin",
                )
                if m[0] == 3:
                    check_critic_ds(
                        raw_model,
                        x32[i : i + 1].copy(),
                        score[i : i + 1, 21:23].copy(),
                        want[j],
                        used,
                        m,
                    )
                    guards += 1
                else:
                    need(np.array_equal(orig, used) and not np.any(m[41:97]), "critic_far_mask")
        # Verify Adam update independently from actual combined gradient, including
        # when guard affected an ordered derivative. Never use it as a CPU optimizer.
        ps, ms, vs, t = actor_r_adam(pp, mm, vv, tuple(r2.unflat(g.copy())), clock)
        need(t == clock + nz, "observed_adam_clock")
        close(post.view("<f4"), r2.flatten((*ps, *ms, *vs)), "observed_adam_replay", stats)
        sums += cf[[5, 6, 8, 10, 9, 11]].astype("<f8") * size / n
        totalcounts += counts
        near_hinge += nv["near_hinge"]
        near_actor += int(nv["near"].sum())
        min_margin = min(min_margin, float(nv["margin"].min()))
        prev = post
        clock += nz
    need(
        clock == int(p[2])
        and np.array_equal(prev, w[: 3 * P])
        and np.array_equal(cell[24 + 6 * P :], w[3 * P : 6 * P]),
        "final_network_gradients",
    )
    need(
        np.array_equal(p[[13, 14, 19, 20, 21, 22]], cell[[5, 6, 8, 10, 9, 11]]),
        "final_tail_metrics",
    )
    need(np.array_equal(p[[33, 34, 35, 36, 37]], cell[[12, 13, 16, 17, 18]]), "native_tail_counts")
    need(
        np.array_equal(p[[23, 24, 25, 26, 27, 28, 29, 31, 30]], totalcounts)
        and p[32] == near_hinge
        and p[11] == near_actor
        and float(f[6 * P + 10]) == min_margin,
        "epoch_counts",
    )
    for j, k in enumerate((8, 9, 15, 16, 17, 18)):
        close(f[6 * P + k], sums[j], "epoch_metric_" + str(k), stats)
    need(nonzero_b > 0, "nontrivial_B_gradient")
    result["science"] = dict(
        metrics=stats,
        masks=masks,
        audit_sha256=sha(audit),
        nonzero_b=nonzero_b,
        guards=guards,
        terminal_representation=terminal_representation,
        r_norm=float(sums[3]),
        b_norm=float(sums[5]),
        rows=n,
        batches=K,
    )
    return result
