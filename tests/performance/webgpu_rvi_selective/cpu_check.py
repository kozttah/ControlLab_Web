"""F9 CPU checker for independent real software Worker, no training result claim."""

from __future__ import annotations

import base64
import hashlib
import json
import math
import os
from pathlib import Path
import sys

import numpy as np

from fixtures import arithmetic, inputs, physical, witnesses, sha

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from control_lab.core.optimal_webgpu_rvi_session import _digest, _canonical  # noqa: E402
from control_lab.optimization.optimal_control.webgpu_rvi_reference import (  # noqa: E402
    evaluate,
    greedy_reference,
)
from control_lab.optimization.optimal_control.webgpu_rvi_selective_precision import (  # noqa: E402
    masked_evaluate,
)

RECEIPT = Path(os.environ["RVSP_RECEIPT"])
PRIVATE = Path(os.environ["RVSP_PRIVATE"])
PROFILE = os.environ["RVSP_PROFILE"]
SEED = int(os.environ["RVSP_SEED"])
F = np.float32
ACTIONS = np.array([[0, 0], [-1, 0], [1, 0], [0, -1], [0, 1]], F)


class GateError(RuntimeError):
    def __init__(self, label, metrics=None):
        super().__init__(label)
        self.metrics = metrics


def check(x, label, metrics=None):
    if not x:
        raise GateError(label, metrics)


def p95(a):
    a = np.sort(a)
    return float(a[math.ceil(0.95 * len(a)) - 1]) if len(a) else 0.0


def maxabs(a):
    return float(np.max(np.abs(a), initial=0))


def decode(s, shape, label):
    check(type(s) is str and len(s) <= 16 * 1024**2, label + " encoding")
    a = base64.b64decode(s, validate=True)
    n = math.prod(shape)
    check(len(a) == n * 4, label + " bytes")
    b = np.frombuffer(a, dtype="<f4").reshape(shape)
    check(np.isfinite(b).all(), label + " finite")
    return b


def compare(a, b, label):
    check(np.array_equal(a, b), label)


def represented(m):
    r = dict(m, params=tuple(a.astype("<f8") for a in m["params"]), dt=float(F(m["dt"])))
    r["ir"] = {**m["ir"], "nodes": [{**n, "c": float(F(n["c"]))} for n in m["ir"]["nodes"]]}
    for key in [
        "state_lower",
        "state_upper",
        "target_lower",
        "target_upper",
        "center",
        "scale",
        "action_lower",
        "action_upper",
    ]:
        r[key] = m[key].astype("<f8")
    return r


def greedy_groups(states, meta):
    # Exact same arithmetic order as original WGSL projected(): step*d/scale, no normalization rewrite.
    xs = []
    us = []
    spans = []
    for i, x in enumerate(states):
        start = len(xs)
        xs.extend([x] * 5)
        us.extend(ACTIONS)
        initial = meta[i, 3:5]
        if int(meta[i, 0]) in (2, 3):
            direction = -meta[i, 7:9]
            scale = np.max(np.abs(direction))
            if scale > 0:
                seen = list(ACTIONS)
                for step in (F(0.25), F(0.5), F(1)):
                    cmd = np.clip(initial + step * direction / scale, F(-1), F(1))
                    if not any(np.array_equal(cmd, v) for v in seen):
                        xs.append(x)
                        us.append(cmd)
                        seen.append(cmd)
        spans.append((start, len(xs)))
    return np.asarray(xs, F), np.asarray(us, F), spans


