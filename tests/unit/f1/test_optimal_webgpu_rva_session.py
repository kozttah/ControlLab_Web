"""RVA02 private structural contract tests. Synthetic packets are not GPU evidence."""

from __future__ import annotations

import copy
import hashlib
import importlib.util
from pathlib import Path
import struct

import numpy as np
import pytest

from control_lab.core import optimal_webgpu_rva_session as s
from control_lab.core import optimal_webgpu_rvi_session as base
from control_lab.diagnostics import CancelledError, ResourceLimitError, ValidationError
from control_lab.optimization.optimal_control import webgpu_rva_reference as f6


LIMITS = {
    "max_buffer_size": 1 << 25,
    "max_storage_binding": 1 << 25,
    "max_workgroups": 65_535,
    "max_invocations": 256,
    "max_workgroup_size_x": 256,
    "max_storage_buffers": 8,
}
OWNER = "private-test-owner"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def bridge_json(x):
    # Same raw boundary as browser toPy (integral Numbers are integers).
    if type(x) is float and x.is_integer():
        return int(x)
    if type(x) is dict:
        return {k: bridge_json(v) for k, v in x.items()}
    if type(x) in (list, tuple):
        return [bridge_json(v) for v in x]
    return x


@pytest.fixture(scope="module")
def actual():
    # Host BLAS dispatch is not universally bitwise reproducible. Load the
    # accepted historical bytes for structural validation, never a new hash.
    spec = importlib.util.spec_from_file_location(
        "rva_historical_fixture", Path(__file__).with_name("rva_historical_fixture.py")
    )
    assert spec is not None and spec.loader is not None
    fixture = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fixture)
    return fixture.historical()


@pytest.fixture(autouse=True)
def canonical_preparation(actual, monkeypatch):
    # This is a structural provider, not actual same-runtime F6 execution.
    # The production _critic and _prepared still validate every original hash.
    # rva_pyodide_contract.mjs separately executes the real stock F6 admission.
    from control_lab.optimization.optimal_control.harmonic_vi import frozen_critic

    def provider(problem, params):
        assert s._runtime() == "cpython"
        assert base._sha(base._canonical(problem.to_dict())) == s._TYPED_SHA
        assert frozen_critic(params)[1] == s._CRITIC_SHA["cpython"]
        return actual[2]

    monkeypatch.setattr(f6, "actor_reference_inputs", provider)


@pytest.fixture
def cached(actual, monkeypatch):
    # Only repeated structural adversaries reuse the real F6 output. The
    # positive structural admission uses the explicit canonical provider; actual
    # F6 admission is separately verified by the pinned Node Pyodide test.
    monkeypatch.setattr(f6, "actor_reference_inputs", lambda *_args, **_kw: actual[2])
    return actual


@pytest.fixture(autouse=True)
def cleanup():
    assert not s._sessions and not s._opening
    yield
    for token, session in list(s._sessions.items()):
        s.rva_close(session._owner, token)
    assert not s._sessions and not s._opening


def start(data, *, audit=False, **overrides):
    raw, critic, _prepared = data
    plan = {
        "max_bytes": s.PROFILE_CAP,
        **LIMITS,
        "audit": audit,
        **overrides,
    }
    return s.begin_rva_session(OWNER, raw, critic, **plan)


def init(data, *, audit=False):
    token = start(data, audit=audit)
    d = s.rva_descriptor(OWNER, token)
    p = s.rva_input_bytes(OWNER, token)
    return token, d, p


def epoch(token):
    ticket = s.rva_begin_epoch(OWNER, token)
    order = s.rva_order_bytes(OWNER, token, ticket)
    assert sha(order) == ticket["order_sha256"]
    return ticket, order


def net(p):
    return b"".join(p[k] for k in ("params", "moments", "variances"))


