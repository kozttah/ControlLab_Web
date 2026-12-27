"""Private prospective RVT CPU oracle, not a device implementation or public route.

RVI01 and P01 mathematical primitives are immutable. This module only lifts
the frozen two-update driver to the exact Q01 roster, and exposes independent
same-snapshot and matched-target diagnostics for F9. No GPU results are used
to change targets, precision, update count, action search or stopping.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import replace

import numpy as np

from control_lab.diagnostics import ValidationError
from .meshless_gpi import Network, _diagnose_meshless
from .meshless_model import MeshlessModel
from .webgpu_rvi_reference import (
    SHAPES,
    _forward,
    adam_step,
    evaluate,
    greedy_reference,
    initial_parameters,
    reference_model,
    regression_gradient,
)
from .webgpu_rvi_selective_precision import represented64, selective_greedy

N, V, B, P, C = 1536, 96, 64, 323, 256
PILOT_SEEDS = (0, 9, 17)
FINAL_SEEDS = (7, 23, 41)
# SHA256 canonical parsed MeshlessProblem DTO. Exact previous fixtures and
# Q01 seeds/batteries, not a permissive model-family recognizer.
_ROSTER = {
    "99130bf2297e45bcea0bd544618800f74fda8d0e51483289af1fd5eeafc9c423": ("ring", 0, 2, 79),
    "c681b622a2c70ec56e4e0c5f5b77bfcd873fb9c453abd4545333488f6b28e2e6": ("ring", 9, 2, 79),
    "0629aeee7a7a8408420f88b97b2d4ddc430855f906fc1afdf42a2f58675f9c73": ("ring", 17, 2, 79),
    "d95ac2678e5359bb781858d936e68306c59a43f0da030c634adf311171769b5d": ("vant", 0, 2, 70),
    "7d4daf25cab7b466fc1588b3606ae7b119eb33237bed30e8d72b9684266974e0": ("vant", 9, 2, 70),
    "235c47ef78ce7836a5c1952f2280b6413dfdce12b7e460a5d56c3baa6988f542": ("vant", 17, 2, 70),
    "a9069316b53fccc3d49bd6918446398078a82dfd51627aa5e2131f677b0a682e": ("q01", 0, 40, 90),
    "d7e00d15bb9e849efd78477045f9d2740cacb930e3b3acbff0bf2dfd54d63932": ("q01", 9, 40, 90),
    "f3966e973ef6d8f148ddfd812a9296fe4f63699c6faa3432a86d2753a1c8453f": ("q01", 17, 40, 90),
    "c0cf68eff7fc7d9c2e412317065d9c2ec5c6af32fa9c1ffbd34f65d34af87714": ("q01", 7, 40, 90),
    "ec1fd15d396ed5e45dcd954dfed2dbeb480566e703a7651a205f93821722099d": ("q01", 23, 40, 90),
    "3c18549e156af8407e57cd8db3ae80915b066a97a45de82b9eccee2152496974": ("q01", 41, 40, 90),
}
TOL32 = dict(atol=1e-5, rtol=1e-4)
TOL64 = dict(atol=1e-10, rtol=1e-8)
_GEOMETRY = (
    "state_lower",
    "state_upper",
    "target_lower",
    "target_upper",
    "center",
    "scale",
    "action_lower",
    "action_upper",
)


def canonical(value):
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode("utf-8")


def digest(value):
    """Canonical binary identity independent of F1's session/receipt code."""
    h = hashlib.sha256()

    def write(obj):
        if type(obj) is np.ndarray:
            h.update(canonical({"array": obj.dtype.str, "shape": obj.shape}))
            h.update(obj.tobytes(order="C"))
        elif type(obj) is dict:
            h.update(b"{")
            for key in sorted(obj):
                h.update(canonical(key))
                write(obj[key])
            h.update(b"}")
        elif type(obj) in (tuple, list):
            h.update(b"[")
            for item in obj:
                write(item)
            h.update(b"]")
        else:
            h.update(canonical(obj))
            h.update(b";")

    write(value)
    return h.hexdigest()


