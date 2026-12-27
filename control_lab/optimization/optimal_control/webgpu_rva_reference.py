"""Private Q01 R-only actor reference, not a GPU implementation or public route.

RVA separates actor regression from teacher generation. Only the historical
Q01 seed-0 problem and its established same-runtime stock 40-update critic
are admissible. A two-epoch R-only diagnostic explicitly differs from the
full product R/B/D schedule; it is not evidence of actor closed-loop quality.
"""

from __future__ import annotations

from dataclasses import replace

import numpy as np

from control_lab.diagnostics import CancelledError, ValidationError

from .harmonic_vi import frozen_critic, vi_targets
from .meshless_gpi import Network, _network_from_weights
from .meshless_model import MeshlessModel
from .reverse_objective import adjoint_problem_score
from .webgpu_rvi_reference import _ordered_dense, _ordered_matmul, adam_step
from .webgpu_rvi_selective_train_reference import digest, roster_identity

ACTOR_SHAPES = ((6, 14), (14,), (14, 14), (14,), (14, 2), (2,))
CRITIC_SHAPES = ((6, 14), (14,), (14, 14), (14,), (14, 1), (1,))
ACTOR_PARAMS = 338
ACTIVE_ROWS, ORIGINS, BATCH, EPOCHS = 1534, 1536, 64, 2
TEACHER_EVALUATIONS = 10782
# Historical stock seed-0 checkpoint hashes, accepted independently before RVA.
CRITIC_CHECKPOINTS = {
    "860187f7e7baa419746c8ef5c4d186a9bea30a5c4ab69266a4beaddf27459bc6",
    "b2c8e2ced530ac5085e3fc5cab179c333e688d657efd62e56b768e9619635210",
}


def _require(ok, detail):
    if not ok:
        raise ValidationError("RVA R: " + detail)


def _frozen(a):
    """Detached immutable byte-backed C-order snapshot."""
    return np.frombuffer(a.tobytes(order="C"), dtype=a.dtype).reshape(a.shape)


def _array(a, shape, dtype, *, label):
    _require(
        type(a) is np.ndarray
        and a.dtype == np.dtype(dtype)
        and a.shape == shape
        and a.flags.c_contiguous
        and np.isfinite(a).all(),
        "invalid " + label,
    )
    return a


def _tensors(values, shapes, dtype, *, label):
    _require(type(values) in (tuple, list) and len(values) == len(shapes), "invalid " + label)
    return tuple(
        _array(a, shape, dtype, label=label) for a, shape in zip(values, shapes, strict=True)
    )


def diagnostic_problem(problem):
    """Explicit R-only two-epoch derivation, never a mutation of the base DTO."""
    identity = roster_identity(problem)
    _require(
        (identity["profile"], identity["seed"], identity["updates"]) == ("q01", 0, 40)
        and tuple(problem.actor_hidden_layers) == (14, 14),
        "unfrozen Q01 actor profile",
    )
    s = problem.actor_loss
    _require(s is not None, "missing actor loss")
    # Set absolute R weight 1. The product's pretrain/refinement are not
    # altered globally, and the derived DTO is not admitted to public RPC.
    r_only = replace(s.pretrain.weights, r=1.0, b=0.0, c=0.0, d=0.0, e=0.0)
    return replace(
        problem,
        test_battery=replace(problem.test_battery, action_selection="actor"),
        actor_loss=replace(
            s,
            pretrain=replace(s.pretrain, epochs=EPOCHS, weights=r_only),
            refinement=replace(s.refinement, epochs=0),
        ),
    )