def stage_oracle(m, states, commands, rows):
    dtype = m["params"][0].dtype
    q = evaluate(m, states.astype(dtype), commands.astype(dtype))
    v = rows[:, 1] == 1
    terminal = rows[:, 2] == 1
    compare(v, q["valid"], "stage valid")
    compare(terminal, q["terminal"], "stage terminal")
    grad = np.column_stack((q["dx"], q["du"]))
    smooth = (
        v
        & (np.min(rows[:, 18:21], axis=1) > 1e-4)
        & (np.minimum.reduce([q["dm"], q["tm"], q["kink"]]) > 1e-4)
    )
    e = rows[smooth, 10:18] - grad[smooth]
    report = dict(
        valid=int(v.sum()),
        excluded=int(v.sum() - smooth.sum()),
        score=maxabs(rows[v, 0] - q["value"][v]),
        endpoint=maxabs(rows[v, 4:10] - q["y"][v]),
        gradient=maxabs(e),
        relative95=p95(
            np.linalg.norm(e, axis=1) / np.maximum(1e-3, np.linalg.norm(grad[smooth], axis=1))
        ),
    )
    check(
        max(report[k] for k in ("score", "endpoint", "gradient", "relative95")) <= 1e-4,
        "stage numerical",
        report,
    )
    return q, report


def strict(values, valid):
    valid = np.flatnonzero(valid)
    return None if len(valid) == 0 else int(valid[np.argmin(values[valid])])


def unpack_masks(words):
    words = np.asarray(words)
    check(
        np.all(words == np.floor(words)) and np.all((words >= 0) & (words < 2**14)), "mask integer"
    )
    return ((words.astype(np.uint32)[:, None] >> np.arange(14, dtype=np.uint32)) & 1).astype(bool)


