"""F9-only CPU science and control-quality gate; reads private ephemeral Worker data."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import math
import os
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from control_lab.core.optimal_webgpu_rvi_session import _digest  # noqa: E402
from control_lab.optimization.optimal_control.meshless_gpi import Network, _diagnose_meshless  # noqa: E402
from control_lab.optimization.optimal_control.meshless_model import MeshlessModel  # noqa: E402
from control_lab.optimization.optimal_control.webgpu_rvi_reference import (  # noqa: E402
    SHAPES,
    _forward,
    adam_step,
    evaluate,
    greedy_reference,
    initial_parameters,
    reference_model,
    regression_gradient,
    train_reference,
)

N = 1536
V = 96
P = 323
TOL = dict(atol=1e-5, rtol=1e-4)


class GateError(RuntimeError):
    """Only bounded predetermined labels cross into public receipt."""


class TeacherNumericalError(GateError):
    def __init__(self, label, diagnostic):
        super().__init__(label)
        self.diagnostic = diagnostic


def check(cond, label):
    if not cond:
        raise GateError(label)


def canon(value):
    return json.dumps(value, allow_nan=False, separators=(",", ":"), sort_keys=True).encode()


def sha(value):
    return hashlib.sha256(value).hexdigest()


def p95(a):
    a = np.sort(a)
    return float(a[math.ceil(0.95 * len(a)) - 1]) if len(a) else 0.0


def maxabs(a):
    return float(np.max(np.abs(a), initial=0.0))


def close(a, b, label, **tol):
    check(np.shape(a) == np.shape(b) and np.isfinite(a).all() and np.isfinite(b).all(), label)
    check(np.allclose(a, b, **tol), label)
    return maxabs(a - b)


def floats(raw, shape, label):
    a = np.asarray(raw)
    check(a.shape == shape and a.dtype.kind in "fiu" and np.isfinite(a).all(), label)
    b = a.astype(np.float32)
    check(np.array_equal(a, b.astype(a.dtype)), label + " binary32")
    return b


def pack(raw, label):
    check(isinstance(raw, list) and len(raw) == 6, label)
    return tuple(floats(a, s, label) for a, s in zip(raw, SHAPES, strict=True))


def checkpoint(raw):
    check(
        set(raw)
        == {
            "params",
            "moments",
            "variances",
            "clock",
            "update",
            "digest",
            "permutation_hash",
            "train_scores",
            "train_mask",
            "val_scores",
            "val_mask",
        },
        "checkpoint schema",
    )
    for k in ("clock", "update"):
        check(type(raw[k]) is int and 0 <= raw[k] <= (48 if k == "clock" else 2), k)
    for k in ("digest", "permutation_hash"):
        check(
            isinstance(raw[k], str)
            and len(raw[k]) == 64
            and all(c in "0123456789abcdef" for c in raw[k]),
            k,
        )
    p, m, v = (pack(raw[k], k) for k in ("params", "moments", "variances"))
    check(all((a >= 0).all() for a in v), "variance")
    targets = {}
    for tag, n in (("train", N), ("val", V)):
        s = floats(raw[tag + "_scores"], (n,), "checkpoint scores")
        mask = np.asarray(raw[tag + "_mask"])
        check(
            mask.shape == (n,) and mask.dtype.kind in "fiu" and np.isin(mask, (0, 1)).all(),
            "checkpoint mask",
        )
        valid = mask.astype(bool)
        check((s >= 0).all() and (s <= 1).all() and (s[~valid] == 1).all(), "checkpoint sentinel")
        targets[tag] = (s, valid)
    return p, m, v, raw["clock"], targets


def teacher(problem, params, states, packed_rows, context=None):
    n = len(states)
    arr = floats(packed_rows, (28 * n,), "teacher packed")
    rows = arr[: 24 * n].reshape(n, 24)
    tele = arr[24 * n :].reshape(n, 4)
    check(np.isin(rows[:, [1, 2, 3, 23]], (0, 1)).all(), "teacher flags")
    valid = rows[:, 1] == 1
    terminal = rows[:, 2] == 1
    check(valid.any() and (rows[:, 3] == 1).all() and (rows[:, 23] == 0).all(), "teacher valid")
    check(
        not np.any(terminal & ~valid) and np.all((rows[:, 0] >= 0) & (rows[:, 0] <= 1)),
        "teacher scores",
    )
    check(
        (rows[~valid, 0] == 1).all()
        and (rows[~valid, 10:18] == 0).all()
        and np.array_equal(rows[~valid, 4:10], states[~valid])
        and (rows[~valid, 21:23] == 0).all(),
        "teacher invalid sentinel",
    )
    check((rows[terminal, 10:18] == 0).all(), "terminal gradient")
    check((np.abs(rows[:, 21:23]) <= 1).all(), "teacher commands")
    check(
        (tele[:, 0] == 5).all()
        and (tele[:, 2] == valid).all()
        and (tele[:, 3] == valid).all()
        and np.isin(tele[:, 1], (0, 1, 2, 3)).all()
        and (tele[~valid, 1] == 0).all(),
        "teacher telemetry",
    )
    scores = rows[:, 0]
    u = rows[:, 21:23]
    m32 = reference_model(problem, params, np.float32)
    m64 = reference_model(problem, tuple(a.astype(np.float64) for a in params), np.float64)
    ref32 = greedy_reference(m32, states, np.zeros(2, np.float32))
    ref64 = greedy_reference(m64, states.astype(np.float64), np.zeros(2, np.float64))
    # Matched physical states and actual selected commands, not control from another precision.
    q32 = evaluate(m32, states, u)
    q64 = evaluate(m64, states.astype(np.float64), u.astype(np.float64))
    check(
        all(np.array_equal(valid, q["admissible"]) for q in (ref32, ref64)),
        "teacher reference mask",
    )
    check(
        all(
            np.array_equal(valid, q["valid"]) and np.array_equal(terminal, q["terminal"])
            for q in (q32, q64)
        ),
        "teacher matched mask terminal",
    )
    score = max(maxabs(scores[valid] - q["value"][valid]) for q in (q32, q64))
    endpoint = max(maxabs(rows[valid, 4:10] - q["y"][valid]) for q in (q32, q64))
    smooth = valid & (np.min(rows[:, 18:21], axis=1) > 1e-4)
    check(smooth.any(), "smooth teacher")
    grad = rows[smooth, 10:18]
    errors = [grad - np.column_stack((q["dx"], q["du"]))[smooth] for q in (q32, q64)]
    gradients = max(maxabs(e) for e in errors)
    rel = p95(
        np.linalg.norm(errors[1], axis=1)
        / np.maximum(1e-3, np.linalg.norm(np.column_stack((q64["dx"], q64["du"]))[smooth], axis=1))
    )
    # Greedy final row regret against independently computed same-snapshot greedy teacher.
    # RVS00 stage-local no-incumbent comparator remains a distinct earlier predicate.
    regret32 = np.maximum(0, q32["value"][valid] - ref32["scores"][valid])
    regret64 = np.maximum(0, q64["value"][valid] - ref64["scores"][valid])
    regret = np.maximum(regret32, regret64)
    if not (max(score, endpoint, gradients, rel, maxabs(regret)) <= 1e-4 and p95(regret) <= 1e-5):
        # A1 deliberately omitted failing aggregate. A2 retains only fixed,
        # bounded scalar metrics and the ordinal of each exceeded predicate.
        observed = dict(
            score=score,
            endpoint=endpoint,
            gradient=gradients,
            relative95=rel,
            regret_max=maxabs(regret),
            regret95=p95(regret),
        )
        limits = {k: (1e-5 if k == "regret95" else 1e-4) for k in observed}
        vi, si = np.flatnonzero(valid), np.flatnonzero(smooth)
        rel_rows = np.linalg.norm(errors[1], axis=1) / np.maximum(
            1e-3, np.linalg.norm(np.column_stack((q64["dx"], q64["du"]))[smooth], axis=1)
        )
        err_score = np.maximum(
            np.abs(scores[valid] - q32["value"][valid]), np.abs(scores[valid] - q64["value"][valid])
        )
        err_endpoint = np.maximum(
            np.max(np.abs(rows[valid, 4:10] - q32["y"][valid]), axis=1),
            np.max(np.abs(rows[valid, 4:10] - q64["y"][valid]), axis=1),
        )
        err_grad = np.maximum(np.max(np.abs(errors[0]), axis=1), np.max(np.abs(errors[1]), axis=1))
        idx = {
            "score": vi[int(np.argmax(err_score))],
            "endpoint": vi[int(np.argmax(err_endpoint))],
            "gradient": si[int(np.argmax(err_grad))],
            "relative95": si[
                int(np.argsort(rel_rows, kind="stable")[math.ceil(0.95 * len(rel_rows)) - 1])
            ],
            "regret_max": vi[int(np.argmax(regret))],
            "regret95": vi[
                int(np.argsort(regret, kind="stable")[math.ceil(0.95 * len(regret)) - 1])
            ],
        }

        def scalar(v):
            return float(v) if np.isfinite(v) else None

        failures = []
        for key, value in observed.items():
            if np.isfinite(value) and value <= limits[key]:
                continue
            j = int(idx[key])
            failures.append(
                dict(
                    metric=key,
                    observed=scalar(value),
                    limit=limits[key],
                    ordinal=j,
                    min_margin_gpu=scalar(np.min(rows[j, 18:21])),
                    min_margin_fp64=scalar(min(q64[k][j] for k in ("dm", "tm", "kink"))),
                    norm_grad_fp64=scalar(np.linalg.norm(np.r_[q64["dx"][j], q64["du"][j]])),
                    selected_score_gpu=scalar(scores[j]),
                    selected_score_fp32=scalar(q32["value"][j]),
                    selected_score_fp64=scalar(q64["value"][j]),
                    greedy_score_fp32=scalar(ref32["scores"][j]),
                    greedy_score_fp64=scalar(ref64["scores"][j]),
                )
            )
        raise TeacherNumericalError(
            "teacher local numerical",
            dict(
                context=context,
                observed={k: scalar(v) for k, v in observed.items()},
                limits=limits,
                failures=failures,
                valid=int(valid.sum()),
                smooth=int(smooth.sum()),
            ),
        )
    summary = dict(
        rows=n,
        valid=int(valid.sum()),
        terminal=int(terminal.sum()),
        excluded=int(valid.sum() - smooth.sum()),
        max_score=score,
        max_endpoint=endpoint,
        max_gradient=gradients,
        rel95=rel,
        greedy_regret_max=maxabs(regret),
        greedy_regret95=p95(regret),
        regret_scope="final_teacher_same_frozen_checkpoint",
        actions_changed32=int(
            np.count_nonzero(np.any(u[valid] != ref32["actions"][valid], axis=1))
        ),
        actions_changed64=int(
            np.count_nonzero(np.any(u[valid] != ref64["actions"][valid], axis=1))
        ),
        score_vs_greedy32=maxabs(scores - ref32["scores"]),
        score_vs_greedy64=maxabs(scores - ref64["scores"]),
        initial=int(tele[:, 0].sum()),
        descent=int(tele[:, 1].sum()),
        vjp_initial=int(tele[:, 2].sum()),
        vjp_final=int(tele[:, 3].sum()),
        reference_evals32=int(ref32["evaluations"]),
        reference_evals64=int(ref64["evaluations"]),
    )
    if not max(summary["score_vs_greedy32"], summary["score_vs_greedy64"]) <= 1e-4:
        errors_by_precision = (np.abs(scores - ref32["scores"]), np.abs(scores - ref64["scores"]))
        failures = []
        for label, err in zip(
            ("score_vs_greedy32", "score_vs_greedy64"), errors_by_precision, strict=True
        ):
            if summary[label] > 1e-4:
                j = int(np.argmax(err))
                failures.append(
                    dict(
                        metric=label,
                        observed=summary[label],
                        limit=1e-4,
                        ordinal=j,
                        selected_score_gpu=float(scores[j]),
                        greedy_score_fp32=float(ref32["scores"][j]),
                        greedy_score_fp64=float(ref64["scores"][j]),
                    )
                )
        raise TeacherNumericalError(
            "greedy score",
            dict(
                context=context,
                observed={k: summary[k] for k in ("score_vs_greedy32", "score_vs_greedy64")},
                limits={"score_vs_greedy32": 1e-4, "score_vs_greedy64": 1e-4},
                failures=failures,
            ),
        )
    return scores, valid, summary


def state_drift(a, b):
    return {
        k: max(maxabs(x - y) for x, y in zip(a[k], b[k], strict=True))
        for k in ("params", "moments", "variances")
    }


def replay(problem, states, params, moments, variances, clock, scores, valid, perm):
    model = reference_model(problem, params, np.float32)
    x = (states[valid] - model["center"]) / model["scale"]
    y = scores[valid]
    max_loss = max_grad = 0.0
    net = Network(6, 1, np.random.default_rng(0), hidden_layers=(14, 14))
    net.params = [a.copy() for a in params]
    net.m = [a.copy() for a in moments]
    net.v = [a.copy() for a in variances]
    net.t = clock
    for start in range(0, len(perm), 64):
        idx = perm[start : start + 64]
        z = x[idx]
        target = y[idx]
        pred, _ = _forward(z, params)
        grad = regression_gradient(z, target, params)
        net.params = [a.copy() for a in params]
        net.m = [a.copy() for a in moments]
        net.v = [a.copy() for a in variances]
        net.t = clock
        out, act, _ = net.forward(z)
        max_loss = max(
            max_loss,
            close(
                np.mean((pred[:, 0] - target) ** 2),
                np.mean((out[:, 0] - target) ** 2),
                "operational loss",
                **TOL,
            ),
        )
        prod = net.parameter_gradients(out, act, 2 * (out - target[:, None]) / out.size)
        for g, q in zip(grad, prod, strict=True):
            max_grad = max(max_grad, close(g, q, "operational gradients", **TOL))
        net.apply_gradients(prod)
        params, moments, variances, clock = adam_step(params, moments, variances, grad, clock)
        for gg, oo in zip((params, moments, variances), (net.params, net.m, net.v), strict=True):
            for g, o in zip(gg, oo, strict=True):
                close(g, o, "operational Adam", **TOL)
    check(net.t == clock, "operational clock")
    return params, moments, variances, clock, dict(loss_max=max_loss, grad_max=max_grad)


def diagnostic(problem, refs, states, raw):
    check(
        set(raw) == {"loss", "gradients", "params", "moments", "variances", "clock"},
        "diagnostic schema",
    )
    cp = refs["updates"][0]
    p = cp["frozen"]
    m = tuple(np.zeros_like(a) for a in p)
    v = tuple(np.zeros_like(a) for a in p)
    mask = cp["train"]["admissible"]
    idx = cp["permutation"][:64]
    model = reference_model(problem, p, np.float32)
    x = ((states[mask] - model["center"]) / model["scale"])[idx]
    y = cp["train"]["scores"][mask][idx]
    out, _ = _forward(x, p)
    loss = np.mean((out[:, 0] - y) ** 2)
    grad = regression_gradient(x, y, p)
    # Predetermined central FD indices in each tensor, no post-result selection.
    gpu_grad = pack(raw["gradients"], "GPU isolated gradient")
    pp = tuple(a.astype(np.float64) for a in p)
    xx, yy = x.astype(np.float64), y.astype(np.float64)
    _, activ = _forward(xx, pp)
    maxfd = 0.0
    tested = excluded = 0
    for layer, a in enumerate(pp):
        for j in sorted({0, a.size // 2, a.size - 1}):
            plus = [b.copy() for b in pp]
            minus = [b.copy() for b in pp]
            plus[layer].flat[j] += 1e-6
            minus[layer].flat[j] -= 1e-6
            yp, ap = _forward(xx, tuple(plus))
            ym, am = _forward(xx, tuple(minus))
            if not all(
                np.array_equal(b > 0, c > 0) and np.array_equal(b > 0, d > 0)
                for b, c, d in zip(activ[1:], ap[1:], am[1:], strict=True)
            ):
                excluded += 1
                continue
            fd = (np.mean((yp[:, 0] - yy) ** 2) - np.mean((ym[:, 0] - yy) ** 2)) / (2e-6)
            maxfd = max(
                maxfd,
                close(
                    np.asarray(gpu_grad[layer].flat[j]),
                    np.asarray(fd),
                    "GPU differentiable FD",
                    **TOL,
                ),
            )
            tested += 1
    check(tested > 0, "GPU differentiable FD coverage")
    p, m, v, clk = adam_step(p, m, v, grad, 0)
    check(raw["clock"] == clk == 1, "diagnostic clock")
    errors = {"loss": close(np.asarray(raw["loss"]), loss, "GPU loss", **TOL)}
    for name, expected in (("gradients", grad), ("params", p), ("moments", m), ("variances", v)):
        errors[name] = max(
            close(got, ex, "diagnostic " + name, **TOL)
            for got, ex in zip(pack(raw[name], name), expected, strict=True)
        )
    return dict(errors=errors, fd_max=maxfd, fd_tested=tested, fd_excluded=excluded)


def control_quality(problem, profile, points, p_gpu, p_ref):
    model = MeshlessModel.from_problem(problem)
    original = np.asarray(problem.test_battery.initial_states)
    held = (
        np.asarray(
            [[round(0.46 * np.sin((i + 1) * (k + 1)), 8) for i in range(6)] for k in range(4, 8)]
        )
        if profile == "ring"
        else model.sample_splits(1, 1, 4, seed=20261226)["test"]
    )
    starts = np.concatenate([original, held])
    disjoint = len(set(map(tuple, starts))) == 8 and not set(map(tuple, starts)).intersection(
        set(map(tuple, np.concatenate([points["train"], points["validation"]])))
    )
    spec = replace(
        problem.test_battery,
        initial_states=tuple(map(tuple, starts)),
        action_selection="enumeration",
    )
    check(
        spec.action_points == 3
        and spec.substeps == 3
        and spec.arrival_timeout == 28
        and spec.post_contact_window == 3,
        "quality config",
    )
    arms = {}
    for name, params in (("fp64", p_ref), ("gpu_fp32", p_gpu), ("zero", None)):
        net = None

        def zero_control(_x):
            return np.zeros(2)

        actor = zero_control
        if params is not None:
            net = Network(6, 1, np.random.default_rng(0), hidden_layers=(14, 14))
            net.params = [x.astype(np.float64) for x in params]
            actor = None
        r = _diagnose_meshless(problem, actor, spec, critic=net, model=model)
        rows = []
        for i, raw in enumerate(r["rows"]):
            xx = np.asarray(raw["states"])
            uu = np.asarray(raw["actions"])
            admissible = (
                np.isfinite(xx).all()
                and np.isfinite(uu).all()
                and np.max(np.abs(xx), initial=0) <= 1
                and np.max(np.abs(uu), initial=0) <= 1
                and raw["stop_reason"] in ("observation_complete", "arrival_timeout")
            )
            rows.append(
                dict(
                    index=i,
                    kind="original" if i < 4 else "heldout",
                    reached=bool(raw["reached"]),
                    stayed=bool(raw["stayed"]),
                    admissible=bool(admissible),
                    arrival=raw["arrival_time"],
                    cost=raw["arrival_cost"],
                    reason=raw["stop_reason"],
                    outside=raw["outside_time"],
                    exits=raw["exits"],
                    max_distance=raw["max_distance"],
                    trajectory_hash=sha(canon({k: raw[k] for k in ("states", "actions", "times")})),
                )
            )
        check(len(rows) == 8, "quality all trajectories")
        arms[name] = dict(
            rows=rows,
            arrived=sum(x["reached"] for x in rows),
            stayed=sum(x["stayed"] for x in rows),
            admissible=sum(x["admissible"] for x in rows),
        )
    quality = {"status": "ND", "reason": None, "disjoint": disjoint, "arms": arms}
    if not disjoint:
        quality["reason"] = "overlap"
    elif arms["fp64"]["stayed"] != 8 or arms["fp64"]["admissible"] != 8:
        quality["reason"] = "reference_ineligible"
    elif arms["zero"]["stayed"] == 8 and arms["zero"]["admissible"] == 8:
        quality["reason"] = "trivial_zero"
    elif any(
        r["reason"] in ("numerical_failure", "infrastructure_error", "cancelled")
        for r in arms["zero"]["rows"]
    ):
        quality["reason"] = "baseline_failure"
    else:
        refs = arms["fp64"]["rows"]
        got = arms["gpu_fp32"]["rows"]
        ok = all(g["reached"] and g["stayed"] and g["admissible"] for g in got)
        if ok:
            c = np.array([g["cost"] for g in got])
            d = np.array([g["cost"] for g in refs])
            ok = bool(
                np.median(c) <= 1.05 * np.median(d) + 0.18 and np.max(c) <= 1.05 * np.max(d) + 0.18
            )
        quality["status"] = "accepted" if ok else "rejected"
        quality["reason"] = "eligible"
    return quality


def main():
    receipt_path = Path(os.environ["RVI04_RECEIPT"])
    private_path = Path(os.environ["RVI04_PRIVATE"])
    receipt = json.loads(receipt_path.read_text())
    stage = "cpu_input"
    try:
        check(private_path.is_file() and private_path.stat().st_size < 8 * 1024**2, "private size")
        raw = json.loads(private_path.read_text())
        check(
            set(raw) == {"profile", "seed", "status", "updates", "final", "diagnostic"},
            "private schema",
        )
        profile, seed = os.environ["RVI04_PROFILE"], int(os.environ["RVI04_SEED"])
        check(
            (profile, seed)
            == (raw["profile"], raw["seed"])
            == (receipt["profile"], receipt["seed"]),
            "cell identity",
        )
        check(
            receipt.get("functional") is True
            and receipt.get("software") is True
            and receipt.get("stage") == "browser_complete",
            "browser witness",
        )
        spec = importlib.util.spec_from_file_location(
            "rvi04_frozen_fixture", ROOT / "tests/unit/f6/test_webgpu_rvi_reference.py"
        )
        check(spec is not None and spec.loader is not None, "fixture import")
        fixture = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(fixture)
        problem = fixture.fixture(profile, seed)
        model = MeshlessModel.from_problem(problem)
        points = model.sample_splits(N, V, 1, seed)
        x = points["train"].astype(np.float32)
        z = points["validation"].astype(np.float32)
        stage = "cpu_reference"
        # Re-execute original RVI01 independent production/analytic FP64 and FP32 comparisons.
        fixture.test_complete_cpu_reference(profile, seed)
        fixture.test_adam_independent_gradient_and_zero_relu(np.float32)
        r32 = train_reference(problem, np.float32)
        r64 = train_reference(problem, np.float64)
        check(
            r32["stop_reason"] == r64["stop_reason"] == "epoch_limit"
            and len(r32["updates"]) == len(r64["updates"]) == 2,
            "reference two epochs",
        )
        check(raw["status"] == "epoch_limit" and len(raw["updates"]) == 2, "actual two epochs")
        rng = np.random.default_rng(np.random.SeedSequence(seed).spawn(2)[0])
        params = initial_parameters(rng, np.float32)
        moments = tuple(np.zeros_like(a) for a in params)
        variances = tuple(np.zeros_like(a) for a in params)
        clock = 0
        result = []
        for i, entry in enumerate(raw["updates"]):
            stage = "cpu_teacher"
            check(set(entry) == {"checkpoint", "teacher", "prior", "permutation"}, "update schema")
            check(
                isinstance(entry["prior"], str)
                and len(entry["prior"]) == 64
                and all(k in "0123456789abcdef" for k in entry["prior"]),
                "prior identity",
            )
            if i > 0:
                check(
                    entry["prior"] == raw["updates"][i - 1]["checkpoint"]["digest"], "prior chain"
                )
            cp = entry["checkpoint"]
            p, m, v, c, targets = checkpoint(cp)
            check(cp["update"] == i + 1, "update identity")
            full = floats(entry["teacher"], (28 * (N + V),), "teacher total")

            # full output has all 24*S row fields then all 4*S telemetry.
            def packed(a, b):
                return np.concatenate(
                    [
                        full[: 24 * (N + V)].reshape(N + V, 24)[a:b].ravel(),
                        full[24 * (N + V) :].reshape(N + V, 4)[a:b].ravel(),
                    ]
                )

            scores, valid, tr = teacher(
                problem, params, x, packed(0, N), context={"update": i + 1, "split": "train"}
            )
            val, vmask, va = teacher(
                problem,
                params,
                z,
                packed(N, N + V),
                context={"update": i + 1, "split": "validation"},
            )
            for name, pair in (("train", (scores, valid)), ("val", (val, vmask))):
                check(
                    all(np.array_equal(g, e) for g, e in zip(targets[name], pair, strict=True)),
                    "checkpoint teacher equality",
                )
            check(valid.sum() > P and vmask.any(), "admissible regression")
            obs = [
                q
                for q in receipt["progress"]
                if q["updates"] == i and q["processed"] == N + V and q["batches"] == 0
            ]
            check(len(obs) == 1, "teacher progress boundary")
            obs = obs[0]
            check(
                obs["active"] == int(valid.sum())
                and obs["validation"] == int(vmask.sum())
                and obs["clock"] == clock
                and not obs["unchanged"],
                "teacher progress counts",
            )
            for key, field in (
                ("initial", "initial"),
                ("descent", "descent"),
                ("initialVjp", "vjp_initial"),
                ("finalVjp", "vjp_final"),
            ):
                check(obs[key] == tr[field] + va[field], "teacher telemetry reduction")
            perm = rng.permutation(int(valid.sum())).astype("<u4")
            check(
                _digest(perm) == cp["permutation_hash"]
                and np.array_equal(perm, np.asarray(entry["permutation"])),
                "F1 permutation digest",
            )
            stage = "cpu_adam_replay"
            a, b, d, k, replay_metrics = replay(
                problem, x, params, moments, variances, clock, scores, valid, perm
            )
            check(c == k == clock + math.ceil(int(valid.sum()) / 64), "checkpoint clock")
            err = {}
            for name, got, want in (("params", p, a), ("moments", m, b), ("variances", v, d)):
                err[name] = max(
                    close(g, w, "GPU Adam " + name, **TOL) for g, w in zip(got, want, strict=True)
                )
            cp_arrays = dict(params=p, moments=m, variances=v)
            result.append(
                dict(
                    update=i + 1,
                    clock=c,
                    teacher_train=tr,
                    teacher_val=va,
                    adam_replay_error=err,
                    replay_operational=replay_metrics,
                    fp32_drift=state_drift(cp_arrays, r32["updates"][i]),
                    fp64_drift=state_drift(cp_arrays, r64["updates"][i]),
                    checkpoint_sha=sha(canon(cp)),
                )
            )
            params, moments, variances, clock = p, m, v, c
        stage = "cpu_final"
        _, _, final = teacher(
            problem, params, x, raw["final"], context={"update": 2, "split": "final"}
        )
        obs = [
            q
            for q in receipt["progress"]
            if q["updates"] == 2 and q["processed"] == N and q["batches"] == 0
        ]
        check(len(obs) == 1, "fresh teacher progress")
        obs = obs[0]
        check(
            obs["clock"] == clock and obs["active"] == final["valid"] and obs["validation"] == 0,
            "final progress identity",
        )
        for key, field in (
            ("initial", "initial"),
            ("descent", "descent"),
            ("initialVjp", "vjp_initial"),
            ("finalVjp", "vjp_final"),
        ):
            check(obs[key] == final[field], "final telemetry reduction")
        stage = "cpu_diagnostic"
        diag = diagnostic(problem, r32, x, raw["diagnostic"])
        stage = "cpu_quality"
        quality = control_quality(problem, profile, points, params, r64["params"])
        receipt.update(
            science=True,
            updates=result,
            final_teacher=final,
            diagnostic=diag,
            quality=quality,
            stage="complete" if quality["status"] != "rejected" else "quality_rejected",
            success=quality["status"] != "rejected",
        )
        receipt_path.write_bytes(canon(receipt) + b"\n")
        check(quality["status"] != "rejected", "eligible quality failed")
    except Exception as e:
        if receipt.get("stage") != "quality_rejected":
            # sanitized failure only; no raw arrays/tokens/paths in receipt.
            receipt.update(
                stage=stage,
                success=False,
                science=False,
                check_label=str(e) if isinstance(e, GateError) else "cpu_exception",
            )
            if isinstance(e, TeacherNumericalError):
                receipt["numeric_failure"] = e.diagnostic
            receipt_path.write_bytes(canon(receipt) + b"\n")
        raise
    finally:
        private_path.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