def actor_reference_inputs(problem, critic_params, *, epochs=EPOCHS, cancelled=None):
    """Prepare the exact stock CPU teacher and actor RNG substream once.

    The caller must establish actual stock critic provenance in its same
    runtime. The hash allowlist binds the supplied snapshot to an already
    accepted CPython or pinned Pyodide baseline (not a new arbitrary critic).
    The caller retains original stock problem and schedule. R ignores scores,
    but scores are committed in teacher identity for future B gates.
    """
    derived = diagnostic_problem(problem)
    _require(type(epochs) is int and epochs == EPOCHS, "unfrozen epoch count")
    check = cancelled or (lambda: False)
    if check():
        raise CancelledError("RVA actor preparation cancelled.")
    critic_params = _tensors(critic_params, CRITIC_SHAPES, "<f8", label="critic snapshot")
    critic, critic_hash = frozen_critic(critic_params)
    _require(critic_hash in CRITIC_CHECKPOINTS, "unfrozen critic checkpoint")
    model = MeshlessModel.from_problem(problem)
    split = model.sample_splits(
        problem.training.points, problem.training.validation_points, 1, problem.training.seed
    )
    points = np.ascontiguousarray(split["train"], dtype="<f8")
    _require(points.shape == (ORIGINS, 6), "training split")

    def objective(weights):
        network = _network_from_weights(
            problem, model, "critic", {"weights": weights[::2], "biases": weights[1::2]}
        )
        return adjoint_problem_score(problem, model, network, batched=True, cancel=check)

    teacher = vi_targets(
        points,
        model.action_lower,
        model.action_upper,
        np.asarray(problem.nominal_action, dtype="<f8"),
        critic,
        objective,
        evaluation_budget=ORIGINS * (5 + 2 * 2),
        cancel_check=check,
    )
    active = np.flatnonzero(teacher.admissible).astype("<u4")
    _require(
        teacher.critic_hash == critic_hash
        and teacher.evaluations == TEACHER_EVALUATIONS
        and active.shape == (ACTIVE_ROWS,),
        "wrong stock teacher work/mask",
    )
    x = np.ascontiguousarray(model.normalize_state(points[active]), dtype="<f8")
    u = np.ascontiguousarray(model.normalize_action(teacher.actions[active]), dtype="<f8")
    q = np.ascontiguousarray(teacher.scores[active], dtype="<f8")
    _array(x, (ACTIVE_ROWS, 6), "<f8", label="normalized states")
    _array(u, (ACTIVE_ROWS, 2), "<f8", label="normalized actions")
    _array(q, (ACTIVE_ROWS,), "<f8", label="teacher scores")
    _require(
        np.max(np.abs(x)) <= 1 and np.max(np.abs(u)) <= 1 and np.all((q >= 0) & (q <= 1)),
        "normalized teacher domain",
    )

    # Stock consumes this substream for the actor initialization, then the
    # permutations. Do not reuse the critic RNG or draw extra random values.
    rng = np.random.default_rng(np.random.SeedSequence(problem.training.seed).spawn(2)[1])
    actor = Network(6, 2, rng, True, hidden_layers=(14, 14))
    _require(tuple(a.shape for a in actor.params) == ACTOR_SHAPES, "actor topology")
    orders = np.stack([rng.permutation(ACTIVE_ROWS) for _ in range(EPOCHS)]).astype("<u4")

    def data(dtype):
        p = tuple(_frozen(np.ascontiguousarray(a, dtype=dtype)) for a in actor.params)
        z = tuple(_frozen(np.zeros_like(a)) for a in p)
        return {
            "states": _frozen(x.astype(dtype)),
            "actions": _frozen(u.astype(dtype)),
            "scores": _frozen(q.astype(dtype)),
            "params": p,
            "moments": z,
            "variances": z,
            "clock": 0,
        }

    raw, represented = data("<f8"), data("<f4")
    active, orders = _frozen(active), _frozen(orders)
    # Hash only array bytes + shapes, no host-pointer IDs or owner tokens.
    identity = dict(
        profile="q01",
        seed=0,
        epochs=EPOCHS,
        rows=ACTIVE_ROWS,
        batch_size=BATCH,
        terms=("R",),
        weights={"R": 1.0},
        original_typed_hash=roster_identity(problem)["typed_hash"],
        diagnostic_dto_hash=digest(derived.to_dict()),
        critic_hash=critic_hash,
        split_hash=digest(split),
        active_hash=digest(active),
        orders_hash=digest(orders),
        teacher_evaluations=teacher.evaluations,
        teacher64_hash=digest({k: raw[k] for k in ("states", "actions", "scores")}),
        teacher32_hash=digest({k: represented[k] for k in ("states", "actions", "scores")}),
        initial64_hash=digest(raw["params"]),
        initial32_hash=digest(represented["params"]),
    )
    return dict(identity=identity, raw=raw, represented=represented, active=active, orders=orders)


