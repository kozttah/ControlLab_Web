"""R80 private structural packets only: no actual teacher/GPU/quality claim."""

from __future__ import annotations

import hashlib
import importlib.util
from pathlib import Path
import struct

import numpy as np
import pytest

from control_lab.core import optimal_webgpu_rva_r80_session as r
from control_lab.core import optimal_webgpu_rva_compose_session as c
from control_lab.core import optimal_webgpu_rva_session as actor
from control_lab.core import optimal_webgpu_rvi_selective_train_session as source
from control_lab.diagnostics import ValidationError, ResourceLimitError, CancelledError
from control_lab.optimization.optimal_control import webgpu_rva_r80_reference as ref

OWNER = "private-r80-unit"
LIMITS = dict(
    max_buffer_size=1 << 25,
    max_storage_binding=1 << 25,
    max_workgroups=65535,
    max_invocations=256,
    max_workgroup_size_x=256,
    max_storage_buffers=8,
)
OPTIONS = dict(max_bytes=r.PROFILE_CAP, **LIMITS)
SEEDS = (0, 9, 17, 7, 23, 41)


def _load(path):
    spec = importlib.util.spec_from_file_location("r80_fixture_" + path.stem, path)
    assert spec and spec.loader
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


@pytest.fixture(scope="module")
def profiles():
    q = _load(Path(__file__).parent.parent / "f6" / "test_webgpu_rvi_quality_reference.py")
    f = _load(Path(__file__).with_name("rva_historical_fixture.py"))
    active0 = f.historical()[2]["active"]
    result = {}
    for seed in SEEDS:
        problem, _ = q.quality_fixture(seed, final=seed in (7, 23, 41))
        raw = ref._bridge(problem.to_dict())
        p = ref.r80_profile(problem, raw=raw)
        active = active0 if seed == 0 else np.arange(p["rows"], dtype="<u4")
        result[seed] = (raw, p, active)
    return result


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    assert not r._sessions and not c._sessions and not source._sessions
    monkeypatch.setattr(c, "_consumed_source_hash", None)
    yield
    for token in list(r._sessions):
        r.rva_r80_close(OWNER, token)
    for token in list(c._sessions):
        c.rva_compose_close(OWNER, token)
    for token in list(source._sessions):
        source.rvt_close(OWNER, token)
    assert not r._sessions and not c._sessions and not source._sessions and not c._opening


def open_source(profile):
    raw, p, active = profile
    token = source.begin_rvt_session(OWNER, raw, capacity=256, **OPTIONS)
    source.rvt_descriptor(OWNER, token)
    network = source.rvt_network_bytes(OWNER, token)
    split = source.rvt_split_bytes(OWNER, token)
    mask = np.zeros(source.N + source.V, dtype="<u4")
    mask[active] = 1
    mask[source.N :] = 1
    scores = np.ones(source.N + source.V, dtype="<f4")
    scores[active] = np.float32(0.5)
    for i in range(1, 41):
        t = source.rvt_begin_update(OWNER, token)
        order = source.rvt_permutation(
            OWNER, token, t, p["rows"], source.V, validation_unchanged=False
        )
        scores[source.N :] = np.float32(i / 100)
        source.rvt_commit(
            OWNER,
            token,
            t,
            network + scores.tobytes() + mask.tobytes() + struct.pack("<I", 24 * i),
            order["digest"],
        )
    n = p["rows"]
    states = np.frombuffer(split, dtype="<f4").reshape(-1, 6)[active]
    teacher = np.column_stack(
        (states, np.zeros((n, 2), dtype="<f4"), np.full(n, 0.5, dtype="<f4"))
    ).astype("<f4")
    witness = (
        teacher.tobytes()
        + active.tobytes()
        + network
        + network[: c.FROZEN_MODEL_BYTES]
        + struct.pack("<8I", 1536, n, n, 323, 969, 0, 1536 - n, 0)
    )
    return token, witness