def compare_boundary(p, params, x, data):
    n = len(x)
    m, raw, *_ = physical(p, params)
    rep = represented(m)
    rows = decode(data["rows"], (n, 24), "teacher")
    tele = decode(data["telemetry"], (n, 4), "telemetry")
    meta = decode(data["metadata"], (n, 100), "metadata")
    check(np.isin(rows[:, [1, 2, 3, 23]], (0, 1)).all(), "teacher flags")
    check(np.isin(meta[:, 0], (0, 1, 2, 3)).all() and np.all(meta[:, 97:100] == 0), "guard status")
    v = rows[:, 1] == 1
    terminal = rows[:, 2] == 1
    active = np.isin(meta[:, 0], (2, 3))
    guard = meta[:, 0] == 3
    compare(v, meta[:, 0] != 0, "metadata valid")
    check(
        not np.any(terminal & ~v) and np.all(rows[:, 3] == 1) and np.all(rows[:, 23] == 0),
        "teacher finite",
    )
    check(
        np.all((rows[:, 0] >= 0) & (rows[:, 0] <= 1)) and np.all(np.abs(rows[:, 21:23]) <= 1),
        "teacher bounds",
    )
    check(
        np.all(rows[~v, 0] == 1)
        and np.all(rows[~v, 10:18] == 0)
        and np.array_equal(rows[~v, 4:10], x[~v])
        and np.all(rows[~v, 21:23] == 0)
        and np.all(rows[terminal, 10:18] == 0),
        "invalid/terminal sentinel",
    )
    check(
        np.all(tele[:, 0] == 5)
        and np.all(tele[:, 2] == v)
        and np.all(tele[:, 3] == v)
        and np.isin(tele[:, 1], (0, 1, 2, 3)).all(),
        "teacher telemetry",
    )
    check(np.all(meta[~guard, 41:97] == 0), "untriggered DS")
    # Terminal status denotes initial terminal (final may become terminal after descent).
    check(np.all(terminal[meta[:, 0] == 1]), "terminal initial")
    xs, us, spans = greedy_groups(x, meta)
    check(len(xs) == int(tele[:, :2].sum()), "reconstructed count")
    for i, (lo, hi) in enumerate(spans):
        check(hi - lo == 5 + int(tele[i, 1]), "per-row descent count")
    d = decode(data["diagnostic"], (len(xs), 24), "diagnostic")
    check(
        np.all(d[:, 3] == 1) and np.all(d[:, 23] == 0) and np.isin(d[:, [1, 2]], (0, 1)).all(),
        "diagnostic flags",
    )
    compare(us, d[:, 21:23], "diagnostic command")
    q32, s32 = stage_oracle(m, xs, us, d)
    q64, s64 = stage_oracle(raw, xs, us, d)
    qrep, srep = stage_oracle(rep, xs, us, d)
    local = {k: [] for k in ("fp32", "raw64", "represented")}
    projection_changed = 0
    projection_error = 0.0
    for i, (lo, hi) in enumerate(spans):
        start = strict(d[lo : lo + 5, 0], d[lo : lo + 5, 1] == 1)
        if start is None:
            check(not v[i] and hi - lo == 5, "no initial candidate")
            continue
        check(v[i] and np.array_equal(meta[i, 3:5], us[lo + start]), "strict initial winner")
        check(abs(float(meta[i, 2]) - float(d[lo + start, 0])) <= 1e-4, "initial score")
        check((meta[i, 0] == 1) == bool(d[lo + start, 2]), "initial terminal status")
        if active[i]:
            check(maxabs(meta[i, 5:7] - d[lo + start, 16:18]) <= 1e-4, "orig native du")
        # Stage-local strict minimum without incumbent, then compare full final selection.
        desc = strict(d[lo + 5 : hi, 0], d[lo + 5 : hi, 1] == 1) if hi > lo + 5 else None
        winner = lo + start
        if desc is not None and d[lo + 5 + desc, 0] < d[winner, 0]:
            winner = lo + 5 + desc
        if not np.array_equal(rows[i, 21:23], us[winner]):
            delta = np.max(np.abs(us[lo:hi] - rows[i, 21:23]), axis=1)
            exact = np.flatnonzero(delta == 0)
            matches = exact if len(exact) else np.flatnonzero(delta <= 2e-6)
            check(
                len(matches) == 1 and lo + int(matches[0]) == winner,
                "strict final cross-pipeline ordinal",
                dict(
                    row=i,
                    expected=winner - lo,
                    matches=len(matches),
                    action_delta=float(delta[winner - lo]),
                ),
            )
            projection_changed += 1
            projection_error = max(projection_error, float(delta[winner - lo]))
        check(abs(float(rows[i, 0]) - float(d[winner, 0])) <= 1e-4, "final selected score")
        for label, q in (("fp32", q32), ("raw64", q64), ("represented", qrep)):
            for sl, w in (
                (slice(lo, lo + 5), lo + start),
                (slice(lo + 5, hi), None if desc is None else lo + 5 + desc),
            ):
                qvalid = q["valid"][sl]
                if w is not None:
                    check(q["valid"][w], "local selected valid")
                    local[label].append(
                        max(0.0, float(q["value"][w] - np.min(q["value"][sl][qvalid])))
                    )
    stage = {"fp32": s32, "raw64": s64, "represented": srep}
    for label, values in local.items():
        stage[label].update(regret_max=maxabs(values), regret95=p95(values))
        check(
            stage[label]["regret_max"] <= 1e-4 and stage[label]["regret95"] <= 1e-5,
            "local regret",
            stage[label],
        )
    # Final teacher same snapshot, no regret exclusion.
    fin = {}
    for label, model in (("fp32", m), ("raw64", raw), ("represented", rep)):
        dtype = model["params"][0].dtype
        ref = greedy_reference(model, x.astype(dtype), np.zeros(2, dtype))
        compare(v, ref["admissible"], "teacher reference valid")
        q, met = stage_oracle(model, x, rows[:, 21:23], rows)
        regret = np.maximum(0, q["value"][v] - ref["scores"][v])
        met.update(
            regret_max=maxabs(regret),
            regret95=p95(regret),
            changed=int(np.any(rows[v, 21:23] != ref["actions"][v], axis=1).sum()),
        )
        check(met["regret_max"] <= 1e-4 and met["regret95"] <= 1e-5, "final teacher regret", met)
        fin[label] = met
    # Actual initial selected masks independently compared with raw64 oracle; verify sign effects.
    count = dict(
        no_proposal=int((meta[:, 0] == 0).sum()),
        terminal=int((meta[:, 0] == 1).sum()),
        safe=int((meta[:, 0] == 2).sum()),
        guarded=int(guard.sum()),
        resolved=int(guard.sum()),
        unresolved=0,
        sign_disagreement=0,
        false_negative=0,
        h_disagreement=0,
        k_disagreement=0,
        ds_error=0.0,
        du_original_error=0.0,
        du_used_error=0.0,
    )
    if active.any():
        x1 = x[active]
        u = meta[active, 3:5]
        z = meta[active]
        qm = masked_evaluate(m, x1, u)
        q = masked_evaluate(raw, x1.astype("<f8"), u.astype("<f8"))
        check(q["valid"].all() and not q["terminal"].any(), "initial raw matched")
        orig = z[:, 13:41]
        h = unpack_masks(z[:, 9])
        k = unpack_masks(z[:, 10])
        uh = unpack_masks(z[:, 11])
        uk = unpack_masks(z[:, 12])
        masks = np.column_stack((h, k))
        used = np.column_stack((uh, uk))
        ref = np.column_stack((q["hidden_h"], q["hidden_k"]))
        refmask = ref > 0
        compare(masks, orig > 0, "reported orig signs")
        compare(z[:, 1], np.min(np.abs(orig), axis=1), "guard margin")
        g = z[:, 0] == 3
        compare(g, z[:, 1] <= F(1e-4), "guard threshold")
        dif = masks != refmask
        count.update(
            sign_disagreement=int(dif.any(1).sum()),
            false_negative=int(dif[~g].any(1).sum()),
            h_disagreement=int(dif[:, :14].any(1).sum()),
            k_disagreement=int(dif[:, 14:].any(1).sum()),
        )
        check(count["false_negative"] == 0, "guard false negative", count)
        compare(used, refmask, "used signs")
        count["orig_hk_error"] = maxabs(orig - np.column_stack((qm["hidden_h"], qm["hidden_k"])))
        check(count["orig_hk_error"] <= 1e-4, "ordinary initial hk", count)
        if g.any():
            ds = z[g, 41:69].astype("<f8") + z[g, 69:97].astype("<f8")
            count["ds_error"] = maxabs(ds - ref[g])
            check(count["ds_error"] <= 1e-9, "DS hk error", count)
            small = np.abs(ref[g]) <= 1e-9
            # Natural roster must contain no unresolved cases; only exact-zero analytic witness separate.
            check(not small.any(), "natural unresolved", count)
            compare(ds > 0, refmask[g], "DS sign")
        # Compare against independent mask-only CPU VJP for the same selected command.
        qorig = masked_evaluate(m, x1, u, masks=(h, k))
        qfix = masked_evaluate(m, x1, u, masks=(uh, uk))
        count["du_original_error"] = maxabs(z[:, 5:7] - qorig["du"])
        count["du_used_error"] = maxabs(z[:, 7:9] - qfix["du"])
        check(max(count["du_original_error"], count["du_used_error"]) <= 1e-4, "initial du", count)
        check(np.array_equal(z[~g, 5:7], z[~g, 7:9]), "unguarded du unchanged")
    # Exact historic witness preserved at natural VANT0 before update2; require triggered.
    if PROFILE == "vant" and SEED == 0 and data["ordinal"] == 1 and data["split"] == "train":
        check(meta[1141, 0] == 3, "historic row guard")
    return dict(
        origins=n,
        candidates=len(xs),
        masks=count,
        stage=stage,
        final=fin,
        projection_nonbitwise=projection_changed,
        projection_delta=projection_error,
    )