def packet(network, *, start_clock=0, skipped=0, change=True):
    """Synthetic valid-shape structural packet, not an optimizer oracle."""
    array = np.frombuffer(network, dtype="<f4").copy()
    g = np.zeros(s.P, dtype="<f4") if skipped == s.BATCHES else np.ones(s.P, dtype="<f4")
    if change:
        array[0] += np.float32(0.01)
    words = [
        s.N,
        s.N,
        start_clock + s.BATCHES - skipped,
        start_clock,
        0,
        s.BATCHES,
        s.BATCHES - skipped,
        skipped,
        0,
        0,
        0,
        0,
        0,
        0,
        0,
        0,
    ]
    data = bytearray(struct.pack("<16I", *words))
    for i, f in {8: 0.6, 9: float(np.any(g)), 10: 0.01, 13: 0.5, 14: float(np.any(g))}.items():
        struct.pack_into("<f", data, i * 4, f)
    return array.tobytes() + g.tobytes() + data


def accepted(token, ticket, packed, *, audit_sha256=None):
    return s.rva_commit(
        OWNER, token, ticket, packed, ticket["order_sha256"], audit_sha256=audit_sha256
    )


@pytest.mark.parametrize(
    "audit,device,total,bindings,largest",
    [
        (False, 165264, 3088736, 6, 86528),
        (True, 1062864, 8474336, 7, 448800),
    ],
)
def test_exact_reserve_limits_and_cap(audit, device, total, bindings, largest):
    limits = {
        "max_buffer_size": largest,
        "max_storage_binding": largest,
        "max_workgroups": 22,
        "max_invocations": 64,
        "max_workgroup_size_x": 64,
        "max_storage_buffers": bindings,
    }
    r = s.reserve_rva(max_bytes=total, audit=audit, **limits)
    assert r.device_bytes == device and r.host_bytes == 4 * device + 2 * 1024**2
    assert r.total_bytes == total and len(r.gpu_buffers) == (12 if audit else 10)
    assert r.pack_bytes == 5472 and r.progress_bytes == 64
    assert r.input_bytes == 59280 and r.order_bytes == 6136
    assert r.max_adam_updates == r.minibatch_attempts == 48
    assert r.audit_bytes == (448800 if audit else 0)
    assert r.audit_disk_cap == 2 * r.audit_bytes
    with pytest.raises(ResourceLimitError):
        s.reserve_rva(max_bytes=total - 1, audit=audit, **limits)
    for field, value in limits.items():
        with pytest.raises(ResourceLimitError, match="limits"):
            s.reserve_rva(max_bytes=total, audit=audit, **{**limits, field: value - 1})


@pytest.mark.parametrize("cap", [0, s.PROFILE_CAP + 1, (1 << 53) - 1])
def test_invalid_cap_preparation_not_started(cap, monkeypatch, actual):
    monkeypatch.setattr(f6, "actor_reference_inputs", lambda *_: pytest.fail("prepared before cap"))
    with pytest.raises(ResourceLimitError):
        start(actual, max_bytes=cap)
    assert not s._sessions and not s._opening


@pytest.mark.parametrize("override", [{"max_bytes": True}, {"audit": 1}, {"max_bytes": -1}])
def test_invalid_reserve_type(override):
    with pytest.raises(ValidationError):
        s.reserve_rva(**{"max_bytes": s.PROFILE_CAP, **LIMITS, **override})