def start(profile, *, audit=False):
    src, witness = open_source(profile)
    p = profile[1]
    token = r.begin_rva_r80(
        OWNER, src, witness, p["historical_final_progress"], seed=p["seed"], audit=audit, **OPTIONS
    )
    desc = r.rva_r80_descriptor(OWNER, token)
    payload = r.rva_r80_input_bytes(OWNER, token)
    assert len(payload) == 3 and sum(map(len, payload.values())) == 4056
    return src, witness, token, desc, b"".join(payload.values())


def order(token):
    t = r.rva_r80_begin_epoch(OWNER, token)
    b = r.rva_r80_order_bytes(OWNER, token, t)
    assert hashlib.sha256(b).hexdigest() == t["order_sha256"]
    return t, b


def packet(network, rows, clock, zero=False):
    stats = bytearray(64)
    for i, v in {
        0: rows,
        1: rows,
        2: clock + (0 if zero else 24),
        3: clock,
        5: 24,
        6: 0 if zero else 24,
        7: 24 if zero else 0,
    }.items():
        struct.pack_into("<I", stats, 4 * i, v)
    for i, v in {8: 0.5, 9: 0 if zero else 1, 10: 0.01, 13: 0.5, 14: 0 if zero else 1}.items():
        struct.pack_into("<f", stats, 4 * i, v)
    grad = np.zeros(actor.P, dtype="<f4") if zero else np.ones(actor.P, dtype="<f4")
    return network + grad.tobytes() + stats


@pytest.mark.parametrize("seed", SEEDS)
@pytest.mark.parametrize("audit", (False, True))
def test_exact_reserved_inventory(seed, audit):
    p = r.reserve_rva_r80(seed=seed, audit=audit, **OPTIONS)
    tail = p.rows == 1535
    assert p.total_bytes == (84513696 if audit else 79128096) + (2208 if audit else 480) * tail
    assert p.history_reserve == 2097152 and p.epochs == 80
    assert p.actor_reservation.max_adam_updates == 1920 and p.actor_reservation.audit_disk_cap == (
        2 * (448800 + 144 * tail) if audit else 0
    )
    assert p.witness_bytes == 66560 + 40 * tail and p.order_bytes == 6136 + 4 * tail
    with pytest.raises(ResourceLimitError):
        r.reserve_rva_r80(seed=seed, audit=audit, **{**OPTIONS, "max_bytes": p.total_bytes - 1})


@pytest.mark.parametrize("seed", (True, False, -1, 1, 0.0, "0"))
def test_seed_refuses(seed):
    with pytest.raises(ValidationError):
        r.reserve_rva_r80(seed=seed, **OPTIONS)


@pytest.mark.parametrize("seed", SEEDS)
def test_all_profiles_source_seal_and_cross_registry(profiles, seed):
    src, w, t, d, net = start(profiles[seed])
    p = profiles[seed][1]
    assert (
        d["identity"]["seed"] == seed
        and d["identity"]["epochs"] == 80
        and d["identity"]["rows"] == p["rows"]
    )
    assert len(d["identity"]["order_sha256"]) == 80 and not r._sessions[t]._orders
    with pytest.raises(ValidationError):
        c.rva_compose_status(OWNER, t)
    with pytest.raises(ValidationError):
        c.begin_rva_compose(OWNER, src, w, p["historical_final_progress"], **OPTIONS)
    ticket, b = order(t)
    assert b == ref.R80OrderStream(seed).next(0).tobytes()
    with pytest.raises(ValidationError):
        r.rva_r80_order_bytes(OWNER, t, ticket)
    r.rva_r80_commit(OWNER, t, ticket, packet(net, p["rows"], 0, True), ticket["order_sha256"])
    assert r.rva_r80_status(OWNER, t)["clock"] == 0
    r.rva_r80_close(OWNER, t)
    with pytest.raises(ValidationError):
        r.begin_rva_r80(OWNER, src, w, p["historical_final_progress"], seed=seed, **OPTIONS)


