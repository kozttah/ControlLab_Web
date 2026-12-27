"""Private CPU selective initial-VJP oracle; no device guarantee or production change.

The static analytic score/VJP and strict candidate loops mirror the independent
RVI01 reference intentionally, to permit derivative-mask intervention without
mutating that frozen historical module. Forward and baseline parity are tested.
"""

import copy

import numpy as np

from control_lab.diagnostics import ValidationError

from .webgpu_rvi_reference import _choose, evaluate

GUARD_THRESHOLD = 1e-4


def represented64(model32):
    """Secondary comparator: exact promotion of binary32 physical descriptor."""
    model = copy.deepcopy(model32)
    for key, value in model.items():
        if isinstance(value, np.ndarray):
            model[key] = value.astype(np.float64)
    model["params"] = tuple(a.astype(np.float64) for a in model["params"])
    model["dt"] = float(np.float32(model["dt"]))
    for node in model["ir"]["nodes"]:
        if node["opcode"] == 0:
            node["c"] = float(np.float32(node["c"]))
    return model


def masked_evaluate(m, x, u, masks=None):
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
    if masks is not None and (
        len(masks) != 2
        or any(np.shape(mask) != (len(x), 14) or mask.dtype != np.bool_ for mask in masks)
    ):
        raise ValidationError("RVSP: invalid derivative masks")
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
        q = transpose_vjp(lamout, W2) * ((k > F(0)) if masks is None else masks[1])
        q = transpose_vjp(q, W1) * ((h > F(0)) if masks is None else masks[0])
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
        hidden_h=h,
        hidden_k=k,
        ranking_score=np.where(score_valid, value, F(1)),
        terminal=terminal & valid,
        dm=dm,
        tm=tm,
        kink=kink,
        y=np.where(valid[:, None], y, x),
        finite=finite,
    )


def _check_same_checkpoint(model, raw64):
    if len(model["params"]) != len(raw64["params"]) or any(
        a.dtype != np.float32
        or b.dtype != np.float64
        or not np.array_equal(a.astype(np.float64), b)
        for a, b in zip(model["params"], raw64["params"], strict=True)
    ):
        raise ValidationError("RVSP: stale checkpoint")
    for key in (
        "state_lower",
        "state_upper",
        "action_lower",
        "action_upper",
        "target_lower",
        "target_upper",
        "center",
        "scale",
    ):
        a, b = model[key], raw64[key]
        if (
            a.dtype != np.float32
            or b.dtype != np.float64
            or not np.array_equal(a, b.astype(np.float32))
        ):
            raise ValidationError("RVSP: mismatched physical descriptor")
    a, b = model["ir"], raw64["ir"]
    if (
        a["outputs"] != b["outputs"]
        or len(a["nodes"]) != len(b["nodes"])
        or np.float32(model["dt"]) != np.float32(raw64["dt"])
    ):
        raise ValidationError("RVSP: mismatched dynamics")
    for n, m in zip(a["nodes"], b["nodes"], strict=True):
        if any(n[key] != m[key] for key in ("opcode", "a", "b")) or np.float32(
            n["c"]
        ) != np.float32(m["c"]):
            raise ValidationError("RVSP: mismatched dynamics")


def selective_greedy(model, raw64, states, nominal, mode, *, trace=False):
    """Ordered nominal/edges -> selected VJP -> projected descent -> final VJP.

    Calculate scores and gradients together only as a CPU oracle. An invalid
    gradient at the selected finite-score winner rejects the experiment; never
    silently selects a second-best candidate.
    """
    F = states.dtype.type
    if mode not in ("base", "A", "B") or F != np.float32:
        raise ValidationError("RVSP: invalid selective mode/precision")
    _check_same_checkpoint(model, raw64)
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
    r = masked_evaluate(model, xx, uu)
    # Select the original initial incumbent. Recheck that exact action only;
    # no additional scores or alternative commands enter the selection.
    selected = []
    for i in range(n):
        sl = slice(i * width, (i + 1) * width)
        j = _choose(r["ranking_score"][sl], r["score_valid"][sl])
        if j is not None:
            idx = i * width + j
            if not r["valid"][idx]:
                raise FloatingPointError("RVSP: selected initial VJP invalid")
            selected.append(idx)
    ids = np.asarray(selected, np.intp)
    terminal_count = int(r["terminal"][ids].sum())
    ids = ids[~r["terminal"][ids]]
    diagnostics = dict(
        initial_valid=len(selected),
        initial_terminal=terminal_count,
        no_initial=n - len(selected),
        guards=0,
        h_diff=0,
        k_diff=0,
        sign_disagreement=0,
        false_negative=0,
        zero_scale=0,
    )
    working_du = r["du"].copy()
    if len(ids):
        precise = masked_evaluate(raw64, xx[ids].astype(np.float64), uu[ids].astype(np.float64))
        if not precise["valid"].all() or not np.array_equal(
            precise["terminal"], r["terminal"][ids]
        ):
            raise FloatingPointError("RVSP: selected matched FP64 VJP invalid")
        mask_h, mask_k = precise["hidden_h"] > 0, precise["hidden_k"] > 0
        dh = np.any((r["hidden_h"][ids] > 0) != mask_h, axis=1)
        dk = np.any((r["hidden_k"][ids] > 0) != mask_k, axis=1)
        guard = r["kink"][ids] <= F(GUARD_THRESHOLD)
        diagnostics.update(
            guards=int(guard.sum()),
            h_diff=int(dh.sum()),
            k_diff=int(dk.sum()),
            sign_disagreement=int((dh | dk).sum()),
            false_negative=int(((dh | dk) & ~guard).sum()),
        )
        if mode == "A" and guard.any():
            repaired = masked_evaluate(
                model, xx[ids[guard]], uu[ids[guard]], masks=(mask_h[guard], mask_k[guard])
            )
            if not repaired["valid"].all() or not np.array_equal(
                repaired["value"], r["value"][ids[guard]]
            ):
                raise FloatingPointError("RVSP: guarded VJP invalid or changed score")
            working_du[ids[guard]] = repaired["du"]
        elif mode == "B" and guard.any():
            with np.errstate(over="ignore", invalid="ignore"):
                fixed = precise["du"][guard].astype(F)
            if not np.isfinite(fixed).all():
                raise FloatingPointError("RVSP: guarded FP64 du cast invalid")
            working_du[ids[guard]] = fixed
    diagnostics["zero_scale"] = int(np.count_nonzero(np.max(np.abs(working_du[ids]), axis=1) == 0))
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
        direction = -working_du[idx] * half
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
        diagnostics=diagnostics,
    )