def test_frozen_canonical_admission_immutable_once_and_exact_orders(actual):
    token = start(actual)
    d = s.rva_descriptor(OWNER, token)
    assert d["identity"]["scope"] == s.SCOPE
    assert d["identity"]["critic_hash"] == s._CRITIC_SHA[s._runtime()]
    assert d["identity"]["teacher64_hash"] == s._TEACHER64_SHA[s._runtime()]
    assert all(d["identity"][k] == v for k, v in s._COMMON_HASHES.items())
    assert d["checkpoint"]["epoch"] == d["checkpoint"]["clock"] == 0
    assert d["identity_hash"] == d["checkpoint"]["identity_hash"]
    assert d["pack_bytes"] == 5472 and d["order_layout"] == [1534, "<u4"]
    # Returned descriptor mutations cannot alter capability or authoritative state.
    identity_hash = d["identity_hash"]
    d["identity"]["weights"]["R"] = 10.0
    d["checkpoint"]["history"] = ("fake",)
    d["identity_hash"] = "x"
    with pytest.raises(ValidationError):
        s.rva_descriptor(OWNER, token)
    with pytest.raises(ValidationError):
        s.rva_begin_epoch(OWNER, token)
    payload = s.rva_input_bytes(OWNER, token)
    represented = actual[2]["represented"]
    for k in ("states", "actions", "scores"):
        assert payload[k] == represented[k].tobytes()
    for k in ("params", "moments", "variances"):
        assert payload[k] == b"".join(a.tobytes() for a in represented[k])
    with pytest.raises(ValidationError):
        s.rva_input_bytes(OWNER, token)
    ticket, first_order = epoch(token)
    assert ticket["identity_hash"] == identity_hash
    assert first_order == actual[2]["orders"][0].tobytes()
    with pytest.raises(ValidationError):
        s.rva_order_bytes(OWNER, token, ticket)
    r1 = accepted(token, ticket, packet(net(payload)))
    assert r1["epoch"] == 1 and r1["clock"] == 24
    assert r1["history"][0]["prior"] == ticket["prior"]
    network1 = s.rva_export(OWNER, token)["network"]
    t2, second_order = epoch(token)
    assert t2["prior"] == r1["digest"] and t2["generation"] == 2
    assert second_order == actual[2]["orders"][1].tobytes()
    r2 = accepted(token, t2, packet(network1, start_clock=24))
    assert r2["epoch"] == 2 and r2["clock"] == 48 and len(r2["history"]) == 2
    assert s.rva_status(OWNER, token)["state"] == "complete"
    with pytest.raises(ValidationError):
        s.rva_begin_epoch(OWNER, token)
    s.rva_close(OWNER, token)
    with pytest.raises(ValidationError):
        s.rva_export(OWNER, token)


def test_foreign_stale_parallel_and_registry_overlap(cached, monkeypatch):
    token, _, p = init(cached)
    with pytest.raises(ValidationError, match="isolated"):
        start(cached)
    with pytest.raises(ValidationError, match="foreign"):
        s.rva_close("foreign", token)
    t, _ = epoch(token)
    old = s.rva_export(OWNER, token)
    forged = {**t, "generation": t["generation"] + 1}
    with pytest.raises(ValidationError, match="stale"):
        accepted(token, forged, packet(net(p)))
    assert s.rva_status(OWNER, token)["state"] == "active"
    assert s.rva_export(OWNER, token) == old
    with pytest.raises(ValidationError):
        s.rva_begin_epoch(OWNER, token)
    first = accepted(token, t, packet(net(p)))
    t2, _ = epoch(token)
    with pytest.raises(ValidationError, match="stale"):
        accepted(token, t, packet(net(p)))
    assert s.rva_status(OWNER, token)["checkpoint_digest"] == first["digest"]
    monkeypatch.setattr(s.train, "_opening", True)
    with pytest.raises(ValidationError, match="overlap"):
        s.rva_status(OWNER, token)
    # Cleanup remains available on overlap.
    s.rva_abort(OWNER, token, t2, "device_lost")
    s.rva_close(OWNER, token)


