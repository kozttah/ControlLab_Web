"""Metadata and one-minibatch R80 checks only: no R80 training or quality."""

import importlib.util
from pathlib import Path
import hashlib

import numpy as np
import pytest
from control_lab.diagnostics import ValidationError, CancelledError
from control_lab.optimization.optimal_control.meshless_gpi import Network
from control_lab.optimization.optimal_control.webgpu_rva_reference import actor_r_snapshot_oracles
from control_lab.optimization.optimal_control.webgpu_rva_r80_reference import (
    R80OrderStream,
    r80_actor_initial,
    r80_profile,
    r80_diagnostic_problem,
    r80_snapshot_oracles,
    r80_adam,
    r80_validate_teacher,
    r80_replay_actual_teacher,
    r80_stock_reference,
    STOCK_CP64,
)
from control_lab.optimization.optimal_control.webgpu_rvi_selective_train_reference import (
    reference_inputs,
    digest,
)

spec = importlib.util.spec_from_file_location(
    "q01", Path(__file__).with_name("test_webgpu_rvi_quality_reference.py")
)
assert spec and spec.loader
quality = importlib.util.module_from_spec(spec)
spec.loader.exec_module(quality)


def problem(seed):
    return quality.quality_fixture(seed, final=seed in (7, 23, 41))[0]


@pytest.mark.parametrize(
    "seed,rows", [(0, 1534), (9, 1535), (17, 1534), (7, 1534), (23, 1535), (41, 1535)]
)
def test_original_stream_and_metadata(seed, rows):
    p = problem(seed)
    meta = r80_profile(p)
    assert (meta["rows"], meta["tail"], meta["epochs"], meta["batches"], meta["attempts"]) == (
        rows,
        rows % 64,
        80,
        24,
        1920,
    )
    assert meta["stock_critic_sha"] == STOCK_CP64[seed]
    assert (meta["pyodide_stock_critic_sha"] is not None) == (seed == 0)
    q = r80_diagnostic_problem(p)
    assert q.actor_loss.pretrain.epochs == 80 and q.actor_loss.refinement.epochs == 0
    assert (
        q.test_battery.action_selection == "actor"
        and p.test_battery.action_selection == "enumeration"
    )
    assert q.actor_loss.pretrain.weights.r == 1 and not any(
        getattr(q.actor_loss.pretrain.weights, k) for k in "bcde"
    )
    rng = np.random.default_rng(np.random.SeedSequence(seed).spawn(2)[1])
    actor = Network(6, 2, rng, True, hidden_layers=(14, 14))
    initial = r80_actor_initial(seed)
    assert all(
        np.array_equal(a, b) and not b.flags.writeable
        for a, b in zip(actor.params, initial["params64"], strict=True)
    )
    stream = R80OrderStream(seed)
    h = hashlib.sha256()
    with pytest.raises(ValidationError):
        stream.next(1)
    for epoch in range(80):
        order = stream.next(epoch)
        expected = rng.permutation(rows).astype("<u4")
        assert np.array_equal(order, expected) and not order.flags.writeable
        assert digest(order) == meta["order_hashes"][epoch]
        h.update(order.tobytes())
    assert h.hexdigest() == meta["order_stream_hash"]
    with pytest.raises(ValidationError):
        stream.next(80)
    with pytest.raises(ValidationError):
        r80_diagnostic_problem(q)