@pytest.mark.parametrize("seed,audit", ((0, False), (9, True)))
def test_full_80_epochs_stream_and_final_staged(profiles, seed, audit):
    src, w, t, d, net = start(profiles[seed], audit=audit)
    rows = profiles[seed][1]["rows"]
    stream = ref.R80OrderStream(seed)
    for i in range(80):
        ticket, b = order(t)
        assert b == stream.next(i).tobytes()
        cp = r.rva_r80_commit(
            OWNER,
            t,
            ticket,
            packet(net, rows, 24 * i),
            ticket["order_sha256"],
            audit_sha256="a" * 64 if audit else None,
        )
        assert cp["epoch"] == i + 1 and cp["clock"] == 24 * (i + 1)
        assert not r._sessions[t]._orders
    status = r.rva_r80_status(OWNER, t)
    assert (
        status["state"] == "awaiting_post_seal"
        and status["committed"] == 79
        and status["trained_epochs"] == 80
    )
    assert r.rva_r80_export(OWNER, t)["checkpoint"]["clock"] == 1896
    cp = r.rva_r80_finish(OWNER, t, w)
    assert cp["epoch"] == 80 and cp["clock"] == 1920 and len(cp["history"]) == 80
    assert r.rva_r80_status(OWNER, t)["state"] == "complete"
    assert all(len(actor.base._canonical(row)) <= 4096 for row in cp["history"])
    with pytest.raises(ValidationError):
        r.rva_r80_begin_epoch(OWNER, t)


@pytest.mark.parametrize(
    "kind", ("foreign", "stale", "partial", "source_mutation", "cancel", "seal")
)
def test_atomicity(profiles, kind):
    src, w, t, d, net = start(profiles[9])
    ticket, _ = order(t)
    first = r.rva_r80_commit(OWNER, t, ticket, packet(net, 1535, 0), ticket["order_sha256"])
    next_ticket, _ = order(t)
    before = r.rva_r80_export(OWNER, t)
    if kind == "foreign":
        with pytest.raises(ValidationError):
            r.rva_r80_commit(
                "foreign", t, next_ticket, packet(net, 1535, 24), next_ticket["order_sha256"]
            )
    elif kind == "stale":
        with pytest.raises(ValidationError):
            r.rva_r80_commit(OWNER, t, ticket, packet(net, 1535, 24), ticket["order_sha256"])
    elif kind == "partial":
        with pytest.raises(ValidationError):
            r.rva_r80_commit(
                OWNER,
                t,
                next_ticket,
                packet(net, 1535, 24),
                next_ticket["order_sha256"],
                completed=False,
            )
    elif kind == "source_mutation":
        source._sessions[src]._data["lane_words"] = 99
        with pytest.raises(ValidationError):
            r.rva_r80_commit(
                OWNER, t, next_ticket, packet(net, 1535, 24), next_ticket["order_sha256"]
            )
    elif kind == "cancel":
        with pytest.raises(CancelledError):
            r.rva_r80_abort(OWNER, t, next_ticket, "cancelled")
    else:
        with pytest.raises(ValidationError):
            r.rva_r80_finish(OWNER, t, w)
    assert (
        r.rva_r80_export(OWNER, t) == before and before["checkpoint"]["digest"] == first["digest"]
    )


@pytest.mark.parametrize(
    "field,value",
    (
        ("max_buffer_size", 1),
        ("max_storage_binding", 1),
        ("max_workgroups", 1),
        ("max_invocations", 63),
        ("max_workgroup_size_x", 63),
        ("max_storage_buffers", 7),
        ("max_bytes", 0),
        ("max_bytes", (1 << 53)),
    ),
)
def test_resource_limits(field, value):
    with pytest.raises((ResourceLimitError, ValidationError)):
        r.reserve_rva_r80(seed=9, audit=True, **{**OPTIONS, field: value})