def sha_bytes(value):
    return hashlib.sha256(value).hexdigest()


def _freeze(arrays):
    # Detached bytes-backed snapshots, safe against accidental caller mutation.
    return tuple(
        np.frombuffer(a.tobytes(order="C"), dtype=a.dtype).reshape(a.shape) for a in arrays
    )


def _check(cond, message):
    if not cond:
        raise ValidationError("RVT: " + message)


def roster_identity(problem):
    typed_hash = sha_bytes(canonical(problem.to_dict()))
    _check(typed_hash in _ROSTER, "unfrozen typed roster")
    profile, seed, updates, k = _ROSTER[typed_hash]
    t = problem.training
    _check(t.seed == seed and t.updates == updates, "training identity")
    return dict(profile=profile, seed=seed, updates=updates, graph_nodes=k, typed_hash=typed_hash)


def _physical(model, nominal):
    return np.asarray(
        [
            *(float(n["c"]) if n["opcode"] == 0 else 0.0 for n in model["ir"]["nodes"]),
            *(v for key in _GEOMETRY for v in model[key]),
            *nominal,
            model["dt"],
            0.5,
            1 / 3,
            1 / 6,
        ],
        dtype="<f8",
    )


def reference_inputs(problem, *, raw=None):
    """Pin raw/typed/split/IR/physical/initial identities before device outputs.

    The optional raw DTO is hashed as explicitly supplied; parsed typed identity
    remains the canonical roster. Raw omitted means the canonical typed DTO,
    never a claim that another serialization has the same raw hash.
    """
    meta = roster_identity(problem)
    if raw is not None:
        from control_lab.core.meshless import MeshlessProblem

        _check(
            sha_bytes(canonical(MeshlessProblem.from_dict(raw).to_dict())) == meta["typed_hash"],
            "raw/typed identity",
        )
    p32 = initial_parameters(
        np.random.default_rng(np.random.SeedSequence(meta["seed"]).spawn(2)[0]), np.float32
    )
    p64 = initial_parameters(
        np.random.default_rng(np.random.SeedSequence(meta["seed"]).spawn(2)[0]), np.float64
    )
    m32 = reference_model(problem, p32, np.float32)
    raw64 = reference_model(problem, tuple(a.astype("<f8") for a in p32), np.float64)
    rep64 = represented64(m32)
    _check(len(m32["ir"]["nodes"]) == meta["graph_nodes"], "IR size")
    _check(m32["ir"] == raw64["ir"], "raw IR identity")
    physical = _physical(raw64, problem.nominal_action)
    secondary = _physical(rep64, problem.nominal_action).astype("<f4").astype("<f8")
    hi = physical.astype("<f4")
    lo = (physical - hi.astype("<f8")).astype("<f4")
    _check(secondary.tobytes() == hi.astype("<f8").tobytes(), "represented physical identity")
    model = MeshlessModel.from_problem(problem)
    split64 = {
        k: np.ascontiguousarray(v, dtype="<f8")
        for k, v in model.sample_splits(N, V, 1, meta["seed"]).items()
    }
    split32 = {k: a.astype("<f4") for k, a in split64.items()}
    for split in (split64, split32):
        _check(
            set(split) == {"train", "validation", "test"}
            and len({tuple(row) for part in split.values() for row in part}) == N + V + 1,
            "split identity",
        )
    return dict(
        identity={
            **meta,
            "raw_hash": sha_bytes(canonical(problem.to_dict() if raw is None else raw)),
            "ir_hash": sha_bytes(canonical(raw64["ir"])),
            "split64_hash": digest(split64),
            "split32_hash": digest(split32),
            "split_parts64": {k: sha_bytes(a.tobytes()) for k, a in split64.items()},
            "split_parts32": {k: sha_bytes(a.tobytes()) for k, a in split32.items()},
            "physical_hash": sha_bytes(physical.tobytes()),
            "represented_hash": sha_bytes(secondary.tobytes()),
            "hi_lo_hash": digest(np.stack([hi, lo])),
            "residual_hash": sha_bytes(
                (physical - (hi.astype("<f8") + lo.astype("<f8"))).tobytes()
            ),
            "initial32_hash": digest(p32),
            "initial64_hash": digest(p64),
        },
        split64=split64,
        split32=split32,
        physical=physical,
        represented=secondary,
        hi_lo=np.stack([hi, lo]),
        initial32=_freeze(p32),
        initial64=_freeze(p64),
    )