def actor_r_batch(states, targets, params):
    """Independent ordered dense/ReLU/tanh regression and exact parameter VJP.

    The state/command geometry is already normalized. The value is mean
    squared error over ALL rows and output coordinates, including a short
    tail; the output cotangent includes 2/(len(rows)*2). No Bellman step is
    performed here. In particular an all-zero gradient is not an Adam step.
    """
    _require(type(states) is np.ndarray and states.ndim == 2, "invalid state batch")
    n = len(states)
    dtype = states.dtype
    _require(dtype in (np.dtype("<f4"), np.dtype("<f8")) and 1 <= n <= BATCH, "batch bounds")
    _array(states, (n, 6), dtype, label="states")
    _array(targets, (n, 2), dtype, label="targets")
    p = _tensors(params, ACTOR_SHAPES, dtype, label="actor parameters")
    f = dtype.type
    _require(np.max(np.abs(states)) <= 1 and np.max(np.abs(targets)) <= 1, "batch domain")
    h = np.maximum(f(0), _ordered_dense(states, p[0], p[1]))
    k = np.maximum(f(0), _ordered_dense(h, p[2], p[3]))
    raw = _ordered_dense(k, p[4], p[5])
    y = np.tanh(raw)
    error = y - targets
    # Ordered reductions are an explicit independent FP32 model, not a
    # promise of bitwise agreement with BLAS or transcendental device code.
    loss = f(0)
    for row in error:
        for e in row:
            loss += e * e
    loss /= f(y.size)
    d3 = f(2) * error / f(y.size) * (f(1) - y * y)
    d2 = _ordered_matmul(d3, p[4].T) * (k > 0)
    d1 = _ordered_matmul(d2, p[2].T) * (h > 0)
    grads = []
    for a, d in zip((states, h, k), (d1, d2, d3), strict=True):
        b = np.zeros(d.shape[1], dtype=dtype)
        for row in d:
            b += row
        grads.extend((_ordered_matmul(a.T, d), b))
    _require(
        np.isfinite(loss) and all(np.isfinite(a).all() for a in (h, k, raw, y, *grads)),
        "nonfinite actor loss/gradient",
    )
    return dict(y=y, activations=(h, k), raw=raw, loss=float(loss), grads=tuple(grads))


def actor_r_adam(params, moments, variances, gradients, clock):
    """Functional Adam with precisely the production nonzero-gradient guard."""
    _require(type(clock) is int and 0 <= clock < 49, "invalid clock")
    _require(type(params) in (tuple, list) and len(params) == 6, "invalid parameters")
    _require(type(params[0]) is np.ndarray, "invalid parameter dtype")
    dtype = params[0].dtype
    _require(dtype in (np.dtype("<f4"), np.dtype("<f8")), "invalid Adam dtype")
    p, m, v, g = (
        _tensors(x, ACTOR_SHAPES, dtype, label=label)
        for x, label in zip(
            (params, moments, variances, gradients),
            ("parameters", "moments", "variances", "gradients"),
            strict=True,
        )
    )
    _require(all(np.all(a >= 0) for a in v), "negative variance")
    if not any(np.any(a) for a in g):
        # The production actor does not advance the clock or decay old m/v
        # when the complete combined parameter gradient is exactly zero.
        return tuple(tuple(a.copy() for a in group) for group in (p, m, v)) + (clock,)
    return adam_step(p, m, v, g, clock)


def actor_r_snapshot_oracles(raw_states, raw_targets, params, moments, variances, clock):
    """Independent same-snapshot comparisons of device-represented tensors.

    The primary comparator uses original binary64 normalized teacher rows,
    while represented64 promotes the binary32 row values. Both promote the
    identical supplied current binary32 actor and optimizer snapshot, NOT
    independently trained parameters. FP32 is an ordered model. This helper
    never advances/replaces device state or derives future labels.
    """
    _require(type(raw_states) is np.ndarray and raw_states.ndim == 2, "raw rows")
    n = len(raw_states)
    _require(1 <= n <= BATCH, "raw batch bounds")
    _array(raw_states, (n, 6), "<f8", label="raw states")
    _array(raw_targets, (n, 2), "<f8", label="raw targets")
    snapshot = tuple(
        _tensors(a, ACTOR_SHAPES, "<f4", label=label)
        for a, label in zip(
            (params, moments, variances), ("params", "moments", "variances"), strict=True
        )
    )
    x32 = raw_states.astype("<f4")
    u32 = raw_targets.astype("<f4")
    p64m64v64 = tuple(tuple(a.astype("<f8") for a in arrays) for arrays in snapshot)
    results = {}
    for name, x, u, (p, m, v) in (
        ("raw64", raw_states, raw_targets, p64m64v64),
        ("represented64", x32.astype("<f8"), u32.astype("<f8"), p64m64v64),
        ("ordered32", x32, u32, snapshot),
    ):
        result = actor_r_batch(x, u, p)
        after = actor_r_adam(p, m, v, result["grads"], clock)
        results[name] = {
            **result,
            "params": after[0],
            "moments": after[1],
            "variances": after[2],
            "clock": after[3],
        }
    return results


