"""Immutable historical CPython Q01 fixture for *structural* tests only.

No runtime allowlist change, no claim that these bytes are fresh host BLAS
output. Native and same-runtime stock reference tests remain separate.
"""

from __future__ import annotations

import base64
import hashlib
import importlib.util
import json
from pathlib import Path

import numpy as np

from control_lab.core import optimal_webgpu_rva_session as actor
from control_lab.core import optimal_webgpu_rvi_session as base
from control_lab.core.meshless import MeshlessProblem
from control_lab.optimization.optimal_control.harmonic_vi import frozen_critic
from control_lab.optimization.optimal_control.meshless_model import MeshlessModel
from control_lab.optimization.optimal_control.webgpu_rva_reference import diagnostic_problem

HERE = Path(__file__).resolve().parent
FIXTURE = HERE / "rva_canonical_q01_v1.json"
FIXTURE_SHA = "25035b5e9fb2a1fbe529e8a3961865621d97bfa0031e92aacf250f2907cbeb86"
HISTORICAL_TESTS = {
    "test_optimal_webgpu_rva_session.py": "fdb3ed19a07369633e67c26ec05292f900170b74936568cfb1fc571ab35ee37e",
    "test_optimal_webgpu_rva_compose_session.py": "1035a6239dfdaae52ffb29e77b9975e261ec04fec42175a9e76de05a9b5ec979",
}
HISTORICAL_FIXTURES = {
    "test_webgpu_rvi_quality_reference.py": "01ed258d75006decda8f55d9afa664a453963570c95d5d9be6cf10555262c250",
    "test_webgpu_rvi_reference.py": "67f2b8a9a2c1d192010dd445fa32fa83e5580ff894026573a8d3ad8a74558b4e",
}


def sha(value):
    return hashlib.sha256(value).hexdigest()


def _bridge(x):
    if type(x) is float and x.is_integer():
        return int(x)
    if type(x) is dict:
        return {k: _bridge(v) for k, v in x.items()}
    if type(x) in (list, tuple):
        return [_bridge(v) for v in x]
    return x


def original_problem():
    root = HERE.parent / "f6"
    for name, expected in HISTORICAL_FIXTURES.items():
        assert sha((root / name).read_bytes()) == expected
    spec = importlib.util.spec_from_file_location(
        "rva_canonical_problem", root / "test_webgpu_rvi_quality_reference.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    problem, _ = module.quality_fixture(0, final=False)
    return problem


def _decode(value, n):
    assert type(value) is str
    data = base64.b64decode(value, validate=True)
    assert len(data) == n
    return data


def _array(value, shape, dtype):
    dt = np.dtype(dtype)
    data = _decode(value, int(np.prod(shape)) * dt.itemsize)
    out = np.frombuffer(data, dtype=dt).reshape(shape)
    assert out.flags.c_contiguous and not out.flags.writeable and np.isfinite(out).all()
    return out


def _params(data, shapes):
    flat = np.frombuffer(data, dtype="<f8")
    result = []
    offset = 0
    for shape in shapes:
        n = int(np.prod(shape))
        result.append(flat[offset : offset + n].reshape(shape))
        offset += n
    assert offset == len(flat) and np.isfinite(flat).all()
    return tuple(result)


def historical():
    """Return the immutable fixture in the old test tuple format.

    Verify the frozen bytes against independent historical constants before
    use, and independently regenerate DTO/split/RNG geometry, not the critic.
    """
    data = FIXTURE.read_bytes()
    assert sha(data) == FIXTURE_SHA
    record = json.loads(data)
    assert set(record) == {
        "schema",
        "identity",
        "critic64",
        "raw64",
        "initial64",
        "active",
        "orders",
        "raw_dto",
    }
    assert record["schema"] == "rva-q01-cpython-historical-v1"
    raw = record["raw_dto"]
    problem = original_problem()
    assert base._canonical(raw) == base._canonical(_bridge(problem.to_dict()))
    assert base._sha(base._canonical(raw)) == actor._RAW_SHA
    assert base._sha(base._canonical(MeshlessProblem.from_dict(raw).to_dict())) == actor._TYPED_SHA
    identity = record["identity"]
    assert identity["profile"] == "q01" and identity["seed"] == 0 and identity["rows"] == actor.N
    assert identity["epochs"] == actor.EPOCHS and identity["batch_size"] == actor.B
    assert identity["terms"] == ["R"] and identity["weights"] == {"R": 1.0}
    assert identity["original_typed_hash"] == actor._TYPED_SHA
    assert (
        identity["diagnostic_dto_hash"]
        == base._digest(diagnostic_problem(problem).to_dict())
        == actor._DIAG_SHA
    )
    assert identity["critic_hash"] == actor._CRITIC_SHA["cpython"]
    assert identity["teacher64_hash"] == actor._TEACHER64_SHA["cpython"]
    assert identity["split_hash"] == actor._SPLIT_SHA and identity["teacher_evaluations"] == 10782
    assert all(identity[key] == value for key, value in actor._COMMON_HASHES.items())
    critic_le = _decode(record["critic64"], actor.CRITIC_LE_BYTES)
    critic = _params(critic_le, actor.CRITIC_SHAPES)
    assert frozen_critic(critic)[1] == identity["critic_hash"]
    assert record["raw64"].keys() == {"states", "actions", "scores"}
    prepared64 = {
        key: _array(record["raw64"][key], shape, "<f8")
        for key, shape in (
            ("states", (actor.N, 6)),
            ("actions", (actor.N, 2)),
            ("scores", (actor.N,)),
        )
    }
    prepared32 = {
        k: np.frombuffer(v.astype("<f4").tobytes(), dtype="<f4").reshape(v.shape)
        for k, v in prepared64.items()
    }
    assert base._digest(prepared64) == identity["teacher64_hash"]
    assert base._digest(prepared32) == identity["teacher32_hash"]
    active = _array(record["active"], (actor.N,), "<u4")
    orders = _array(record["orders"], (actor.EPOCHS, actor.N), "<u4")
    assert base._digest(active) == identity["active_hash"]
    assert base._digest(orders) == identity["orders_hash"]
    assert np.all(active[1:] > active[:-1]) and int(active[-1]) < actor.ORIGINS
    assert all(np.array_equal(np.sort(order), np.arange(actor.N, dtype="<u4")) for order in orders)
    model = MeshlessModel.from_problem(problem)
    split = model.sample_splits(
        problem.training.points, problem.training.validation_points, 1, problem.training.seed
    )
    assert base._digest(split) == identity["split_hash"]
    assert np.array_equal(prepared64["states"], split["train"][active])
    assert np.max(np.abs(prepared64["actions"])) <= 1
    assert np.all((prepared64["scores"] >= 0) & (prepared64["scores"] <= 1))
    p64 = _params(_decode(record["initial64"], actor.P * 8), actor.SHAPES)
    p32 = tuple(np.frombuffer(a.astype("<f4").tobytes(), dtype="<f4").reshape(a.shape) for a in p64)
    assert base._digest(p64) == identity["initial64_hash"]
    assert base._digest(p32) == identity["initial32_hash"]
    for prepared, params, dtype in ((prepared64, p64, "<f8"), (prepared32, p32, "<f4")):
        zeros = tuple(np.frombuffer(bytes(a.nbytes), dtype=dtype).reshape(a.shape) for a in params)
        prepared.update(params=params, moments=zeros, variances=zeros, clock=0)
    return (
        raw,
        critic_le,
        dict(
            identity=identity, raw=prepared64, represented=prepared32, active=active, orders=orders
        ),
    )
