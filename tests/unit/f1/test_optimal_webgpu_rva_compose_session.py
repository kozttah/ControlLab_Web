"""RVA05A structure on real RVT registry and stock Q01 data; no native proof."""

from __future__ import annotations

import hashlib
import importlib.util
from pathlib import Path
import struct

import numpy as np
import pytest

from control_lab.core import optimal_webgpu_rva_compose_session as c
from control_lab.core import optimal_webgpu_rva_session as actor
from control_lab.core import optimal_webgpu_rvi_session as base
from control_lab.core import optimal_webgpu_rvi_selective_train_session as source
from control_lab.diagnostics import CancelledError, ResourceLimitError, ValidationError
from control_lab.optimization.optimal_control.actor_loss_train import train_harmonic_vi
from control_lab.optimization.optimal_control import webgpu_rva_reference as ref

OWNER = "private-compose-test"
LIMITS = dict(
    max_buffer_size=1 << 25,
    max_storage_binding=1 << 25,
    max_workgroups=65_535,
    max_invocations=256,
    max_workgroup_size_x=256,
    max_storage_buffers=8,
)
OPTIONS = dict(max_bytes=c.PROFILE_CAP, **LIMITS)
PROGRESS = dict(
    processed=1536,
    active=1534,
    validation=0,
    unchanged=False,
    error=0,
    initial=7680,
    descent=3102,
    initialVjp=1534,
    finalVjp=1534,
    batches=0,
    updates=40,
    clock=960,
    loss=0.0,
    noProposal=2,
    terminal=500,
    unguarded=1029,
    resolved=5,
    unresolved=0,
    disagreement=0,
)


def sha(value):
    return hashlib.sha256(value).hexdigest()


def bridge_json(value):
    if type(value) is float and value.is_integer():
        return int(value)
    if type(value) is dict:
        return {k: bridge_json(v) for k, v in value.items()}
    if type(value) in (list, tuple):
        return [bridge_json(v) for v in value]
    return value