def run_actor_r_reference(inputs, order, *, cancelled=None):
    """Full detached two-epoch diagnostic with same-snapshot audit packets.

    The explicit order must be the exact supplied permutation tensor. The
    outputs contain private local numeric arrays; no RPC/public route.
    """
    _require(type(inputs) is dict, "invalid input descriptor")
    _require(type(order) is np.ndarray and order.shape == (EPOCHS, ACTIVE_ROWS), "order shape")
    _array(order, (EPOCHS, ACTIVE_ROWS), "<u4", label="orders")
    rng = np.random.default_rng(np.random.SeedSequence(0).spawn(2)[1])
    initial = Network(6, 2, rng, True, hidden_layers=(14, 14))
    expected = np.stack([rng.permutation(ACTIVE_ROWS) for _ in range(EPOCHS)]).astype("<u4")
    _require(np.array_equal(order, expected), "unfrozen actor order")
    # Validate complete fixed row arrays before executing any minibatch.
    x, u, q = (inputs.get(k) for k in ("states", "actions", "scores"))
    _require(type(x) is np.ndarray, "invalid states")
    dtype = x.dtype
    _require(dtype in (np.dtype("<f4"), np.dtype("<f8")), "dtype")
    _array(x, (ACTIVE_ROWS, 6), dtype, label="states")
    _array(u, (ACTIVE_ROWS, 2), dtype, label="actions")
    _array(q, (ACTIVE_ROWS,), dtype, label="scores")
    p, m, v = (
        _tensors(inputs.get(k), ACTOR_SHAPES, dtype, label=k)
        for k in ("params", "moments", "variances")
    )
    clock = inputs.get("clock")
    _require(type(clock) is int and clock == 0, "initial clock")
    _require(
        all(np.array_equal(a, b.astype(dtype)) for a, b in zip(p, initial.params, strict=True))
        and all(not np.any(a) for a in (*m, *v))
        and np.max(np.abs(x)) <= 1
        and np.max(np.abs(u)) <= 1
        and np.all((q >= 0) & (q <= 1)),
        "initial actor teacher/optimizer",
    )
    check = cancelled or (lambda: False)
    packets, history = [], []
    for epoch, permutation in enumerate(order):
        value = norm = 0.0
        for offset in range(0, ACTIVE_ROWS, BATCH):
            if check():
                raise CancelledError("RVA actor reference cancelled.")
            ids = permutation[offset : offset + BATCH]
            result = actor_r_batch(x[ids], u[ids], p)
            g = result["grads"]
            before = clock
            p, m, v, clock = actor_r_adam(p, m, v, g, clock)
            grad_norm = float(np.sqrt(sum(np.sum(a.astype("<f8") ** 2) for a in g)))
            value += result["loss"] * len(ids) / ACTIVE_ROWS
            norm += grad_norm * len(ids) / ACTIVE_ROWS
            packets.append(
                dict(
                    epoch=epoch,
                    batch=offset // BATCH,
                    count=len(ids),
                    ids_hash=digest(ids),
                    loss=result["loss"],
                    gradient_norm=grad_norm,
                    gradient_hash=digest(g),
                    before_clock=before,
                    clock=clock,
                    checkpoint_hash=digest((p, m, v)),
                )
            )
        history.append(
            dict(epoch=epoch, value=value, weighted=value, gradient_norm=norm, invalid=0)
        )
    return dict(
        params=p,
        moments=m,
        variances=v,
        clock=clock,
        packets=tuple(packets),
        history=tuple(history),
        checkpoint_hash=digest((p, m, v)),
    )
