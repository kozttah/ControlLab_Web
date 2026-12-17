"""Reprodução em CPython da comparação local. A malha opcional requer Numba."""

import argparse
import json
from dataclasses import replace
from pathlib import Path

import numpy as np
from scipy.linalg import solve_continuous_are

from control_lab.core.meshless import MeshlessProblem, _digest
from control_lab.io.meshless import export_meshless_ctrlab, load_meshless_ctrlab
from control_lab.optimization.optimal_control.meshless_gpi import (
    Network,
    diagnose_meshless_actor,
    meshless_actor,
)
from control_lab.optimization.optimal_control.meshless_model import MeshlessModel

CONFIG = Path(__file__).resolve().parents[2] / "manual" / "assets" / "vant_longitudinal_6d.ctrlab"
r = load_meshless_ctrlab(CONFIG.read_bytes())
p = MeshlessProblem.from_dict(r["problem"])
m = MeshlessModel.from_problem(p)
eye = np.eye(8)
A = np.stack([m.problem.dynamics_at(w[:6], w[6:])[:4] for w in eye])
dt = p.dt
lo = np.array(p.target_lower)
hi = np.array(p.target_upper)


def rhs(x, u):
    r = np.empty_like(x)
    r[..., :4] = x @ A[:6] + u @ A[6:]
    r[..., 4] = (18 + 0.5 * x[..., 5] + x[..., 0]) * np.sin(0.1 * (x[..., 3] - x[..., 1])) / 8
    r[..., 5] = 0
    return r


def rk(x, u, sub=1):
    val = np.ones(np.broadcast_shapes(x.shape[:-1], u.shape[:-1]), dtype=bool)
    x = np.broadcast_to(x, (*val.shape, 6)).copy()
    for i in range(sub):
        h = dt / sub
        k1 = rhs(x, u)
        y = x + h / 2 * k1
        k2 = rhs(y, u)
        z = x + h / 2 * k2
        k3 = rhs(z, u)
        w = x + h * k3
        k4 = rhs(w, u)
        x = x + h * (k1 + 2 * k2 + 2 * k3 + k4) / 6
        for q in [y, z, w, x]:
            val &= (abs(q) <= 1 + 1e-14).all(axis=-1)
    return x, val


def terminal(x):
    return ((x >= lo) & (x <= hi)).all(axis=-1)


def score(v):
    return (v + dt * (1 - v)) / (1 + dt * (1 - v))


def report(n, f):
    u = diagnose_meshless_actor(p, f)
    print(
        n,
        u["arrived"],
        u["uninterrupted"],
        [(q["arrival_time"], q["reason"], q["exits"]) for q in u["runs"]],
        flush=True,
    )


def indices(axes, y):
    z = np.empty(y.shape[:-1] + (5,))
    ii = np.empty(z.shape, int)
    for j, g in enumerate(axes):
        i = np.clip(np.searchsorted(g, y[..., j], side="right") - 1, 0, len(g) - 2)
        z[..., j] = np.clip((y[..., j] - g[i]) / (g[i + 1] - g[i]), 0, 1)
        ii[..., j] = i
    inds = np.argsort(-z, axis=-1)
    z = np.take_along_axis(z, inds, axis=-1)
    stride = np.cumprod([1] + [len(g) for g in axes[:0:-1]])[::-1]
    delta = np.concatenate(
        [np.zeros(z.shape[:-1] + (1,), dtype=int), np.cumsum(stride[inds], axis=-1)], axis=-1
    )
    ix = (ii @ stride)[..., None] + delta
    wg = -np.diff(
        np.concatenate([np.ones(z.shape[:-1] + (1,)), z, np.zeros(z.shape[:-1] + (1,))], axis=-1),
        axis=-1,
    )
    return ix.astype(np.int32), wg.astype(np.float32)


