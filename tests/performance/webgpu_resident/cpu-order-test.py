"""CPU NumPy fixture and resident-order model only; never claims WGSL execution."""

import json
from pathlib import Path
import numpy as np
from cpu_oracle_fp32 import evaluate

F = np.float32


def model(raw):
    m = dict(raw)
    for k in [
        "state_lower",
        "state_upper",
        "target_lower",
        "target_upper",
        "scale",
        "center",
        "action_lower",
        "action_upper",
    ]:
        m[k] = np.asarray(m[k], dtype=F)
    m["params"] = [np.asarray(v, dtype=F) for v in m["params"]]
    return m


def choose(vals, valid):
    best = None
    for i in range(len(vals)):
        if valid[i] and (best is None or vals[i] < vals[best]):
            best = i
    return best


def candidates(nom, lo, hi):
    out = [nom.copy()]
    for j in range(2):
        for edge in (lo[j], hi[j]):
            u = nom.copy()
            u[j] = edge
            if not any(np.array_equal(u, v) for v in out):
                out.append(u)
    return out


def descent(u, du, lo, hi, seen):
    half = hi / F(2) - lo / F(2)
    mid = hi / F(2) + lo / F(2)
    base = np.clip((u - mid) / half, F(-1), F(1))
    direction = -du * half
    scale = np.max(np.abs(direction))
    out = []
    if np.isfinite(scale) and scale > 0:
        for step in (F(0.25), F(0.5), F(1.0)):
            v = np.clip(mid + np.clip(base + step * direction / scale, F(-1), F(1)) * half, lo, hi)
            if not any(np.array_equal(v, a) for a in seen + out):
                out.append(v)
    return out


assert choose([0.5, 0.5, 0.5], [False, True, True]) == 1
assert choose([0.5, 0.5], [False, False]) is None
assert (
    len(candidates(np.array([-1.0, 1.0], F), np.array([-1.0, -1.0], F), np.array([1.0, 1.0], F)))
    == 3
)
assert (
    descent(
        np.array([1.0, 1.0], F),
        np.zeros(2, F),
        np.array([-1.0, -1.0], F),
        np.array([1.0, 1.0], F),
        [],
    )
    == []
)
for path in sorted((Path(__file__).resolve().parent / "fixtures").glob("wgsl-*.json")):
    j = json.loads(path.read_text())
    d = j["descriptor"]
    m = model(d["model"])
    x = np.asarray(d["states"], F)
    u = np.asarray(d["commands"], F)
    r = evaluate(m, x, u)
    ref = j["reference32"]
    for k in ["value", "dx", "du", "valid", "terminal", "finite", "y"]:
        v = np.asarray(ref[k], dtype=r[k].dtype)
        assert np.array_equal(r[k], v), (path, k)
    rr = np.unique(d["row_ids"])
    w = 0
    nd = 0
    checked = 0
    if j["stage"] == "initial":
        for row in rr:
            at = np.where(np.asarray(d["row_ids"]) == row)[0]
            origin = x[at[0]]
            nom = np.zeros(2, F)
            seen = candidates(nom, m["action_lower"], m["action_upper"])
            uc = np.asarray(seen, F)
            xc = np.repeat(origin[None, :], len(uc), axis=0)
            assert np.array_equal(uc, u[at]), (path, row, "ordered initial fixture roster")
            full = evaluate(m, xc, uc)
            i = choose(full["value"], full["valid"])
            if i is None:
                continue
            w += 1
            only = evaluate(m, xc[i : i + 1], uc[i : i + 1])
            for k in ["value", "dx", "du", "valid", "terminal"]:
                assert np.array_equal(full[k][i : i + 1], only[k]), (path, row, k)
            dc = descent(uc[i], only["du"][0], m["action_lower"], m["action_upper"], seen)
            nd += len(dc)
            if dc:
                a = np.asarray(dc, F)
                b = np.repeat(origin[None, :], len(a), axis=0)
                ds = evaluate(m, b, a)
                i2 = choose(ds["value"], ds["valid"])
                if i2 is not None and ds["value"][i2] < full["value"][i]:
                    winner = evaluate(m, b[i2 : i2 + 1], a[i2 : i2 + 1])
                    assert np.array_equal(winner["dx"], ds["dx"][i2 : i2 + 1])
                    assert np.array_equal(winner["du"], ds["du"][i2 : i2 + 1])
            checked += 1
    print(
        path.name,
        "rows",
        len(x),
        "cpu_fixture_exact",
        True,
        "resident_origins",
        len(rr) if j["stage"] == "initial" else 0,
        "winner_vjp_identical",
        checked,
        "generated_descent",
        nd,
    )
