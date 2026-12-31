"""Structural C/RBC tests; packets are synthetic, not native training."""

import importlib.util
from pathlib import Path
import struct

import numpy as np
import pytest

from control_lab.core import optimal_webgpu_rva_c_session as c
from control_lab.core import optimal_webgpu_rva_actor_terms_session as rb
from control_lab.core import optimal_webgpu_rva_compose_session as compose
from control_lab.core import optimal_webgpu_rvi_selective_train_session as source
from control_lab.diagnostics import CancelledError, ResourceLimitError, ValidationError

spec = importlib.util.spec_from_file_location(
    "c_rb_fixture", Path(__file__).with_name("test_optimal_webgpu_rva_actor_terms_session.py")
)
assert spec and spec.loader
old = importlib.util.module_from_spec(spec)
spec.loader.exec_module(old)
profiles = old.profiles
OWNER, OPTIONS = old.OWNER, old.OPTIONS


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    assert not c._sessions and not source._sessions
    monkeypatch.setattr(compose, "_consumed_source_hash", None)
    yield
    for token in list(c._sessions):
        c.rva_c_close(OWNER, token)
    for token in list(source._sessions):
        source.rvt_close(OWNER, token)


def start(profile, mode, audit=False, **kwargs):
    src, witness = old.old.open_source(profile)
    p = profile[1]
    token = c.begin_rva_c(
        OWNER,
        src,
        witness,
        p["historical_final_progress"],
        seed=p["seed"],
        mode=mode,
        audit=audit,
        **kwargs,
        **OPTIONS,
    )
    desc = c.rva_c_descriptor(OWNER, token)
    data = c.rva_c_input_bytes(OWNER, token)
    assert set(data) == {"params", "moments", "variances"}
    return src, witness, token, desc, b"".join(data.values())


def packet(network, rows, clock, mode, zero=False):
    tail = rows % 64
    grad = np.zeros(c.P, dtype="<f4") if zero else np.full(c.P, 0.125, dtype="<f4")
    gr = grad.copy() if mode == "RBC" else np.zeros_like(grad)
    gb = gr.copy()
    gc = grad.copy()
    g = (gr + gb) + gc
    p = bytearray(c.PROGRESS_BYTES)
    ints = {
        0: rows,
        1: rows,
        2: clock + (0 if zero else 24),
        3: clock,
        5: 24,
        6: 0 if zero else 24,
        7: 24 if zero else 0,
        38: c.MODE_TAGS[mode],
        44: rows * 16,
        45: tail * 16,
        46: 1024,
        47: tail * 16,
        55: rows,
    }
    if mode == "RBC":
        ints.update({23: rows, 27: rows, 33: tail, 35: tail})

    def norm(x):
        return float(np.linalg.norm(x.astype("<f8")))

    loss = 0.25
    rl = bl = 0.125 if mode == "RBC" else 0
    floats = {
        8: rl + bl + loss,
        9: norm(g),
        10: 0.01,
        13: rl + bl + loss,
        14: norm(g),
        15: rl,
        16: norm(gr),
        17: bl,
        18: norm(gb),
        19: rl,
        20: norm(gr),
        21: bl,
        22: norm(gb),
        40: loss,
        41: norm(gc),
        42: loss,
        43: norm(gc),
    }
    for i, v in ints.items():
        struct.pack_into("<I", p, i * 4, v)
    for i, v in floats.items():
        struct.pack_into("<f", p, i * 4, v)
    return network + b"".join(x.tobytes() for x in (g, gr, gb, gc)) + p


@pytest.mark.parametrize("seed", (0, 9))
@pytest.mark.parametrize("mode", ("C", "RBC"))
@pytest.mark.parametrize("audit", (False, True))
def test_reserve(seed, mode, audit):
    plan = c.reserve_rva_c(seed=seed, mode=mode, audit=audit, **OPTIONS)
    phase_bytes = 8 if mode == "RBC" else 0
    assert (
        plan.total_bytes == (100406328 if audit else 80465592) + 480 * (seed == 9) + 6 * phase_bytes
    )
    inventory = dict(plan.actor_reservation.gpu_buffers)
    if mode == "RBC":
        assert (inventory["scorePhaseRB"], inventory["scorePhaseC"]) == (4, 4)
        assert tuple(inventory)[17:19] == ("scorePhaseRB", "scorePhaseC")
        base = c.reserve_rva_c(seed=seed, mode="C", audit=audit, **OPTIONS)
        base_inventory = dict(base.actor_reservation.gpu_buffers)
        assert {
            k: v for k, v in inventory.items() if k not in ("scorePhaseRB", "scorePhaseC")
        } == base_inventory
        assert plan.actor_reservation.device_bytes == base.actor_reservation.device_bytes + 8
        assert plan.actor_reservation.host_bytes == base.actor_reservation.host_bytes + 32
        assert plan.actor_reservation.total_bytes == base.actor_reservation.total_bytes + 48
    else:
        assert "scorePhaseRB" not in inventory and "scorePhaseC" not in inventory
    assert plan.actor_reservation.audit_disk_cap == (39881472 if audit else 0)
    for cap in (plan.total_bytes - 1, 0):
        with pytest.raises(ResourceLimitError):
            c.reserve_rva_c(seed=seed, mode=mode, audit=audit, **dict(OPTIONS, max_bytes=cap))
    assert (
        c.reserve_rva_c(
            seed=seed, mode=mode, audit=audit, **dict(OPTIONS, max_bytes=plan.total_bytes)
        ).total_bytes
        == plan.total_bytes
    )