def teacher_oracles(problem, params, states, nominal=None, *, trace=False):
    """All three same-snapshot comparators and independent selective A.

    These are analytic CPU computations on the same binary32 physical states
    and current binary32 weights, never independently trained weights or a
    source of replacement GPU choices.
    """
    roster_identity(problem)
    _check(states.dtype == np.dtype("<f4"), "same snapshot state dtype")
    m32 = reference_model(problem, params, np.float32)
    raw64 = reference_model(problem, tuple(a.astype("<f8") for a in params), np.float64)
    rep64 = represented64(m32)
    nominal = problem.nominal_action if nominal is None else nominal
    x64 = states.astype("<f8")
    return {
        "fp32": greedy_reference(m32, states, nominal, trace=trace),
        "raw64": greedy_reference(raw64, x64, nominal, trace=trace),
        "represented64": greedy_reference(rep64, x64, nominal, trace=trace),
        "A": selective_greedy(m32, raw64, states, nominal, "A", trace=trace),
    }


def matched_oracles(problem, params, states, commands):
    """Evaluate actual commands rather than substituting reference winners."""
    roster_identity(problem)
    _check(states.dtype == commands.dtype == np.dtype("<f4"), "matched physical dtype")
    m32 = reference_model(problem, params, np.float32)
    raw64 = reference_model(problem, tuple(a.astype("<f8") for a in params), np.float64)
    x, u = states.astype("<f8"), commands.astype("<f8")
    return {
        "fp32": evaluate(m32, states, commands),
        "raw64": evaluate(raw64, x, u),
        "represented64": evaluate(represented64(m32), x, u),
    }


def _residual(model, states, teacher):
    mask = teacher["admissible"]
    z = (states[mask] - model["center"]) / model["scale"]
    prediction, _ = _forward(z, model["params"])
    d = np.abs(prediction[:, 0] - teacher["scores"][mask])
    _check(len(d) > 0 and np.isfinite(d).all(), "invalid residual")
    return dict(
        active=len(d),
        maximum=float(np.max(d)),
        p95=float(np.sort(d)[math.ceil(0.95 * len(d)) - 1]),
        mse=float(np.mean(d.astype(np.float64) ** 2)),
    )


