"""Independent structural fixture identity and explicit alternate refusal."""

from __future__ import annotations

import ast
import base64
import hashlib
import importlib.util
import json
from pathlib import Path

import numpy as np
import pytest

from control_lab.core import optimal_webgpu_rva_session as actor
from control_lab.core.meshless import MeshlessProblem
from control_lab.diagnostics import ValidationError
from control_lab.optimization.optimal_control import webgpu_rva_reference as ref
from control_lab.optimization.optimal_control.harmonic_vi import frozen_critic

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location(
    "f1_historical_fixture", HERE / "rva_historical_fixture.py"
)
assert spec and spec.loader
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)


def sha(value):
    return hashlib.sha256(value).hexdigest()


def decode(value):
    return base64.b64decode(value, validate=True)


def function_ast(source):
    return {node.name: node for node in ast.parse(source).body if isinstance(node, ast.FunctionDef)}


def test_reverse_exact_historical_bytes_and_test_bodies():
    data = (HERE / "rva_f1_portability_delta.json").read_bytes()
    assert sha(data) == "3c920fb2b64e5951c0f7398594293fc1f513320c348f420bb275728f0ab8d71c"
    rows = json.loads(data)
    assert set(rows) == set(fixture.HISTORICAL_TESTS)
    renames = {
        "test_actual_f6_admission_immutable_once_and_exact_orders": "test_frozen_canonical_admission_immutable_once_and_exact_orders",
        "test_real_stock_source_lease_no_teacher_upload_and_atomic_final_seal": "test_frozen_stock_source_lease_no_teacher_upload_and_atomic_final_seal",
    }
    renamed = 0
    for name, row in rows.items():
        new = (HERE / name).read_bytes()
        assert sha(new) == row["candidate_sha256"]
        restored = new
        last = len(new)
        for span in reversed(row["spans"]):
            offset, added, removed = span["start"], decode(span["new"]), decode(span["old"])
            assert type(offset) is int and 0 <= offset <= last and offset + len(added) <= last
            assert restored[offset : offset + len(added)] == added
            restored = restored[:offset] + removed + restored[offset + len(added) :]
            last = offset
        assert sha(restored) == row["original_sha256"] == fixture.HISTORICAL_TESTS[name]
        previous = function_ast(restored)
        current = function_ast(new)
        for old_name, old_fn in previous.items():
            if not old_name.startswith("test_"):
                continue
            next_name = renames.get(old_name, old_name)
            renamed += old_name != next_name
            # AST name is the only intentional change to the two positive cases.
            old_fn.name = next_name
            assert ast.dump(old_fn, include_attributes=False) == ast.dump(
                current[next_name], include_attributes=False
            )
        assert {renames.get(k, k) for k in previous if k.startswith("test_")} == {
            k for k in current if k.startswith("test_")
        }
    assert renamed == 2


def test_fixture_exact_historical_hashes_and_actual_alternate_guard_refuses():
    raw, critic, prepared = fixture.historical()
    assert len(critic) == 2584
    assert prepared["identity"]["critic_hash"] == actor._CRITIC_SHA["cpython"]
    data = (HERE / "rva_q01_alternate_refusal_v1.json").read_bytes()
    assert sha(data) == "e3a43e585cf11b821eb05744ed4b778915908115c8a923daf92f29714c8da431"
    alt = json.loads(data)
    assert alt["schema"] == "rva-q01-alternate-refusal-only-v1"
    alternate = decode(alt["critic64"])
    assert len(alternate) == len(critic) and alternate != critic
    np.testing.assert_allclose(
        np.frombuffer(alternate, "<f8"), np.frombuffer(critic, "<f8"), atol=1e-10, rtol=1e-8
    )
    params = fixture._params(alternate, actor.CRITIC_SHAPES)
    digest = frozen_critic(params)[1]
    assert (
        digest
        == alt["observed_frozen_critic_sha"]
        == "dffb424cc7faf747bc775220a06009da6ec81bb0fd7697f57404bd1e17f404b6"
    )
    assert digest not in actor._CRITIC_SHA.values() and digest not in ref.CRITIC_CHECKPOINTS
    with pytest.raises(ValidationError, match="unfrozen critic checkpoint"):
        ref.actor_reference_inputs(MeshlessProblem.from_dict(raw), params)
    with pytest.raises(ValidationError, match="wrong same-runtime stock critic"):
        actor.begin_rva_session(
            "private-alternate-refusal",
            raw,
            alternate,
            max_bytes=actor.PROFILE_CAP,
            max_buffer_size=1 << 25,
            max_storage_binding=1 << 25,
            max_workgroups=65_535,
            max_invocations=256,
            max_workgroup_size_x=256,
            max_storage_buffers=8,
        )
    assert not actor._sessions and not actor._opening