@pytest.mark.parametrize("kind", ("status", "duplicate", "state", "network", "progress"))
def test_bad_witness_consumes_authenticated_once(profiles, kind):
    src, w = open_source(profiles[9])
    p = profiles[9][1]
    modified = bytearray(w)
    progress = dict(p["historical_final_progress"])
    if kind == "status":
        modified[-4] = 1
    elif kind == "duplicate":
        modified[55260 + 4 : 55260 + 8] = modified[55260 : 55260 + 4]
    elif kind == "state":
        struct.pack_into("<f", modified, 0, 0.998)
    elif kind == "network":
        modified[61400] ^= 1
    else:
        progress["descent"] += 1
    with pytest.raises(ValidationError):
        r.begin_rva_r80(OWNER, src, bytes(modified), progress, seed=9, **OPTIONS)
    assert not r._sessions and c._consumed_source_hash
    with pytest.raises(ValidationError):
        r.begin_rva_r80(OWNER, src, w, p["historical_final_progress"], seed=9, **OPTIONS)


def test_foreign_and_wrong_seed_do_not_consume_source(profiles):
    src, w = open_source(profiles[9])
    p = profiles[9][1]
    for owner, seed in (("foreign", 9), (OWNER, 17)):
        with pytest.raises(ValidationError):
            r.begin_rva_r80(owner, src, w, p["historical_final_progress"], seed=seed, **OPTIONS)
        assert not c._consumed_source_hash
    token = r.begin_rva_r80(OWNER, src, w, p["historical_final_progress"], seed=9, **OPTIONS)
    assert token in r._sessions


def test_exact_zero_epochs_and_post_seal_failure_preserve_last(profiles):
    _, w, t, d, net = start(profiles[9])
    for i in range(80):
        ticket, _ = order(t)
        cp = r.rva_r80_commit(OWNER, t, ticket, packet(net, 1535, 0, True), ticket["order_sha256"])
        assert cp["clock"] == 0
    prior = r.rva_r80_export(OWNER, t)
    assert prior["checkpoint"]["epoch"] == 79 and prior["network"] == net
    mutable = bytearray(w)
    struct.pack_into("<f", mutable, 24, 0.25)
    with pytest.raises(ValidationError):
        r.rva_r80_finish(OWNER, t, bytes(mutable))
    assert r.rva_r80_status(OWNER, t)["state"] == "aborted"
    assert r.rva_r80_export(OWNER, t) == prior


def test_source_close_and_new_source_cannot_reuse_lease(profiles):
    src, w, t, d, net = start(profiles[9])
    ticket, _ = order(t)
    first = r.rva_r80_commit(OWNER, t, ticket, packet(net, 1535, 0), ticket["order_sha256"])
    saved = r.rva_r80_export(OWNER, t)
    source.rvt_close(OWNER, src)
    new_src, new_w = open_source(profiles[0])
    assert new_src != src
    with pytest.raises(ValidationError):
        r.rva_r80_begin_epoch(OWNER, t)
    assert r.rva_r80_status(OWNER, t)["state"] == "aborted"
    assert r.rva_r80_export(OWNER, t) == saved and saved["checkpoint"]["digest"] == first["digest"]
    p = profiles[0][1]
    with pytest.raises(ValidationError):
        r.begin_rva_r80(OWNER, new_src, new_w, p["historical_final_progress"], seed=0, **OPTIONS)
    with pytest.raises(ValidationError):
        c.begin_rva_compose(OWNER, new_src, new_w, p["historical_final_progress"], **OPTIONS)


def test_internal_order_stream_mismatch_aborts_without_checkpoint_change(profiles):
    _, _, t, _, _ = start(profiles[0])
    prior = r.rva_r80_export(OWNER, t)
    ticket = r.rva_r80_begin_epoch(OWNER, t)
    r._sessions[t]._order_stream._epoch = 1
    with pytest.raises(ValidationError):
        r.rva_r80_order_bytes(OWNER, t, ticket)
    assert r.rva_r80_status(OWNER, t)["state"] == "aborted"
    assert r.rva_r80_export(OWNER, t) == prior