def test_invalid_raw_runtime_and_nonfinite_critic_refused(actual, monkeypatch):
    raw, critic, _ = actual
    monkeypatch.setattr(
        f6, "actor_reference_inputs", lambda *_: pytest.fail("prepared before validation")
    )
    altered = copy.deepcopy(raw)
    altered["training"]["seed"] = 17
    kwargs = {"max_bytes": s.PROFILE_CAP, **LIMITS}
    with pytest.raises(ValidationError, match="roster"):
        s.begin_rva_session(OWNER, altered, critic, **kwargs)
    with pytest.raises(ValidationError, match="length"):
        s.begin_rva_session(OWNER, raw, critic[:-1], **kwargs)
    corrupted = bytearray(critic)
    struct.pack_into("<d", corrupted, 0, float("nan"))
    with pytest.raises(ValidationError, match="nonfinite"):
        s.begin_rva_session(OWNER, raw, bytes(corrupted), **kwargs)
    with pytest.raises(ValidationError, match="stock critic"):
        s.begin_rva_session(OWNER, raw, bytes(len(critic)), **kwargs)
    monkeypatch.setattr(s, "_runtime", lambda: "pyodide")
    with pytest.raises(ValidationError, match="same-runtime"):
        s.begin_rva_session(OWNER, raw, critic, **kwargs)
    assert not s._opening and not s._sessions


@pytest.mark.parametrize(
    "kind", ["mask", "order", "teacher", "coherent_teacher_forgery", "dtype", "identity", "initial"]
)
def test_prepared_f6_tampering_rejected(cached, monkeypatch, kind):
    raw, critic, prepared = cached
    data = copy.deepcopy(prepared)
    if kind == "mask":
        data["active"][1] = data["active"][0]
    elif kind == "order":
        data["orders"][0, 0] = data["orders"][0, 1]
    elif kind == "teacher":
        data["represented"]["actions"][0, 0] = np.float32(0.123)
    elif kind == "coherent_teacher_forgery":
        data["raw"]["actions"][0, 0] = 0.123
        data["represented"]["actions"][0, 0] = np.float32(0.123)
        for mode, precision in (("raw", "64"), ("represented", "32")):
            data["identity"][f"teacher{precision}_hash"] = base._digest(
                {k: data[mode][k] for k in ("states", "actions", "scores")}
            )
    elif kind == "dtype":
        data["represented"]["scores"] = data["represented"]["scores"].astype("<f8")
    elif kind == "identity":
        data["identity"]["teacher_evaluations"] -= 1
    else:
        data["raw"]["params"][0][0, 0] += 0.1
        data["represented"]["params"][0][0, 0] = np.float32(data["raw"]["params"][0][0, 0])
    monkeypatch.setattr(f6, "actor_reference_inputs", lambda *_: data)
    with pytest.raises(ValidationError):
        s.begin_rva_session(OWNER, raw, critic, max_bytes=s.PROFILE_CAP, **LIMITS)
    assert not s._opening and not s._sessions


@pytest.mark.parametrize(
    "index,value,fmt",
    [
        (0, 1533, "<I"),
        (1, 1533, "<I"),
        (2, 23, "<I"),
        (3, 1, "<I"),
        (4, 1, "<I"),
        (5, 23, "<I"),
        (6, 25, "<I"),
        (7, 1, "<I"),
        (8, float("nan"), "<f"),
        (9, -1.0, "<f"),
        (10, -0.1, "<f"),
        (11, 42953, "<I"),
        (11, 1, "<I"),
        (12, 1, "<I"),
        (13, 4.01, "<f"),
        (14, float("inf"), "<f"),
        (15, 1, "<I"),
    ],
)
def test_bad_progress_aborts_without_partial_commit(cached, index, value, fmt):
    token, _, p = init(cached)
    t, _ = epoch(token)
    previous = s.rva_export(OWNER, token)
    data = bytearray(packet(net(p)))
    struct.pack_into(fmt, data, 16 * s.P + 4 * index, value)
    with pytest.raises(ValidationError):
        accepted(token, t, bytes(data))
    assert s.rva_export(OWNER, token) == previous
    status = s.rva_status(OWNER, token)
    assert status["state"] == "aborted" and status["reason"] == "invalid_readback"
    with pytest.raises(ValidationError):
        s.rva_begin_epoch(OWNER, token)


