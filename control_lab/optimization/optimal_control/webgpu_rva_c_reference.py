"""Private Q01 deterministic C oracle: detached, origin-major trajectory sampling."""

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
from .webgpu_rva_rb_reference import _profile, _forward, _vjp, hold_scores, rb_batch
from .webgpu_rvi_reference import reference_model
from .webgpu_rvi_selective_precision import represented64

HORIZON = 16
MAX_VISITS = BATCH * HORIZON
PROFILES = ("C", "RBC")


def c_diagnostic_problem(problem, profile):
    _profile(problem)
    _require(profile in PROFILES and problem.actor_loss.horizon == HORIZON, "C profile/horizon")
    settings = problem.actor_loss
    weights = replace(
        settings.pretrain.weights,
        r=float(profile == "RBC"),
        b=float(profile == "RBC"),
        c=1.0,
        d=0.0,
        e=0.0,
    )
    return replace(
        problem,
        test_battery=replace(problem.test_battery, action_selection="actor"),
        actor_loss=replace(
            settings,
            pretrain=replace(settings.pretrain, epochs=2, weights=weights),
            refinement=replace(settings.refinement, epochs=0),
        ),
    )


def _target(model, x):
    return ((x >= model["target_lower"]) & (x <= model["target_upper"])).all(1)


def _commands(model, y):
    f = y.dtype.type
    lo, hi = model["action_lower"], model["action_upper"]
    return np.where(y == -1, lo, np.where(y == 1, hi, lo / f(2) + hi / f(2) + (hi - lo) / f(2) * y))


def transition_reference(model, x, u):
    """Independent ordered forward-only physical RK4, unit cost, one substep.

    No critic or VJP is consulted to decide whether visitation continues.
    Test domain at all four RK stages and the endpoint; only sampled endpoints
    contact the target. Invalid endpoints are never added to a future visit.
    """
    f = x.dtype.type
    n = len(x)
    _array(x, (n, 6), x.dtype, label="C transition states")
    _array(u, (n, 2), x.dtype, label="C transition actions")
    valid = ((u >= model["action_lower"]) & (u <= model["action_upper"])).all(1)
    domain_margin = np.full(n, f(1e20), dtype=x.dtype)

    def inside(z):
        nonlocal valid, domain_margin
        valid &= np.isfinite(z).all(1) & (
            (z >= model["state_lower"]) & (z <= model["state_upper"])
        ).all(1)
        margin = np.min(
            np.minimum(np.abs(z - model["state_lower"]), np.abs(model["state_upper"] - z))
            / model["scale"],
            axis=1,
        )
        domain_margin = np.minimum(domain_margin, np.where(np.isfinite(margin), margin, f(0)))

    def flow(z):
        nonlocal valid
        inside(z)
        z = np.where(valid[:, None], z, x)
        vals = []
        for node in model["ir"]["nodes"]:
            op, a, b = node["opcode"], node["a"], node["b"]
            if op == 0:
                v = np.full(n, f(node["c"]), dtype=x.dtype)
            elif op == 1:
                v = z[:, a] if a < 6 else u[:, a - 6]
            elif op == 2:
                v = vals[a]
            elif op == 3:
                v = -vals[a]
            elif op == 4:
                v = vals[a] + vals[b]
            elif op == 5:
                v = vals[a] - vals[b]
            elif op == 6:
                v = vals[a] * vals[b]
            elif op == 7:
                v = vals[a] / vals[b]
            elif op == 9:
                v = np.sin(vals[a])
            else:
                raise ValueError(op)
            valid &= np.isfinite(v)
            vals.append(np.where(np.isfinite(v), v, f(0)))
        return np.column_stack([vals[i] for i in model["ir"]["outputs"]])

    dt = f(model["dt"])
    with np.errstate(all="ignore"):
        inside(x)
        initial_target = valid & _target(model, x)
        a = flow(x)
        b = flow(x + dt / f(2) * a)
        c = flow(x + dt / f(2) * b)
        d = flow(x + dt * c)
        y = x + dt * (a / f(6) + b / f(3) + c / f(3) + d / f(6))
        inside(y)
        valid |= initial_target
        y = np.where(initial_target[:, None], x, y)
        terminal = valid & _target(model, y)
        margin = np.min(
            np.minimum(np.abs(y - model["target_lower"]), np.abs(model["target_upper"] - y))
            / model["scale"],
            axis=1,
        )
    return dict(
        y=np.where(valid[:, None], y, x),
        valid=valid,
        terminal=terminal,
        domain_margin=domain_margin,
        target_margin=np.where(np.isfinite(margin), margin, f(0)),
    )


