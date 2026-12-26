"""Scratch true-f32 analytic VJP; per-op f32 rounding, CPU ufunc math not GPU bitwise proof."""

import numpy as np

F = np.float32


def evaluate(m, x, u):
    assert x.dtype == u.dtype == np.dtype("float32")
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
        terminal=terminal & valid,
        dm=dm,
        tm=tm,
        kink=kink,
        y=np.where(valid[:, None], y, x),
        finite=finite,
    )
