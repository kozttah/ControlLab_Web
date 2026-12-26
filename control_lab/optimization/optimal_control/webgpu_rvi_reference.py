"""Private resident harmonic VI CPU reference (not a GPU or control qualification)."""

import numpy as np

from control_lab.core.optimal_rust_contract import compile_expression_graph
from control_lab.diagnostics import ValidationError

from .meshless_model import MeshlessModel


def evaluate(m, x, u):
    """Analytic unit-cost RK4 score/VJP with explicit precision and ordered dense evaluation."""
    F = x.dtype.type
    if (
        F not in (np.float32, np.float64)
        or x.dtype != u.dtype
        or x.ndim != 2
        or x.shape[1] != 6
        or u.shape != (len(x), 2)
        or not len(x)
        or not np.isfinite(x).all()
        or not np.isfinite(u).all()
    ):
        raise ValidationError("RVI: invalid score input")
    n, nx = x.shape
    nu = u.shape[1]
    dt = F(m["dt"])
    lo, hi = m["state_lower"], m["state_upper"]
    tlo, thi = m["target_lower"], m["target_upper"]
    scale = m["scale"]
    nodes = m["ir"]["nodes"]
    outputs = m["ir"]["outputs"]
    finite = np.ones(n, bool)
    dm = np.full(n, F(1e20))
    tm = np.full(n, F(1e20))

    def dist(z, lower, h):
        return np.min(np.minimum(np.abs(z - lower), np.abs(h - z)) / scale, axis=1)

    def hit(z):
        return ((z >= tlo) & (z <= thi)).all(1)

    valid = ((u >= m["action_lower"]) & (u <= m["action_upper"])).all(1) & ~hit(x)

    def inside(z):
        nonlocal dm, valid, finite
        finite &= np.isfinite(z).all(1)
        dm = np.minimum(dm, dist(z, lo, hi))
        valid &= finite & ((z >= lo) & (z <= hi)).all(1)

    def flow(z):
        nonlocal finite
        inside(z)
        z = np.where(valid[:, None], z, x)
        vals = []
        for node in nodes:
            op, a, b = node["opcode"], node["a"], node["b"]
            if op == 0:
                v = np.full(n, F(node["c"]), dtype=F)
            elif op == 1:
                v = z[:, a] if a < nx else u[:, a - nx]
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
            assert v.dtype == F
            finite &= np.isfinite(v)
            vals.append(np.where(np.isfinite(v), v, F(0)))
        valid[:] &= finite
        return np.column_stack([vals[i] for i in outputs]), vals

    def vjp(vals, cot):
        adj = [np.zeros(n, F) for v in vals]
        dux = np.zeros((n, nx + nu), F)
        for j, i in enumerate(outputs):
            adj[i] += cot[:, j]
        for i in range(len(nodes) - 1, -1, -1):
            op, a, b = nodes[i]["opcode"], nodes[i]["a"], nodes[i]["b"]
            q = adj[i]
            if op == 0:
                continue
            if op == 1:
                dux[:, a] += q
            elif op == 2:
                adj[a] += q
            elif op == 3:
                adj[a] -= q
            elif op == 4:
                adj[a] += q
                adj[b] += q
            elif op == 5:
                adj[a] += q
                adj[b] -= q
            elif op == 6:
                adj[a] += q * vals[b]
                adj[b] += q * vals[a]
            elif op == 7:
                # WGSL support requires divisor to be nonzero constant.
                assert nodes[b]["opcode"] == 0
                adj[a] += q * (F(1) / vals[b])
            elif op == 9:
                adj[a] += q * np.cos(vals[a])
            else:
                raise ValueError(op)
        assert dux.dtype == F
        return dux

    def dense(a, w, b):
        z = np.broadcast_to(b, (n, len(b))).copy()
        for j in range(a.shape[1]):
            z += a[:, j, None] * w[j]
        return z

    def transpose_vjp(a, w):
        z = np.zeros((n, w.shape[0]), F)
        for j in range(w.shape[1]):
            z += a[:, j, None] * w[:, j]
        return z

    with np.errstate(all="ignore"):
        a, t1 = flow(x)
        b, t2 = flow(x + (dt / F(2)) * a)
        c, t3 = flow(x + (dt / F(2)) * b)
        d, t4 = flow(x + dt * c)
        y = x + dt * (a / F(6) + b / F(3) + c / F(3) + d / F(6))
        inside(y)
        terminal = hit(y)
        tm = np.minimum(dist(x, tlo, thi), dist(y, tlo, thi))
        z = (np.where(valid[:, None], y, x) - m["center"]) / scale
        W0, B0, W1, B1, W2, B2 = m["params"]
        h = dense(z, W0, B0)
        k = dense(np.maximum(F(0), h), W1, B1)
        logits = dense(np.maximum(F(0), k), W2, B2)[:, 0]
        finite &= np.isfinite(h).all(1) & np.isfinite(k).all(1) & np.isfinite(logits)
        kink = np.minimum(np.min(np.abs(h), axis=1), np.min(np.abs(k), axis=1))
        e = np.exp(-np.abs(logits))
        w = np.where(logits >= F(0), F(1) / (F(1) + e), e / (F(1) + e))
        w = np.where(terminal, F(0), w)
        cc = dt * (F(1) - w)
        value = (w + cc) / (F(1) + cc)
        inv = F(1) / (F(1) + cc)
        lamout = (w * (F(1) - w) * inv * inv)[:, None]
        q = transpose_vjp(lamout, W2) * (k > F(0))
        q = transpose_vjp(q, W1) * (h > F(0))
        lam = transpose_vjp(q, W0) / scale
        score_valid = (
            valid & finite & np.isfinite(value) & (value >= F(0)) & (value <= F(1))
        ).copy()
        q4 = vjp(t4, (dt / F(6)) * lam)
        q3 = vjp(t3, (dt / F(3)) * lam + dt * q4[:, :nx])
        q2 = vjp(t2, (dt / F(3)) * lam + (dt / F(2)) * q3[:, :nx])
        q1 = vjp(t1, (dt / F(6)) * lam + (dt / F(2)) * q2[:, :nx])
        total = q1 + q2 + q3 + q4
        dx = lam + total[:, :nx]
        du = total[:, nx:]
        valid &= (
            finite
            & np.isfinite(value)
            & np.isfinite(dx).all(1)
            & np.isfinite(du).all(1)
            & (value >= F(0))
            & (value <= F(1))
        )
        for v in (value, dx, du, y, dm, tm, kink):
            assert v.dtype == F
    return dict(
        value=np.where(valid, value, F(1)),
        dx=np.where(valid[:, None], dx, F(0)),
        du=np.where(valid[:, None], du, F(0)),
        valid=valid,
        score_valid=score_valid,
        ranking_score=np.where(score_valid, value, F(1)),
        terminal=terminal & valid,
        dm=dm,
        tm=tm,
        kink=kink,
        y=np.where(valid[:, None], y, x),
        finite=finite,
    )