def order(token):
    ticket = c.rva_c_begin_epoch(OWNER, token)
    c.rva_c_order_bytes(OWNER, token, ticket)
    return ticket


@pytest.mark.parametrize("seed", (0, 9))
@pytest.mark.parametrize("mode", ("C", "RBC"))
def test_epochs_and_seal(profiles, seed, mode):
    _, witness, token, desc, network = start(profiles[seed], mode, True)
    n = profiles[seed][1]["rows"]
    assert desc["identity"]["horizon"] == 16
    for i in range(2):
        ticket = order(token)
        p = packet(network, n, i * 24, mode)
        c.rva_c_commit(
            OWNER,
            token,
            ticket,
            p,
            ticket["order_sha256"],
            audit_sha256=tuple(f"{j:064x}" for j in range(12)),
        )
    assert c.rva_c_export(OWNER, token)["checkpoint"]["epoch"] == 1
    c.rva_c_finish(OWNER, token, witness)
    assert c.rva_c_export(OWNER, token)["checkpoint"]["epoch"] == 2


@pytest.mark.parametrize("word,value", ((44, 0), (45, 0), (47, 0), (51, 1), (55, 0)))
def test_invalid_visits_atomic(profiles, word, value):
    _, _, token, _, network = start(profiles[0], "C")
    ticket = order(token)
    p = bytearray(packet(network, 1534, 0, "C"))
    struct.pack_into("<I", p, 4 * (7 * c.P + word), value)
    with pytest.raises(ValidationError):
        c.rva_c_commit(OWNER, token, ticket, bytes(p), ticket["order_sha256"])
    assert c.rva_c_export(OWNER, token)["checkpoint"]["epoch"] == 0


def test_foreign_and_duplicate(profiles):
    src, witness, token, _, network = start(profiles[0], "C")
    with pytest.raises(ValidationError):
        c.rva_c_begin_epoch("foreign", token)
    with pytest.raises(ValidationError):
        rb.begin_rva_terms(
            OWNER,
            src,
            witness,
            profiles[0][1]["historical_final_progress"],
            seed=0,
            mode="RB",
            **OPTIONS,
        )
    ticket = order(token)
    p = packet(network, 1534, 0, "C", True)
    c.rva_c_commit(OWNER, token, ticket, p, ticket["order_sha256"])
    with pytest.raises(ValidationError):
        c.rva_c_commit(OWNER, token, ticket, p, ticket["order_sha256"])
    assert c.rva_c_export(OWNER, token)["checkpoint"]["clock"] == 0


@pytest.mark.parametrize("reason", ("device_lost", "cancelled"))
def test_abort_preserves_epoch(profiles, reason):
    _, _, token, _, network = start(profiles[0], "RBC")
    ticket = order(token)
    c.rva_c_commit(OWNER, token, ticket, packet(network, 1534, 0, "RBC"), ticket["order_sha256"])
    before = c.rva_c_export(OWNER, token)
    ticket = order(token)
    if reason == "cancelled":
        with pytest.raises(CancelledError):
            c.rva_c_abort(OWNER, token, ticket, reason)
    else:
        c.rva_c_abort(OWNER, token, ticket, reason)
    assert c.rva_c_export(OWNER, token) == before


def test_post_seal_and_source_close(profiles):
    src, witness, token, _, network = start(profiles[0], "RBC")
    ticket = order(token)
    c.rva_c_commit(OWNER, token, ticket, packet(network, 1534, 0, "RBC"), ticket["order_sha256"])
    before = c.rva_c_export(OWNER, token)
    ticket = order(token)
    c.rva_c_commit(OWNER, token, ticket, packet(network, 1534, 24, "RBC"), ticket["order_sha256"])
    source.rvt_close(OWNER, src)
    with pytest.raises(ValidationError):
        c.rva_c_finish(OWNER, token, witness)
    assert c.rva_c_export(OWNER, token) == before


