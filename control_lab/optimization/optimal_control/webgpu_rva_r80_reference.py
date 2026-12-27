"""Private R80 scientific oracle; full outputs are reserved for F9 pilot/heldout gates."""

from __future__ import annotations

import copy
import hashlib
from dataclasses import replace

import numpy as np

from control_lab.diagnostics import CancelledError, ValidationError
from .actor_loss_train import train_harmonic_vi
from .harmonic_vi import frozen_critic
from .meshless_gpi import Network, meshless_actor, diagnose_meshless_actor
from .webgpu_rva_reference import ACTOR_SHAPES, BATCH, _array, _tensors, _frozen, actor_r_batch
from .webgpu_rvi_reference import SHAPES, adam_step, reference_model
from .webgpu_rvi_selective_train_reference import (
    PILOT_SEEDS,
    TOL64,
    reference_inputs,
    roster_identity,
    digest,
    canonical,
    sha_bytes,
)

EPOCHS, ATTEMPTS = 80, 1920
_ROWS = {0: 1534, 9: 1535, 17: 1534, 7: 1534, 23: 1535, 41: 1535}
_EVALS = {0: 469422, 9: 470658, 17: 470781, 7: 469887, 23: 469926, 41: 470658}
STOCK_CP64 = {
    0: "860187f7e7baa419746c8ef5c4d186a9bea30a5c4ab69266a4beaddf27459bc6",
    9: "b9d16f29d436c03e98fda29c2b1b5c59a52a4dd5be658c5c46dabc8458aae6eb",
    17: "953723a91a6c840d841d3369984c1b45e4ac8b9e4f834e5229f581f6213b667b",
    7: "03befea8af8a14a23b88ed3900b60ad691189f60827b7605117da7a7b251c441",
    23: "556be8499d54e5be08287eb79ff0a0bda6725596dce05b02d4126784d64ffe59",
    41: "367255ab882f1d94ef963901417ee84eecbe0d6fcca4b3a81bd03f15fda1e5b8",
}
# Native final-progress roster observed in the accepted RVT05 receipts.
# These are historical counters only, not a pin on newly generated labels/IDs.
_FINAL = {
    0: (3102, 500, 5, 2, 1029),
    9: (3138, 489, 5, 1, 1041),
    17: (3141, 487, 3, 2, 1044),
    7: (3126, 492, 7, 2, 1035),
    23: (3126, 493, 5, 1, 1037),
    41: (3138, 489, 7, 1, 1039),
}
STOCK_PYODIDE64 = {0: "b2c8e2ced530ac5085e3fc5cab179c333e688d657efd62e56b768e9619635210"}


def _require(ok, detail):
    if not ok:
        raise ValidationError("RVA R80: " + detail)


def _seed(seed):
    _require(type(seed) is int and seed in _ROWS, "seed outside Q01")
    return seed


def r80_actor_initial(seed):
    seed = _seed(seed)
    rng = np.random.default_rng(np.random.SeedSequence(seed).spawn(2)[1])
    actor = Network(6, 2, rng, True, hidden_layers=(14, 14))
    p64 = tuple(_frozen(np.asarray(a, dtype="<f8")) for a in actor.params)
    p32 = tuple(_frozen(a.astype("<f4")) for a in p64)
    return dict(params64=p64, params32=p32, rng_state=copy.deepcopy(rng.bit_generator.state))


class R80OrderStream:
    """Only one order materialized per epoch; the 80 hashes are metadata."""

    def __init__(self, seed):
        self.seed = _seed(seed)
        self.rows = _ROWS[seed]
        initial = r80_actor_initial(seed)
        self._rng = np.random.default_rng(0)
        self._rng.bit_generator.state = initial["rng_state"]
        shadow = np.random.default_rng(0)
        shadow.bit_generator.state = copy.deepcopy(initial["rng_state"])
        hashes = []
        stream = hashlib.sha256()
        for _ in range(EPOCHS):
            a = shadow.permutation(self.rows).astype("<u4")
            hashes.append(digest(a))
            stream.update(a.tobytes())
        self.order_hashes = tuple(hashes)
        self.stream_hash = stream.hexdigest()
        self._epoch = 0

    def next(self, epoch):
        _require(type(epoch) is int and epoch == self._epoch and epoch < EPOCHS, "epoch order")
        a = self._rng.permutation(self.rows).astype("<u4")
        _require(digest(a) == self.order_hashes[epoch], "order digest")
        self._epoch += 1
        return _frozen(a)


