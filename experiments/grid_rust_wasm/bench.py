import json
import sys
import time

import numpy as np
from control_lab.optimization.optimal_control.policy import solve_policy
from control_lab.optimization.optimal_control.reverse_gpi_tape import ReverseTape
from control_lab.optimization.optimal_control.transport import build_transport

from cases import SIZES, problem

if sys.platform == "emscripten":
    import js

    prepare = js.makeTable

    def read(name, *args):
        return np.frombuffer(getattr(js, name)(*args).to_py(), dtype=np.float64).copy()
else:
    import ctypes as ct

    lib = ct.CDLL("./out/native.so")
    lib.reserve.argtypes = [ct.c_size_t]
    lib.reserve.restype = lib.data.restype = ct.POINTER(ct.c_double)
    lib.prepare.restype = ct.c_bool
    lib.solve.argtypes = [ct.c_double, ct.c_size_t, ct.c_size_t]
    lib.solve.restype = lib.dump.restype = ct.c_size_t

    def prepare(mode, a):
        np.ctypeslib.as_array(lib.reserve(a.size), (a.size,))[:] = a
        return lib.prepare(mode)

    def read(name, *args):
        n = getattr(lib, name)(*args)
        return np.ctypeslib.as_array(lib.data(), (n,)).copy()


def graph(p):
    d = len(p.states)
    t = ReverseTape(p.dynamics, [v.name for v in p.states + p.actions])
    codes = ["const", "symbol", "neg", "+", "-", "*", "/", "^", "sin", "cos"]
    if (
        len(t.ops) > 512
        or len(p.actions) != 1
        or p.grid_kind != "uniform"
        or p.terminal_lqr is not None
    ):
        raise ValueError("unsupported model")
    ops = [[codes.index(op), a, b, c] for op, a, b, c, _ in t.ops]
    k, q, r = p.cost or (1.0, [0.0] * d, [[0.0]])
    return np.concatenate(
        [
            [p.grid_budget()["nodes"], p.action_points[0], d, p.dt],
            p.target_lower,
            p.target_upper,
            p.action_axes()[0],
            *[[len(x), *x] for x in p.state_axes()],
            [k, *q, r[0][0]],
            t.outputs,
            np.array(ops).ravel(),
        ]
    )


def packed(table, d):
    n, m = table.costs.shape
    return np.concatenate(
        [
            [n, m, d],
            table.mesh.target_mask,
            np.concatenate(
                [table.costs[..., None], table.indices, table.weights], axis=-1
            ).ravel(),
        ]
    )


def delta(v):
    assert np.isfinite(v).all()
    return float(np.max(np.abs(v), initial=0))


clock = time.perf_counter


def once(name):
    p = problem(name)
    d = len(p.states)
    start = clock()
    tab = build_transport(p)
    mid = clock()
    ref = solve_policy(p, tab)
    end = clock()
    n, m = tab.costs.shape
    assert ref.status == "converged"
    if name == "integrator":
        assert abs(ref.values[12] - 1 / 3) < 1e-10
    times = {"build": mid - start, "howard": end - mid, "python": end - start}
    result = {
        "nodes": n,
        "actions": m,
        "iterations": [i.value_iterations for i in ref.history],
        "residual": float(ref.history[-1].bellman_residual),
    }
    for mode, key in [(1, "hybrid"), (0, "rust")]:
        start = clock()
        a = packed(tab, d) if mode else graph(p)
        if not prepare(mode, a):
            raise RuntimeError("Picard failed")
        mid = clock()
        y = read("solve", p.tolerance, p.max_policy_iterations, p.max_value_iterations)
        end = clock()
        times.update(
            {
                key + "_prepare": mid - start,
                key + "_howard": end - mid,
                key: end - start + (times["build"] if mode else 0),
            }
        )
        h = y[1 + 2 * n :].reshape(-1, 5)
        assert y[0] == 0
        result[key] = {
            "input_bytes": a.nbytes,
            "output_bytes": y.nbytes,
            "error": delta(y[1 : n + 1] - ref.values),
            "disagree": int(np.sum(y[1 + n : 1 + 2 * n] != ref.policy)),
            "iterations": h[:, 0].astype(int).tolist(),
            "residual": float(h[-1, 3]),
        }
    raw = read("dump")
    assert np.array_equal(raw[:n], tab.mesh.target_mask)
    rows = raw[n:].reshape(n, m, -1)
    valid = rows[:, :, 0] > 0
    assert np.array_equal(valid, tab.admissible)
    w = rows[:, :, d + 2 :]
    ids = rows[:, :, 1 : d + 2]
    result.update(
        cost_error=delta((rows[:, :, 0] - tab.costs)[valid]),
        weight_error=delta((w - tab.weights)[valid]),
        different_indices=int(
            np.sum(
                (ids != tab.indices) & valid[..., None] & ((w > 0) | (tab.weights > 0))
            )
        ),
    )
    return result, times


def run(names, reps=3):
    once("gallery")
    out = {}
    for name in names:
        samples = []
        for _ in range(reps):
            res, t = once(name)
            if samples:
                assert out[name]["checks"] == res
            samples.append(t)
            out[name] = {"checks": res, "seconds": samples}
        med = {k: float(np.median([r[k] for r in samples])) for k in samples[0]}
        out[name]["median"] = med
        print(
            name,
            med["python"],
            med["hybrid"],
            med["rust"],
            res["rust"]["error"],
            res["rust"]["disagree"],
            flush=True,
        )
    return out


if __name__ == "__main__":
    with open("native.json", "w") as f:
        json.dump(run(sys.argv[1:] or SIZES), f, indent=2)