@pytest.mark.parametrize(
    "kwargs",
    (
        {"seed": True},
        {"seed": 17},
        {"mode": "R"},
        {"audit": 1},
        {"max_storage_buffers": 1},
        {"max_buffer_size": 1},
        {"max_workgroups": 1},
    ),
)
def test_negative_admission(kwargs):
    with pytest.raises((ValidationError, ResourceLimitError)):
        c.reserve_rva_c(**dict(OPTIONS, seed=0, mode="RBC", audit=True) | kwargs)


@pytest.mark.parametrize("targets,visit_count", ((1534, 24544), (1, 24544), (1, 24529), (1, 24527)))
def test_origin_target_visit_bound_atomic(profiles, targets, visit_count):
    """Terminal origins contribute zero visits, horizon origins exactly H."""
    _, _, token, _, network = start(profiles[0], "C")
    ticket = order(token)
    c.rva_c_commit(OWNER, token, ticket, packet(network, 1534, 0, "C"), ticket["order_sha256"])
    before = c.rva_c_export(OWNER, token)
    ticket = order(token)
    forged = bytearray(packet(network, 1534, 24, "C"))
    for index, value in ((44, visit_count), (52, targets), (55, 1534 - targets)):
        struct.pack_into("<I", forged, 4 * (7 * c.P + index), value)
    with pytest.raises(ValidationError):
        c.rva_c_commit(OWNER, token, ticket, bytes(forged), ticket["order_sha256"])
    assert c.rva_c_export(OWNER, token) == before
    assert c.rva_c_status(OWNER, token)["state"] == "aborted"


def test_partial_origin_target_exact_visit_bound(profiles):
    _, witness, token, _, network = start(profiles[0], "C")
    for i in range(2):
        ticket = order(token)
        valid = bytearray(packet(network, 1534, i * 24, "C"))
        for index, value in ((44, 24528), (52, 1), (55, 1533)):
            struct.pack_into("<I", valid, 4 * (7 * c.P + index), value)
        c.rva_c_commit(OWNER, token, ticket, bytes(valid), ticket["order_sha256"])
    c.rva_c_finish(OWNER, token, witness)
    assert c.rva_c_export(OWNER, token)["checkpoint"]["clock"] == 48


def test_impossible_epoch_max_with_tail(profiles):
    _, _, token, _, network = start(profiles[0], "C")
    ticket = order(token)
    forged = bytearray(packet(network, 1534, 0, "C"))
    # Partial origin target; valid total in isolation, but an impossible
    # maximum with the actual tail and 23 full batches.
    for index, value in ((44, 24528), (46, 1023), (52, 1), (55, 1533)):
        struct.pack_into("<I", forged, 4 * (7 * c.P + index), value)
    with pytest.raises(ValidationError):
        c.rva_c_commit(OWNER, token, ticket, bytes(forged), ticket["order_sha256"])
    assert c.rva_c_export(OWNER, token)["checkpoint"]["clock"] == 0


@pytest.mark.parametrize(
    "visits,targets,accepted",
    (
        (123, 1480, False),
        (171, 1480, False),
        (172, 1480, True),
        (2251, 1300, True),
        (2252, 1300, False),
    ),
)
def test_simultaneous_extrema_with_fixed_tail(profiles, visits, targets, accepted):
    _, witness, token, _, network = start(profiles[0], "C")
    ticket = order(token)
    c.rva_c_commit(OWNER, token, ticket, packet(network, 1534, 0, "C"), ticket["order_sha256"])
    before = c.rva_c_export(OWNER, token)
    ticket = order(token)
    forged = bytearray(packet(network, 1534, 24, "C"))
    nonterm = 1534 - targets
    for i, v in (
        (44, visits),
        (45, 1),
        (46, 100),
        (47, 50),
        (48, nonterm),
        (52, targets),
        (53, nonterm),
        (55, 0),
    ):
        struct.pack_into("<I", forged, 4 * (7 * c.P + i), v)
    if accepted:
        c.rva_c_commit(OWNER, token, ticket, bytes(forged), ticket["order_sha256"])
        c.rva_c_finish(OWNER, token, witness)
        assert c.rva_c_export(OWNER, token)["checkpoint"]["clock"] == 48
    else:
        with pytest.raises(ValidationError):
            c.rva_c_commit(OWNER, token, ticket, bytes(forged), ticket["order_sha256"])
        assert c.rva_c_export(OWNER, token) == before