def arithmetic_gate(records):
    out = {}
    for label, packed, truth, refused in arithmetic():
        rec = records[label]
        a = decode(rec, (len(truth), 3), "arith")
        compare(a[:, 2], refused.astype(F), "arithmetic refusal")
        got = a[:, 0].astype("<f8") + a[:, 1].astype("<f8")
        good = ~refused
        resolve = good & (np.abs(truth) > 1e-9)
        err = maxabs(got[good] - truth[good])
        if label == "sin":
            check(got[512] == 0, "sin exact zero")
        if label == "edge":
            check(got[0] == 0 and got[11] == 0, "edge exact zero")
        check(
            err <= 1e-9 and np.array_equal(got[resolve] > 0, truth[resolve] > 0),
            "arithmetic accuracy",
            dict(max_error=err),
        )
        out[label] = dict(
            rows=len(truth),
            refused=int(refused.sum()),
            resolved=int(resolve.sum()),
            marginal=int(good.sum() - resolve.sum()),
            max_error=err,
            input_hash=sha(packed),
            truth_hash=sha(truth),
        )
    return out


def witness_gate(records):
    reports = []
    corrected_witnesses = 0
    for (layer, s, p, params, x), rec in zip(witnesses(), records, strict=True):
        check(rec["layer"] == layer and rec["side"] == s, "frozen witness roster")
        if layer == "uncertain":
            check(rec["reason"] == "numerically_uncertain", "uncertain refusal")
            reports.append(dict(layer=layer, side=s, refused=True))
            continue
        out = decode(rec["rows"], (1, 24), "witness teacher")
        z = decode(rec["metadata"], (1, 100), "witness metadata")[0]
        old = decode(rec["originalVjp"], (1, 24), "witness native prior")
        base = decode(rec["originalGreedy"], (1, 24), "witness greedy")
        m, raw, *_ = physical(p, params)
        u = z[3:5].reshape(1, 2)
        check(z[0] == 3 and np.array_equal(u, np.array([[-1, 0]], F)), "witness selected guard")
        q = masked_evaluate(raw, x.astype("<f8"), u.astype("<f8"))
        ref = np.column_stack((q["hidden_h"], q["hidden_k"]))[0]
        hi_lo = z[41:69].astype("<f8") + z[69:97].astype("<f8")
        check(maxabs(hi_lo - ref) <= 1e-9, "witness DS accuracy")
        orig = np.concatenate(
            [unpack_masks(np.array([z[9]]))[0], unpack_masks(np.array([z[10]]))[0]]
        )
        used = np.concatenate(
            [unpack_masks(np.array([z[11]]))[0], unpack_masks(np.array([z[12]]))[0]]
        )
        compare(used, ref > 0, "witness correct mask")
        compare(orig, z[13:41] > 0, "witness actual orig mask")
        duorig = z[5:7]
        duused = z[7:9]
        check(maxabs(old[0, 16:18] - duorig) <= 1e-7, "witness native original du")
        qa = masked_evaluate(m, x, u, masks=(used[:14][None, :], used[14:][None, :]))
        qb = masked_evaluate(m, x, u, masks=(orig[:14][None, :], orig[14:][None, :]))
        check(
            maxabs(qa["du"][0] - duused) <= 1e-7 and maxabs(qb["du"][0] - duorig) <= 1e-7,
            "witness used du",
        )
        check(abs(float(old[0, 0]) - float(z[2])) <= 1e-4, "witness same initial score")
        if layer in ("h", "k"):
            j = 0 if layer == "h" else 14
            check(ref[j] == s * 2**-25, "witness analytical sign")
            mismatch = bool(orig[j]) != bool(used[j])
            if mismatch:
                corrected_witnesses += 1
                check(
                    abs(float(duorig[1] - duused[1])) > 1e-5,
                    "witness observable control derivative",
                )
                check(
                    (duorig[1] > 0 and duused[1] < 0) if s > 0 else (duorig[1] > duused[1] > 0),
                    "witness branch direction",
                )
            else:
                compare(orig, used, "already correct witness masks")
                compare(duorig, duused, "already correct witness du")
        else:
            check(ref[0] == 0 and hi_lo[0] == 0 and not used[0], "exact analytic zero")
        qout = evaluate(raw, x.astype("<f8"), out[:, 21:23].astype("<f8"))
        ref64 = greedy_reference(raw, x.astype("<f8"), np.zeros(2, "<f8"))
        q32 = evaluate(m, x, out[:, 21:23])
        ref32 = greedy_reference(m, x, np.zeros(2, F))
        regret = max(
            0.0,
            float(qout["value"][0] - ref64["scores"][0]),
            float(q32["value"][0] - ref32["scores"][0]),
        )
        check(
            regret <= 1e-5 and abs(float(out[0, 0]) - float(qout["value"][0])) <= 1e-4,
            "witness regret",
            dict(regret=regret),
        )
        reports.append(
            dict(
                layer=layer,
                side=s,
                actual_disagreement=bool(layer in ("h", "k") and mismatch),
                corrected=int(np.count_nonzero(orig != used)),
                du_delta=maxabs(duused - duorig),
                regret=regret,
                original_score=float(base[0, 0]),
                selective_score=float(out[0, 0]),
            )
        )
    check(len(reports) == 6, "witness count")
    check(
        corrected_witnesses >= 1,
        "native efficacy ND no actual mismatch",
        dict(corrected_witnesses=corrected_witnesses),
    )
    return reports


