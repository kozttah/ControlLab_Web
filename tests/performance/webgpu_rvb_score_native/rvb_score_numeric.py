"""Independent score/physical derivative comparison of actual native readback."""

from __future__ import annotations
import base64
import numpy as np
from rvb_score_fixtures import expected, sha
from control_lab.optimization.optimal_control.webgpu_rva_rb_reference import hold_scores
from control_lab.optimization.optimal_control.webgpu_rvi_selective_precision import (
    masked_evaluate,
)

TOL64 = dict(atol=1e-10, rtol=1e-8)
TOL32 = dict(atol=1e-5, rtol=1e-4)
GUARD = np.float32(1e-4)


def require(ok, tag):
    if not bool(ok):
        raise ValueError(tag)


def exact(a, b, tag):
    require(np.array_equal(a, b), tag)


def close(a, b, tag, tol=TOL32):
    require(np.allclose(a, b, **tol), tag)


def maxabs(a):
    return float(np.max(np.abs(a), initial=0))


def decode(payload, rows, width, tag):
    require(type(payload) is str and len(payload) <= 4 * 64 * 100 * 2, tag + " encoding")
    raw = base64.b64decode(payload, validate=True)
    require(len(raw) == 4 * rows * width, tag + " size")
    arr = np.frombuffer(raw, dtype="<f4").reshape(rows, width)
    require(np.isfinite(arr).all(), tag + " finite")
    return raw, arr


def mask(word):
    require(np.isfinite(word) and word == int(word) and 0 <= word < 2**14, "mask_word")
    return (int(word) & (1 << np.arange(14, dtype=np.uint32))) != 0


def fd_cell(c, reference):
    # Fixed detached physical commands, only smooth rows/branches. No
    # derivative claim at a kink or terminal/invalid boundary.
    q = reference["raw64"]
    rows = np.flatnonzero(
        reference["active"] & (q["dm"] > 1e-4) & (q["tm"] > 1e-4) & (q["kink"] > 1e-4)
    )
    maxerr = 0.0
    count = 0
    for row in rows:
        x = c["x"][row : row + 1]
        u = c["u"][row : row + 1]
        for j in range(2):
            hi, lo = u.copy(), u.copy()
            hi[0, j] += 1e-6
            lo[0, j] -= 1e-6
            if (
                hi[0, j] > c["raw_model"]["action_upper"][j]
                or lo[0, j] < c["raw_model"]["action_lower"][j]
            ):
                continue
            qp = hold_scores(c["raw_model"], x, hi)
            qm = hold_scores(c["raw_model"], x, lo)
            require(
                qp["valid"][0]
                and qm["valid"][0]
                and not qp["terminal"][0]
                and not qm["terminal"][0],
                "fd_branch",
            )
            a = masked_evaluate(c["raw_model"], x, hi)
            b = masked_evaluate(c["raw_model"], x, lo)
            exact(a["hidden_h"] > 0, b["hidden_h"] > 0, "fd_h_mask")
            exact(a["hidden_k"] > 0, b["hidden_k"] > 0, "fd_k_mask")
            fd = (qp["value"][0] - qm["value"][0]) / (2e-6)
            close(fd, q["du"][row, j], "fd_physical_du", dict(atol=1e-8, rtol=1e-5))
            maxerr = max(maxerr, abs(float(fd - q["du"][row, j])))
            count += 1
    return count, maxerr