def r80_diagnostic_problem(problem):
    meta = roster_identity(problem)
    _require(
        meta["profile"] == "q01"
        and meta["seed"] in _ROWS
        and meta["updates"] == 40
        and tuple(problem.actor_hidden_layers) == (14, 14),
        "original Q01 needed",
    )
    s = problem.actor_loss
    _require(s is not None, "actor loss")
    weights = replace(s.pretrain.weights, r=1.0, b=0.0, c=0.0, d=0.0, e=0.0)
    return replace(
        problem,
        test_battery=replace(problem.test_battery, action_selection="actor"),
        actor_loss=replace(
            s,
            pretrain=replace(s.pretrain, epochs=EPOCHS, weights=weights),
            refinement=replace(s.refinement, epochs=0),
        ),
    )


def _bridge(x):
    if type(x) is float and x.is_integer():
        return int(x)
    if type(x) is dict:
        return {k: _bridge(v) for k, v in x.items()}
    if type(x) in (list, tuple):
        return [_bridge(v) for v in x]
    return x


def r80_profile(problem, *, raw=None):
    derived = r80_diagnostic_problem(problem)
    expected_raw = _bridge(problem.to_dict())
    _require(raw is None or canonical(raw) == canonical(expected_raw), "exact raw Q01 DTO")
    inputs = reference_inputs(problem, raw=expected_raw)
    seed = inputs["identity"]["seed"]
    init = r80_actor_initial(seed)
    stream = R80OrderStream(seed)
    i = inputs["identity"]
    # Independent numerical identity fields match the historical F1 source
    # descriptor. ABI/layout/admission pins are the accepted Q01 shared ABI,
    # not a new runtime claim; F1 independently holds owner/token/reservation.
    model = {**reference_model(problem, inputs["initial32"], np.float32), "substeps": 1}
    source_identity = dict(
        profile="q01",
        seed=seed,
        updates=40,
        raw_hash=i["raw_hash"],
        typed_hash=i["typed_hash"],
        split_hash=i["split32_hash"],
        snapshot_hash=i["initial32_hash"],
        legacy_model_hash=digest(model),
        physical_hash=i["physical_hash"],
        represented_hash=i["represented_hash"],
        hi_lo_hash=i["hi_lo_hash"],
        residual_hash=i["residual_hash"],
        physics_layout_hash="de248116e2cadf2416fe5d370f696d8edc6162e9fbee3a183858143797008179",
        abi_hash="92999f7b28d1ea2e7fc0a70b884dbc21e05d0415a4e60501d2ea8ee97ab1210f",
        admission_hash="925d28440bea2a68a7fe3688bd10e9e49e45a23f46e1694556ef2f8735755908",
    )
    descent, terminal, resolved, no_proposal, unguarded = _FINAL[seed]
    final_progress = dict(
        processed=1536,
        active=_ROWS[seed],
        validation=0,
        unchanged=False,
        error=0,
        initial=7680,
        descent=descent,
        initialVjp=_ROWS[seed],
        finalVjp=_ROWS[seed],
        batches=0,
        updates=40,
        clock=960,
        loss=0,
        noProposal=no_proposal,
        terminal=terminal,
        unguarded=unguarded,
        resolved=resolved,
        unresolved=0,
        disagreement=0,
    )
    return dict(
        profile="q01",
        seed=seed,
        rows=_ROWS[seed],
        tail=_ROWS[seed] % BATCH,
        epochs=EPOCHS,
        batches=24,
        attempts=ATTEMPTS,
        updates=40,
        critic_clock=960,
        origins=66816,
        candidates=_EVALS[seed],
        teacher_calls=81,
        chunks=286,
        identity=inputs["identity"],
        source_identity=source_identity,
        historical_final_progress=final_progress,
        stock_critic_sha=STOCK_CP64[seed],
        pyodide_stock_critic_sha=STOCK_PYODIDE64.get(seed),
        actor_dto_hash=digest(derived.to_dict()),
        actor_initial64_hash=digest(init["params64"]),
        actor_initial32_hash=digest(init["params32"]),
        order_hashes=stream.order_hashes,
        order_stream_hash=stream.stream_hash,
    )