def mesh(epochs, nk, agrid):
    import numba

    @numba.njit
    def sweep(v, ix, wg, codes, goal):
        r = np.empty_like(v)
        for j in range(len(v)):
            if goal[j]:
                r[j] = 0
                continue
            best = 1.0
            for i in range(codes.shape[1]):
                c = codes[j, i]
                if c < 0:
                    continue
                f = 0.0
                if c == 0:
                    for k in range(6):
                        f += wg[j, i, k] * v[ix[j, i, k]]
                y = (f + dt * (1 - f)) / (1 + dt * (1 - f))
                if y < best:
                    best = y
            r[j] = best
        return r

    axes = [
        np.unique(np.r_[np.linspace(-1, 1, nk), lower, upper])
        for lower, upper in zip(lo[:5], hi[:5])
    ]
    x5 = np.stack(np.meshgrid(*axes, indexing="ij"), axis=-1).reshape(-1, 5)
    maps = {}
    rvlist = sorted(set(x[-1] for x in p.test_battery.initial_states))
    for rv in rvlist:
        x = np.column_stack([x5, np.full(len(x5), rv)])
        y, ok = rk(x[:, None, :], agrid[None, :, :])
        goal = terminal(x)
        codes = (ok.astype(np.int8) - 1) + terminal(y).astype(np.int8) * ok.astype(np.int8)
        ix, wg = indices(axes, y)
        v = (~goal).astype(float)
        for j in range(epochs):
            w = sweep(v, ix, wg, codes, goal)
            diff = np.max(abs(v - w))
            v = w
            if diff < 1e-7:
                break
        maps[rv] = v
        print("slice", rv, len(v), j + 1, diff, flush=True)

    def policy(x):
        y, ok = rk(x, agrid)
        ii, ww = indices(axes, y)
        v = maps[min(rvlist, key=lambda rv: abs(rv - x[-1]))]
        vals = np.sum(v[ii] * ww, axis=-1)
        s = score(np.where(terminal(y), 0, vals))
        s[~ok] = 1
        return agrid[np.argmin(s)]

    report("mesh greedy", policy)


