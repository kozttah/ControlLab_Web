"""Independent F9 verifier of actual post-commit RVT bytes, not a GPU implementation."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import shutil
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from control_lab.core.optimal_webgpu_rvi_session import _digest  # noqa: E402
from control_lab.optimization.optimal_control.meshless_model import MeshlessModel  # noqa: E402
from control_lab.optimization.optimal_control.webgpu_rvi_reference import (  # noqa: E402
    SHAPES,
    _forward,
    evaluate,
    greedy_reference,
    initial_parameters,
)
from control_lab.optimization.optimal_control.webgpu_rvi_selective_precision import (  # noqa: E402
    masked_evaluate,
)

N, V, P = 1536, 96, 323
S, C, B = N + V, 256, 64
F = np.float32
TOL = dict(atol=1e-5, rtol=1e-4)
ACTIONS = np.asarray([[0, 0], [-1, 0], [1, 0], [0, -1], [0, 1]], F)
MAX_PACKET = 2 * 1024**2
MAX_PRIVATE = 64 * 1024**2
MAX_PUBLIC = 128 * 1024


class GateError(RuntimeError):
    def __init__(self, label, observed=None):
        super().__init__(label)
        self.observed = observed


def check(condition, label, observed=None):
    if not condition:
        raise GateError(label, observed)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def load_module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    check(spec is not None and spec.loader is not None, "module spec")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def json_bytes(value):
    return json.dumps(value, allow_nan=False, separators=(",", ":"), sort_keys=True).encode()


def p95(x):
    a = np.sort(x)
    return float(a[math.ceil(0.95 * len(a)) - 1]) if len(a) else 0.0


def maxabs(a):
    return float(np.max(np.abs(a), initial=0))


def exact(a, b, label):
    check(np.array_equal(a, b), label)


def bits_equal(a, b, label):
    check(a.shape == b.shape and a.dtype == b.dtype and a.tobytes() == b.tobytes(), label)


def hex64(v):
    return type(v) is str and len(v) == 64 and all(c in "0123456789abcdef" for c in v)


def atomic_receipt(path, receipt):
    b = json_bytes(receipt) + b"\n"
    check(len(b) <= MAX_PUBLIC, "public receipt bound")
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(b)
    os.replace(tmp, path)


def old_oracle():
    # Accepted F9 replay/FD/quality functions, source pinned in manifest. Do not
    # reuse its u2-specific main/packet schema or its historical gate verdict.
    return load_module(
        ROOT / "tests/performance/webgpu_rvi_train_worker/quality_check.py",
        "rvt_old_oracle",
    )


def problem_for(stage, profile, seed):
    if stage == "u2":
        check(profile in ("ring", "vant") and seed in (0, 9, 17), "u2 roster")
        mod = load_module(ROOT / "tests/unit/f6/test_webgpu_rvi_reference.py", "rvt_old_fixture")
        return mod.fixture(profile, seed), 2
    check(
        stage == "u40" and profile == "q01" and seed in (0, 9, 17, 7, 23, 41),
        "u40 roster",
    )
    mod = load_module(
        ROOT / "tests/unit/f6/test_webgpu_rvi_quality_reference.py",
        "rvt_quality_fixture",
    )
    problem, dto_sha = mod.quality_fixture(seed, final=seed in mod.FINAL_SEEDS)
    check(
        dto_sha == mod.DTO_HASHES[seed]
        and len(problem.test_battery.initial_states) == (8 if seed in mod.FINAL_SEEDS else 4),
        "Q01 frozen fixture",
    )
    return problem, 40


def bridge_json_identity(obj):
    """Predict Python bridge raw JSON scalar types, separately from typed DTO.

    Locked Pyodide toPy maps finite integral JS Number values to Python int.
    The frozen DTOs have no negative zero or non-safe integer; F7 refuses
    signed-zero raw scalars. The parsed typed DTO and all tensor bits remain
    independently checked. This is only the raw JSON representation identity.
    """
    if type(obj) is float:
        check(np.isfinite(obj) and not (obj == 0 and np.signbit(obj)), "bridge raw float")
        if obj.is_integer():
            check(abs(obj) <= 2**53 - 1, "bridge raw integer bound")
            return int(obj)
    if isinstance(obj, dict):
        return {k: bridge_json_identity(v) for k, v in obj.items()}
    if isinstance(obj, (tuple, list)):
        return [bridge_json_identity(v) for v in obj]
    return obj


def represented(m32, raw64):
    # Secondary reference is the rounded legacy f32 geometry/constants/dt
    # promoted to FP64, not a claim that original f64 physics are representable.
    r = dict(
        raw64,
        params=tuple(a.astype("<f8") for a in m32["params"]),
        dt=float(F(m32["dt"])),
    )
    r["ir"] = {
        **m32["ir"],
        "nodes": [{**n, "c": float(F(n["c"]))} for n in m32["ir"]["nodes"]],
    }
    for key in (
        "state_lower",
        "state_upper",
        "target_lower",
        "target_upper",
        "center",
        "scale",
        "action_lower",
        "action_upper",
    ):
        r[key] = m32[key].astype("<f8")
    return r


def candidates(meta):
    # Slot order and deduplication are independent of the kernel's output.
    # Every initial slot is distinct for the fixed symmetric normalized box.
    n = len(meta)
    commands = np.zeros((n, 8, 2), F)
    commands[:, :5] = ACTIONS
    present = np.zeros((n, 8), bool)
    present[:, :5] = True
    for row, data in enumerate(meta):
        if data[0] not in (2, 3):
            continue
        d = -data[7:9]
        scale = np.max(np.abs(d))
        if scale <= 0:
            continue
        seen = list(ACTIONS)
        for j, step in enumerate((F(0.25), F(0.5), F(1))):
            cmd = np.clip(data[3:5] + step * d / scale, F(-1), F(1))
            if not any(np.array_equal(cmd, earlier) for earlier in seen):
                commands[row, 5 + j] = cmd
                present[row, 5 + j] = True
            seen.append(cmd)
    return commands, present


def strict(scores, valid, incumbent=8, begin=0, end=8):
    winner = incumbent
    for j in range(begin, end):
        if valid[j] and (winner == 8 or scores[j] < scores[winner]):
            winner = j
    return winner


def unpack_mask(words):
    check(
        np.all(words == np.floor(words)) and np.all((words >= 0) & (words < 2**14)),
        "mask integer",
    )
    return ((words.astype(np.uint32)[:, None] >> np.arange(14, dtype=np.uint32)) & 1).astype(bool)


def guard_oracle(m32, raw, x, meta, profile, seed, ordinal, split):
    active = np.isin(meta[:, 0], (2, 3))
    guarded = meta[:, 0] == 3
    counts = {
        "no_proposal": int((meta[:, 0] == 0).sum()),
        "terminal": int((meta[:, 0] == 1).sum()),
        "safe": int((meta[:, 0] == 2).sum()),
        "guarded": int(guarded.sum()),
        "resolved": int(guarded.sum()),
        "unresolved": 0,
        "sign_disagreement": 0,
        "false_negative": 0,
        "h_disagreement": 0,
        "k_disagreement": 0,
        "ds_error": 0.0,
        "orig_hk_error": 0.0,
        "du_original_error": 0.0,
        "du_used_error": 0.0,
    }
    check(np.isin(meta[:, 0], (0, 1, 2, 3)).all(), "guard status")
    check(
        np.all(meta[:, 97:100] == 0) and np.all(meta[~guarded, 41:97] == 0),
        "metadata canary",
    )
    if active.any():
        z, x1 = meta[active], x[active]
        u = z[:, 3:5]
        qm = masked_evaluate(m32, x1, u)
        q = masked_evaluate(raw, x1.astype("<f8"), u.astype("<f8"))
        check(q["valid"].all() and not q["terminal"].any(), "initial raw matched")
        orig = z[:, 13:41]
        h, k, uh, uk = (unpack_mask(z[:, j]) for j in (9, 10, 11, 12))
        masks, used = np.column_stack((h, k)), np.column_stack((uh, uk))
        ref = np.column_stack((q["hidden_h"], q["hidden_k"]))
        refmask = ref > 0
        exact(masks, orig > 0, "reported orig signs")
        exact(z[:, 1], np.min(np.abs(orig), axis=1), "guard margin")
        g = z[:, 0] == 3
        exact(g, z[:, 1] <= F(1e-4), "guard threshold")
        dif = masks != refmask
        counts.update(
            sign_disagreement=int(dif.any(1).sum()),
            false_negative=int(dif[~g].any(1).sum()),
            h_disagreement=int(dif[:, :14].any(1).sum()),
            k_disagreement=int(dif[:, 14:].any(1).sum()),
        )
        check(counts["false_negative"] == 0, "guard false negative", counts)
        exact(used, refmask, "used signs")
        counts["orig_hk_error"] = maxabs(orig - np.column_stack((qm["hidden_h"], qm["hidden_k"])))
        check(counts["orig_hk_error"] <= 1e-4, "ordinary initial hk", counts)
        if g.any():
            ds = z[g, 41:69].astype("<f8") + z[g, 69:97].astype("<f8")
            counts["ds_error"] = maxabs(ds - ref[g])
            check(counts["ds_error"] <= 1e-9, "DS hk", counts)
            check(not (np.abs(ref[g]) <= 1e-9).any(), "natural unresolved", counts)
            exact(ds > 0, refmask[g], "DS signs")
        qo = masked_evaluate(m32, x1, u, masks=(h, k))
        qf = masked_evaluate(m32, x1, u, masks=(uh, uk))
        counts["du_original_error"] = maxabs(z[:, 5:7] - qo["du"])
        counts["du_used_error"] = maxabs(z[:, 7:9] - qf["du"])
        check(
            max(counts["du_original_error"], counts["du_used_error"]) <= 1e-4,
            "initial du",
            counts,
        )
        exact(z[~g, 5:7], z[~g, 7:9], "safe du unchanged")
    if profile == "vant" and seed == 0 and ordinal == 1 and split == "train":
        # Actual GPU-trained weights may differ from the old P04 frozen CPU
        # snapshot. Report the old failure ordinal without forcing a trigger.
        counts["historic_guard_status"] = int(meta[1141, 0])
    return counts


def lane_oracle(models, states, rows, tele, meta, witness):
    n = len(states)
    scores = witness[:, :8].copy().view("<f4")
    w = witness[:, 8]
    present = ((w[:, None] >> np.arange(8, dtype=np.uint32)) & 1).astype(bool)
    valid = ((w[:, None] >> np.arange(8, 16, dtype=np.uint32)) & 1).astype(bool)
    initial, final = (w >> 16) & 15, (w >> 20) & 15
    cmds, expected = candidates(meta)
    check((w >> 24 == 0).all(), "witness reserved")
    exact(present, expected, "lane presence dedupe")
    check(
        np.isfinite(scores).all() and ((scores >= 0) & (scores <= 1)).all(),
        "lane scores",
    )
    check(
        not np.any(valid & ~present) and (scores[~valid] == 1).all(),
        "lane invalid sentinel",
    )
    exact(present[:, :5].sum(1), tele[:, 0], "initial count")
    exact(present[:, 5:].sum(1), tele[:, 1], "descent count")
    selected = rows[:, 1] == 1
    projection_nonbitwise = 0
    projection_delta = 0.0
    local = {label: [] for label in models}
    row_idx, lane_idx = np.where(present)
    physical = cmds[row_idx, lane_idx]
    native = scores[row_idx, lane_idx]
    references = {}
    for label, model in models.items():
        dtype = model["params"][0].dtype
        q = evaluate(model, states[row_idx].astype(dtype), physical.astype(dtype))
        exact(valid[row_idx, lane_idx], q["valid"], "lane admissibility")
        err = maxabs(native[q["valid"]] - q["value"][q["valid"]])
        check(err <= 1e-4, "lane score", {"model": label, "max": err})
        ref_scores = np.ones((n, 8), dtype)
        ref_scores[row_idx, lane_idx] = q["value"]
        terminals = np.zeros((n, 8), bool)
        terminals[row_idx, lane_idx] = q["terminal"]
        references[label] = (ref_scores, terminals, err)
    for i in range(n):
        a = strict(scores[i], valid[i], end=5)
        b = strict(scores[i], valid[i], a, begin=5)
        check(initial[i] == a and final[i] == b, "native strict lane ordinal")
        if a == 8:
            check(not selected[i] and meta[i, 0] == 0 and b == 8, "no proposal witness")
            continue
        check(
            selected[i] and np.array_equal(meta[i, 3:5], cmds[i, a]),
            "initial witness action",
        )
        check(
            abs(float(meta[i, 2]) - float(scores[i, a])) <= 1e-4,
            "initial score witness",
        )
        if not np.array_equal(rows[i, 21:23], cmds[i, b]):
            delta = np.max(np.abs(cmds[i] - rows[i, 21:23]), axis=1)
            match = np.flatnonzero(present[i] & (delta == 0))
            if not len(match):
                match = np.flatnonzero(present[i] & (delta <= 2e-6))
            check(len(match) == 1 and int(match[0]) == b, "physical winner ordinal")
            projection_nonbitwise += 1
            projection_delta = max(projection_delta, float(delta[b]))
        check(abs(float(rows[i, 0]) - float(scores[i, b])) <= 1e-4, "final score witness")
        d = strict(scores[i], valid[i], begin=5)
        for label, (ref, terminals, _) in references.items():
            check(bool(terminals[i, a]) == (meta[i, 0] == 1), "initial terminal lane")
            # Final terminal uses actual selected physical action below; here
            # ensure reconstructed candidate terminal also matches.
            check(bool(terminals[i, b]) == bool(rows[i, 2]), "final terminal lane")
            for lo, hi, win in ((0, 5, a), (5, 8, d)):
                if win != 8:
                    local[label].append(
                        max(
                            0.0,
                            float(ref[i, win] - np.min(ref[i, lo:hi][valid[i, lo:hi]])),
                        )
                    )
    report = {}
    for label, vals in local.items():
        report[label] = dict(
            score=references[label][2], regret_max=maxabs(vals), regret95=p95(vals)
        )
        check(
            report[label]["regret_max"] <= 1e-4 and report[label]["regret95"] <= 1e-5,
            "stage regret",
            report[label],
        )
    return dict(
        candidates=int(present.sum()),
        stage=report,
        projection_nonbitwise=projection_nonbitwise,
        projection_delta=projection_delta,
    )


def teacher(problem, params, states, rows, tele, meta, witness, *, profile, seed, ordinal, split):
    from control_lab.optimization.optimal_control.webgpu_rvi_reference import (
        reference_model,
    )

    n = len(states)
    check(
        rows.shape == (n, 24)
        and tele.shape == (n, 4)
        and meta.shape == (n, 100)
        and witness.shape == (n, 9),
        "teacher shape",
    )
    check(
        all(a.dtype == np.dtype("<f4") and np.isfinite(a).all() for a in (rows, tele, meta))
        and witness.dtype == np.dtype("<u4"),
        "teacher typed finite",
    )
    m32 = reference_model(problem, params, np.float32)
    raw = reference_model(problem, tuple(a.astype("<f8") for a in params), np.float64)
    models = dict(fp32=m32, raw64=raw, represented=represented(m32, raw))
    check(
        np.isin(rows[:, [1, 2, 3, 23]], (0, 1)).all()
        and (rows[:, 3] == 1).all()
        and (rows[:, 23] == 0).all(),
        "teacher flags",
    )
    v = rows[:, 1] == 1
    t = rows[:, 2] == 1
    exact(v, meta[:, 0] != 0, "metadata valid")
    check(
        not np.any(t & ~v)
        and ((rows[:, 0] >= 0) & (rows[:, 0] <= 1)).all()
        and (np.abs(rows[:, 21:23]) <= 1).all(),
        "teacher bounds",
    )
    check(
        (rows[~v, 0] == 1).all()
        and (rows[~v, 10:18] == 0).all()
        and np.array_equal(rows[~v, 4:10], states[~v])
        and (rows[~v, 21:23] == 0).all()
        and (rows[t, 10:18] == 0).all(),
        "teacher sentinels",
    )
    check(
        (tele[:, 2] == v).all()
        and (tele[:, 3] == v).all()
        and np.isin(tele[:, 1], (0, 1, 2, 3)).all()
        and np.all(t[meta[:, 0] == 1]),
        "teacher telemetry",
    )
    lanes = lane_oracle(models, states, rows, tele, meta, witness)
    guards = guard_oracle(m32, raw, states, meta, profile, seed, ordinal, split)
    fin = {}
    for label, model in models.items():
        dtype = model["params"][0].dtype
        q = evaluate(model, states.astype(dtype), rows[:, 21:23].astype(dtype))
        ref = greedy_reference(model, states.astype(dtype), np.zeros(2, dtype))
        exact(v, q["valid"], "actual selected admissibility")
        exact(t, q["terminal"], "actual selected terminal")
        exact(v, ref["admissible"], "teacher reference valid")
        grad = np.column_stack((q["dx"], q["du"]))
        smooth = (
            v
            & (np.min(rows[:, 18:21], axis=1) > 1e-4)
            & (np.minimum.reduce([q["dm"], q["tm"], q["kink"]]) > 1e-4)
        )
        check(smooth.any(), "smooth teacher")
        err = rows[smooth, 10:18] - grad[smooth]
        regret = np.maximum(0.0, q["value"][v] - ref["scores"][v])
        met = dict(
            valid=int(v.sum()),
            excluded=int(v.sum() - smooth.sum()),
            score=maxabs(rows[v, 0] - q["value"][v]),
            endpoint=maxabs(rows[v, 4:10] - q["y"][v]),
            gradient=maxabs(err),
            relative95=p95(
                np.linalg.norm(err, axis=1) / np.maximum(1e-3, np.linalg.norm(grad[smooth], axis=1))
            ),
            regret_max=maxabs(regret),
            regret95=p95(regret),
            score_vs_greedy=maxabs(rows[:, 0] - ref["scores"]),
            changed=int(np.any(rows[v, 21:23] != ref["actions"][v], axis=1).sum()),
        )
        check(
            max(
                met[k]
                for k in (
                    "score",
                    "endpoint",
                    "gradient",
                    "relative95",
                    "regret_max",
                    "score_vs_greedy",
                )
            )
            <= 1e-4
            and met["regret95"] <= 1e-5,
            "final teacher numerical",
            {"model": label, **met},
        )
        fin[label] = met
    x = (states[v] - m32["center"]) / m32["scale"]
    pred, _ = _forward(x, params)
    residual = np.abs(pred[:, 0] - rows[v, 0])
    return (
        rows[:, 0],
        v,
        dict(
            origins=n,
            **lanes,
            masks=guards,
            final=fin,
            initial=int(tele[:, 0].sum()),
            descent=int(tele[:, 1].sum()),
            initialVjp=int(tele[:, 2].sum()),
            finalVjp=int(tele[:, 3].sum()),
            residual=dict(
                max=maxabs(residual),
                p95=p95(residual),
                mse=float(np.mean(residual**2)) if len(residual) else 0.0,
            ),
        ),
    )


def pack_parameters(words):
    out = []
    off = 0
    for shape in SHAPES:
        size = math.prod(shape)
        out.append(words[off : off + size].reshape(shape))
        off += size
    check(off == P and words.shape == (P,), "packed parameters")
    return tuple(out)


def packet(root, ordinal, updates):
    """Read a detached exact LE packet; never accumulate all raw boundaries."""
    path = root / f"boundary-{ordinal:02d}.bin"
    desc = root / f"boundary-{ordinal:02d}.json"
    check(
        path.is_file()
        and desc.is_file()
        and path.stat().st_size <= MAX_PACKET
        and desc.stat().st_size <= 16 * 1024,
        "private packet bounds",
    )
    b = path.read_bytes()
    m = json.loads(desc.read_text())
    check(
        set(m)
        == {
            "ordinal",
            "kind",
            "checkpoint",
            "permutation_hash",
            "permutation_count",
            "progress",
            "sha256",
        },
        "packet schema",
    )
    final = ordinal == updates
    n = N if final else S
    check(
        m["ordinal"] == ordinal
        and m["kind"] == ("final" if final else "update")
        and sha(b) == m["sha256"],
        "packet identity",
    )
    cp = m["checkpoint"]
    check(
        set(cp)
        == {
            "digest",
            "prior",
            "update",
            "clock",
            "identity",
            "history_entry",
            "history_sha",
        }
        and "owner" not in cp["identity"]
        and "token" not in cp["identity"],
        "checkpoint redaction",
    )
    check(
        hex64(cp["digest"])
        and hex64(cp["prior"])
        and type(cp["clock"]) is int
        and 0 <= cp["clock"] <= 24 * updates,
        "checkpoint metadata",
    )
    check(cp["update"] == (updates if final else ordinal + 1), "checkpoint ordinal")
    w = np.frombuffer(b, dtype="<u4")
    off = 0

    def read(shape, dtype):
        nonlocal off
        size = math.prod(shape)
        check(off + size <= len(w), "packet truncation")
        out = w[off : off + size].view(dtype).reshape(shape)
        off += size
        return out

    params = moments = variances = targets = perm = None
    if not final:
        check(
            type(m["permutation_count"]) is int
            and P < m["permutation_count"] <= N
            and hex64(m["permutation_hash"]),
            "permutation metadata",
        )
        params, moments, variances = (pack_parameters(read((P,), "<f4")) for _ in range(3))
        targets = read((S,), "<f4"), read((S,), "<u4")
        clock = read((1,), "<u4")[0]
        perm = read((m["permutation_count"],), "<u4")
        check(
            clock == cp["clock"]
            and all(np.isfinite(a).all() for a in (*params, *moments, *variances))
            and all((a >= 0).all() for a in variances),
            "checkpoint arrays",
        )
        check(
            np.isfinite(targets[0]).all()
            and ((targets[0] >= 0) & (targets[0] <= 1)).all()
            and np.isin(targets[1], (0, 1)).all()
            and (targets[0][targets[1] == 0] == 1).all(),
            "checkpoint targets",
        )
    else:
        check(
            m["permutation_count"] == 0 and m["permutation_hash"] is None,
            "final permutation",
        )
    rows, tele, meta, witness = (
        read((n, 24), "<f4"),
        read((n, 4), "<f4"),
        read((n, 100), "<f4"),
        read((n, 9), "<u4"),
    )
    check(off == len(w), "packet trailing bytes")
    return m, params, moments, variances, targets, perm, rows, tele, meta, witness


def summary_reduce(items):
    """Keep worst metrics across *all* individually checked boundaries."""
    check(bool(items), "summary nonempty")
    agg = dict(
        rows=sum(x["origins"] for x in items),
        candidates=sum(x["candidates"] for x in items),
    )
    agg["masks"] = {}
    for k in (
        "no_proposal",
        "terminal",
        "safe",
        "guarded",
        "resolved",
        "unresolved",
        "sign_disagreement",
        "false_negative",
        "h_disagreement",
        "k_disagreement",
    ):
        agg["masks"][k] = sum(d["masks"][k] for d in items)
    for k in ("ds_error", "orig_hk_error", "du_original_error", "du_used_error"):
        agg["masks"][k] = max(d["masks"][k] for d in items)
    for tag in ("stage", "final"):
        agg[tag] = {}
        for prec in ("fp32", "raw64", "represented"):
            keys = (
                ("score", "regret_max", "regret95")
                if tag == "stage"
                else (
                    "score",
                    "endpoint",
                    "gradient",
                    "relative95",
                    "regret_max",
                    "regret95",
                    "score_vs_greedy",
                )
            )
            agg[tag][prec] = {k: max(d[tag][prec][k] for d in items) for k in keys}
    agg["projection_nonbitwise"] = sum(d["projection_nonbitwise"] for d in items)
    agg["projection_delta"] = max(d["projection_delta"] for d in items)
    return agg


def quality_q01(problem, points, p_gpu, p_ref, seed):
    # Same independent external diagnostic enumeration, never feed labels back.
    from control_lab.optimization.optimal_control.meshless_gpi import (
        Network,
        _diagnose_meshless,
    )

    starts = tuple(problem.test_battery.initial_states)
    final = seed in (7, 23, 41)
    check(len(starts) == (8 if final else 4), "Q01 starts")
    disjoint = len(set(starts)) == len(starts) and not set(starts).intersection(
        map(tuple, np.concatenate([points["train"], points["validation"]]))
    )
    starts32 = np.asarray(starts, dtype="<f4")
    split32 = np.concatenate([points["train"], points["validation"]]).astype("<f4")
    disjoint = (
        disjoint
        and len(set(map(tuple, starts32))) == len(starts)
        and not set(map(tuple, starts32)).intersection(map(tuple, split32))
    )
    spec = problem.test_battery
    check(
        (
            spec.action_selection,
            spec.action_points,
            spec.substeps,
            spec.arrival_timeout,
            spec.post_contact_window,
        )
        == ("enumeration", 3, 3, 28, 3),
        "Q01 quality config",
    )
    model = MeshlessModel.from_problem(problem)
    arms = {}
    for name, p in (("fp64", p_ref), ("gpu_fp32", p_gpu), ("zero", None)):
        net = None
        actor = lambda _: np.zeros(2)  # noqa: E731
        if p is not None:
            net = Network(6, 1, np.random.default_rng(0), hidden_layers=(14, 14))
            net.params = [x.astype(np.float64) for x in p]
            actor = None
        result = _diagnose_meshless(problem, actor, spec, critic=net, model=model)
        check(len(result["rows"]) == len(starts), "Q01 trajectory count")
        rows = []
        for i, raw in enumerate(result["rows"]):
            xx, uu, tt = (np.asarray(raw[k]) for k in ("states", "actions", "times"))
            check(len(xx) == len(tt) == len(uu) + 1, "trajectory alignment")
            finite = bool(np.isfinite(xx).all() and np.isfinite(uu).all() and np.isfinite(tt).all())
            admissible = (
                finite
                and maxabs(xx) <= 1
                and maxabs(uu) <= 1
                and raw["stop_reason"] in ("observation_complete", "arrival_timeout")
            )
            rows.append(
                dict(
                    index=i,
                    kind="pilot" if i < 4 else "heldout",
                    reached=bool(raw["reached"]),
                    stayed=bool(raw["stayed"]),
                    window_completed=bool(raw["window_completed"]),
                    admissible=bool(admissible),
                    finite=finite,
                    arrival=raw["arrival_time"],
                    cost=raw["arrival_cost"],
                    reason=raw["stop_reason"],
                    outside=raw["outside_time"],
                    exits=raw["exits"],
                    max_distance=raw["max_distance"],
                    trajectory_hash=sha(
                        json_bytes({k: raw[k] for k in ("states", "actions", "times")})
                    ),
                )
            )
        arms[name] = rows

    def good(rows):
        return all(
            r["reached"]
            and r["stayed"]
            and r["window_completed"]
            and r["admissible"]
            and r["outside"] == 0
            and r["exits"] == 0
            for r in rows
        )

    zero = arms["zero"]
    zero_valid = all(
        r["finite"] and r["reason"] in ("observation_complete", "arrival_timeout", "domain_exit")
        for r in zero
    )
    eligible = (
        disjoint and good(arms["fp64"]) and zero_valid and not good(zero[4:] if final else zero)
    )
    if not eligible:
        return dict(status="ND", reason="reference_ineligible", disjoint=disjoint, arms=arms)
    ok = good(arms["gpu_fp32"])
    if ok:
        c, d = (np.asarray([r["cost"] for r in arms[name]]) for name in ("gpu_fp32", "fp64"))
        ok = bool(
            np.isfinite(c).all()
            and np.isfinite(d).all()
            and np.median(c) <= 1.05 * np.median(d) + 0.18
            and np.max(c) <= 1.05 * np.max(d) + 0.18
        )
    return dict(
        status="accepted" if ok else "rejected",
        reason="eligible",
        disjoint=disjoint,
        arms=arms,
    )


def witness_inputs():
    return load_module(
        ROOT / "tests/performance/webgpu_rvi_selective/fixtures.py",
        "rvt_witness_fixtures",
    )


def witnesses():
    return witness_inputs().witnesses()


def physical_witness(p, params):
    return witness_inputs().physical(p, params)


def decode_witness(s, shape, label):
    import base64

    check(type(s) is str and len(s) <= 131072, label + " encoding")
    b = base64.b64decode(s, validate=True)
    check(len(b) == math.prod(shape) * 4, label + " byte count")
    a = np.frombuffer(b, "<f4").reshape(shape)
    check(np.isfinite(a).all(), label + " finite")
    return a


def witness_subset_gate(records, seed):
    reports = []
    corrected_witnesses = 0
    rost = list(witnesses())
    roster = rost[{0: slice(0, 2), 9: slice(2, 4), 17: slice(4, 6)}[seed]]
    for (layer, s, p, params, x), rec in zip(roster, records, strict=True):
        check(rec["layer"] == layer and rec["side"] == s, "frozen witness roster")
        if layer == "uncertain":
            check(rec["reason"] == "numerically_uncertain", "uncertain refusal")
            reports.append(dict(layer=layer, side=s, refused=True))
            continue
        out = decode_witness(rec["rows"], (1, 24), "witness teacher")
        z = decode_witness(rec["metadata"], (1, 100), "witness metadata")[0]
        old = decode_witness(rec["originalVjp"], (1, 24), "witness native prior")
        base = decode_witness(rec["originalGreedy"], (1, 24), "witness greedy")
        m, raw, *_ = physical_witness(p, params)
        u = z[3:5].reshape(1, 2)
        check(
            z[0] == 3 and np.array_equal(u, np.array([[-1, 0]], F)),
            "witness selected guard",
        )
        q = masked_evaluate(raw, x.astype("<f8"), u.astype("<f8"))
        ref = np.column_stack((q["hidden_h"], q["hidden_k"]))[0]
        hi_lo = z[41:69].astype("<f8") + z[69:97].astype("<f8")
        check(maxabs(hi_lo - ref) <= 1e-9, "witness DS accuracy")
        orig = np.concatenate([unpack_mask(np.array([z[9]]))[0], unpack_mask(np.array([z[10]]))[0]])
        used = np.concatenate(
            [unpack_mask(np.array([z[11]]))[0], unpack_mask(np.array([z[12]]))[0]]
        )
        exact(used, ref > 0, "witness correct mask")
        exact(orig, z[13:41] > 0, "witness actual orig mask")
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
                exact(orig, used, "already correct witness masks")
                exact(duorig, duused, "already correct witness du")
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
    check(len(reports) == 2, "witness count")
    check(
        corrected_witnesses >= 1 if seed in (0, 9) else corrected_witnesses == 0,
        "native efficacy ND no actual mismatch",
        dict(corrected_witnesses=corrected_witnesses),
    )
    return reports


def main():
    receipt_path = Path(os.environ["RVT_RECEIPT"])
    private = Path(os.environ["RVT_PRIVATE"])
    stage, profile, seed = (
        os.environ["RVT_STAGE"],
        os.environ["RVT_PROFILE"],
        int(os.environ["RVT_SEED"]),
    )
    receipt = json.loads(receipt_path.read_text())
    phase = "cpu_input"
    ordinal = -1
    split = None
    try:
        problem, updates = problem_for(stage, profile, seed)
        check(
            private.is_dir() and not private.is_symlink() and private.stat().st_mode & 0o077 == 0,
            "private directory",
        )
        roster = {f"boundary-{i:02d}.{ext}" for i in range(updates + 1) for ext in ("bin", "json")}
        # Additional isolated native diagnostic packet, not part of the train.
        roster.add("diagnostic.json")
        if stage == "u2" and profile == "ring":
            roster.add("witness.json")
        check(
            {p.name for p in private.iterdir()} == roster
            and all(
                p.is_file() and not p.is_symlink() and p.stat().st_mode & 0o077 == 0
                for p in private.iterdir()
            ),
            "private roster",
        )
        check(
            sum(p.stat().st_size for p in private.iterdir()) <= MAX_PRIVATE,
            "private total cap",
        )
        check(
            receipt.get("stage") == "browser_complete"
            and receipt.get("software") is True
            and receipt.get("functional") is True
            and (receipt.get("profile"), receipt.get("seed"), receipt.get("workload"))
            == (profile, seed, stage),
            "browser witness identity",
        )
        model = MeshlessModel.from_problem(problem)
        points = model.sample_splits(N, V, 1, seed)
        states = np.concatenate((points["train"], points["validation"])).astype("<f4")
        rng = np.random.default_rng(np.random.SeedSequence(seed).spawn(2)[0])
        p = initial_parameters(rng, np.float32)
        m, v = (tuple(np.zeros_like(a) for a in p) for _ in range(2))
        clock = 0
        prev = receipt["initial_checkpoint"]
        check(hex64(prev), "initial checkpoint witness")
        phase = "cpu_reference"
        from control_lab.optimization.optimal_control.webgpu_rvi_selective_train_reference import (
            train_selective_reference,
            reference_inputs,
            production_reference,
        )

        independent = reference_inputs(problem)
        iid = independent["identity"]
        bridge = reference_inputs(problem, raw=bridge_json_identity(problem.to_dict()))["identity"]
        check(
            all(bridge[k] == iid[k] for k in iid if k != "raw_hash"),
            "bridge typed identity",
        )
        check(
            receipt["identity"]["raw_hash"] == bridge["raw_hash"],
            "independent bridge raw hash",
        )
        proof = receipt["identity"]
        for actual, expected in (
            ("typed_hash", "typed_hash"),
            ("split_hash", "split32_hash"),
            ("snapshot_hash", "initial32_hash"),
            ("physical_hash", "physical_hash"),
            ("represented_hash", "represented_hash"),
            ("hi_lo_hash", "hi_lo_hash"),
            ("residual_hash", "residual_hash"),
        ):
            check(proof[actual] == iid[expected], "independent identity " + actual)
        check(
            proof["profile"] == profile and proof["seed"] == seed and proof["updates"] == updates,
            "independent identity roster",
        )
        r32 = train_selective_reference(problem, np.float32, mode="base", trace=False)
        r64 = train_selective_reference(problem, np.float64, mode="base", trace=False)
        check(
            len(r32["updates"]) == len(r64["updates"]) == updates
            and r32["stop_reason"] == r64["stop_reason"] == "epoch_limit",
            "independent updates",
        )
        production = production_reference(problem)
        check(
            production["audit"] is True
            and production["actual_updates"] == updates
            and production["stop_reason"] == "epoch_limit",
            "actual production reference",
        )
        check(
            production["inputs"] == iid
            and len(production["teacher_rows"]) == 2 * updates + 1
            and production["evaluations"]
            == sum(t["evaluations"] for t in production["teacher_rows"]),
            "production teacher identity",
        )
        if stage == "u40":
            expected_checkpoints = {
                0: "860187f7e7baa419746c8ef5c4d186a9bea30a5c4ab69266a4beaddf27459bc6",
                9: "b9d16f29d436c03e98fda29c2b1b5c59a52a4dd5be658c5c46dabc8458aae6eb",
                17: "953723a91a6c840d841d3369984c1b45e4ac8b9e4f834e5229f581f6213b667b",
                7: "03befea8af8a14a23b88ed3900b60ad691189f60827b7605117da7a7b251c441",
                23: "556be8499d54e5be08287eb79ff0a0bda6725596dce05b02d4126784d64ffe59",
                41: "367255ab882f1d94ef963901417ee84eecbe0d6fcca4b3a81bd03f15fda1e5b8",
            }
            check(
                production["checkpoint_sha"] == expected_checkpoints[seed],
                "Q01 historical production checkpoint",
            )
            check(
                r32["clock"] == r64["clock"] == production["clock"] == 960,
                "Q01 reference clock",
            )
        else:
            check(
                production["clock"] == r64["clock"]
                and all(
                    np.allclose(a, b, atol=1e-10, rtol=1e-8)
                    for a, b in zip(production["params"], r64["params"], strict=True)
                ),
                "u2 production FP64 independent",
            )
        old = old_oracle()
        reports = []
        trajectory = []
        history = []
        for ordinal in range(updates + 1):
            phase = "cpu_teacher"
            d, np_, nm, nv, target, perm, rows, tel, meta, wit = packet(private, ordinal, updates)
            final = ordinal == updates
            cp = d["checkpoint"]
            check(
                cp["prior"] == prev and (cp["digest"] == prev if final else cp["digest"] != prev),
                "checkpoint digest chain",
            )
            check(cp["identity"] == receipt["identity"], "checkpoint sanitized identity")
            check(
                hex64(cp["history_sha"])
                and (cp["history_entry"] is None if final else type(cp["history_entry"]) is dict),
                "checkpoint compact history",
            )
            if final:
                check(
                    cp["history_sha"] == sha(json_bytes(history)) and len(history) == updates,
                    "final history digest",
                )
            check(
                d["sha256"] == receipt["boundaries"][ordinal]["sha256"],
                "packet SHA witness",
            )
            parts = []
            for split, a, b in (
                (("train", 0, N),) if final else (("train", 0, N), ("validation", N, S))
            ):
                score, valid, rep = teacher(
                    problem,
                    p,
                    states[a:b],
                    rows[a:b],
                    tel[a:b],
                    meta[a:b],
                    wit[a:b],
                    profile=profile,
                    seed=seed,
                    ordinal=ordinal,
                    split=split,
                )
                reports.append(rep)
                parts.append((score, valid, rep))
            progress = d["progress"]
            # Reduced progress at end of teacher before the first minibatch.
            check(
                progress["processed"] == (N if final else S)
                and progress["active"] == int(parts[0][1].sum())
                and progress["validation"] == (0 if final else int(parts[1][1].sum()))
                and progress["clock"] == clock
                and progress["error"] == 0
                and not progress["unchanged"],
                "reduced teacher identity",
            )
            for k in ("initial", "descent", "initialVjp", "finalVjp"):
                check(progress[k] == sum(t[2][k] for t in parts), "reduced teacher counts")
            for native_key, key in (
                ("noProposal", "no_proposal"),
                ("terminal", "terminal"),
                ("unguarded", "safe"),
                ("resolved", "resolved"),
                ("unresolved", "unresolved"),
                ("disagreement", "sign_disagreement"),
            ):
                check(
                    progress[native_key] == sum(t[2]["masks"][key] for t in parts),
                    "reduced guard counts",
                )
            if final:
                check(cp["clock"] == clock, "fresh final clock")
                if stage == "u40":
                    check(clock == 960, "Q01 actual full clock")
                break
            phase = "cpu_adam"
            score, valid = parts[0][:2]
            target_scores = np.concatenate([t[0] for t in parts]).astype("<f4")
            target_mask = np.concatenate([t[1] for t in parts]).astype("<u4")
            bits_equal(target[0], target_scores, "actual pack scores")
            bits_equal(target[1], target_mask, "actual pack masks")
            expected = rng.permutation(int(valid.sum())).astype("<u4")
            bits_equal(perm, expected, "F1 exact permutation")
            check(_digest(expected) == d["permutation_hash"], "F1 permutation digest")
            entry = cp["history_entry"]
            check(
                set(entry)
                == {
                    "update",
                    "clock",
                    "active",
                    "validation_active",
                    "permutation_hash",
                    "targets_hash",
                    "prior",
                    "snapshot_hash",
                },
                "history schema",
            )
            target_digest = _digest(
                {
                    "train": {"scores": target[0][:N], "mask": target[1][:N]},
                    "validation": {"scores": target[0][N:], "mask": target[1][N:]},
                }
            )
            check(
                entry
                == dict(
                    update=ordinal + 1,
                    clock=cp["clock"],
                    active=int(valid.sum()),
                    validation_active=int(parts[1][1].sum()),
                    permutation_hash=d["permutation_hash"],
                    targets_hash=target_digest,
                    prior=prev,
                    snapshot_hash=_digest(np_),
                ),
                "history hashes independently regenerated",
            )
            history.append(entry)
            check(
                cp["history_sha"] == sha(json_bytes(history)),
                "checkpoint history digest",
            )

            a, b, c, k, replay_metrics = old.replay(
                problem, states[:N], p, m, v, clock, score, valid, perm
            )
            check(
                k == cp["clock"] == clock + math.ceil(int(valid.sum()) / B),
                "actual checkpoint clock",
            )
            errors = {}
            for key, got, want in (
                ("params", np_, a),
                ("moments", nm, b),
                ("variances", nv, c),
            ):
                errors[key] = max(maxabs(g - w) for g, w in zip(got, want, strict=True))
                check(
                    all(np.allclose(g, w, **TOL) for g, w in zip(got, want, strict=True)),
                    "actual Adam replay",
                    errors,
                )
            cur = dict(params=np_, moments=nm, variances=nv)
            trajectory.append(
                dict(
                    ordinal=ordinal,
                    clock=k,
                    active=int(valid.sum()),
                    digest=cp["digest"],
                    pack_sha=d["sha256"],
                    adam_replay_error=errors,
                    replay_operational=replay_metrics,
                    fp32_drift=old.state_drift(cur, r32["updates"][ordinal]),
                    fp64_drift=old.state_drift(cur, r64["updates"][ordinal]),
                    residual_train=parts[0][2]["residual"],
                    residual_val=parts[1][2]["residual"],
                )
            )
            p, m, v, clock = np_, nm, nv, k
            prev = cp["digest"]
            # Views refer only to the current record bytes; CP arrays persist
            # from exactly one preceding commit, not the entire trajectory.
        phase = "cpu_diagnostic"
        diagnostic = old.diagnostic(
            problem,
            r32,
            states[:N],
            json.loads((private / "diagnostic.json").read_text()),
        )
        witness_result = None
        if stage == "u2" and profile == "ring":
            phase = "cpu_witness"
            witness_result = witness_subset_gate(
                json.loads((private / "witness.json").read_text()), seed
            )
        phase = "cpu_quality"
        if stage == "u2":
            quality = old.control_quality(problem, profile, points, p, r64["params"])
            original = np.asarray(problem.test_battery.initial_states)
            held = (
                np.asarray(
                    [
                        [round(0.46 * np.sin((i + 1) * (k + 1)), 8) for i in range(6)]
                        for k in range(4, 8)
                    ]
                )
                if profile == "ring"
                else model.sample_splits(1, 1, 4, seed=20261226)["test"]
            )
            starts32 = np.concatenate((original, held)).astype("<f4")
            check(
                len(set(map(tuple, starts32))) == 8
                and not set(map(tuple, starts32)).intersection(map(tuple, states)),
                "u2 rounded quality disjoint",
            )
        else:
            # Reference must be the independent actual production FP64 Q01,
            # not the GPU trajectory or a better post-hoc reference.
            quality = quality_q01(problem, points, p, production["params"], seed)
        phase = "complete"
        success = quality["status"] == "accepted" or (stage == "u2" and quality["status"] == "ND")
        receipt.update(
            stage="complete" if success else "quality_rejected",
            success=success,
            science=True,
            aggregate=summary_reduce(reports),
            production_reference=dict(
                checkpoint_sha=production["checkpoint_sha"],
                clock=production["clock"],
                evaluations=production["evaluations"],
                actual_updates=production["actual_updates"],
                identity=iid,
                bridge_raw_hash=bridge["raw_hash"],
            ),
            independent_references=dict(
                fp32_clock=r32["clock"],
                fp64_clock=r64["clock"],
                fp32_evaluations=r32["evaluations"],
                fp64_evaluations=r64["evaluations"],
            ),
            trajectory=trajectory,
            final_teacher=reports[-1],
            diagnostic=diagnostic,
            witness=witness_result,
            quality=quality,
        )
        atomic_receipt(receipt_path, receipt)
        check(success, "eligible quality failed")
    except Exception as e:
        if receipt.get("stage") != "quality_rejected":
            receipt.update(
                stage=phase,
                success=False,
                science=False,
                ordinal=ordinal,
                split=split,
                check_label=str(e) if isinstance(e, GateError) else "cpu_exception",
            )
            if isinstance(e, GateError) and e.observed is not None:
                receipt["numeric_failure"] = e.observed
            atomic_receipt(receipt_path, receipt)
        raise
    finally:
        if private.is_dir() and not private.is_symlink():
            shutil.rmtree(private)


if __name__ == "__main__":
    main()