SHAPES = ((6, 14), (14,), (14, 14), (14,), (14, 1), (1,))
SEEDS = (0, 9, 17)
UPDATES = 2
N_TRAIN = 1536
N_VALIDATION = 96
BATCH_SIZE = 64
# Frozen by F9 prior to candidate evaluation. Not an error enclosure.
SCORE_ATOL = 1e-4
GRAD_REL95 = 1e-4
REGRET_MAX = 1e-4
REGRET_P95 = 1e-5
STATE_ATOL = 1e-5
STATE_RTOL = 1e-4


def initial_parameters(rng, dtype):
    """Same RNG consumption as production Network initialization."""
    out = []
    for a, b in ((6, 14), (14, 14), (14, 1)):
        out.extend((rng.normal(0, np.sqrt(2 / (a + b)), (a, b)).astype(dtype), np.zeros(b, dtype)))
    return tuple(out)


def _freeze(params):
    out = tuple(p.copy() for p in params)
    for a in out:
        a.flags.writeable = False
    return out


def _check_parameters(params, dtype):
    if tuple(p.shape for p in params) != SHAPES or any(
        p.dtype != dtype or not np.isfinite(p).all() for p in params
    ):
        raise ValidationError("RVI: invalid critic parameters")


def reference_model(problem, params, dtype):
    """Construct typed mathematical input without changing production model."""
    dt = np.dtype(dtype)
    if dt.type not in (np.float32, np.float64):
        raise ValidationError("RVI: unsupported dtype")
    _check_parameters(params, dt)
    if (
        len(problem.states) != 6
        or len(problem.actions) != 2
        or problem.training_method != "harmonic_vi"
        or getattr(problem, "terminal_controller", None) is not None
        or problem.cost is not None
        or problem.use_gauss_newton
        or getattr(problem, "terminal_lqr", None) is not None
        or problem.substeps != 1
        or tuple(problem.critic_hidden_layers) != (14, 14)
    ):
        raise ValidationError("RVI: unsupported profile")
    model = MeshlessModel.from_problem(problem)
    ir = compile_expression_graph(
        problem.dynamics, [v.name for v in (*problem.states, *problem.actions)]
    )
    for node in ir["nodes"]:
        if node["opcode"] not in (0, 1, 2, 3, 4, 5, 6, 7, 9):
            raise ValidationError("RVI: unsupported dynamics operator")
        if node["opcode"] == 7:
            divisor = ir["nodes"][node["b"]]
            if divisor["opcode"] != 0 or dt.type(divisor["c"]) == 0:
                raise ValidationError("RVI: nonconstant or singular denominator")
    result = dict(ir=ir, dt=model.dt, params=_freeze(params))
    for key in (
        "state_lower",
        "state_upper",
        "action_lower",
        "action_upper",
        "target_lower",
        "target_upper",
    ):
        a = np.asarray(getattr(model, key), dtype=dt)
        if not np.isfinite(a).all():
            raise ValidationError("RVI: nonfinite model")
        result[key] = a
    result["center"] = ((model.state_lower + model.state_upper) / 2).astype(dt)
    result["scale"] = ((model.state_upper - model.state_lower) / 2).astype(dt)
    if (
        not 0 < dt.type(model.dt) <= 1
        or not np.isfinite(result["scale"]).all()
        or np.any(result["scale"] <= 0)
        or np.any(result["state_lower"] < -1)
        or np.any(result["state_upper"] > 1)
        or np.any(result["state_upper"] - result["state_lower"] < dt.type(1e-3))
        or np.any(result["action_lower"] < -1)
        or np.any(result["action_upper"] > 1)
        or np.any(result["target_lower"] < result["state_lower"])
        or np.any(result["target_upper"] > result["state_upper"])
        or np.any(result["target_lower"] > result["target_upper"])
        or np.any(result["action_upper"] <= result["action_lower"])
    ):
        raise ValidationError("RVI: degenerate domain")
    return result


