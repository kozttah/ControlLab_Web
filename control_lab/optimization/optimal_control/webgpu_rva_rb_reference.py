"""Private Q01 frozen-critic R/B same-snapshot oracle; no device or public route."""

from __future__ import annotations

from dataclasses import replace

import numpy as np

from .webgpu_rva_reference import (
    ACTOR_SHAPES,
    CRITIC_SHAPES,
    BATCH,
    _array,
    _tensors,
    _require,
    actor_r_adam,
)
from .webgpu_rvi_reference import _ordered_dense, _ordered_matmul, evaluate, reference_model
from .webgpu_rvi_selective_precision import represented64
from .webgpu_rvi_selective_train_reference import roster_identity

PROFILES = ("B", "RB")
SEEDS = (0, 9)
EPOCHS = 2


def _profile(problem):
    identity = roster_identity(problem)
    _require(
        identity["profile"] == "q01" and identity["seed"] in SEEDS and identity["updates"] == 40,
        "RB profile",
    )
    _require(tuple(problem.actor_hidden_layers) == (14, 14), "RB topology")
    return identity


def rb_diagnostic_problem(problem, profile):
    """Derived short pretrain only; never mutates or re-admits product DTO."""
    _profile(problem)
    _require(profile in PROFILES, "RB loss profile")
    settings = problem.actor_loss
    _require(settings is not None, "RB missing settings")
    weights = replace(
        settings.pretrain.weights, r=float("R" in profile), b=1.0, c=0.0, d=0.0, e=0.0
    )
    return replace(
        problem,
        test_battery=replace(problem.test_battery, action_selection="actor"),
        actor_loss=replace(
            settings,
            pretrain=replace(settings.pretrain, epochs=EPOCHS, weights=weights),
            refinement=replace(settings.refinement, epochs=0),
        ),
    )


def _forward(x, p):
    f = x.dtype.type
    h_raw = _ordered_dense(x, p[0], p[1])
    h = np.maximum(f(0), h_raw)
    z_raw = _ordered_dense(h, p[2], p[3])
    z = np.maximum(f(0), z_raw)
    raw = _ordered_dense(z, p[4], p[5])
    y = np.tanh(raw)
    _require(all(np.isfinite(a).all() for a in (h_raw, z_raw, raw, y)), "RB nonfinite forward")
    return y, raw, h_raw, z_raw, (x, h, z)


def _vjp(y, raw_h, raw_z, activations, p, dy):
    f = y.dtype.type
    dz = dy * (f(1) - y * y)
    d2 = _ordered_matmul(dz, p[4].T) * (raw_z > f(0))
    d1 = _ordered_matmul(d2, p[2].T) * (raw_h > f(0))
    grads = []
    for a, d in zip(activations, (d1, d2, dz), strict=True):
        b = np.zeros(d.shape[1], dtype=y.dtype)
        for row in d:
            b += row
        grads.extend((_ordered_matmul(a.T, d), b))
    _require(all(np.isfinite(a).all() for a in grads), "RB nonfinite VJP")
    return tuple(grads)


def hold_scores(model, states, actions):
    """Extend the accepted independent teacher evaluator to terminal origins.

    Stock actor objective returns q=0/du=0/valid at a valid target origin;
    invalid origin/command/path returns 1/0/invalid. A unit-cost endpoint hit
    has q=dt/(1+dt) and zero du. Do not differentiate branch tests.
    """
    f = states.dtype.type
    row = evaluate(model, states, actions)
    origin = ((states >= model["target_lower"]) & (states <= model["target_upper"])).all(1)
    origin &= ((states >= model["state_lower"]) & (states <= model["state_upper"])).all(1)
    origin &= ((actions >= model["action_lower"]) & (actions <= model["action_upper"])).all(1)
    out = dict(row)
    out["value"] = np.where(origin, f(0), row["value"])
    out["du"] = np.where(origin[:, None], f(0), row["du"])
    out["dx"] = np.where(origin[:, None], f(0), row["dx"])
    out["valid"] = origin | row["valid"]
    out["score_valid"] = origin | row["score_valid"]
    out["ranking_score"] = np.where(origin, f(0), row["ranking_score"])
    out["finite"] = origin | row["finite"]
    out["terminal"] = origin | row["terminal"]
    out["terminal_origin"] = origin
    return out


