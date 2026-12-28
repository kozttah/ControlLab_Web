"""Immutable synthetic component roster; no training or candidate-derived values."""

from __future__ import annotations

import sys
import importlib.util
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
_path = Path(__file__).resolve().parents[1] / "webgpu_rvb_score_native" / "rvb_score_fixtures.py"
_spec = importlib.util.spec_from_file_location("_rvc_historical_fixtures", _path)
assert _spec and _spec.loader
_old = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_old)
canonical, sha, plain, physical, historical, guard_cases = (
    _old.canonical,
    _old.sha,
    _old.plain,
    _old.physical,
    _old.historical,
    _old.guard_cases,
)
from control_lab.core.meshless import MeshlessProblem  # noqa: E402
from control_lab.optimization.optimal_control.webgpu_rva_reference import ACTOR_SHAPES  # noqa: E402
from control_lab.optimization.optimal_control.webgpu_rva_c_reference import (  # noqa: E402
    c_visits,
)
from control_lab.optimization.optimal_control.webgpu_rvi_selective_precision import represented64  # noqa: E402


def flat(p):
    return np.concatenate([a.reshape(-1) for a in p])


def constant(action):
    p = tuple(np.zeros(s, "<f4") for s in ACTOR_SHAPES)
    p[-1][:] = action
    return p


def build():
    problem, critic, states = historical()
    edge = np.array(
        [[0] * 6, [1] * 6, [0.31, 0, 0, 0, 0, 0], [0.4, -0.4, 0.4, -0.4, 0.4, -0.4]], "<f8"
    )
    horizon = np.tile(np.array([[0.31, -0.31, 0.31, -0.31, 0.31, -0.31]], "<f8"), (64, 1))
    # Mixed original Q01, positive full-horizon, near target and invalid.
    yield_case = [
        ("empty_C", problem, critic, edge[:1], constant([0, 0]), "empty"),
        ("empty_RBC", problem, critic, edge[:1], constant([0, 0]), "empty"),
        ("mixed", problem, critic, edge, constant([np.arctanh(-0.5), 0]), "regular"),
        ("zero_moments", problem, critic, edge[2:3], constant([np.arctanh(-0.5), 0]), "regular"),
        ("tail62", problem, critic, states[:62], constant([0, 0]), "regular"),
        ("tail63", problem, critic, states[:63], constant([0, 0]), "regular"),
        ("max1024", problem, critic, horizon, constant([0, 0]), "regular"),
    ]
    dto = problem.to_dict()
    dto["actions"][0].update(lower=-0.75, upper=0.5)
    dto["actions"][1].update(lower=-0.25, upper=0.875)
    # Smooth actor: both layers positive except the intentionally zero tie elsewhere.
    p = constant([-0.2, 0.15])
    p[1][:] = 0.5
    p[3][:] = 0.5
    p[0][0, 0] = 0.125
    p[2][0, 0] = 0.25
    p[4][0, :] = [0.125, -0.125]
    yield_case.append(
        ("asymmetric_RBC", MeshlessProblem.from_dict(dto), critic, states[:8], p, "regular")
    )
    yield_case.append(
        ("asymmetric_flip_RBC", MeshlessProblem.from_dict(dto), critic, states[:8], p, "regular")
    )
    # Constant exactly saturated -1,0 reproduces the prospectively published
    # DS witness state/action. No native action used to select these rows.
    for name, pr, cp, x, _, _, kind in guard_cases():
        yield_case.append((name, pr, cp, x, constant([-100, 0]), kind))
    out = []
    for name, pr, cp, x, p, kind in yield_case:
        model32, raw, physics = physical(pr, cp)
        x = x.astype("<f8")
        n = len(x)
        targets = np.zeros((n, 2), "<f4")
        scores = np.resize(np.array([0.0, 1.0], "<f4"), n)
        if name == "asymmetric_flip_RBC":
            scores = 1.0 - scores
        order = np.arange(n - 1, -1, -1, dtype="<u4")
        net = np.concatenate((flat(p), np.full(338, 0.125, "<f4"), np.full(338, 0.25, "<f4")))
        out.append(
            dict(
                name=name,
                problem=pr,
                model32=model32,
                raw=raw,
                physics=physics,
                x=x,
                p=p,
                kind=kind,
                order=order,
                targets=targets,
                scores=scores,
                net=net,
            )
        )
    return out


def refs(c):
    p64 = tuple(a.astype("<f8") for a in c["p"])
    x = c["x"][c["order"]]
    x32 = x.astype("<f4")
    return tuple(
        (name, m, p, c_visits(m, xx, p))
        for name, m, p, xx in (
            ("raw64", c["raw"], p64, x),
            ("represented64", represented64(c["model32"]), p64, x32.astype("<f8")),
            ("ordered32", c["model32"], c["p"], x32),
        )
    )


def wire(cells):
    return plain(
        [
            dict(
                name=c["name"],
                kind=c["kind"],
                model=c["model32"],
                physics=c["physics"],
                origins=np.column_stack((c["x"].astype("<f4"), c["targets"], c["scores"])),
                order=c["order"],
                network=c["net"],
            )
            for c in cells
        ]
    )


def discrete(v, n):
    sizes = np.bincount(v["origin"].astype(int), minlength=n)
    codes = np.empty(n, "<u4")
    at = 0
    for j, size in enumerate(sizes):
        stop = (
            1
            if size == 0
            else 2
            if not v["valid"][at + size - 1]
            else 3
            if v["terminal"][at + size - 1]
            else 4
        )
        codes[j] = int(size) | (stop << 8)
        at += size
    return codes


def frozen_summary(c):
    rr = refs(c)
    n = len(c["x"])
    dis = [discrete(v, n) for _, _, _, v in rr]
    assert all(np.array_equal(dis[0], d) for d in dis)
    return dict(name=c["name"], rows=n, visits=int(len(rr[0][3]["states"])), codes=dis[0].tolist())
