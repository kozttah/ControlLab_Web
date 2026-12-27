"""F9 frozen CPU inputs; no expected values depend on candidate shader."""

from __future__ import annotations

from decimal import Decimal, localcontext
from fractions import Fraction
import hashlib
import importlib.util
import json
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from control_lab.core.meshless import MeshlessProblem  # noqa: E402
from control_lab.optimization.optimal_control.meshless_model import MeshlessModel  # noqa: E402
from control_lab.optimization.optimal_control.webgpu_rvi_reference import (  # noqa: E402
    SHAPES,
    reference_model,
    train_reference,
)


def load_fixture():
    spec = importlib.util.spec_from_file_location(
        "rvsp_frozen", ROOT / "tests/unit/f6/test_webgpu_rvi_reference.py"
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def sha(a):
    return hashlib.sha256(a.tobytes(order="C")).hexdigest()


def fields(model):
    return json.loads(
        json.dumps(
            model,
            default=lambda a: a.tolist() if isinstance(a, np.ndarray) else list(a),
            allow_nan=False,
        )
    )


def inputs(profile, seed):
    p = load_fixture().fixture(profile, seed)
    splits = MeshlessModel.from_problem(p).sample_splits(1536, 96, 1, seed)
    result = train_reference(p, np.float32)
    assert len(result["updates"]) == 2
    snapshots = [r["frozen"] for r in result["updates"]] + [result["params"]]
    return p, {k: a.astype("<f4") for k, a in splits.items()}, snapshots


def physical(p, params):
    m32 = reference_model(p, params, np.float32)
    raw = reference_model(p, tuple(a.astype("<f8") for a in params), np.float64)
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
            *p.nominal_action,
            raw["dt"],
            0.5,
            1 / 3,
            1 / 6,
        ],
        "<f8",
    )
    high = v.astype("<f4")
    low = (v - high.astype("<f8")).astype("<f4")
    return m32, raw, v, np.stack([high, low])


def witnesses():
    raw = load_fixture().fixture("ring", 0).to_dict()
    raw["dynamics"] = ["0", "0", "0", "u0+1", "u1", "0"]
    p = MeshlessProblem.from_dict(raw)
    state = np.array([[0.5, 0.5, 0.5, 0, 0, 0]], np.float32)
    for layer, side in [("h", 1), ("h", -1), ("k", 1), ("k", -1), ("zero", 0), ("uncertain", 0)]:
        a = [np.zeros(s, np.float32) for s in SHAPES]
        a[1][:] = 1
        a[3][:] = 1
        if layer in ("h", "zero", "uncertain"):
            if layer == "h":
                a[0][:, 0] = side * np.array([2**-23, -2, -(2**-24), 0, -1, 0])
                a[1][0] = side
            else:
                a[1][0] = 0 if layer == "zero" else 2**-31
            a[0][3, 1] = 2
            a[0][4, 1] = 0.125
            a[2][0, 0] = a[2][1, 1] = 1
        else:
            for i in range(3):
                a[0][i, i] = 1
                a[1][i] = 0
            a[0][4, 3] = 1
            a[1][3] = a[1][4] = 0.25
            a[0][3, 5] = 2
            a[0][4, 5] = 0.125
            a[2][:5, 0] = side * np.array([2**-23, -2, -(2**-24), -1, 1])
            a[3][0] = side
            a[2][5, 1] = 1
        a[4][0, 0] = a[4][1, 0] = 2**-8
        yield layer, side, p, tuple(a), state