@pytest.mark.parametrize(
    "kind", ["short", "bytearray", "nonfinite", "negative_variance", "wrong_order", "partial"]
)
def test_bad_pack_or_order_aborts(cached, kind):
    token, _, p = init(cached)
    t, _ = epoch(token)
    previous = s.rva_export(OWNER, token)
    data = packet(net(p))
    digest = t["order_sha256"]
    completed = True
    if kind == "short":
        data = data[:-4]
    elif kind == "bytearray":
        data = bytearray(data)
    elif kind in ("nonfinite", "negative_variance"):
        data = bytearray(data)
        struct.pack_into(
            "<f",
            data,
            0 if kind == "nonfinite" else 8 * s.P,
            float("inf") if kind == "nonfinite" else -1,
        )
        data = bytes(data)
    elif kind == "wrong_order":
        digest = "0" * 64
    else:
        completed = False
    with pytest.raises(ValidationError):
        s.rva_commit(OWNER, token, t, data, digest, completed=completed)
    assert s.rva_export(OWNER, token) == previous
    assert s.rva_status(OWNER, token)["state"] == "aborted"


def test_allzero_moment_bytes_retained_and_cancel_after_epoch(cached):
    token, _, p = init(cached, audit=True)
    t, _ = epoch(token)
    # Structural first epoch commits nonzero old moments/variance to prove
    # that the second all-zero epoch cannot decay them or change clock.
    packed = bytearray(packet(net(p)))
    struct.pack_into("<f", packed, 4 * s.P, 0.3)
    struct.pack_into("<f", packed, 8 * s.P, 0.7)
    r1 = accepted(token, t, bytes(packed), audit_sha256="a" * 64)
    prev = s.rva_export(OWNER, token)
    t2, _ = epoch(token)
    r2 = accepted(
        token,
        t2,
        packet(prev["network"], start_clock=24, skipped=24, change=False),
        audit_sha256="b" * 64,
    )
    assert r1["clock"] == r2["clock"] == 24
    assert prev["network"] == s.rva_export(OWNER, token)["network"]
    assert r2["history"][-1]["skipped"] == 24
    assert r2["history"][-1]["updates"] == 0
    assert r2["history"][-1]["audit_sha256"] == "b" * 64


@pytest.mark.parametrize("offset", [0, 4 * s.P, 8 * s.P])
def test_entire_zero_epoch_rejects_even_finite_network_change(cached, offset):
    token, _, p = init(cached)
    t, _ = epoch(token)
    prev = s.rva_export(OWNER, token)
    data = bytearray(packet(net(p), skipped=24, change=False))
    struct.pack_into("<f", data, offset, 0.1)
    with pytest.raises(ValidationError, match="all-zero"):
        accepted(token, t, bytes(data))
    assert s.rva_export(OWNER, token) == prev


@pytest.mark.parametrize("reason", ["cancelled", "device_lost", "timeout", "invalid_readback"])
def test_abort_after_first_epoch_preserves_last_checkpoint(cached, reason):
    token, _, p = init(cached)
    t1, _ = epoch(token)
    accepted(token, t1, packet(net(p)))
    previous = s.rva_export(OWNER, token)
    t2, _ = epoch(token)
    if reason == "cancelled":
        with pytest.raises(CancelledError):
            s.rva_abort(OWNER, token, t2, reason)
    else:
        s.rva_abort(OWNER, token, t2, reason)
    assert s.rva_export(OWNER, token) == previous
    assert s.rva_status(OWNER, token)["reason"] == reason
    with pytest.raises(ValidationError):
        accepted(token, t2, packet(previous["network"], start_clock=24))
    s.rva_close(OWNER, token)


@pytest.mark.parametrize("audit,digest", [(True, None), (False, "a" * 64), (True, "truncated")])
def test_audit_digest_required_only_for_audited_commit(cached, audit, digest):
    token, _, p = init(cached, audit=audit)
    t, _ = epoch(token)
    previous = s.rva_export(OWNER, token)
    with pytest.raises(ValidationError, match="audit digest"):
        accepted(token, t, packet(net(p)), audit_sha256=digest)
    assert s.rva_export(OWNER, token) == previous
    assert s.rva_status(OWNER, token)["state"] == "aborted"