def r80_adam(params, moments, variances, gradients, clock):
    _require(type(clock) is int and 0 <= clock <= ATTEMPTS, "clock")
    _require(
        type(params) in (list, tuple) and len(params) == 6 and type(params[0]) is np.ndarray,
        "params",
    )
    dtype = params[0].dtype
    _require(dtype in (np.dtype("<f4"), np.dtype("<f8")), "dtype")
    p, m, v, g = (
        _tensors(pack, ACTOR_SHAPES, dtype, label=label)
        for pack, label in zip(
            (params, moments, variances, gradients),
            ("params", "moments", "variances", "gradients"),
            strict=True,
        )
    )
    _require(all(np.all(a >= 0) for a in v), "variance")
    if not any(np.any(a) for a in g):
        return tuple(tuple(a.copy() for a in pack) for pack in (p, m, v)) + (clock,)
    _require(clock < ATTEMPTS, "Adam bound")
    return adam_step(p, m, v, g, clock)


def r80_snapshot_oracles(raw_states, raw_targets, params, moments, variances, clock):
    _require(
        type(raw_states) is np.ndarray and raw_states.ndim == 2 and 1 <= len(raw_states) <= BATCH,
        "rows",
    )
    n = len(raw_states)
    _array(raw_states, (n, 6), "<f8", label="raw states")
    _array(raw_targets, (n, 2), "<f8", label="raw targets")
    snapshot = tuple(
        _tensors(pack, ACTOR_SHAPES, "<f4", label=label)
        for pack, label in zip(
            (params, moments, variances), ("params", "moments", "variances"), strict=True
        )
    )
    x32, u32 = raw_states.astype("<f4"), raw_targets.astype("<f4")
    promote = tuple(tuple(a.astype("<f8") for a in pack) for pack in snapshot)
    result = {}
    for name, x, u, (p, m, v) in (
        ("raw64", raw_states, raw_targets, promote),
        ("represented64", x32.astype("<f8"), u32.astype("<f8"), promote),
        ("ordered32", x32, u32, snapshot),
    ):
        step = actor_r_batch(x, u, p)
        after = r80_adam(p, m, v, step["grads"], clock)
        result[name] = {
            **step,
            "params": after[0],
            "moments": after[1],
            "variances": after[2],
            "clock": after[3],
        }
    return result


def r80_validate_teacher(problem, active, states, actions, scores):
    """Passive descriptor check only; F9 must verify actual mask/teacher regret."""
    meta = r80_profile(problem)
    rows = meta["rows"]
    _array(active, (rows,), "<u4", label="active")
    _array(states, (rows, 6), "<f4", label="states")
    _array(actions, (rows, 2), "<f4", label="actions")
    _array(scores, (rows,), "<f4", label="scores")
    _require(np.all(active[1:] > active[:-1]) and int(active[-1]) < 1536, "active order")
    inputs = reference_inputs(problem)
    _require(
        np.array_equal(states, inputs["split32"]["train"][active])
        and np.max(np.abs(actions)) <= 1
        and np.all((scores >= 0) & (scores <= 1)),
        "teacher rows",
    )
    return dict(
        raw_states=_frozen(inputs["split64"]["train"][active]),
        states=_frozen(states),
        actions=_frozen(actions),
        scores=_frozen(scores),
        active=_frozen(active),
        teacher_hash=digest((states, actions, scores, active)),
    )