def fit(seed, n, kmax, archive):
    wd = 48
    rng = np.random.default_rng(seed)
    axis = np.array([-1.0, -0.33, 0, 0.33, 1.0])
    agrid = np.stack(np.meshgrid(axis, axis, indexing="ij"), axis=-1).reshape(-1, 2)
    x = m.sample_splits(n, 16, 1, seed)["train"]
    j = n // 2
    semi = np.array([0.68, 0.16, 0.11, 0.42, 0.57, 1.0])
    r0 = rng.uniform(-semi, semi, (j, 6))
    while np.any(bad := terminal(r0)):
        r0[bad] = rng.uniform(-semi, semi, (bad.sum(), 6))
    x[-j:] = r0
    y, valid = rk(x[:, None, :], agrid[None, :, :])
    term = terminal(y) & valid
    cr = Network(6, 1, rng, hidden_layers=(wd, wd))
    ac = Network(6, 2, rng, True, hidden_layers=(wd, wd))
    shape = y.shape[:2]
    flat = y.reshape(-1, 6)
    mask = valid.ravel()
    flatvalid = flat[mask]
    all_x = np.r_[x, rng.uniform(lo, hi, size=(n // 5, 6))]
    valid_rows = valid.any(axis=1)
    vx = x[valid_rows]
    v = np.ones(shape)
    for k in range(kmax):
        v.ravel()[mask] = cr.forward(flatvalid)[0].ravel()
        v[term] = 0
        sc = score(v)
        sc[~valid] = 1
        i = np.argmin(sc, axis=1)
        target = np.r_[sc[np.arange(n), i], np.zeros(len(all_x) - n)][:, None]
        for _ in range(2):
            cr.epoch(all_x, target, 256, rng, lambda: False)
        if k % 4 == 0 or k + 1 == kmax:
            for _ in range(3):
                ac.epoch(vx, agrid[i][valid_rows], 128, rng, lambda: False)

    def actor(x):
        return ac.forward(x[None, :])[0][0]

    A5 = np.vstack([A[:5].T, [0, -0.225, 0, 0.225, 0]])
    B = np.vstack([A[6:].T, [0, 0]])
    K = B.T @ solve_continuous_are(A5, B, np.diag([2, 0.1, 0.1, 0.3, 10]), np.eye(2))

    def lqr(x):
        return np.clip(-K @ x[:5], -1, 1)

    ev = np.random.default_rng(60246)
    sig = np.array([0.075, 0.07, 0.065, 0.075, 0.05, 0.13])
    starts = []
    for xx in p.test_battery.initial_states:
        for i in range(8):
            while True:
                z = np.clip(np.asarray(xx) + ev.normal(0, sig), -0.98, 0.98)
                if not terminal(z):
                    break
            starts.append(tuple(z))
    h = replace(p, test_battery=replace(p.test_battery, initial_states=tuple(starts)))

    def allreport(pr):
        out = {}
        for label, fn in [("lqr", lqr), ("actor", actor)]:
            b0 = diagnose_meshless_actor(pr, fn)
            out[label] = [
                b0["arrived"],
                b0["uninterrupted"],
                [rr["arrival_time"] for rr in b0["runs"]],
            ]
        return out

    print(
        json.dumps(
            {"seed": seed, "n": n, "steps": kmax, "official": allreport(p), "heldout": allreport(h)}
        ),
        flush=True,
    )
    if archive is not None:
        cfg = dict(r["problem"])
        cfg["training"] = dict(cfg["training"])
        cfg.update(actor_hidden_layers=[wd, wd], critic_hidden_layers=[wd, wd])
        cfg["training"].update(
            seed=seed,
            points=n,
            updates=kmax,
            validation_points=96,
            warmup=5,
            block_size=4,
            batch_size=128,
        )
        pc = MeshlessProblem.from_dict(cfg)
        a, c = ac.export(), cr.export()
        snapshot = {
            "synthesis_hash": pc.synthesis_hash,
            "weights_hash": _digest([a, c]),
            "actor": a,
            "critic": c,
            "history": [],
        }
        record = {"version": "1.0", "problem": pc.to_dict(), "snapshot": snapshot}
        archive.write_bytes(export_meshless_ctrlab(record))


def switched_references(archive):
    """Replay the same actor across steps, rebasing errors without resetting the physical state."""
    record = load_meshless_ctrlab(archive.read_bytes())
    if record["snapshot"] is None:
        raise ValueError("O ensaio não contém pesos.")
    problem = MeshlessProblem.from_dict(record["problem"])
    model = MeshlessModel.from_problem(problem)
    actor = meshless_actor(problem, record["snapshot"]["actor"])
    sequences = (
        ((17.6, 1397.6), (18, 1400), (18.4, 1402.4), (18, 1400)),
        ((18.4, 1402.4), (18, 1400), (17.6, 1397.6), (18, 1400)),
        ((17.7, 1402.4), (18, 1400), (18.3, 1397.6), (18, 1400)),
    )
    for sequence in sequences:
        x = np.zeros(6)
        speed, height = 18.0, 1400.0
        cases = []
        for speed_ref, height_ref in sequence:
            dv = speed_ref - speed
            # Local trim slope of alpha and pitch: -0.0072 rad per m/s.
            x += [-dv, 0.072 * dv, 0, 0.072 * dv, (height - height_ref) / 8, 0]
            x[-1] = (speed_ref - 18) / 0.5
            speed, height = speed_ref, height_ref
            inside = model.contains_target(x)
            arrival = 0.0 if inside else None
            exits = 0
            for k in range(84):
                tr = model.transition(
                    x, actor(x), substeps=3, stop_at_target=False, accumulate_cost=False
                )
                if tr.status != "ok":
                    raise RuntimeError(f"Sequência saiu do perfil local: {tr.status}")
                x = tr.x_next
                now = model.contains_target(x)
                exits += int(inside and not now)
                if now and arrival is None:
                    arrival = (k + 1) * problem.dt
                inside = now
            cases.append(
                {"arrival": arrival, "exits_after_contact": exits, "inside_at_end": inside}
            )
        print(json.dumps(cases))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--mesh", action="store_true", help="Resolver a malha de referência em fatias."
    )
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--points", type=int, default=6144)
    parser.add_argument("--updates", type=int, default=160)
    parser.add_argument("--export-trained", type=Path)
    parser.add_argument(
        "--sequence", type=Path, help="Repetir trocas de referência com um ensaio treinado."
    )
    args = parser.parse_args()
    if args.sequence:
        switched_references(args.sequence)
    elif args.mesh:
        levels = np.asarray([-1.0, -0.33, 0.0, 0.33, 1.0])
        commands = np.stack(np.meshgrid(levels, levels, indexing="ij"), axis=-1).reshape(-1, 2)
        mesh(240, 5, commands)
    else:
        fit(args.seed, args.points, args.updates, args.export_trained)