def _choose(scores, valid, incumbent=None):
    """Strict first minimum, with incumbent retained on ties."""
    for i in range(len(scores)):
        if valid[i] and (incumbent is None or scores[i] < scores[incumbent]):
            incumbent = i
    return incumbent


def greedy_reference(model, states, nominal, *, trace=False):
    """Ordered nominal/edges -> selected VJP -> projected descent -> final VJP.

    Calculate scores and gradients together only as a CPU oracle. An invalid
    gradient at the selected finite-score winner rejects the experiment; never
    silently selects a second-best candidate.
    """
    F = states.dtype.type
    if F not in (np.float32, np.float64) or states.ndim != 2:
        raise ValidationError("RVI: invalid state precision/shape")
    n = len(states)
    lo, hi = model["action_lower"], model["action_upper"]
    if states.ndim != 2 or states.shape[1] != 6 or not n or not np.isfinite(states).all():
        raise ValidationError("RVI: invalid states")
    nominal = np.asarray(nominal, dtype=F)
    if (
        nominal.shape != (2,)
        or not np.isfinite(nominal).all()
        or np.any(nominal < lo)
        or np.any(nominal > hi)
    ):
        raise ValidationError("RVI: invalid nominal action")
    half, mid = hi / F(2) - lo / F(2), hi / F(2) + lo / F(2)
    initial = [nominal.copy()]
    for j in range(2):
        for edge in (lo[j], hi[j]):
            u = nominal.copy()
            u[j] = edge
            if not any(np.array_equal(u, v) for v in initial):
                initial.append(u)
    width = len(initial)
    uu = np.tile(initial, (n, 1))
    xx = np.repeat(states, width, axis=0)
    r = evaluate(model, xx, uu)
    traces = [(xx, uu, np.repeat(np.arange(n), width), r)] if trace else []
    admissible = np.zeros(n, bool)
    actions = np.full((n, 2), np.nan, F)
    scores = np.ones(n, F)
    gradients = np.zeros((n, 6), F)
    terminal = np.zeros(n, bool)
    initial_winners = np.full(n, -1, np.int32)
    descent_winners = np.full(n, -1, np.int32)
    descent_states, descent_actions, descent_rows = [], [], []
    for i in range(n):
        sl = slice(i * width, (i + 1) * width)
        j = _choose(r["ranking_score"][sl], r["score_valid"][sl])
        if j is None:
            continue
        idx = i * width + j
        if not r["valid"][idx]:
            raise FloatingPointError("RVI: selected initial VJP invalid")
        admissible[i] = True
        initial_winners[i] = j
        actions[i], scores[i] = uu[idx], r["value"][idx]
        gradients[i], terminal[i] = r["dx"][idx], r["terminal"][idx]
        base = np.clip((actions[i] - mid) / half, F(-1), F(1))
        direction = -r["du"][idx] * half
        scale = np.max(np.abs(direction))
        if not np.isfinite(scale) or scale <= 0:
            continue
        used = initial.copy()
        for step in (F(0.25), F(0.5), F(1)):
            v = np.clip(mid + np.clip(base + step * direction / scale, F(-1), F(1)) * half, lo, hi)
            if not any(np.array_equal(v, a) for a in used):
                used.append(v)
                descent_states.append(states[i])
                descent_actions.append(v)
                descent_rows.append(i)
    if descent_rows:
        dd = np.asarray(descent_actions, dtype=F)
        dstate = np.asarray(descent_states, dtype=F)
        d = evaluate(model, dstate, dd)
        if trace:
            traces.append((dstate, dd, np.asarray(descent_rows), d))
        # Select by score first; verify only the final selected derivative.
        final = np.full(n, -1, np.int32)
        for j, i in enumerate(descent_rows):
            if d["score_valid"][j] and d["ranking_score"][j] < scores[i]:
                scores[i] = d["ranking_score"][j]
                final[i] = j
        for i in np.flatnonzero(final >= 0):
            j = final[i]
            if not d["valid"][j]:
                raise FloatingPointError("RVI: selected final VJP invalid")
            actions[i], gradients[i], terminal[i] = dd[j], d["dx"][j], d["terminal"][j]
            descent_winners[i] = j
    evaluations = len(uu) + len(descent_rows)
    return dict(
        actions=actions,
        scores=scores,
        gradients=gradients,
        admissible=admissible,
        terminal=terminal,
        evaluations=evaluations,
        evaluation_bound=n * 9,
        initial_winners=initial_winners,
        descent_winners=descent_winners,
        traces=tuple(traces),
    )