def train_selective_reference(
    problem, dtype, *, mode="base", trace=False, observer=None, retain=True
):
    """Full CPU reference in the exact roster. Default stock RVI01 arithmetic.

    Optional A is a separate binary32 mask-only CPU arm, not proof of DS
    execution. Observer sees a completed immutable parameter checkpoint and
    teacher diagnostics; it is not consulted for control or stopping.
    retain=False streams boundaries instead of retaining all teacher arrays.
    """
    meta = roster_identity(problem)
    dt = np.dtype(dtype)
    _check(dt.type in (np.float32, np.float64), "unsupported precision")
    _check(mode == "base" or (mode == "A" and dt.type is np.float32), "oracle mode")
    splits = reference_inputs(problem)
    spec = problem.training
    x = splits["split32" if dt.type is np.float32 else "split64"]["train"]
    val = splits["split32" if dt.type is np.float32 else "split64"]["validation"]
    rng = np.random.default_rng(np.random.SeedSequence(spec.seed).spawn(2)[0])
    params = initial_parameters(rng, dt)
    moments = tuple(np.zeros_like(p) for p in params)
    variances = tuple(np.zeros_like(p) for p in params)
    clock = actual = evaluations = 0
    previous = None
    updates = []
    summaries = []
    nominal = problem.nominal_action

    def teach(model, states):
        if mode == "base":
            return greedy_reference(model, states, nominal, trace=trace)
        raw64 = reference_model(
            problem, tuple(a.astype("<f8") for a in model["params"]), np.float64
        )
        rows = selective_greedy(model, raw64, states, nominal, "A", trace=trace)
        _check(rows["diagnostics"]["false_negative"] == 0, "selective CPU false negative")
        return rows

    for ordinal in range(meta["updates"]):
        frozen = reference_model(problem, params, dt)
        tr = teach(frozen, x)
        va = teach(frozen, val)
        evaluations += tr["evaluations"] + va["evaluations"]
        active, valid = tr["admissible"], va["admissible"]
        if (
            previous is not None
            and np.array_equal(valid, previous["admissible"])
            and np.max(np.abs(va["scores"][valid] - previous["scores"][valid]), initial=0)
            <= getattr(spec, "vi_tolerance", 0.0)
        ):
            return dict(
                params=_freeze(params),
                moments=_freeze(moments),
                variances=_freeze(variances),
                clock=clock,
                updates=updates,
                summaries=summaries,
                actual_updates=actual,
                final=tr,
                stop_reason="validation_target_tolerance",
                evaluations=evaluations,
                inputs=splits["identity"],
                final_validation=None,
            )
        _check(active.sum() > P and valid.any(), "insufficient admissible coverage")
        xx = (x[active] - frozen["center"]) / frozen["scale"]
        yy = tr["scores"][active]
        perm = rng.permutation(len(xx))
        cp = dict(
            frozen=_freeze(params),
            train=tr,
            validation=va,
            permutation=perm.copy(),
            prior_clock=clock,
            prior_moments=_freeze(moments),
            prior_variances=_freeze(variances),
        )
        for start in range(0, len(xx), spec.batch_size):
            i = perm[start : start + spec.batch_size]
            grad = regression_gradient(xx[i], yy[i], params)
            params, moments, variances, clock = adam_step(params, moments, variances, grad, clock)
        actual += 1
        cp.update(
            params=_freeze(params),
            moments=_freeze(moments),
            variances=_freeze(variances),
            clock=clock,
        )
        summaries.append(
            dict(
                ordinal=ordinal,
                frozen_hash=digest(cp["frozen"]),
                params_hash=digest(cp["params"]),
                moments_hash=digest(cp["moments"]),
                variances_hash=digest(cp["variances"]),
                permutation_hash=digest(perm.astype("<u4")),
                train_mask_hash=digest(active.astype("<u4")),
                val_mask_hash=digest(valid.astype("<u4")),
                train_scores_hash=digest(tr["scores"]),
                val_scores_hash=digest(va["scores"]),
                train_evaluations=tr["evaluations"],
                validation_evaluations=va["evaluations"],
                train_active=int(active.sum()),
                validation_active=int(valid.sum()),
                residual=_residual(frozen, val, va),
                prior_clock=cp["prior_clock"],
                clock=clock,
            )
        )
        previous = va
        if retain:
            updates.append(cp)
        if observer is not None:
            # Observer gets detached copies, including all mutable teacher arrays.
            import copy

            observer(ordinal, copy.deepcopy(cp))
    frozen = reference_model(problem, params, dt)
    final = teach(frozen, x)
    evaluations += final["evaluations"]
    # Extra diagnostic after the complete training trajectory; no optimizer step
    # and not counted as work of historical training or native teacher.
    final_val = teach(frozen, val)
    return dict(
        params=_freeze(params),
        moments=_freeze(moments),
        variances=_freeze(variances),
        clock=clock,
        updates=updates,
        summaries=summaries,
        actual_updates=actual,
        final=final,
        stop_reason="epoch_limit",
        evaluations=evaluations,
        final_validation=_residual(frozen, val, final_val),
        diagnostic_evaluations=final_val["evaluations"],
        inputs=splits["identity"],
    )