@pytest.mark.parametrize(
    "low,high,last,visits,accepted",
    (
        (1, 100, 1, 123, True),
        (1, 100, 100, 123, True),
        (1, 100, 1, 122, False),
        (1, 100, 100, 122, False),
        (100, 100, 100, 2400, True),
        (100, 100, 100, 2399, False),
    ),
)
def test_tail_attains_extrema(profiles, low, high, last, visits, accepted):
    _, _, token, _, network = start(profiles[0], "C")
    ticket = order(token)
    forged = bytearray(packet(network, 1534, 0, "C"))
    for i, v in (
        (44, visits),
        (45, low),
        (46, high),
        (47, last),
        (48, 234),
        (52, 1300),
        (53, 234),
        (55, 0),
    ):
        struct.pack_into("<I", forged, 4 * (7 * c.P + i), v)
    # For the low-count examples 54 nonterminal origins are enough and
    # satisfy the separate per-origin aggregate bounds.
    if visits < 234:
        for i, v in ((48, 54), (52, 1480), (53, 54)):
            struct.pack_into("<I", forged, 4 * (7 * c.P + i), v)
    if accepted:
        c.rva_c_commit(OWNER, token, ticket, bytes(forged), ticket["order_sha256"])
        assert c.rva_c_export(OWNER, token)["checkpoint"]["clock"] == 24
    else:
        with pytest.raises(ValidationError):
            c.rva_c_commit(OWNER, token, ticket, bytes(forged), ticket["order_sha256"])
        assert c.rva_c_export(OWNER, token)["checkpoint"]["clock"] == 0


@pytest.mark.parametrize("mode", ("C", "RBC"))
def test_full_lean_reservation(mode):
    old_plan = c.reserve_rva_c(seed=0, mode=mode, **OPTIONS)
    assert old_plan == c.reserve_rva_c(seed=0, mode=mode, epochs=2, **OPTIONS)
    plan = c.reserve_rva_c(seed=0, mode=mode, epochs=80, **OPTIONS)
    assert plan.history_reserve == 4 * 1024**2
    assert plan.total_bytes == old_plan.total_bytes + 2 * 1024**2
    assert plan.actor_reservation.gpu_buffers == old_plan.actor_reservation.gpu_buffers
    assert plan.epochs == plan.actor_reservation.epochs == 80
    assert (
        plan.actor_reservation.minibatch_attempts == plan.actor_reservation.max_adam_updates == 1920
    )
    assert plan.actor_reservation.audit_disk_cap == 0
    with pytest.raises(ResourceLimitError):
        c.reserve_rva_c(
            seed=0, mode=mode, epochs=80, **dict(OPTIONS, max_bytes=plan.total_bytes - 1)
        )


@pytest.mark.parametrize("epochs", (True, 0, 79, 81, 80.0))
def test_invalid_epoch_count(epochs):
    with pytest.raises(ValidationError):
        c.reserve_rva_c(seed=0, mode="C", epochs=epochs, **OPTIONS)


def test_full_audit_disallowed():
    with pytest.raises(ValidationError):
        c.reserve_rva_c(seed=0, mode="C", epochs=80, audit=True, **OPTIONS)


def test_full_lean_stages_final_epoch(profiles):
    """Exercise all tickets and accumulated clock without running native compute."""
    _, witness, token, desc, network = start(profiles[0], "RBC", epochs=80)
    identity = desc["identity"]
    assert identity["epochs"] == 80
    assert len(identity["order_sha256"]) == 80
    for i in range(80):
        ticket = order(token)
        assert ticket["epoch"] == i + 1
        assert ticket["order_sha256"] == identity["order_sha256"][i]
        p = packet(network, desc["identity"]["rows"], i * 24, "RBC")
        c.rva_c_commit(OWNER, token, ticket, p, ticket["order_sha256"])
    status = c.rva_c_status(OWNER, token)
    assert status["state"] == "awaiting_post_seal"
    assert status["trained_epochs"] == 80 and status["committed"] == 79
    assert c.rva_c_export(OWNER, token)["checkpoint"]["epoch"] == 79
    c.rva_c_finish(OWNER, token, witness)
    final = c.rva_c_export(OWNER, token)["checkpoint"]
    assert final["epoch"] == 80 and final["clock"] == 1920
    assert len(final["history"]) == 80
    assert c.rva_c_status(OWNER, token)["state"] == "complete"
    with pytest.raises(ValidationError):
        c.rva_c_begin_epoch(OWNER, token)