def _ordered_dense(x, w, b):
    out = np.broadcast_to(b, (len(x), len(b))).copy()
    for j in range(x.shape[1]):
        out += x[:, j, None] * w[j]
    return out


def _ordered_matmul(x, w):
    return _ordered_dense(x, w, np.zeros(w.shape[1], dtype=x.dtype))


def _forward(states, parameters):
    F = states.dtype.type
    h = np.maximum(F(0), _ordered_dense(states, parameters[0], parameters[1]))
    k = np.maximum(F(0), _ordered_dense(h, parameters[2], parameters[3]))
    raw = _ordered_dense(k, parameters[4], parameters[5])
    e = np.exp(-np.abs(raw))
    y = np.where(raw >= F(0), F(1) / (F(1) + e), e / (F(1) + e))
    return y, (states, h, k)


def regression_gradient(states, targets, parameters):
    """MSE output gradient, exact ReLU-zero rule, ascending-index reductions."""
    F = states.dtype.type
    y, activations = _forward(states, parameters)
    delta = F(2) * (y - targets[:, None]) / F(y.size) * (y * (F(1) - y))
    deltas = [delta]
    for layer in (2, 1):
        delta = _ordered_matmul(delta, parameters[2 * layer].T) * (activations[layer] > F(0))
        deltas.append(delta)
    grads = []
    for x, d in zip(activations, reversed(deltas), strict=True):
        grad = _ordered_matmul(x.T, d)
        bias = np.zeros(d.shape[1], dtype=F)
        for row in d:
            bias += row
        grads.extend((grad, bias))
    return tuple(grads)