def replay_checkpoint(
    problem, states, params, moments, variances, clock, scores, valid, permutation
):
    """Reproduce one update using the actual supplied frozen inputs, not guessed labels.

    Analytic ordered regression/Adam and operational Network are compared on
    the same minibatch and same starting parameters/m/v/clock, not on two
    independently divergent trajectories.
    """
    roster_identity(problem)
    dt = states.dtype
    _check(dt.type in (np.float32, np.float64), "replay precision")
    _check(type(clock) is int and clock >= 0, "replay clock")
    for pack in (params, moments, variances):
        _check(
            tuple(a.shape for a in pack) == SHAPES
            and all(a.dtype == dt and np.isfinite(a).all() for a in pack),
            "replay tensor pack",
        )
    _check(all((a >= 0).all() for a in variances), "replay variance")
    _check(states.shape == (N, 6) and np.isfinite(states).all(), "replay states")
    _check(
        valid.dtype == np.bool_
        and valid.shape == (N,)
        and scores.dtype == dt
        and scores.shape == (N,)
        and np.isfinite(scores).all()
        and ((scores >= 0) & (scores <= 1)).all()
        and (scores[~valid] == 1).all(),
        "replay scores/mask",
    )
    n = int(valid.sum())
    _check(
        n > P
        and permutation.dtype.kind in "iu"
        and permutation.shape == (n,)
        and np.array_equal(np.sort(permutation), np.arange(n)),
        "replay permutation",
    )
    mdl = reference_model(problem, params, dt)
    x = (states[valid] - mdl["center"]) / mdl["scale"]
    y = scores[valid]
    net = Network(6, 1, np.random.default_rng(0), hidden_layers=(14, 14))
    tol = TOL32 if dt.type is np.float32 else TOL64
    errors = dict(loss=0.0, gradient=0.0, params=0.0, moments=0.0, variances=0.0)

    def compare(a, b, name):
        _check(
            np.shape(a) == np.shape(b)
            and np.isfinite(a).all()
            and np.isfinite(b).all()
            and np.allclose(a, b, **tol),
            "operational " + name,
        )
        errors[name] = max(errors[name], float(np.max(np.abs(a - b), initial=0)))

    for start in range(0, n, B):
        idx = permutation[start : start + B]
        z, target = x[idx], y[idx]
        net.params = [p.copy() for p in params]
        net.m = [m.copy() for m in moments]
        net.v = [v.copy() for v in variances]
        net.t = clock
        pr, _ = _forward(z, params)
        gradients = regression_gradient(z, target, params)
        out, act, _ = net.forward(z)
        compare(np.mean((pr[:, 0] - target) ** 2), np.mean((out[:, 0] - target) ** 2), "loss")
        prod = net.parameter_gradients(out, act, 2 * (out - target[:, None]) / out.size)
        for a, b in zip(gradients, prod, strict=True):
            compare(a, b, "gradient")
        net.apply_gradients(prod)
        params, moments, variances, clock = adam_step(params, moments, variances, gradients, clock)
        _check(net.t == clock, "operational Adam clock")
        for a, b, name in zip(
            (params, moments, variances),
            (net.params, net.m, net.v),
            ("params", "moments", "variances"),
            strict=True,
        ):
            for aa, bb in zip(a, b, strict=True):
                compare(aa, bb, name)
    return dict(
        params=_freeze(params),
        moments=_freeze(moments),
        variances=_freeze(variances),
        clock=clock,
        errors=errors,
    )