def arithmetic():
    """Packed independent arithmetic cases and truth; pinned SHA input/oracles."""
    rng = np.random.Generator(np.random.PCG64(20261227))
    x = rng.uniform(-1, 1, (10000, 14)).astype("<f4")
    w = rng.uniform(-1, 1, (10000, 14)).astype("<f4")
    bias = np.empty(10000, "<f4")
    truth = np.empty(10000, "<f8")
    for i, (a, b) in enumerate(zip(x, w, strict=True)):
        q = sum(
            (
                Fraction.from_float(float(aa)) * Fraction.from_float(float(bb))
                for aa, bb in zip(a, b, strict=True)
            ),
            Fraction(0),
        )
        bias[i] = np.nextafter(np.float32(-float(q)), np.float32(np.inf if i % 2 == 0 else -np.inf))
        truth[i] = float(q + Fraction.from_float(float(bias[i])))
    dots = np.column_stack([x, w, bias]).astype("<f4")
    assert sha(dots) == "593766922ba2da1ae749a5b9a276401e1f46482f7e1bc584afd0d2f40dc9e64a"
    assert sha(truth) == "bc80db29a630bb461a1e2c7f2dd939d60493db023bb4d2088e424f03f97c3c47"
    packed = np.column_stack((np.zeros(10000, "<f4"), dots))
    assert sha(packed) == "577b507afb4a4699a4e26d63d817b5a852f7a969e8a83eccadb7dc185f6da928"
    yield "dot", packed, truth, np.zeros(len(truth), bool)
    sin = np.concatenate(
        [
            np.arange(-512, 513, dtype=np.float32) / np.float32(512),
            np.array(
                [
                    np.nextafter(np.float32(0), np.float32(-1)),
                    np.nextafter(np.float32(0), np.float32(1)),
                    np.nextafter(np.float32(-1), np.float32(0)),
                    np.nextafter(np.float32(1), np.float32(0)),
                ],
                "<f4",
            ),
        ]
    )
    ref = []
    with localcontext() as ctx:
        ctx.prec = 80
        for v in sin:
            a = Decimal.from_float(float(v))
            term = a
            total = term
            for j in range(1, 40):
                term = -(term * a * a) / Decimal((2 * j) * (2 * j + 1))
                total += term
            ref.append(float(total))
    ref = np.asarray(ref, "<f8")
    assert sha(sin) == "931bd05d8a582ee9de28bc4e73d9f0a10ec9e1a8bff9de35161ddcbc9534a4bc"
    assert sha(ref) == "84f8a5b79bcaa9748c684b4a68e47276cfabbffbe50998a21ca115be45d234c6"
    packed = np.zeros((len(sin), 30), "<f4")
    packed[:, 0] = 1
    packed[:, 1] = sin
    refused = np.zeros(len(ref), bool)
    refused[1025:1027] = True
    assert sha(packed) == "fa63ecb5b100ea291b0c5de085a62b1873b41507ae61e6bfbc98f46a10b0095a"
    yield "sin", packed, ref, refused
    tiny = np.nextafter(np.float32(0), np.float32(1))
    m = np.finfo(np.float32).max
    v = np.float32(0.18)
    vl = np.float32(0.18 - float(v))
    edge = np.zeros((18, 30), "<f4")
    values = [
        [2, 0, 0, 0, 0],
        [2, 1, 2**-25, -1, 0],
        [2, -1, -(2**-25), 1, 0],
        [2, tiny, 0, 0, 0],
        [2, -tiny, 0, 0, 0],
        [3, 0.5, 2**-25, 0.5, -(2**-26)],
        [3, -0.5, 2**-25, 0.5, 2**-26],
        [4, 1, 0, 3, 0],
        [4, 1, 0, 6, 0],
        [4, -1, 0, 2, 0],
        [4, v, vl, 3, 0],
        [4, 0, 0, 1, 0],
        [4, 1, 0, 0, 0],
        [2, m, 0, m, 0],
        [3, m, 0, 2, 0],
        [4, m, 0, 0.5, 0],
        [1, np.nextafter(np.float32(1), np.float32(np.inf)), 0, 0, 0],
        [1, np.nextafter(np.float32(-1), np.float32(-np.inf)), 0, 0, 0],
    ]
    edge[:, :5] = values
    ref = np.zeros(18, "<f8")
    for i, row in enumerate(edge[:12]):
        a = Fraction.from_float(float(row[1])) + Fraction.from_float(float(row[2]))
        b = Fraction.from_float(float(row[3])) + Fraction.from_float(float(row[4]))
        ref[i] = float(a + b if row[0] == 2 else a * b if row[0] == 3 else a / b)
    refused = (np.arange(18) >= 12) | np.isin(np.arange(18), [3, 4])
    assert sha(edge) == "d826a852efc082f909e3f7cd96cb74c12b79cd7da377ca4cafd33cd4c2cc20e0"
    assert sha(ref) == "331856c1e3fa8427f46adaf38a581154fbd48cb1e15a33e64d13c95f0c6dd01a"
    yield "edge", edge, ref, refused