def main():
    receipt = json.loads(RECEIPT.read_text())
    check(receipt["stage"] == "browser_complete" and receipt["functional"], "browser receipt")
    check(PRIVATE.stat().st_size <= 32 * 1024**2, "private bound")
    raw = json.loads(PRIVATE.read_text())
    p, split, params = inputs(PROFILE, SEED)
    expected = [(0, "train"), (0, "validation"), (1, "train"), (1, "validation"), (2, "train")]
    reports = []
    try:
        for o, a in enumerate(params):
            m, _, vec, pair = physical(p, a)
            rep = pair[0].astype("<f8")
            resid = vec - (rep + pair[1].astype("<f8"))
            expected_hashes = dict(
                typed_hash=hashlib.sha256(_canonical(p.to_dict())).hexdigest(),
                split_hash=_digest(split),
                snapshot_hash=_digest(a),
                legacy_model_hash=_digest(m),
                physical_hash=sha(vec),
                represented_hash=sha(rep),
                hi_lo_hash=_digest(pair),
                residual_hash=sha(resid),
            )
            check(
                all(receipt["reports"][o]["identity"][k] == v for k, v in expected_hashes.items()),
                "CPU snapshot identity",
            )
        for data, (ordinal, key) in zip(raw["boundaries"], expected, strict=True):
            check(data["ordinal"] == ordinal and data["split"] == key, "boundary order")
            metrics = compare_boundary(p, params[ordinal], split[key], data)
            reports.append(dict(ordinal=ordinal, split=key, **metrics))
        for o, report in enumerate(receipt["reports"]):
            m = [q for q in reports if q["ordinal"] == o]
            c = report["optimized"]["counters"]
            check(
                sum(q["candidates"] for q in m)
                == c["greedyInitialScored"] + c["greedyDescentScored"],
                "CPU native candidate totals",
            )
            for k, field in (
                ("no_proposal", "noProposal"),
                ("terminal", "terminal"),
                ("safe", "unguarded"),
                ("guarded", "guarded"),
                ("resolved", "resolved"),
                ("unresolved", "unresolved"),
            ):
                check(sum(q["masks"][k] for q in m) == c[field], "CPU native guard totals")
        extra = {}
        if (PROFILE, SEED) == ("ring", 9):
            extra["arithmetic"] = arithmetic_gate(raw["arithmetic"])
        if (PROFILE, SEED) == ("ring", 17):
            extra["witnesses"] = witness_gate(raw["witnesses"])
        receipt.update(
            stage="complete", success=True, science=True, boundaries=reports, extra_science=extra
        )
        encoded = json.dumps(receipt, allow_nan=False, separators=(",", ":")) + "\n"
        check(len(encoded.encode()) <= 49152, "public receipt bound")
        RECEIPT.write_text(encoded)
    except GateError as exc:
        receipt.update(
            stage="cpu_failure",
            success=False,
            science=False,
            check_label=str(exc),
            metrics=exc.metrics,
            completed_boundaries=len(reports),
        )
        RECEIPT.write_text(json.dumps(receipt, allow_nan=False, separators=(",", ":")) + "\n")
        raise
    finally:
        PRIVATE.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