def quality_reference(problem, params_by_arm, *, reference_name="fp64", candidate_name="candidate"):
    """FP64 rollout evaluation for exact frozen external batteries and zero arm.

    Not part of training. Full physical trajectories hashed, exact starts, no
    actor/refinement or changing the cost. Eligibility and costs are per seed.
    """
    meta = roster_identity(problem)
    model = MeshlessModel.from_problem(problem)
    starts = np.asarray(problem.test_battery.initial_states, dtype="<f8")
    if meta["profile"] != "q01":
        held = (
            np.asarray(
                [
                    [round(0.46 * np.sin((i + 1) * (k + 1)), 8) for i in range(6)]
                    for k in range(4, 8)
                ]
            )
            if meta["profile"] == "ring"
            else model.sample_splits(1, 1, 4, seed=20261226)["test"]
        )
        starts = np.concatenate([starts, held])
    expected = 4 if meta["profile"] == "q01" and meta["seed"] in PILOT_SEEDS else 8
    spec = replace(
        problem.test_battery,
        initial_states=tuple(map(tuple, starts)),
        action_selection="enumeration",
    )
    _check(
        len(starts) == expected
        and (spec.action_points, spec.substeps, spec.arrival_timeout, spec.post_contact_window)
        == (3, 3, 28, 3),
        "diagnostic roster",
    )
    splits = model.sample_splits(N, V, 1, meta["seed"])
    disjoint = len(set(map(tuple, starts))) == expected and not set(
        map(tuple, starts)
    ).intersection(map(tuple, np.concatenate([splits["train"], splits["validation"]])))
    _check("zero" not in params_by_arm and reference_name in params_by_arm, "quality arms")
    arms = {}
    for label, params in [*params_by_arm.items(), ("zero", None)]:
        actor, net = (lambda _: np.zeros(2)), None
        if params is not None:
            _check(
                tuple(a.shape for a in params) == SHAPES
                and all(np.isfinite(a).all() for a in params),
                "quality tensor pack",
            )
            net = Network(6, 1, np.random.default_rng(0), hidden_layers=(14, 14))
            net.params = [a.astype(np.float64) for a in params]
            actor = None
        diag = _diagnose_meshless(problem, actor, spec, critic=net, model=model)
        rows = []
        _check(len(diag["rows"]) == expected, "incomplete quality battery")
        for i, row in enumerate(diag["rows"]):
            xx, uu, tt = map(np.asarray, (row["states"], row["actions"], row["times"]))
            finite = bool(np.isfinite(xx).all() and np.isfinite(uu).all() and np.isfinite(tt).all())
            complete = len(xx) == len(tt) == len(uu) + 1
            admissible = bool(
                finite
                and complete
                and np.max(abs(xx), initial=0) <= 1
                and np.max(abs(uu), initial=0) <= 1
                and row["stop_reason"] in ("observation_complete", "arrival_timeout")
            )
            rows.append(
                dict(
                    index=i,
                    kind="pilot" if i < 4 else "heldout",
                    reached=bool(row["reached"]),
                    stayed=bool(row["stayed"]),
                    window_completed=bool(row["window_completed"]),
                    admissible=admissible,
                    finite=finite,
                    complete=complete,
                    arrival=row["arrival_time"],
                    cost=row["arrival_cost"],
                    reason=row["stop_reason"],
                    outside=row["outside_time"],
                    exits=row["exits"],
                    max_distance=row["max_distance"],
                    action_max=float(np.max(abs(uu), initial=0)),
                    state_max=float(np.max(abs(xx), initial=0)),
                    trajectory_hash=sha_bytes(
                        canonical({k: row[k] for k in ("states", "actions", "times")})
                    ),
                )
            )
        arms[label] = rows

    def success(rows):
        return all(
            r["reached"] and r["stayed"] and r["window_completed"] and r["admissible"] for r in rows
        )

    ref, zero = arms[reference_name], arms["zero"]
    counterfactual = zero[4:] if meta["profile"] == "q01" and expected == 8 else zero
    zero_valid = all(
        r["finite"]
        and r["complete"]
        and r["reason"] in ("observation_complete", "arrival_timeout", "domain_exit")
        for r in zero
    )
    reason = (
        "overlap"
        if not disjoint
        else "reference_ineligible"
        if not success(ref)
        else "baseline_failure"
        if not zero_valid
        else "trivial_zero"
        if success(counterfactual)
        else "eligible"
    )
    status = "ND"
    if reason == "eligible" and candidate_name in arms:
        got = arms[candidate_name]
        ok = success(got)
        if ok:
            c, d = (np.array([r["cost"] for r in arm], np.float64) for arm in (got, ref))
            ok = bool(
                np.isfinite(c).all()
                and np.isfinite(d).all()
                and np.median(c) <= 1.05 * np.median(d) + 0.18
                and np.max(c) <= 1.05 * np.max(d) + 0.18
            )
        status = "accepted" if ok else "rejected"
    return dict(
        status=status, reason=reason, eligible=reason == "eligible", disjoint=disjoint, arms=arms
    )