@pytest.mark.parametrize("rows", [1, 62, 63, 64])
def test_snapshot_exact_old_math_and_new_clock(rows):
    rng = np.random.default_rng(3)
    p = r80_actor_initial(9)["params32"]
    z = tuple(np.zeros_like(a) for a in p)
    x = rng.uniform(-1, 1, (rows, 6))
    u = rng.uniform(-1, 1, (rows, 2))
    a = actor_r_snapshot_oracles(x, u, p, z, z, 7)
    b = r80_snapshot_oracles(x, u, p, z, z, 7)
    for arm in a:
        for field in ("y", "grads", "params", "moments", "variances"):
            if field == "y":
                np.testing.assert_array_equal(a[arm][field], b[arm][field])
            else:
                for v, w in zip(a[arm][field], b[arm][field], strict=True):
                    np.testing.assert_array_equal(v, w)
        assert a[arm]["clock"] == b[arm]["clock"] == 8
    last = r80_snapshot_oracles(x, u, p, z, z, 1919)
    assert all(v["clock"] == 1920 for v in last.values())
    with pytest.raises(ValidationError):
        r80_snapshot_oracles(x, u, p, z, z, 1920)
    m = tuple(np.ones_like(v) for v in p)
    after = r80_adam(p, m, m, z, 1920)
    assert after[3] == 1920
    for group, original in zip(after[:3], (p, m, m), strict=True):
        for a, b in zip(group, original, strict=True):
            np.testing.assert_array_equal(a, b)


def test_teacher_passive_validation_and_cancel():
    p = problem(0)
    inputs = reference_inputs(p)
    active = np.arange(1534, dtype="<u4")
    x = inputs["split32"]["train"][active]
    u = np.zeros((1534, 2), dtype="<f4")
    q = np.zeros(1534, dtype="<f4")
    pack = r80_validate_teacher(p, active, x, u, q)
    assert np.array_equal(pack["raw_states"], inputs["split64"]["train"][active])
    bad = active.copy()
    bad[1] = bad[0]
    with pytest.raises(ValidationError):
        r80_validate_teacher(p, bad, x, u, q)
    with pytest.raises(ValidationError):
        r80_validate_teacher(p, active, x[::-1].copy(), u, q)
    with pytest.raises(CancelledError):
        r80_replay_actual_teacher(p, active, x, u, q, cancelled=lambda: True)
    with pytest.raises(ValidationError):
        r80_stock_reference(p, {}, ())
    with pytest.raises(ValidationError):
        r80_actor_initial(True)


@pytest.mark.parametrize("seed", [0, 9, 17, 7, 23, 41])
def test_source_identity_without_training(seed):
    from control_lab.core import optimal_webgpu_rvi_selective_train_session as source
    from control_lab.optimization.optimal_control.webgpu_rva_r80_reference import _bridge

    p = problem(seed)
    raw = _bridge(p.to_dict())
    m = r80_profile(p, raw=raw)
    opts = dict(
        capacity=256,
        max_bytes=96 * 1024**2,
        max_buffer_size=1 << 25,
        max_storage_binding=1 << 25,
        max_workgroups=65535,
        max_invocations=256,
        max_workgroup_size_x=256,
        max_storage_buffers=8,
    )
    token = source.begin_rvt_session("r80-metadata", raw, **opts)
    try:
        data = source.rvt_descriptor("r80-metadata", token)
        assert data["checkpoint"]["clock"] == 0
        assert {k: data["identity"][k] for k in m["source_identity"]} == m["source_identity"]
    finally:
        source.rvt_close("r80-metadata", token)


def test_zero_physical_failure_requires_explicit_stop(monkeypatch):
    """Synthetic classifier adversary only, no actual policy rollout."""
    from control_lab.optimization.optimal_control import webgpu_rva_r80_reference as ref

    p = problem(0)
    calls = []

    def fake_diagnostic(derived, _actor, **_kwargs):
        assert derived.test_battery.action_selection == "actor"
        calls.append(1)
        zero = len(calls) == 2
        return {
            "rows": [
                dict(
                    states=[[0.0] * 6, [0.0] * 6],
                    actions=[[0.0] * 2],
                    times=[0.0, 0.18],
                    reached=True,
                    stayed=not zero,
                    window_completed=True,
                    arrival_cost=0.18,
                    arrival_time=0.18,
                    stop_reason="observation_complete",
                    outside_time=0.0,
                    exits=0,
                    max_distance=0.0,
                )
                for _ in range(4)
            ]
        }

    monkeypatch.setattr(ref, "diagnose_meshless_actor", fake_diagnostic)
    report = ref.r80_actor_quality(p, {"fp64": r80_actor_initial(0)["params64"]})
    assert len(calls) == 2
    assert report["status"] == "ND" and report["reason"] == "trivial_zero"