def r80_replay_actual_teacher(
    problem, active, states, actions, scores, *, dtype=np.float64, cancelled=None
):
    """Offline exact-label replay. Never use its output to update native training."""
    pack = r80_validate_teacher(problem, active, states, actions, scores)
    seed = roster_identity(problem)["seed"]
    d = np.dtype(dtype)
    _require(d in (np.dtype("<f4"), np.dtype("<f8")), "dtype")
    init = r80_actor_initial(seed)
    p = init["params64" if d == np.dtype("<f8") else "params32"]
    m = tuple(np.zeros_like(a) for a in p)
    v = tuple(np.zeros_like(a) for a in p)
    x = pack["raw_states"] if d == np.dtype("<f8") else pack["states"]
    u = pack["actions"].astype(d)
    clock = 0
    history = []
    stream = R80OrderStream(seed)
    for epoch in range(EPOCHS):
        order = stream.next(epoch)
        value = norm = 0.0
        for offset in range(0, len(order), BATCH):
            if cancelled is not None and cancelled():
                raise CancelledError("R80 replay cancelled.")
            ids = order[offset : offset + BATCH]
            step = actor_r_batch(x[ids], u[ids], p)
            g = step["grads"]
            p, m, v, clock = r80_adam(p, m, v, g, clock)
            value += step["loss"] * len(ids) / len(order)
            norm += (
                float(np.sqrt(sum(np.sum(a.astype("<f8") ** 2) for a in g))) * len(ids) / len(order)
            )
        history.append(
            dict(
                epoch=epoch,
                value=value,
                weighted=value,
                gradient_norm=norm,
                invalid=0,
                clock=clock,
                checkpoint_hash=digest((p, m, v)),
            )
        )
    return dict(
        params=p,
        moments=m,
        variances=v,
        clock=clock,
        history=tuple(history),
        teacher_hash=pack["teacher_hash"],
        checkpoint_hash=digest((p, m, v)),
    )


def r80_stock_reference(problem, production, historical_params, *, cancelled=None):
    """Actual stock refit using own fresh, independently audited CPU critic."""
    profile = r80_profile(problem)
    _require(
        type(production) is dict
        and production.get("audit") is True
        and production.get("actual_updates") == 40
        and production.get("clock") == 960
        and production.get("evaluations") == profile["candidates"]
        and production.get("stop_reason") == "epoch_limit"
        and len(production.get("teacher_rows", ())) == 81
        and production.get("inputs") == reference_inputs(problem)["identity"]
        and len(production.get("checkpoints", ())) == 40,
        "fresh stock critic evidence",
    )
    _require(
        all(
            c.get("prior_clock") == i * 24 and c.get("clock") == 24 * (i + 1)
            for i, c in enumerate(production["checkpoints"])
        )
        and production["teacher_rows"][-1]["active"] == profile["rows"],
        "stock clock and teacher mask",
    )
    _require(
        all(
            row.get("ordinal") == i and row.get("active") == (profile["rows"] if i % 2 == 0 else 96)
            for i, row in enumerate(production["teacher_rows"])
        )
        and sum(row.get("evaluations", 0) for row in production["teacher_rows"])
        == profile["candidates"],
        "stock teacher chronology",
    )
    historical = _tensors(historical_params, SHAPES, "<f8", label="historical critic")
    _require(
        frozen_critic(historical)[1] == profile["stock_critic_sha"], "historical stock critic pin"
    )
    p = _tensors(production["params"], SHAPES, "<f8", label="critic")
    _require(
        all(np.allclose(a, b, **TOL64) for a, b in zip(p, historical, strict=True)),
        "stock critic differs from historical precision tolerance",
    )
    _require(
        frozen_critic(p)[1] == production["checkpoint_sha"]
        and production["teacher_rows"][-1]["frozen_hash"] == production["checkpoint_sha"],
        "stock checkpoint",
    )
    w = dict(weights=[a.tolist() for a in p[::2]], biases=[a.tolist() for a in p[1::2]])
    result = train_harmonic_vi(
        r80_diagnostic_problem(problem), critic_weights=w, engine="python", cancelled=cancelled
    )
    _require(
        result.get("status") == "completed" and len(result.get("history", ())) == EPOCHS,
        "incomplete stock actor R80",
    )
    return result