def c_visits(model, states, params):
    """Origin-major stable visits at fixed current actor; no path derivatives."""
    _require(
        type(states) is np.ndarray and states.ndim == 2 and 1 <= len(states) <= BATCH, "C origins"
    )
    n = len(states)
    dtype = states.dtype
    _require(dtype in (np.dtype("<f4"), np.dtype("<f8")), "C state dtype")
    _array(states, (n, 6), dtype, label="C origins")
    p = _tensors(params, ACTOR_SHAPES, dtype, label="C actor")
    x = states.copy()
    active = np.ones(n, dtype=bool)
    parts = []
    for t in range(HORIZON):
        ids = np.flatnonzero(active & ~_target(model, x))
        if not len(ids):
            break
        before = x[ids].copy()
        y, raw, h, z, _ = _forward((before - model["center"]) / model["scale"], p)
        commands = _commands(model, y)
        hold = transition_reference(model, before, commands)
        parts.append(
            dict(
                states=before,
                origin=ids.astype("<u4"),
                step=np.full(len(ids), t, dtype="<u4"),
                commands=commands,
                successor=hold["y"],
                valid=hold["valid"],
                terminal=hold["terminal"],
                domain_margin=hold["domain_margin"],
                target_margin=hold["target_margin"],
                kink=np.minimum(np.min(abs(h), axis=1), np.min(abs(z), axis=1)),
            )
        )
        active[ids] &= hold["valid"] & ~hold["terminal"]
        x[ids] = hold["y"]
    if not parts:
        return dict(
            states=np.empty((0, 6), dtype=dtype),
            origin=np.empty(0, dtype="<u4"),
            step=np.empty(0, dtype="<u4"),
            commands=np.empty((0, 2), dtype=dtype),
            successor=np.empty((0, 6), dtype=dtype),
            valid=np.empty(0, bool),
            terminal=np.empty(0, bool),
            domain_margin=np.empty(0, dtype=dtype),
            target_margin=np.empty(0, dtype=dtype),
            kink=np.empty(0, dtype=dtype),
        )
    out = {k: np.concatenate([v[k] for v in parts]) for k in parts[0]}
    order = np.argsort(out["origin"], kind="stable")
    _require(len(order) <= n * HORIZON, "C visit bound")
    return {k: v[order] for k, v in out.items()}


def c_detached_term(model, visited, params):
    """Deterministic gradient at FIXED visited states, denominator actual count."""
    _require(type(visited) is np.ndarray and visited.ndim == 2, "C visited states")
    n, dtype = len(visited), visited.dtype
    _require(
        1 <= n <= MAX_VISITS and dtype in (np.dtype("<f4"), np.dtype("<f8")), "C empty/visit bounds"
    )
    _array(visited, (n, 6), dtype, label="C visited states")
    p = _tensors(params, ACTOR_SHAPES, dtype, label="C actor")
    f = dtype.type
    y, raw, h, z, act = _forward((visited - model["center"]) / model["scale"], p)
    commands = _commands(model, y)
    hold = hold_scores(model, visited, commands)
    loss = f(0)
    for v in hold["value"]:
        loss += v
    loss /= f(n)
    scale = (model["action_upper"] - model["action_lower"]) / f(2)
    grad = _vjp(y, h, z, act, p, hold["du"] * scale / f(n))
    return dict(
        value=float(loss),
        weighted=float(loss),
        grads=grad,
        gradient_norm=float(np.sqrt(sum(np.sum(g.astype("<f8") ** 2) for g in grad))),
        invalid=int((~hold["valid"]).sum()),
        count=n,
        y=y,
        raw=raw,
        h=h,
        z=z,
        commands=commands,
        hold=hold,
    )