def compare(c, record):
    n = len(c["x"])
    r = expected(c)
    q64 = r["raw64"]
    qrep = r["represented64"]
    q32 = r["ordered32"]
    require(record["name"] == c["name"] and record["n"] == n, "cell_roster")
    ob, rows = decode(record["score"], n, 24, "score")
    mb, meta = decode(record["meta"], n, 100, "meta")
    require(
        sha(ob) == record["score_sha256"] and sha(mb) == record["meta_sha256"],
        "observer_readback_hash",
    )
    require(
        np.isin(rows[:, [1, 2, 3, 23]], (0.0, 1.0)).all() and np.isin(meta[:, 0], range(6)).all(),
        "flags",
    )
    require(np.all(meta[:, 97:100] == 0), "meta_reserved")
    for key in ("valid", "terminal", "terminal_origin"):
        exact(q64[key], qrep[key], "fixture_branch_raw_rep")
        exact(q64[key], q32[key], "fixture_branch_fp32")
    if c["kind"] == "uncertain":
        require(
            n == 1
            and record["reason"] == "numerically_uncertain"
            and meta[0, 0] == 4
            and rows[0, 23] == 1,
            "uncertain_explicit_refusal",
        )
        require(
            rows[0, 1] == 0
            and rows[0, 2] == 0
            and rows[0, 3] == 1
            and rows[0, 0] == 1
            and np.all(rows[0, 10:18] == 0),
            "uncertain_sentinel",
        )
        exact(rows[:, 4:10], c["x32"], "uncertain_state")
        exact(rows[:, 21:23], c["u32"], "uncertain_command")
        return dict(
            n=n,
            sha256_score=sha(ob),
            sha256_meta=sha(mb),
            reason="numerically_uncertain",
            status_counts=[0, 0, 0, 0, 1, 0],
            valid=0,
        )
    require(record["reason"] is None and np.all(rows[:, 23] == 0), "no_unresolved_success")
    valid, terminal, origin = q64["valid"], q64["terminal"], q64["terminal_origin"]
    active = r["active"]
    invalid = ~valid
    exact(rows[:, 1].astype(bool), valid, "valid_branch")
    exact(rows[:, 2].astype(bool), terminal, "terminal_branch")
    exact(meta[:, 0] == 5, origin, "terminal_origin")
    exact(meta[:, 0] == 0, invalid, "invalid_status")
    exact(meta[:, 0] == 1, terminal & ~origin, "endpoint_status")
    exact(np.isin(meta[:, 0], (2, 3)), active, "active_status")
    require(np.all((rows[:, 0] >= 0) & (rows[:, 0] <= 1)), "bounded_score")
    exact(rows[:, 3].astype(bool), q32["finite"], "finite_branch")
    require(np.all(rows[valid, 3] == 1), "valid_finite")
    require(
        np.all(rows[invalid, 0] == 1)
        and np.all(rows[invalid, 10:18] == 0)
        and np.all(rows[invalid, 20] == 0),
        "invalid_sentinel",
    )
    require(
        np.all(rows[terminal, 10:18] == 0) and np.all(rows[origin, 0] == 0),
        "terminal_gradient",
    )
    exact(rows[invalid, 4:10], c["x32"][invalid], "invalid_state")
    exact(rows[origin, 4:10], c["x32"][origin], "origin_state")
    exact(
        meta[origin, 1:],
        np.zeros((int(origin.sum()), 99), dtype="<f4"),
        "origin_meta_canonical",
    )
    exact(
        meta[invalid],
        np.zeros((int(invalid.sum()), 100), dtype="<f4"),
        "invalid_meta_canonical",
    )
    exact(rows[:, 21:23], c["u32"], "actual_command")
    scores = {}
    endpoints = {}
    grads = {}
    for key, ref in (("raw64", q64), ("represented64", qrep), ("ordered32", q32)):
        close(rows[:, 0], ref["value"], key + "_score")
        close(rows[valid, 4:10], ref["y"][valid], key + "_endpoint")
        # Ordered32 VJP at guarded rows may intentionally recover masks.
        compare_rows = valid if key != "ordered32" else valid & (meta[:, 0] != 3)
        target = np.column_stack((ref["dx"], ref["du"]))
        close(rows[compare_rows, 10:18], target[compare_rows], key + "_gradient")
        scores[key] = maxabs(rows[:, 0] - ref["value"])
        endpoints[key] = maxabs(rows[valid, 4:10] - ref["y"][valid])
        grads[key] = maxabs(rows[compare_rows, 10:18] - target[compare_rows])
    ds_error = 0.0
    corrected = 0
    ordinary_mask_disagreement = 0
    conditional_error = 0.0
    if active.any():
        rawh = np.column_stack((r["raw_hk"]["hidden_h"], r["raw_hk"]["hidden_k"]))
        reph = np.column_stack((r["rep_hk"]["hidden_h"], r["rep_hk"]["hidden_k"]))
        exact(rawh > 0, reph > 0, "raw_rep_mask")
        # Independent conditional FP32 gradient uses raw64 masks, not
        # candidate-derived expected masks.
        target = np.column_stack((r["masked32"]["dx"], r["masked32"]["du"]))
        close(rows[active, 10:18], target, "conditional_fp32_gradient")
        conditional_error = maxabs(rows[active, 10:18] - target)
        for j, i in enumerate(np.flatnonzero(active)):
            m = meta[i]
            q = rows[i]
            orig = np.concatenate((mask(m[9]), mask(m[10])))
            used = np.concatenate((mask(m[11]), mask(m[12])))
            exact(orig, m[13:41] > 0, "origin_mask_bits")
            exact(used, rawh[j] > 0, "used_mask_exact")
            require(m[1] == np.min(np.abs(m[13:41])), "metadata_margin")
            require((m[0] == 3) == (m[1] <= GUARD), "guard_threshold")
            exact(m[3:5], c["u32"][i], "metadata_actual_command")
            close(m[2], q[0], "metadata_score")
            close(m[7:9], q[16:18], "metadata_used_du")
            # Original ordinary masks/derivatives checked separately.
            o = masked_evaluate(
                c["model32"],
                c["x32"][i : i + 1],
                c["u32"][i : i + 1],
                masks=(orig[:14][None, :], orig[14:][None, :]),
            )
            close(m[5:7], o["du"][0], "ordinary_du")
            diff = bool(np.any(orig != used))
            ordinary_mask_disagreement += int(diff)
            if m[0] == 3:
                ds = m[41:69].astype("<f8") + m[69:97].astype("<f8")
                exact(ds > 0, used, "ds_mask_exact")
                ds_error = max(ds_error, maxabs(ds - rawh[j]))
                require(maxabs(ds - rawh[j]) <= 1e-9, "ds_sign_accuracy")
                corrected += int(diff)
            else:
                exact(orig, used, "far_mask")
                exact(m[5:7], m[7:9], "far_du")
                require(np.all(m[41:97] == 0), "far_meta_reserved")
    if c["kind"] == "guard":
        require(n == 1 and meta[0, 0] == 3, "guard_witness_actual")
        if "zero" in c["name"]:
            require(
                meta[0, 41] + meta[0, 69] == 0 and not mask(meta[0, 11])[0],
                "exact_zero_guard",
            )
    count, fd_error = fd_cell(c, r)
    return dict(
        n=n,
        valid=int(valid.sum()),
        terminal=int(terminal.sum()),
        origin=int(origin.sum()),
        invalid=int(invalid.sum()),
        status_counts=[int(np.sum(meta[:, 0] == i)) for i in range(6)],
        reason=None,
        sha256_score=sha(ob),
        sha256_meta=sha(mb),
        score_error=scores,
        endpoint_error=endpoints,
        gradient_error=grads,
        conditional_fp32_error=conditional_error,
        ds_error=ds_error,
        ordinary_mask_disagreement=ordinary_mask_disagreement,
        corrected=corrected,
        fd_count=count,
        fd_max_error=fd_error,
    )