def r80_actor_quality(
    problem, params_by_arm, *, reference_name="fp64", candidate_name="candidate", cancelled=None
):
    """Unmodified closed-loop actor policy and separate zero arm, outside training."""
    derived = r80_diagnostic_problem(problem)
    seed = roster_identity(problem)["seed"]
    starts = np.asarray(problem.test_battery.initial_states, dtype="<f8")
    expected = 4 if seed in PILOT_SEEDS else 8
    inputs = reference_inputs(problem)
    disjoint = all(
        len(set(map(tuple, starts.astype(dtype)))) == expected
        and not set(map(tuple, starts.astype(dtype))).intersection(
            map(tuple, np.concatenate([inputs[split]["train"], inputs[split]["validation"]]))
        )
        for dtype, split in (("<f8", "split64"), ("<f4", "split32"))
    )
    _require(
        type(params_by_arm) is dict
        and len(starts) == expected
        and "zero" not in params_by_arm
        and reference_name in params_by_arm
        and all(
            type(label) is str and bool(label) and params is not None
            for label, params in params_by_arm.items()
        )
        and (
            derived.test_battery.substeps,
            derived.test_battery.arrival_timeout,
            derived.test_battery.post_contact_window,
        )
        == (3, 28, 3),
        "battery",
    )
    arms = {}
    for label, params in [*params_by_arm.items(), ("zero", None)]:

        def actor(_):
            return np.zeros(2)

        if params is not None:
            _require(
                type(params) in (tuple, list)
                and len(params) == 6
                and all(
                    type(a) is np.ndarray
                    and a.dtype in (np.dtype("<f4"), np.dtype("<f8"))
                    and np.isfinite(a).all()
                    for a in params
                )
                and tuple(a.shape for a in params) == ACTOR_SHAPES,
                "actor",
            )
            w = dict(
                weights=[a.tolist() for a in params[::2]], biases=[a.tolist() for a in params[1::2]]
            )
            actor = meshless_actor(derived, w)
        diag = diagnose_meshless_actor(derived, actor, cancelled=cancelled)
        _require(len(diag["rows"]) == expected, "incomplete battery")
        rows = []
        for i, row in enumerate(diag["rows"]):
            x, u, t = map(np.asarray, (row["states"], row["actions"], row["times"]))
            finite = bool(np.isfinite(x).all() and np.isfinite(u).all() and np.isfinite(t).all())
            complete = len(x) == len(t) == len(u) + 1
            admissible = (
                finite
                and complete
                and np.max(abs(x), initial=0) <= 1
                and np.max(abs(u), initial=0) <= 1
                and row["stop_reason"] in ("observation_complete", "arrival_timeout")
            )
            rows.append(
                dict(
                    index=i,
                    kind="pilot" if i < 4 else "heldout",
                    reached=bool(row["reached"]),
                    stayed=bool(row["stayed"]),
                    window_completed=bool(row["window_completed"]),
                    finite=finite,
                    complete=complete,
                    admissible=bool(admissible),
                    cost=row["arrival_cost"],
                    arrival=row["arrival_time"],
                    reason=row["stop_reason"],
                    outside=row["outside_time"],
                    exits=row["exits"],
                    max_distance=row["max_distance"],
                    action_max=float(np.max(abs(u), initial=0)),
                    state_max=float(np.max(abs(x), initial=0)),
                    trajectory_hash=sha_bytes(
                        canonical({k: row[k] for k in ("states", "actions", "times")})
                    ),
                )
            )
        arms[label] = rows

    def success(rows):
        return all(
            r["reached"]
            and r["stayed"]
            and r["window_completed"]
            and r["admissible"]
            and r["outside"] == 0
            and r["exits"] == 0
            and r["arrival"] is not None
            and np.isfinite(r["arrival"])
            and r["cost"] is not None
            and np.isfinite(r["cost"])
            for r in rows
        )

    ref, zero = arms[reference_name], arms["zero"]
    counterfactual = zero[4:] if expected == 8 else zero
    zero_valid = all(
        r["finite"]
        and r["complete"]
        and r["reason"] in ("observation_complete", "arrival_timeout", "domain_exit")
        for r in zero
    )
    nontrivial_zero = any(
        r["reason"] in ("domain_exit", "arrival_timeout") and not success([r])
        for r in counterfactual
    )
    reason = (
        "overlap"
        if not disjoint
        else "reference_ineligible"
        if not success(ref)
        else "baseline_failure"
        if not zero_valid
        else "trivial_zero"
        if not nontrivial_zero
        else "eligible"
    )
    status = "ND"
    if reason == "eligible" and candidate_name in arms:
        got = arms[candidate_name]
        ok = success(got)
        if ok:
            c, d = (np.asarray([r["cost"] for r in arm], np.float64) for arm in (got, ref))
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