def c_batch(model, states, targets, scores, params, profile, *, visits=None):
    """C or R+B+C with one combined gradient; supplied visits are detached."""
    _require(profile in PROFILES, "C loss profile")
    _require(
        type(states) is np.ndarray and states.ndim == 2 and 1 <= len(states) <= BATCH, "C origins"
    )
    _array(states, (len(states), 6), states.dtype, label="C origins")
    visit = c_visits(model, states, params) if visits is None else visits
    _require(
        type(visit) is dict
        and type(visit.get("states")) is np.ndarray
        and visit["states"].dtype == states.dtype
        and len(visit["states"]) <= len(states) * HORIZON,
        "C detached visit bounds",
    )
    term = c_detached_term(model, visit["states"], params)
    rb = None if profile == "C" else rb_batch(model, states, targets, scores, params, "RB")
    terms = {} if rb is None else dict(rb["terms"])
    terms["C"] = term
    gradients = tuple(np.zeros_like(a) for a in params)
    for t in terms.values():
        for total, g in zip(gradients, t["grads"], strict=True):
            total += g
    _require(all(np.isfinite(g).all() for g in gradients), "C nonfinite combined gradient")
    return dict(visits=visit, terms=terms, grads=gradients, rb=rb)


def c_snapshot_oracles(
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
    *,
    actual_visits=None,
):
    """Independent trajectories and optional local comparison at actual detached visits.

    Three trajectories are generated prospectively from the SAME current actor,
    never from separately trained actor parameters. Actual native visits are
    only evaluated for same-snapshot local VJP evidence; not replacements for
    the independent trajectory/branch validation.
    """
    _profile(problem)
    _require(problem.actor_loss.horizon == HORIZON and profile in PROFILES, "C snapshot profile")
    n = len(raw_states)
    _require(1 <= n <= BATCH, "C origins")
    _array(raw_states, (n, 6), "<f8", label="C raw origins")
    _array(actual_states, (n, 6), "<f4", label="C actual origins")
    _array(teacher_actions, (n, 2), "<f4", label="C actions")
    _array(teacher_scores, (n,), "<f4", label="C scores")
    _require(np.array_equal(raw_states.astype("<f4"), actual_states), "C raw/represented geometry")
    cp = _tensors(critic_params, CRITIC_SHAPES, "<f4", label="C critic")
    snapshot = tuple(
        _tensors(v, ACTOR_SHAPES, "<f4", label="C optimizer") for v in (params, moments, variances)
    )
    p64 = tuple(tuple(a.astype("<f8") for a in group) for group in snapshot)
    m32 = reference_model(problem, cp, np.float32)
    m64 = reference_model(problem, tuple(a.astype("<f8") for a in cp), np.float64)
    out = {}
    if actual_visits is not None:
        _require(
            type(actual_visits) is np.ndarray
            and actual_visits.ndim == 2
            and 1 <= len(actual_visits) <= n * HORIZON,
            "C actual visits bound",
        )
        _array(actual_visits, (len(actual_visits), 6), "<f4", label="C actual visits")
    for name, model, x, (p, m, v) in (
        ("raw64", m64, raw_states, p64),
        ("represented64", represented64(m32), actual_states.astype("<f8"), p64),
        ("ordered32", m32, actual_states, snapshot),
    ):
        r = c_batch(
            model, x, teacher_actions.astype(x.dtype), teacher_scores.astype(x.dtype), p, profile
        )
        pp, mm, vv, t = actor_r_adam(p, m, v, r["grads"], clock)
        out[name] = dict(r, params=pp, moments=mm, variances=vv, clock=t)
        if actual_visits is not None:
            local = c_batch(
                model,
                x,
                teacher_actions.astype(x.dtype),
                teacher_scores.astype(x.dtype),
                p,
                profile,
                visits={"states": actual_visits.astype(x.dtype)},
            )
            lp, lm, lv, lt = actor_r_adam(p, m, v, local["grads"], clock)
            out[name]["actual_detached"] = dict(
                local, params=lp, moments=lm, variances=lv, clock=lt
            )
    return out