@pytest.fixture(scope="module")
def actual():
    """Fresh stock CPU reference only, no claim synthetic RVT commits were native."""
    path = Path(__file__).parent.parent / "f6" / "test_webgpu_rvi_quality_reference.py"
    spec = importlib.util.spec_from_file_location("rva_compose_q01", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    problem, _ = module.quality_fixture(0, final=False)
    raw = bridge_json(problem.to_dict())
    assert sha(base._canonical(raw)) == actor._RAW_SHA
    learned = train_harmonic_vi(problem, engine="python", critic_only=True)
    params = tuple(
        np.asarray(a, dtype="<f8", order="C")
        for pair in zip(learned["critic"]["weights"], learned["critic"]["biases"], strict=True)
        for a in pair
    )
    prepared = ref.actor_reference_inputs(problem, params)
    p32 = b"".join(np.asarray(a, dtype="<f4").tobytes() for a in params)
    # A structural source packet witness uses actual stock weights/teacher
    # and synthetic moments/targets merely to exercise the original registry.
    network = p32 + bytes(c.SOURCE_NETWORK_BYTES - len(p32))
    return raw, prepared, network


@pytest.fixture(autouse=True)
def isolated_worker(monkeypatch):
    assert not c._sessions and not source._sessions and not actor._sessions
    monkeypatch.setattr(c, "_consumed_source_hash", None)
    yield
    for token, actor_session in list(c._sessions.items()):
        c.rva_compose_close(actor_session._owner, token)
    for token, source_session in list(source._sessions.items()):
        source.rvt_close(source_session._identity["owner"], token)
    assert not c._sessions and not c._opening and not source._sessions and not source._opening


def open_source(actual):
    token = source.begin_rvt_session(OWNER, actual[0], capacity=256, **OPTIONS)
    descriptor = source.rvt_descriptor(OWNER, token)
    assert descriptor["reservation"]["total_bytes"] == c.SOURCE_RESERVE
    return token


def complete_source(token, actual):
    """Exercise all 40 real F1 source transactions with synthetic optimizer packs."""
    _raw, prepared, network = actual
    mask = np.zeros(source.N + source.V, dtype="<u4")
    mask[prepared["active"]] = 1
    mask[source.N :] = 1
    scores = np.ones(source.N + source.V, dtype="<f4")
    scores[prepared["active"]] = prepared["represented"]["scores"]
    for i in range(1, 41):
        ticket = source.rvt_begin_update(OWNER, token)
        order = source.rvt_permutation(
            OWNER, token, ticket, c.N, source.V, validation_unchanged=False
        )
        # Avoid fake plateau; this is transaction/ownership, not a teacher claim.
        scores[source.N :] = np.float32(i / 100)
        packed = network + scores.tobytes() + mask.tobytes() + struct.pack("<I", 24 * i)
        result = source.rvt_commit(OWNER, token, ticket, packed, order["digest"])
        assert result["update"] == i
    assert source.rvt_status(OWNER, token)["state"] == "complete"


def native_witness(token, actual):
    _raw, prepared, _network = actual
    data = prepared["represented"]
    # Test-only passive packed witness; a structural consumer cannot prove
    # its native origin, exactly why the independent browser gate is needed.
    teacher = np.column_stack((data["states"], data["actions"], data["scores"])).astype("<f4")
    network = source.rvt_network_bytes(OWNER, token)
    witness = (
        teacher.tobytes()
        + prepared["active"].tobytes()
        + network
        + network[: c.FROZEN_MODEL_BYTES]
        + struct.pack("<8I", *c._STATUS)
    )
    assert len(witness) == c.WITNESS_BYTES == 66560
    return witness


@pytest.fixture
def live(actual):
    token = open_source(actual)
    complete_source(token, actual)
    return token, native_witness(token, actual)


def begin(live, *, audit=False, witness=None, progress=None, owner=OWNER, **kwargs):
    token, original = live
    return c.begin_rva_compose(
        owner,
        token,
        original if witness is None else witness,
        PROGRESS if progress is None else progress,
        audit=audit,
        **{**OPTIONS, **kwargs},
    )


def init(live, *, audit=False):
    token = begin(live, audit=audit)
    d = c.rva_compose_descriptor(OWNER, token)
    data = c.rva_compose_input_bytes(OWNER, token)
    return token, d, data


def epoch(token):
    t = c.rva_compose_begin_epoch(OWNER, token)
    order = c.rva_compose_order_bytes(OWNER, token, t)
    assert sha(order) == t["order_sha256"]
    return t, order


def net(data):
    return b"".join(data[k] for k in ("params", "moments", "variances"))


def actor_packet(network, *, start=0, skipped=0, mutate=True):
    """Synthetic structure only; native R2 math is separately accepted/audited."""
    p = np.frombuffer(network, dtype="<f4").copy()
    if mutate:
        p[0] += np.float32(0.01)
    grad = np.zeros(c.P, dtype="<f4") if skipped == 24 else np.ones(c.P, dtype="<f4")
    progress = bytearray(64)
    for i, number in {
        0: c.N,
        1: c.N,
        2: start + 24 - skipped,
        3: start,
        5: 24,
        6: 24 - skipped,
        7: skipped,
    }.items():
        struct.pack_into("<I", progress, 4 * i, number)
    for i, value in {
        8: 0.6,
        9: float(np.any(grad)),
        10: 0.01,
        13: 0.5,
        14: float(np.any(grad)),
    }.items():
        struct.pack_into("<f", progress, 4 * i, value)
    return p.tobytes() + grad.tobytes() + progress


def commit(token, t, packet, *, audit_sha256=None):
    return c.rva_compose_commit(
        OWNER, token, t, packet, t["order_sha256"], audit_sha256=audit_sha256
    )


def two_epochs(live, *, audit=False, skip_second=False):
    token, d, data = init(live, audit=audit)
    t1, _ = epoch(token)
    first = commit(token, t1, actor_packet(net(data)), audit_sha256="a" * 64 if audit else None)
    previous = c.rva_compose_export(OWNER, token)
    t2, _ = epoch(token)
    second = commit(
        token,
        t2,
        actor_packet(
            previous["network"], start=24, skipped=24 if skip_second else 0, mutate=not skip_second
        ),
        audit_sha256="b" * 64 if audit else None,
    )
    return token, d, first, previous, second


@pytest.mark.parametrize("audit,total", [(False, 77030944), (True, 82416544)])
def test_combined_reserve_exact_and_cap_minus_one(audit, total):
    r = c.reserve_rva_compose(max_bytes=total, audit=audit, **LIMITS)
    assert r.total_bytes == total
    assert r.source_reservation.total_bytes == 71437752
    assert r.actor_reservation.total_bytes == (8474336 if audit else 3088736)
    assert r.handoff_device_bytes == 67884 and r.handoff_total_bytes == 2504456
    assert r.witness_bytes == 66560 and r.actor_input_bytes == 4056
    assert r.teacher_bytes == 55224 and r.order_bytes == 6136 and r.pack_bytes == 5472
    assert sum(size for _, size in r.handoff_buffers) == 67884
    assert dict(r.actor_reservation.gpu_buffers)["teacher"] == 55224
    assert all("teacher" not in name for name, _ in r.handoff_buffers)
    assert c.rva_compose_reservation(max_bytes=total, audit=audit, **LIMITS)["total_bytes"] == total
    with pytest.raises(ResourceLimitError, match="combined reservation"):
        c.reserve_rva_compose(max_bytes=total - 1, audit=audit, **LIMITS)


@pytest.mark.parametrize(
    "overrides",
    [
        {"max_bytes": 0},
        {"max_bytes": c.PROFILE_CAP + 1},
        {"max_buffer_size": 1},
        {"max_storage_binding": 1},
        {"max_workgroups": 1},
        {"max_invocations": 63},
        {"max_workgroup_size_x": 63},
        {"max_storage_buffers": 7},
    ],
)
def test_combined_reserve_limits(overrides):
    with pytest.raises(ResourceLimitError):
        c.reserve_rva_compose(**{**OPTIONS, **overrides})


def test_no_valid_source_or_incomplete_rejected_does_not_consume(actual):
    with pytest.raises(ValidationError, match="single live"):
        begin(("a" * 64, bytes(c.WITNESS_BYTES)))
    token = open_source(actual)
    with pytest.raises(ValidationError, match="complete"):
        begin((token, bytes(c.WITNESS_BYTES)))
    assert c._consumed_source_hash is None and not c._sessions
    complete_source(token, actual)
    witness = native_witness(token, actual)
    with pytest.raises(ValidationError, match="foreign"):
        begin((token, witness), owner="foreign")
    with pytest.raises(ResourceLimitError):
        begin((token, witness), max_bytes=77030943)
    assert c._consumed_source_hash is None
    actor_token = begin((token, witness))
    assert actor_token != token


def test_real_stock_source_lease_no_teacher_upload_and_atomic_final_seal(live, actual):
    source_token, witness = live
    token, d, data = init(live)
    assert d["identity"]["teacher_hash"] == sha(witness[: c.TEACHER_BYTES])
    assert d["identity"]["critic_hash"] == sha(
        source.rvt_network_bytes(OWNER, source_token)[: c.FROZEN_MODEL_BYTES]
    )
    assert (
        d["identity"]["source_checkpoint_digest"]
        == source.rvt_status(OWNER, source_token)["checkpoint_digest"]
    )
    assert d["identity"]["source_generation"] == 40 and d["identity"]["source_clock"] == 960
    assert d["identity"]["scope"] == c.SCOPE and "source_token" not in d["identity"]
    assert set(data) == {"params", "moments", "variances"} and sum(map(len, data.values())) == 4056
    for k in data:
        assert data[k] == b"".join(a.tobytes() for a in actual[1]["represented"][k])
    with pytest.raises(ValidationError):
        c.rva_compose_input_bytes(OWNER, token)
    with pytest.raises(ValidationError, match="consumed"):
        begin(live)
    d["identity"]["teacher_hash"] = "fake"
    t1, order1 = epoch(token)
    assert order1 == actual[1]["orders"][0].tobytes()
    first = commit(token, t1, actor_packet(net(data)))
    prev = c.rva_compose_export(OWNER, token)
    t2, order2 = epoch(token)
    assert order2 == actual[1]["orders"][1].tobytes() and t2["prior"] == first["digest"]
    final = commit(token, t2, actor_packet(prev["network"], start=24))
    assert final["epoch"] == 2 and final["clock"] == 48
    status = c.rva_compose_status(OWNER, token)
    assert (
        status["state"] == "awaiting_post_seal"
        and status["committed"] == 1
        and status["trained_epochs"] == 2
    )
    assert c.rva_compose_export(OWNER, token) == prev
    sealed = c.rva_compose_finish(OWNER, token, witness)
    assert sealed == final
    status = c.rva_compose_status(OWNER, token)
    assert status["committed"] == status["trained_epochs"] == 2 and status["state"] == "complete"
    assert status["post_witness_sha256"] == sha(witness)
    assert c.rva_compose_export(OWNER, token)["checkpoint"] == final
    c.rva_compose_close(OWNER, token)
    assert source.rvt_status(OWNER, source_token)["state"] == "complete"
    assert c._consumed_source_hash == sha(source_token.encode()) and not c._sessions
    with pytest.raises(ValidationError, match="consumed"):
        begin(live)


@pytest.mark.parametrize(
    "kind",
    [
        "short",
        "dtype",
        "state",
        "action",
        "score",
        "active_order",
        "active_mask",
        "network",
        "model",
        "status",
    ],
)
def test_malformed_witness_consumes_own_source_once(live, kind):
    token, witness = live
    data = bytearray(witness)
    if kind == "short":
        data = bytes(data[:-4])
    elif kind == "dtype":
        pass  # mutable bytearray refused
    else:
        if kind == "state":
            struct.pack_into("<f", data, 0, 0.123)
        elif kind == "action":
            struct.pack_into("<f", data, 6 * 4, 1.1)
        elif kind == "score":
            struct.pack_into("<f", data, 8 * 4, float("nan"))
        elif kind == "active_order":
            data[c.TEACHER_BYTES : c.TEACHER_BYTES + 4] = data[
                c.TEACHER_BYTES + 4 : c.TEACHER_BYTES + 8
            ]
        elif kind == "active_mask":
            # The source mask identity, not merely count or ordering.
            struct.pack_into("<I", data, c.TEACHER_BYTES, 1535)
        elif kind == "network":
            data[c.TEACHER_BYTES + c.ACTIVE_BYTES] ^= 1
        elif kind == "model":
            data[c.TEACHER_BYTES + c.ACTIVE_BYTES + c.SOURCE_NETWORK_BYTES] ^= 1
        else:
            struct.pack_into("<I", data, len(data) - 12, 1)
        data = bytes(data)
    with pytest.raises(ValidationError):
        begin(live, witness=data)
    assert not c._sessions and not c._opening
    assert c._consumed_source_hash == sha(token.encode())
    with pytest.raises(ValidationError, match="consumed"):
        begin(live)


@pytest.mark.parametrize(
    "field,value",
    [
        ("processed", 1535),
        ("active", 1535),
        ("updates", 39),
        ("clock", 959),
        ("batches", 1),
        ("initial", 7679),
        ("descent", 3101),
        ("unresolved", 1),
        ("resolved", 6),
        ("error", 1),
        ("unchanged", True),
        ("loss", float("nan")),
        ("loss", 0.01),
        pytest.param("loss", 10**10000, id="unbounded_int_loss"),
    ],
)
def test_wrong_native_final_progress_refused(live, field, value):
    with pytest.raises(ValidationError, match="final progress"):
        begin(live, progress={**PROGRESS, field: value})
    assert not c._sessions and c._consumed_source_hash is not None


def test_source_mutation_or_close_aborts_retains_last_own_checkpoint(live):
    src, _ = live
    token, _, data = init(live)
    t, _ = epoch(token)
    commit(token, t, actor_packet(net(data)))
    previous = c.rva_compose_export(OWNER, token)
    t2, _ = epoch(token)
    source.rvt_close(OWNER, src)
    with pytest.raises(ValidationError, match="single live"):
        commit(token, t2, actor_packet(previous["network"], start=24))
    assert c.rva_compose_export(OWNER, token) == previous
    assert c.rva_compose_status(OWNER, token)["state"] == "aborted"
    c.rva_compose_close(OWNER, token)
    assert not c._sessions and not source._sessions


def test_same_source_split_mutation_detected_even_if_checkpoint_unchanged(live):
    src, _ = live
    token, _, data = init(live)
    t, _ = epoch(token)
    commit(token, t, actor_packet(net(data)))
    prev = c.rva_compose_export(OWNER, token)
    obj = source._sessions[src]
    copy_split = obj._data["split"]["train"].copy()
    copy_split[0, 0] += np.float32(0.02)
    obj._data["split"]["train"] = copy_split
    with pytest.raises(ValidationError, match="source data differs"):
        c.rva_compose_begin_epoch(OWNER, token)
    assert c.rva_compose_export(OWNER, token) == prev


@pytest.mark.parametrize("part", ["teacher", "network", "model", "status"])
def test_post_seal_change_discards_staged_epoch(live, part):
    token, _, _first, prev, _staged = two_epochs(live)
    data = bytearray(live[1])
    offsets = {
        "teacher": 6 * 4,
        "network": c.TEACHER_BYTES + c.ACTIVE_BYTES,
        "model": c.TEACHER_BYTES + c.ACTIVE_BYTES + c.SOURCE_NETWORK_BYTES,
        "status": c.WITNESS_BYTES - 4,
    }
    data[offsets[part]] ^= 1
    with pytest.raises(ValidationError):
        c.rva_compose_finish(OWNER, token, bytes(data))
    assert c.rva_compose_status(OWNER, token)["state"] == "aborted"
    assert c.rva_compose_export(OWNER, token) == prev
    with pytest.raises(ValidationError):
        c.rva_compose_finish(OWNER, token, live[1])


def test_audit_digest_and_allzero_retain_old_moments_until_post_seal(live):
    token, _, _first, prev, staged = two_epochs(live, audit=True, skip_second=True)
    assert staged["clock"] == 24 and staged["history"][-1]["skipped"] == 24
    assert staged["history"][-1]["audit_sha256"] == "b" * 64
    assert c.rva_compose_export(OWNER, token) == prev
    final = c.rva_compose_finish(OWNER, token, live[1])
    assert final == staged and c.rva_compose_export(OWNER, token)["network"] == prev["network"]


def test_cancel_between_epochs_and_no_foreign_or_stale(live):
    token, _, data = init(live)
    t1, _ = epoch(token)
    forged = {**t1, "generation": 2}
    with pytest.raises(ValidationError, match="stale"):
        commit(token, forged, actor_packet(net(data)))
    with pytest.raises(ValidationError, match="foreign"):
        c.rva_compose_close("foreign", token)
    assert c.rva_compose_status(OWNER, token)["state"] == "active"
    commit(token, t1, actor_packet(net(data)))
    prev = c.rva_compose_export(OWNER, token)
    with pytest.raises(CancelledError):
        c.rva_compose_fail(OWNER, token, "cancelled")
    assert c.rva_compose_export(OWNER, token) == prev
    c.rva_compose_close(OWNER, token)
    with pytest.raises(ValidationError, match="consumed"):
        begin(live)


def test_cancel_active_and_cancel_awaiting_post_seal(live):
    token, _, _, prev, _ = two_epochs(live)
    with pytest.raises(CancelledError):
        c.rva_compose_fail(OWNER, token, "cancelled")
    assert c.rva_compose_export(OWNER, token) == prev
    assert c.rva_compose_status(OWNER, token)["state"] == "aborted"


def test_active_abort_typed_and_retains_checkpoint(live):
    token, _, data = init(live)
    t, _ = epoch(token)
    prev = c.rva_compose_export(OWNER, token)
    with pytest.raises(CancelledError):
        c.rva_compose_abort(OWNER, token, t, "cancelled")
    assert c.rva_compose_export(OWNER, token) == prev
    with pytest.raises(ValidationError):
        commit(token, t, actor_packet(net(data)))


def test_finish_without_two_epochs_never_promotes(live):
    token, _, _ = init(live)
    with pytest.raises(ValidationError, match="no staged"):
        c.rva_compose_finish(OWNER, token, live[1])
    assert c.rva_compose_status(OWNER, token)["committed"] == 0


def test_source_checkpoint_structural_corruption_is_typed_and_retains(live):
    src, _ = live
    token, _, data = init(live)
    t, _ = epoch(token)
    commit(token, t, actor_packet(net(data)))
    previous = c.rva_compose_export(OWNER, token)
    source._sessions[src]._checkpoint.pop("history")
    with pytest.raises(ValidationError, match="malformed live source"):
        c.rva_compose_begin_epoch(OWNER, token)
    assert c.rva_compose_export(OWNER, token) == previous
    assert c.rva_compose_status(OWNER, token)["state"] == "aborted"


def test_source_split_mutation_before_admission_rejected(live):
    src, _ = live
    obj = source._sessions[src]
    altered = obj._data["split"]["train"].copy()
    altered[0, 0] += np.float32(0.02)
    obj._data["split"]["train"] = altered
    with pytest.raises(ValidationError, match="source data differs"):
        begin(live)
    assert c._consumed_source_hash is None and not c._sessions


@pytest.mark.parametrize("phase", ["before", "during"])
@pytest.mark.parametrize(
    "kind",
    [
        "physics_layout",
        "metadata_words",
        "terminal_words",
        "physics_binding",
        "metadata_binding",
        "metadata_layout",
        "status_codes",
        "lane_words",
        "lane_layout",
        "nominal",
        "nominal_signed_zero",
        "residual_max",
        "physical_shape",
    ],
)
def test_live_source_layout_mutations_fail_closed(live, phase, kind):
    src, _ = live
    actor_token = None
    previous = None
    if phase == "during":
        actor_token, _, data = init(live)
        ticket, _ = epoch(actor_token)
        commit(actor_token, ticket, actor_packet(net(data)))
        previous = c.rva_compose_export(OWNER, actor_token)
    source_data = source._sessions[src]._data
    if kind == "physics_layout":
        source_data[kind] = (("forged", 0, 136),)
    elif kind in (
        "metadata_words",
        "terminal_words",
        "physics_binding",
        "metadata_binding",
        "lane_words",
    ):
        source_data[kind] += 1
    elif kind in ("metadata_layout", "status_codes", "lane_layout"):
        source_data[kind] = source_data[kind][:-1]
    elif kind.startswith("nominal"):
        source_data["nominal"] = np.array([0.125 if kind == "nominal" else -0.0, 0.0], dtype="<f4")
    elif kind == "residual_max":
        source_data["representation_residual_max"] += 0.001
    else:
        source_data["physical_raw"] = source_data["physical_raw"].reshape(68, 2)
    if actor_token is None:
        with pytest.raises(ValidationError):
            begin(live)
        assert c._consumed_source_hash is None
    else:
        with pytest.raises(ValidationError):
            c.rva_compose_begin_epoch(OWNER, actor_token)
        assert c.rva_compose_export(OWNER, actor_token) == previous
        assert c.rva_compose_status(OWNER, actor_token)["state"] == "aborted"


@pytest.mark.parametrize("phase", ["before", "during"])
@pytest.mark.parametrize(
    "kind",
    [
        "target_rehash",
        "target_mask",
        "target_dtype",
        "moment_shape",
        "moment_dtype",
        "negative_variance",
        "history_numeric_type",
    ],
)
def test_rehashed_source_checkpoint_mutations_fail_closed(live, phase, kind):
    src, _ = live
    actor_token = None
    previous = None
    if phase == "during":
        actor_token, _, data = init(live)
        ticket, _ = epoch(actor_token)
        commit(actor_token, ticket, actor_packet(net(data)))
        previous = c.rva_compose_export(OWNER, actor_token)
    cp = source._sessions[src]._checkpoint
    if kind.startswith("target"):
        targets = {k: {n: a.copy() for n, a in v.items()} for k, v in cp["targets"].items()}
        if kind == "target_rehash":
            targets["validation"]["scores"][0] += np.float32(0.01)
        elif kind == "target_mask":
            targets["validation"]["mask"][0] = 0
        else:
            targets["validation"]["scores"] = targets["validation"]["scores"].astype("<f8")
        cp["targets"] = targets
    elif kind.startswith("moment"):
        tensors = list(cp["moments"])
        tensors[0] = tensors[0].reshape(-1) if kind == "moment_shape" else tensors[0].view("<u4")
        cp["moments"] = tuple(tensors)
    elif kind == "negative_variance":
        tensors = list(cp["variances"])
        tensors[0] = tensors[0].copy()
        tensors[0][0, 0] = -1.0
        cp["variances"] = tuple(tensors)
    else:
        history = list(cp["history"])
        history[-1] = {**history[-1], "update": 40.0}
        cp["history"] = tuple(history)
    # Coherently rewrite only checkpoint digest, not historical targets_hash.
    cp["digest"] = base._digest({k: v for k, v in cp.items() if k != "digest"})
    if actor_token is None:
        with pytest.raises(ValidationError):
            begin(live)
        assert c._consumed_source_hash is None
    else:
        with pytest.raises(ValidationError):
            c.rva_compose_begin_epoch(OWNER, actor_token)
        assert c.rva_compose_export(OWNER, actor_token) == previous
        assert c.rva_compose_status(OWNER, actor_token)["state"] == "aborted"


def test_coherent_wrong_active_mask_and_split_rows_rejected(live):
    src, witness = live
    split = np.frombuffer(source.rvt_split_bytes(OWNER, src), dtype="<f4").reshape(-1, 6)
    rows = np.frombuffer(witness[: c.TEACHER_BYTES], dtype="<f4").reshape(c.N, 9).copy()
    ids = np.frombuffer(
        witness[c.TEACHER_BYTES : c.TEACHER_BYTES + c.ACTIVE_BYTES], dtype="<u4"
    ).copy()
    missing = sorted(set(range(1536)) - set(ids.tolist()))
    assert len(missing) == 2
    ids[0] = missing[0]
    order = np.argsort(ids, kind="stable")
    ids = ids[order]
    rows = rows[order]
    rows[:, :6] = split[ids]
    assert np.all(ids[1:] > ids[:-1]) and len(ids) == c.N
    forged = rows.tobytes() + ids.tobytes() + witness[c.TEACHER_BYTES + c.ACTIVE_BYTES :]
    with pytest.raises(ValidationError, match="exact original ordered Q01 mask"):
        begin(live, witness=forged)


def test_distinct_finite_actual_teacher_labels_are_sealed_not_cpu_pinned(live):
    """Structural acceptance of actual label bytes, never a science claim."""
    src, original = live
    modified = bytearray(original)
    old_u, old_q = (
        struct.unpack_from("<f", original, 6 * 4)[0],
        struct.unpack_from("<f", original, 8 * 4)[0],
    )
    struct.pack_into("<f", modified, 6 * 4, -0.375 if old_u != -0.375 else 0.375)
    struct.pack_into("<f", modified, 8 * 4, 0.25 if old_q != 0.25 else 0.75)
    witness = bytes(modified)
    token, descriptor, _, previous, staged = two_epochs((src, witness))
    assert descriptor["identity"]["teacher_hash"] == sha(witness[: c.TEACHER_BYTES])
    assert descriptor["identity"]["teacher_hash"] != sha(original[: c.TEACHER_BYTES])
    assert descriptor["reservation"]["actor_input_bytes"] == 4056
    assert descriptor["input_layout"] == [
        [k, [c.P], "<f4"] for k in ("params", "moments", "variances")
    ]
    assert c.rva_compose_export(OWNER, token) == previous
    assert c.rva_compose_finish(OWNER, token, witness) == staged