def adam_step(params, moments, variances, gradients, clock):
    """One complete deterministic Adam minibatch; no mutation of inputs."""
    F = params[0].dtype.type
    clock += 1
    m = tuple(F(0.9) * a + F(0.1) * g for a, g in zip(moments, gradients, strict=True))
    v = tuple(F(0.999) * a + F(0.001) * g * g for a, g in zip(variances, gradients, strict=True))
    # Host computes scalar bias correction factors as production Python does.
    c1, c2 = F(1 - 0.9**clock), F(1 - 0.999**clock)
    p = tuple(
        a - F(0.001) * (b / c1) / (np.sqrt(c / c2) + F(1e-8))
        for a, b, c in zip(params, m, v, strict=True)
    )
    if not all(np.isfinite(a).all() for a in (*p, *m, *v)):
        raise FloatingPointError("RVI: failed Adam minibatch")
    return p, m, v, clock


def train_reference(problem, dtype, *, trace=False):
    """Two-update prospective CPU reference; same split, RNG and stop ordering.

    The returned checkpoints and teacher rows are private diagnostic data, not
    RPC/public results; no optimizer warm-start or device implementation here.
    """
    dt = np.dtype(dtype)
    spec = problem.training
    if (
        (spec.points, spec.validation_points, spec.batch_size, spec.updates) != (1536, 96, 64, 2)
        or spec.seed not in SEEDS
        or spec.warmup != 0
        or spec.block_size != 5
        or getattr(spec, "vi_tolerance", 0.0) != 0
    ):
        raise ValidationError("RVI: unsupported frozen roster")
    model = MeshlessModel.from_problem(problem)
    points = model.sample_splits(spec.points, spec.validation_points, 1, spec.seed)
    x = points["train"].astype(dt)
    val = points["validation"].astype(dt)
    if set(map(tuple, x)).intersection(map(tuple, val)):
        raise ValidationError("RVI: rounded splits collide")
    rng = np.random.default_rng(np.random.SeedSequence(spec.seed).spawn(2)[0])
    params = initial_parameters(rng, dt)
    moments = tuple(np.zeros_like(p) for p in params)
    variances = tuple(np.zeros_like(p) for p in params)
    clock = 0
    previous = None
    updates = []
    nominal = problem.nominal_action
    if nominal is None:
        nominal = (model.action_lower + model.action_upper) / 2
    for _ in range(spec.updates):
        frozen = reference_model(problem, params, dt)
        tr = greedy_reference(frozen, x, nominal, trace=trace)
        va = greedy_reference(frozen, val, nominal, trace=trace)
        active = tr["admissible"]
        valid = va["admissible"]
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
                final=tr,
                stop_reason="validation_target_tolerance",
            )
        if active.sum() <= sum(p.size for p in params) or not valid.any():
            raise ValidationError("RVI: insufficient admissible coverage")
        xx = (x[active] - frozen["center"]) / frozen["scale"]
        yy = tr["scores"][active]
        perm = rng.permutation(len(xx))
        checkpoint = dict(frozen=_freeze(params), train=tr, validation=va, permutation=perm.copy())
        for start in range(0, len(xx), spec.batch_size):
            i = perm[start : start + spec.batch_size]
            grad = regression_gradient(xx[i], yy[i], params)
            params, moments, variances, clock = adam_step(params, moments, variances, grad, clock)
        checkpoint.update(
            params=_freeze(params),
            moments=_freeze(moments),
            variances=_freeze(variances),
            clock=clock,
        )
        updates.append(checkpoint)
        previous = va
    final = greedy_reference(reference_model(problem, params, dt), x, nominal, trace=trace)
    return dict(
        params=_freeze(params),
        moments=_freeze(moments),
        variances=_freeze(variances),
        clock=clock,
        updates=updates,
        final=final,
        stop_reason="epoch_limit",
    )