def production_reference(problem, *, audit=True):
    """Actual production CPU FP64 run, read-only instrumentation around operations.

    Return real weights, optimizer clocks/checkpoint identities, teacher counts
    and actual split hashes. audit=True checks every teacher against independent
    same-snapshot reference, and actual regression against a matched replay.
    Instrumentation never supplies replacement outputs or consumes real RNG.
    """
    import copy
    from unittest.mock import patch
    from . import actor_loss_train as prod
    from .harmonic_vi import frozen_critic

    meta = roster_identity(problem)
    inputs = reference_inputs(problem)
    states = inputs["split64"]
    orig_teacher, orig_epoch, orig_sample = (
        prod.vi_targets,
        Network.epoch,
        MeshlessModel.sample_splits,
    )
    teacher_rows, checkpoints, split_hashes = [], [], []
    last = None

    def sample(model, *args, **kwargs):
        result = orig_sample(model, *args, **kwargs)
        split_hashes.append(
            digest({k: np.ascontiguousarray(v, dtype="<f8") for k, v in result.items()})
        )
        return result

    def teacher(x, low, high, nominal, parameters, *args, **kwargs):
        nonlocal last
        got = orig_teacher(x, low, high, nominal, parameters, *args, **kwargs)
        ordinal = len(teacher_rows)
        expected_states = states["train" if ordinal % 2 == 0 else "validation"]
        _check(np.array_equal(x, expected_states), "production teacher split/order")
        mask = got.admissible
        _check(
            np.isfinite(got.scores).all()
            and np.isfinite(got.actions[mask]).all()
            and np.max(np.abs(got.actions[mask]), initial=0) <= 1,
            "production finite/admissible",
        )
        _check(got.critic_hash == frozen_critic(parameters)[1], "production frozen identity")
        score_error = endpoint_error = gradient_error = 0.0
        if audit:
            model = reference_model(problem, tuple(parameters), np.float64)
            ref = greedy_reference(model, x, nominal)
            _check(np.array_equal(mask, ref["admissible"]), "production teacher mask")
            _check(
                np.allclose(got.scores, ref["scores"], atol=1e-12, rtol=0),
                "production teacher score",
            )
            _check(got.evaluations == ref["evaluations"], "production teacher candidate count")
            q = evaluate(model, x[mask], got.actions[mask])
            _check(
                q["valid"].all() and np.allclose(q["value"], got.scores[mask], atol=1e-12, rtol=0),
                "production matched action score",
            )
            _check(
                np.allclose(q["dx"], got.state_gradients[mask], atol=1e-10, rtol=1e-8),
                "production matched state gradient",
            )
            # Operational transition/terminal independent of analytic RK4.
            objective = (
                args[0](tuple(parameters))
                if args
                else kwargs.get("model_objective")(tuple(parameters))
            )
            endpoint, _, valid_prod, _ = objective.batch.hold(x[mask], got.actions[mask])
            _check(
                valid_prod.all()
                and np.array_equal(q["terminal"], objective.batch.target(endpoint))
                and np.allclose(q["y"], endpoint, atol=1e-12, rtol=0),
                "production endpoint/terminal",
            )
            score_error = float(np.max(np.abs(got.scores - ref["scores"]), initial=0))
            endpoint_error = float(np.max(np.abs(q["y"] - endpoint), initial=0))
            gradient_error = float(np.max(np.abs(q["dx"] - got.state_gradients[mask]), initial=0))
        if ordinal % 2 == 0:
            last = (x.copy(), got.scores.copy(), mask.copy(), tuple(a.copy() for a in parameters))
        teacher_rows.append(
            dict(
                ordinal=ordinal,
                frozen_hash=got.critic_hash,
                evaluations=got.evaluations,
                scores_hash=digest(got.scores),
                mask_hash=digest(mask.astype("<u4")),
                active=int(mask.sum()),
                score_error=score_error,
                endpoint_error=endpoint_error,
                gradient_error=gradient_error,
            )
        )
        return got

    def epoch(net, x, target, batch, rng, cancelled):
        _check(last is not None and batch == B and not net.actor, "production epoch identity")
        ss, scores, mask, p = last
        _check(
            np.array_equal(x, ss[mask])
            and np.array_equal(target[:, 0], scores[mask])
            and all(np.array_equal(a, b) for a, b in zip(net.params, p, strict=True)),
            "production frozen targets",
        )
        # Original state bounds are [-1,1], so production normalized x == physical x.
        shadow = np.random.default_rng()
        shadow.bit_generator.state = copy.deepcopy(rng.bit_generator.state)
        perm = shadow.permutation(len(x))
        prior = net.t
        before_m, before_v = tuple(a.copy() for a in net.m), tuple(a.copy() for a in net.v)
        replay = (
            replay_checkpoint(problem, ss, p, before_m, before_v, prior, scores, mask, perm)
            if audit
            else None
        )
        ok = orig_epoch(net, x, target, batch, rng, cancelled)
        _check(
            ok
            and net.t == prior + math.ceil(len(x) / B)
            and canonical(shadow.bit_generator.state) == canonical(rng.bit_generator.state),
            "production observed RNG/clock",
        )
        errors = {}
        if replay is not None:
            for label, actual in (("params", net.params), ("moments", net.m), ("variances", net.v)):
                _check(
                    all(
                        np.allclose(a, b, **TOL64)
                        for a, b in zip(actual, replay[label], strict=True)
                    ),
                    "production actual " + label,
                )
                errors[label] = max(
                    float(np.max(np.abs(a - b), initial=0))
                    for a, b in zip(actual, replay[label], strict=True)
                )
            _check(net.t == replay["clock"], "production replay clock")
        checkpoints.append(
            dict(
                frozen_hash=frozen_critic(p)[1],
                params_hash=frozen_critic(net.params)[1],
                moments_hash=digest(tuple(net.m)),
                variances_hash=digest(tuple(net.v)),
                permutation_hash=digest(perm.astype("<u4")),
                prior_clock=prior,
                clock=net.t,
                train_active=len(x),
                replay_errors=errors,
            )
        )
        return ok

    with (
        patch.object(prod, "vi_targets", teacher),
        patch.object(Network, "epoch", epoch),
        patch.object(MeshlessModel, "sample_splits", sample),
    ):
        result = prod.train_harmonic_vi(problem, critic_only=True, engine="python")
    weights = result["critic"]
    p = tuple(
        np.asarray(a, np.float64)
        for pair in zip(weights["weights"], weights["biases"], strict=True)
        for a in pair
    )
    history = result["vi_history"]
    actual_updates = len(checkpoints)
    stop = history[-1]["stop_reason"]
    _check(
        actual_updates == meta["updates"]
        and stop == "epoch_limit"
        and len(teacher_rows) == 2 * actual_updates + 1,
        "production actual epochs/stop",
    )
    _check(split_hashes == [inputs["identity"]["split64_hash"]], "production actual split")
    _check(
        checkpoints[-1]["params_hash"] == history[-1]["final_critic_hash"] == frozen_critic(p)[1]
        and teacher_rows[-1]["frozen_hash"] == frozen_critic(p)[1],
        "production final fresh teacher",
    )
    evaluations = sum(r["evaluations"] for r in teacher_rows)
    _check(
        evaluations == result["validation"]["vi_evaluations"]
        and result["engine_report"]["engine_effective"] == "python"
        and not result["engine_report"]["executed_in_rust"],
        "production provenance/teacher count",
    )
    return dict(
        params=_freeze(p),
        clock=checkpoints[-1]["clock"],
        actual_updates=actual_updates,
        stop_reason=stop,
        checkpoints=checkpoints,
        teacher_rows=teacher_rows,
        evaluations=evaluations,
        inputs=inputs["identity"],
        checkpoint_sha=frozen_critic(p)[1],
        history=history,
        audit=bool(audit),
    )