def rb_batch(model, states, targets, scores, params, profile):
    """Independent ordered R/B VJP, all rows including invalid Bellman rows.

    states are physical Q01 states; targets and scores are the actual frozen
    teacher values. A strict positive hinge (no epsilon dead zone) gates B.
    Separate per-term reductions and original R then B accumulation.
    """
    _require(profile in ("R", *PROFILES), "RB loss profile")
    _require(type(states) is np.ndarray and states.ndim == 2, "RB states")
    n, dtype = len(states), states.dtype
    _require(dtype in (np.dtype("<f4"), np.dtype("<f8")) and 1 <= n <= BATCH, "RB batch bounds")
    _array(states, (n, 6), dtype, label="RB states")
    _array(targets, (n, 2), dtype, label="RB teacher actions")
    _array(scores, (n,), dtype, label="RB teacher scores")
    p = _tensors(params, ACTOR_SHAPES, dtype, label="RB actor")
    _require(
        np.all(abs(targets) <= 1) and np.all((scores >= 0) & (scores <= 1)), "RB teacher domain"
    )
    f = dtype.type
    x = (states - model["center"]) / model["scale"]
    y, raw, h, z, activations = _forward(x, p)
    result = dict(y=y, raw=raw, h=h, z=z, terms={})
    terms = result["terms"]
    if "R" in profile:
        error = y - targets
        loss = f(0)
        for row in error:
            for e in row:
                loss += e * e
        loss /= f(error.size)
        grad = _vjp(y, h, z, activations, p, f(2) * error / f(error.size))
        terms["R"] = dict(value=float(loss), grads=grad, invalid=0)
    if "B" in profile:
        low, high = model["action_lower"], model["action_upper"]
        scale = (high - low) / f(2)
        center = low / f(2) + high / f(2)
        commands = np.where(y == -1, low, np.where(y == 1, high, center + scale * y))
        hold = hold_scores(model, states, commands)
        gap = hold["value"] - scores
        hinge = gap > f(0)
        loss = f(0)
        for g in gap:
            loss += max(g, f(0))
        loss /= f(n)
        dy = hold["du"] * scale / f(n) * hinge[:, None]
        grad = _vjp(y, h, z, activations, p, dy)
        terms["B"] = dict(value=float(loss), grads=grad, invalid=int((~hold["valid"]).sum()))
        result.update(commands=commands, hold=hold, gap=gap, hinge=hinge)
    gradients = tuple(np.zeros_like(a) for a in p)
    for term in terms.values():
        term["weighted"] = term["value"]  # frozen absolute weights 1
        term["gradient_norm"] = float(
            np.sqrt(sum(np.sum(g.astype("<f8") ** 2) for g in term["grads"]))
        )
        for total, g in zip(gradients, term["grads"], strict=True):
            total += g
    _require(all(np.isfinite(g).all() for g in gradients), "RB nonfinite gradient")
    result["grads"] = gradients
    return result


def rb_snapshot_oracles(
    problem,
    critic_params,
    raw_states,
    actual_states,
    teacher_actions,
    teacher_scores,
    params,
    moments,
    variances,
    clock,
    profile,
):
    """Three independent comparators; same actor/critic snapshot and exact labels.

    raw64 uses original physical geometry and raw constants, represented64
    promotes device states/constants, ordered32 models its represented path.
    No fresh teacher search, no replacement actions, no training or feedback.
    Caller must independently seal source teacher/critic, membership/order.
    """
    _profile(problem)
    _require(profile in PROFILES, "RB snapshot profile")
    _require(type(raw_states) is np.ndarray and raw_states.ndim == 2, "RB raw states")
    n = len(raw_states)
    _require(1 <= n <= BATCH, "RB batch bounds")
    _array(raw_states, (n, 6), "<f8", label="RB raw states")
    _array(actual_states, (n, 6), "<f4", label="RB actual states")
    _array(teacher_actions, (n, 2), "<f4", label="RB actual labels")
    _array(teacher_scores, (n,), "<f4", label="RB actual scores")
    _require(np.array_equal(raw_states.astype("<f4"), actual_states), "RB raw/represented geometry")
    cp = _tensors(critic_params, CRITIC_SHAPES, "<f4", label="RB critic")
    snap = tuple(
        _tensors(v, ACTOR_SHAPES, "<f4", label="RB optimizer") for v in (params, moments, variances)
    )
    p64 = tuple(tuple(a.astype("<f8") for a in group) for group in snap)
    m32 = reference_model(problem, cp, np.float32)
    m64 = reference_model(problem, tuple(a.astype("<f8") for a in cp), np.float64)
    out = {}
    for name, model, x, (p, m, v) in (
        ("raw64", m64, raw_states, p64),
        ("represented64", represented64(m32), actual_states.astype("<f8"), p64),
        ("ordered32", m32, actual_states, snap),
    ):
        result = rb_batch(
            model, x, teacher_actions.astype(x.dtype), teacher_scores.astype(x.dtype), p, profile
        )
        pp, mm, vv, t = actor_r_adam(p, m, v, result["grads"], clock)
        out[name] = dict(result, params=pp, moments=mm, variances=vv, clock=t)
    return out
