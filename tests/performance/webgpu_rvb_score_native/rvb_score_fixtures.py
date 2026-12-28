"""Independent frozen component inputs, never teacher training or candidate expectations."""

from __future__ import annotations
import hashlib
import importlib.util
import json
from pathlib import Path
import numpy as np
from control_lab.core.meshless import MeshlessProblem
from control_lab.optimization.optimal_control.webgpu_rva_reference import CRITIC_SHAPES
from control_lab.optimization.optimal_control.webgpu_rva_rb_reference import hold_scores
from control_lab.optimization.optimal_control.webgpu_rvi_selective_precision import (
    represented64,
    masked_evaluate,
)
from control_lab.optimization.optimal_control.webgpu_rvi_reference import (
    reference_model,
)

ROOT = Path(__file__).resolve().parents[3]


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def canonical(obj):
    return (json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def sha(value):
    return hashlib.sha256(value).hexdigest()


def plain(v):
    if isinstance(v, np.ndarray):
        return v.tolist()
    if isinstance(v, np.generic):
        return v.item()
    if isinstance(v, dict):
        return {k: plain(x) for k, x in v.items()}
    if isinstance(v, (tuple, list)):
        return [plain(x) for x in v]
    return v


def physical(problem, params):
    # Same immutable descriptor ordering as accepted prior independent F9
    # fixtures; model references are generated analytically, not from WGSL.
    m32 = reference_model(problem, params, np.float32)
    raw = reference_model(problem, tuple(a.astype("<f8") for a in params), np.float64)
    m32["substeps"] = 1
    v = np.asarray(
        [
            *(float(n["c"]) if n["opcode"] == 0 else 0.0 for n in raw["ir"]["nodes"]),
            *raw["state_lower"],
            *raw["state_upper"],
            *raw["target_lower"],
            *raw["target_upper"],
            *raw["center"],
            *raw["scale"],
            *raw["action_lower"],
            *raw["action_upper"],
            *problem.nominal_action,
            raw["dt"],
            0.5,
            1 / 3,
            1 / 6,
        ],
        dtype="<f8",
    )
    hi = v.astype("<f4")
    lo = (v - hi.astype("<f8")).astype("<f4")
    return m32, raw, np.concatenate((hi, lo))


def historical():
    fixture = load(ROOT / "tests/unit/f1/rva_historical_fixture.py", "rb_component_historical")
    raw, cp, prep = fixture.historical()
    flat = np.frombuffer(cp, dtype="<f8")
    params, at = [], 0
    for shape in CRITIC_SHAPES:
        n = int(np.prod(shape))
        params.append(flat[at : at + n].reshape(shape).astype("<f4"))
        at += n
    assert at == 323 == len(flat)
    return MeshlessProblem.from_dict(raw), tuple(params), prep["raw"]["states"]


def guard_cases():
    # Historical F9 synthetic independent sign witnesses. No native chosen
    # action: use explicit [-1,0] prospectively (the same mathematical hold).
    old_dir = ROOT / "tests/performance/webgpu_rvi_selective"
    old = load(old_dir / "fixtures.py", "rb_component_guard")
    for layer, side, problem, params, x in old.witnesses():
        yield (
            f"guard_{layer}_{side:+d}",
            problem,
            params,
            x.astype("<f8"),
            np.array([[-1.0, 0.0]], dtype="<f8"),
            [f"{layer}_{side:+d}"],
            "uncertain" if layer == "uncertain" else "guard",
        )


def cases():
    problem, params, x = historical()
    # Natural Q01 fixed first 57 historical rows. Actions are explicit
    # non-teacher commands, not chosen using the candidate under test.
    u = np.array(
        [
            [0.125, -0.25],
            [-0.25, 0.125],
            [0.0, 0.0],
            [0.5, -0.5],
            [-0.5, 0.5],
            [0.25, 0.25],
            [-0.125, -0.375],
            [0.375, 0.125],
        ],
        dtype="<f8",
    )
    # Edge states chosen analytically for this original profile. Origin target
    # boundary exact raw .3; its f32 cast matches represented target bound.
    x_edges = np.zeros((7, 6), dtype="<f8")
    x_edges[0, 0] = 0.31  # endpoint target via -.5
    x_edges[1, 0] = 0.0  # terminal origin inside
    x_edges[2, 0] = 0.3  # inclusive target origin raw + represented
    x_edges[3, 0] = 0.3  # invalid action at target takes precedence
    x_edges[4, 0] = 1.01  # outside domain
    x_edges[5, :] = 1.0  # intermediate or endpoint invalid
    x_edges[6, 0] = 0.75  # outside target, invalid action
    u_edges = np.array(
        [[-0.5, 0], [0, 0], [1, -1], [1.01, 0], [0, 0], [1, 1], [0, -1.01]], dtype="<f8"
    )
    labels = [
        *(f"legal_{i}" for i in range(57)),
        "endpoint_target",
        "origin_target",
        "origin_target_bound",
        "origin_target_bad_action",
        "outside_domain",
        "invalid_hold",
        "bad_action",
    ]
    yield (
        "q01",
        problem,
        params,
        np.vstack((x[:57], x_edges)),
        np.vstack((np.tile(u, (8, 1))[:57], u_edges)),
        labels,
        "regular",
    )
    # Synthetic asymmetric physical action bounds: not a new product profile.
    dto = problem.to_dict()
    dto["actions"][0].update(lower=-0.75, upper=0.5)
    dto["actions"][1].update(lower=-0.25, upper=0.875)
    asym = MeshlessProblem.from_dict(dto)
    yield (
        "asymmetric",
        asym,
        params,
        x[:4].copy(),
        np.array([[-0.25, 0.125], [0, 0.375], [-0.125, -0.125], [0.375, 0.625]], dtype="<f8"),
        [f"asym_{i}" for i in range(4)],
        "regular",
    )
    yield from guard_cases()


def build_cases():
    out = []
    for name, p, params, x, u, labels, kind in cases():
        m32, raw, physics = physical(p, params)
        x32, u32 = x.astype("<f4"), u.astype("<f4")
        out.append(
            dict(
                name=name,
                kind=kind,
                labels=labels,
                model32=m32,
                raw_model=raw,
                physics=physics,
                x=x,
                u=u,
                x32=x32,
                u32=u32,
            )
        )
    return out


def wire(cells):
    return plain(
        [
            dict(
                name=c["name"],
                kind=c["kind"],
                labels=c["labels"],
                model=c["model32"],
                physics=c["physics"],
                rows=np.column_stack((c["x32"], c["u32"])),
            )
            for c in cells
        ]
    )


def expected(c):
    q64 = hold_scores(c["raw_model"], c["x"], c["u"])
    rep = represented64(c["model32"])
    qrep = hold_scores(rep, c["x32"].astype("<f8"), c["u32"].astype("<f8"))
    q32 = hold_scores(c["model32"], c["x32"], c["u32"])
    active = q64["valid"] & ~q64["terminal"]
    if active.any():
        raw_hk = masked_evaluate(c["raw_model"], c["x"][active], c["u"][active])
        rep_hk = masked_evaluate(
            rep, c["x32"][active].astype("<f8"), c["u32"][active].astype("<f8")
        )
        masks = (raw_hk["hidden_h"] > 0, raw_hk["hidden_k"] > 0)
        # For selective sign recovery, use independent raw64 masks rather
        # than the candidate-reported masks to compare the conditional FP32 VJP.
        fixed = masked_evaluate(c["model32"], c["x32"][active], c["u32"][active], masks=masks)
    else:
        raw_hk = rep_hk = masks = fixed = None
    return dict(
        raw64=q64,
        represented64=qrep,
        ordered32=q32,
        raw_hk=raw_hk,
        rep_hk=rep_hk,
        masks=masks,
        masked32=fixed,
        active=active,
    )
