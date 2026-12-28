"""RB admission and packet fixtures are structural only; no actual native claim."""

from __future__ import annotations

import hashlib
import importlib.util
from pathlib import Path
import struct

import numpy as np
import pytest

from control_lab.core import optimal_webgpu_rva_actor_terms_session as t
from control_lab.core import optimal_webgpu_rva_compose_session as c
from control_lab.core import optimal_webgpu_rva_r80_session as r
from control_lab.core import optimal_webgpu_rva_session as actor
from control_lab.core import optimal_webgpu_rvi_selective_train_session as source
from control_lab.core import optimal_webgpu_rvi_session as base
from control_lab.core.meshless import MeshlessProblem
from control_lab.diagnostics import CancelledError, ResourceLimitError, ValidationError
from control_lab.optimization.optimal_control import webgpu_rva_r80_reference as ref
from control_lab.optimization.optimal_control import webgpu_rva_rb_reference as oracle


def _load(path):
    spec = importlib.util.spec_from_file_location("rb_fixture_" + path.stem, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# Reuse the accepted structural complete-source fixture. This test does not
# generate native teacher labels or claim these synthetic packets are GPU work.
old = _load(Path(__file__).with_name("test_optimal_webgpu_rva_r80_session.py"))
OWNER = old.OWNER
OPTIONS = old.OPTIONS


@pytest.fixture(scope="module")
def profiles():
    q = _load(Path(__file__).parent.parent / "f6" / "test_webgpu_rvi_quality_reference.py")
    f = _load(Path(__file__).with_name("rva_historical_fixture.py"))
    result = {}
    for seed in (0, 9):
        problem, _ = q.quality_fixture(seed, final=False)
        raw = ref._bridge(problem.to_dict())
        p = ref.r80_profile(problem, raw=raw)
        active = f.historical()[2]["active"] if seed == 0 else np.arange(p["rows"], dtype="<u4")
        result[seed] = raw, p, active
    return result


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    assert not t._sessions and not r._sessions and not c._sessions and not source._sessions
    monkeypatch.setattr(c, "_consumed_source_hash", None)
    yield
    for token in list(t._sessions):
        t.rva_terms_close(OWNER, token)
    for token in list(r._sessions):
        r.rva_r80_close(OWNER, token)
    for token in list(c._sessions):
        c.rva_compose_close(OWNER, token)
    for token in list(source._sessions):
        source.rvt_close(OWNER, token)
    assert not t._sessions and not source._sessions and not c._opening


def _start(profile, mode="RB", *, audit=False):
    src, witness = old.open_source(profile)
    p = profile[1]
    token = t.begin_rva_terms(
        OWNER,
        src,
        witness,
        p["historical_final_progress"],
        seed=p["seed"],
        mode=mode,
        audit=audit,
        **OPTIONS,
    )
    desc = t.rva_terms_descriptor(OWNER, token)
    values = t.rva_terms_input_bytes(OWNER, token)
    assert set(values) == {"params", "moments", "variances"}
    assert sum(map(len, values.values())) == 4056
    return src, witness, token, desc, b"".join(values.values())


def _order(token):
    ticket = t.rva_terms_begin_epoch(OWNER, token)
    order = t.rva_terms_order_bytes(OWNER, token, ticket)
    assert hashlib.sha256(order).hexdigest() == ticket["order_sha256"]
    return ticket, order


def _packet(network, rows, clock, mode="RB", *, cancel_grad=False, zeros=False, updates=None):
    # Synthetic ABI witness with positive/zero/negative gaps and exact
    # count partitions, not an oracle or optimizer implementation.
    gr = np.zeros(t.P, dtype="<f4") if mode == "B" or zeros else np.full(t.P, 0.125, dtype="<f4")
    gb = (-gr if cancel_grad else np.full(t.P, 0 if zeros else 0.25, dtype="<f4")).copy()
    g = gr + gb
    nonzero = bool(np.any(g))
    if updates is None:
        updates = 24 if nonzero else 0
    tail = rows % 64
    norm, rn, bn = (float(np.float32(np.linalg.norm(x.astype("<f8")))) for x in (g, gr, gb))
    rl, bl = (0.0 if mode == "B" else 0.5), 0.125
    stats = bytearray(t.PROGRESS_BYTES)
    ints = {
        0: rows,
        1: rows,
        2: clock + updates,
        3: clock,
        5: 24,
        6: updates,
        7: 24 - updates,
        11: 0,
        23: rows - 3,
        24: 3,
        25: 3,
        26: 4,
        27: rows - 100,
        28: 50,
        29: 50,
        30: 10,
        31: 0,
        32: 55,
        33: tail - 1,
        34: 1,
        35: tail - 4,
        36: 2,
        37: 2,
        38: t.MODE_TAGS[mode],
        39: 0,
    }
    floats = {
        8: rl + bl,
        9: norm,
        10: 0.01,
        13: rl + bl,
        14: norm,
        15: rl,
        16: rn,
        17: bl,
        18: bn,
        19: rl,
        20: rn,
        21: bl,
        22: bn,
    }
    for i, v in ints.items():
        struct.pack_into("<I", stats, 4 * i, v)
    for i, v in floats.items():
        struct.pack_into("<f", stats, 4 * i, v)
    return network + g.tobytes() + gr.tobytes() + gb.tobytes() + stats


def _word(packet, index, value, fmt="I"):
    result = bytearray(packet)
    struct.pack_into("<" + fmt, result, 4 * (6 * t.P + index), value)
    return bytes(result)


@pytest.mark.parametrize("seed", (0, 9))
@pytest.mark.parametrize("mode", ("B", "RB"))
@pytest.mark.parametrize("audit", (False, True))
def test_frozen_reservations(seed, mode, audit):
    plan = t.reserve_rva_terms(seed=seed, mode=mode, audit=audit, **OPTIONS)
    n = 1534 + int(seed == 9)
    actor_bytes = 296292 + 40 * (n - 1534)
    witness = 1325184 + 672 * (n - 1534)
    assert (
        plan.rows == n and plan.actor_reservation.device_bytes == actor_bytes + 2 * witness * audit
    )
    assert plan.actor_reservation.audit_bytes == witness * audit
    assert plan.actor_reservation.audit_disk_cap == 2 * witness * audit
    assert plan.witness_bytes == 66560 + 40 * (n - 1534)
    assert plan.total_bytes == (
        (95816472 + 8544 * (n - 1534)) if audit else (79914264 + 480 * (n - 1534))
    )
    assert plan.actor_input_bytes == 4056 and plan.pack_bytes == 8272
    assert plan.actor_reservation.max_adam_updates == 48 and plan.epochs == 2
    assert {name for name, _ in plan.actor_reservation.gpu_buffers} == {
        "teacher",
        "permutation",
        "network",
        "rowGR",
        "rowGB",
        "rowStats",
        "reduced",
        "progress",
        "corrections",
        "pack",
        "packMap",
        "scoreInput",
        "scoreOut",
        "guardMeta",
        *({"audit", "auditMap"} if audit else set()),
    }
    assert (
        t.reserve_rva_terms(
            seed=seed, mode=mode, audit=audit, **{**OPTIONS, "max_bytes": plan.total_bytes}
        ).total_bytes
        == plan.total_bytes
    )
    with pytest.raises(ResourceLimitError):
        t.reserve_rva_terms(
            seed=seed, mode=mode, audit=audit, **{**OPTIONS, "max_bytes": plan.total_bytes - 1}
        )


@pytest.mark.parametrize("bad", ("R", "b", "C", "RBC", "D", "E", None, False, 1, [], {}))
def test_unfrozen_mode_refused(bad):
    with pytest.raises(ValidationError):
        t.reserve_rva_terms(seed=0, mode=bad, **OPTIONS)


@pytest.mark.parametrize("bad", (True, False, -1, 17, 23, "0", 0.0))
def test_unfrozen_seed_refused(bad):
    with pytest.raises(ValidationError):
        t.reserve_rva_terms(seed=bad, mode="B", **OPTIONS)


@pytest.mark.parametrize(
    "key,value",
    (
        ("max_buffer_size", 1325183),
        ("max_storage_binding", 1325183),
        ("max_workgroups", 32),
        ("max_invocations", 63),
        ("max_workgroup_size_x", 63),
        ("max_storage_buffers", 7),
        ("max_bytes", t.PROFILE_CAP + 1),
    ),
)
def test_device_or_profile_limits(key, value):
    with pytest.raises(ResourceLimitError):
        t.reserve_rva_terms(
            seed=0,
            mode="RB",
            audit=True,
            **{**OPTIONS, key: value},
        )


@pytest.mark.parametrize("seed,mode,audit", ((0, "B", False), (9, "RB", True)))
def test_exact_short_profile_and_staged_seal(profiles, seed, mode, audit):
    profile = profiles[seed]
    src, witness, token, desc, net = _start(profile, mode, audit=audit)
    identity = desc["identity"]
    assert identity["terms"] == tuple(mode) and identity["epochs"] == 2
    assert identity["weights"] == {"R": float(mode == "RB"), "B": 1.0, "C": 0.0, "D": 0.0, "E": 0.0}
    derived = oracle.rb_diagnostic_problem(MeshlessProblem.from_dict(profile[0]), mode)
    assert identity["diagnostic_dto_hash"] == base._digest(derived.to_dict())
    assert desc["pack_words"] == 2068 and desc["pack_bytes"] == 8272
    assert desc["audit_row_words"] == 168 and desc["audit_batch_words"] == 3066
    assert [offset for _, offset, _, _ in desc["pack_sections"]] == [i * 338 for i in range(6)]
    assert len(desc["progress_layout"]) == 40 and desc["progress_layout"][-2] == (
        "mode",
        2066,
        "<u4",
    )
    assert desc["input_layout"] == [[k, [338], "<f4"] for k in ("params", "moments", "variances")]
    stream = ref.R80OrderStream(seed)
    for i in range(2):
        ticket, order = _order(token)
        assert order == stream.next(i).tobytes()
        with pytest.raises(ValidationError):
            t.rva_terms_order_bytes(OWNER, token, ticket)
        cp = t.rva_terms_commit(
            OWNER,
            token,
            ticket,
            _packet(net, identity["rows"], i * 24, mode),
            ticket["order_sha256"],
            audit_sha256="a" * 64 if audit else None,
        )
        assert cp["epoch"] == i + 1 and cp["clock"] == 24 * (i + 1)
        assert cp["history"][-1]["mode"] == t.MODE_TAGS[mode]
    assert t.rva_terms_status(OWNER, token)["state"] == "awaiting_post_seal"
    assert t.rva_terms_export(OWNER, token)["checkpoint"]["epoch"] == 1
    assert t.rva_terms_finish(OWNER, token, witness)["epoch"] == 2
    assert (
        t.rva_terms_status(OWNER, token)["post_witness_sha256"]
        == hashlib.sha256(witness).hexdigest()
    )
    with pytest.raises(ValidationError):
        t.rva_terms_begin_epoch(OWNER, token)
    with pytest.raises(ValidationError):
        t.rva_terms_finish(OWNER, token, witness)


def test_b_rb_shared_lease_distinct_old_registries(profiles):
    src, witness, token, _, _ = _start(profiles[0])
    p = profiles[0][1]
    with pytest.raises(ValidationError):
        r.rva_r80_status(OWNER, token)
    with pytest.raises(ValidationError):
        c.rva_compose_status(OWNER, token)
    with pytest.raises(ValidationError):
        actor.rva_status(OWNER, token)
    for start, kwargs in (
        (r.begin_rva_r80, {"seed": 0}),
        (c.begin_rva_compose, {}),
        (t.begin_rva_terms, {"seed": 0, "mode": "B"}),
    ):
        with pytest.raises(ValidationError):
            start(OWNER, src, witness, p["historical_final_progress"], **kwargs, **OPTIONS)
    t.rva_terms_close(OWNER, token)
    with pytest.raises(ValidationError):
        t.begin_rva_terms(
            OWNER, src, witness, p["historical_final_progress"], seed=0, mode="RB", **OPTIONS
        )


@pytest.mark.parametrize("historical", ("R2", "R80"))
def test_old_claim_prevents_rb(profiles, historical):
    p = profiles[0][1]
    src, witness = old.open_source(profiles[0])
    if historical == "R2":
        token = c.begin_rva_compose(OWNER, src, witness, p["historical_final_progress"], **OPTIONS)
    else:
        token = r.begin_rva_r80(
            OWNER, src, witness, p["historical_final_progress"], seed=0, **OPTIONS
        )
    with pytest.raises(ValidationError):
        t.rva_terms_status(OWNER, token)
    with pytest.raises(ValidationError):
        t.begin_rva_terms(
            OWNER, src, witness, p["historical_final_progress"], seed=0, mode="RB", **OPTIONS
        )
    if historical == "R2":
        c.rva_compose_close(OWNER, token)
    else:
        r.rva_r80_close(OWNER, token)


def test_admission_or_foreign_does_not_consume_but_bad_witness_does(profiles):
    p = profiles[0][1]
    src, witness = old.open_source(profiles[0])
    kwargs = dict(seed=0, mode="B", **OPTIONS)
    with pytest.raises(ValidationError):
        t.begin_rva_terms("foreign", src, witness, p["historical_final_progress"], **kwargs)
    with pytest.raises(ResourceLimitError):
        t.begin_rva_terms(
            OWNER, src, witness, p["historical_final_progress"], **{**kwargs, "max_bytes": 1}
        )
    assert c._consumed_source_hash is None
    with pytest.raises(ValidationError):
        t.begin_rva_terms(OWNER, src, witness[:-1], p["historical_final_progress"], **kwargs)
    assert c._consumed_source_hash == hashlib.sha256(src.encode()).hexdigest()
    with pytest.raises(ValidationError):
        t.begin_rva_terms(OWNER, src, witness, p["historical_final_progress"], **kwargs)


def test_cancelled_combined_gradient_does_not_change_adam(profiles):
    _, witness, token, _, net = _start(profiles[0])
    ticket, _ = _order(token)
    packet = _packet(net, 1534, 0, cancel_grad=True)
    cp = t.rva_terms_commit(OWNER, token, ticket, packet, ticket["order_sha256"])
    row = cp["history"][-1]
    assert cp["clock"] == 0 and row["updates"] == 0 and row["skipped"] == 24
    assert row["r_gradient_norm"] > 0 and row["b_gradient_norm"] > 0
    assert row["gradient_norm"] == row["last_batch_norm"] == 0
    assert t.rva_terms_export(OWNER, token)["network"] == net
    ticket, _ = _order(token)
    t.rva_terms_commit(OWNER, token, ticket, packet, ticket["order_sha256"])
    assert t.rva_terms_finish(OWNER, token, witness)["clock"] == 0


@pytest.mark.parametrize("kind", ("foreign", "stale", "cancel", "loss", "source_close", "bad_seal"))
def test_atomic_prior_and_close(profiles, kind):
    src, witness, token, _, net = _start(profiles[9])
    ticket1, _ = _order(token)
    t.rva_terms_commit(OWNER, token, ticket1, _packet(net, 1535, 0), ticket1["order_sha256"])
    before = t.rva_terms_export(OWNER, token)
    ticket2, _ = _order(token)
    packet = _packet(net, 1535, 24)
    if kind == "foreign":
        with pytest.raises(ValidationError):
            t.rva_terms_commit("foreign", token, ticket2, packet, ticket2["order_sha256"])
        assert t.rva_terms_status(OWNER, token)["state"] == "active"
    elif kind == "stale":
        with pytest.raises(ValidationError):
            t.rva_terms_commit(OWNER, token, ticket1, packet, ticket1["order_sha256"])
        assert t.rva_terms_status(OWNER, token)["state"] == "active"
    elif kind == "cancel":
        with pytest.raises(CancelledError):
            t.rva_terms_abort(OWNER, token, ticket2, "cancelled")
    elif kind == "loss":
        t.rva_terms_abort(OWNER, token, ticket2, "device_lost")
    elif kind == "source_close":
        source.rvt_close(OWNER, src)
        assert t.rva_terms_status(OWNER, token)["state"] == "aborted"
    else:
        t.rva_terms_commit(OWNER, token, ticket2, packet, ticket2["order_sha256"])
        with pytest.raises(ValidationError):
            t.rva_terms_finish(OWNER, token, witness[:-1])
    assert t.rva_terms_export(OWNER, token) == before


@pytest.mark.parametrize(
    "index,value,fmt",
    (
        (0, 1535, "I"),
        (1, 1, "I"),
        (2, 23, "I"),
        (3, 2, "I"),
        (4, 1, "I"),
        (5, 23, "I"),
        (6, 22, "I"),
        (7, 1, "I"),
        (12, 1, "I"),
        (8, float("nan"), "f"),
        (9, -1.0, "f"),
        (10, 0.0, "f"),
        (11, 100000, "I"),
        (13, 2.0, "f"),
        (15, 5.0, "f"),
        (17, 2.0, "f"),
        (21, -0.1, "f"),
        (23, 1, "I"),
        (25, 1534, "I"),
        (27, 0, "I"),
        (30, 1534, "I"),
        (31, 1, "I"),
        (32, 0, "I"),
        (33, 1, "I"),
        (35, 1, "I"),
        (38, 1, "I"),
        (39, 1, "I"),
    ),
)
def test_stats_refuses_corrupt_word(index, value, fmt):
    plan = t.reserve_rva_terms(seed=0, mode="RB", **OPTIONS)
    good = _packet(bytes(12 * t.P), plan.rows, 0)
    array = np.frombuffer(good, dtype="<f4", count=6 * t.P)
    assert t._stats(good, 0, plan, array)["rows"] == 1534
    with pytest.raises(ValidationError):
        t._stats(_word(good, index, value, fmt), 0, plan, array)


@pytest.mark.parametrize(
    "kind", ("partial", "bad_mode", "bad_sum", "variance", "guard", "bad_audit")
)
def test_corrupted_current_packet_invalidates_owner(profiles, kind):
    _, _, token, _, net = _start(profiles[0], "B", audit=kind == "bad_audit")
    ticket, _ = _order(token)
    packet = _packet(net, 1534, 0, "B")
    completed = True
    if kind == "partial":
        completed = False
    elif kind == "bad_mode":
        packet = _word(packet, 38, 2)
    elif kind == "bad_sum":
        packet = bytearray(packet)
        struct.pack_into("<f", packet, 12 * t.P, 1.0)
        packet = bytes(packet)
    elif kind == "variance":
        packet = bytearray(packet)
        struct.pack_into("<f", packet, 8 * t.P, -1.0)
        packet = bytes(packet)
    elif kind == "guard":
        packet = _word(packet, 31, 1)
    before = t.rva_terms_export(OWNER, token)
    with pytest.raises(ValidationError):
        t.rva_terms_commit(
            OWNER, token, ticket, packet, ticket["order_sha256"], completed=completed
        )
    status = t.rva_terms_status(OWNER, token)
    assert status["state"] == "aborted" and t.rva_terms_export(OWNER, token) == before
    assert status["reason"] == ("numerically_uncertain" if kind == "guard" else "invalid_readback")


def test_absent_r_canonical_zero_and_all_invalid_last(profiles):
    _, _, token, _, net = _start(profiles[0], "B")
    ticket, _ = _order(token)
    packet = bytearray(_packet(net, 1534, 0, "B"))
    struct.pack_into("<I", packet, 16 * t.P, 0x80000000)  # -0 absent R forbidden
    with pytest.raises(ValidationError):
        t.rva_terms_commit(OWNER, token, ticket, bytes(packet), ticket["order_sha256"])


def test_all_zero_epoch_cannot_change_params_moments_or_variances(profiles):
    _, _, token, _, net = _start(profiles[0])
    ticket, _ = _order(token)
    altered = bytearray(net)
    struct.pack_into("<f", altered, 4 * t.P, 0.125)
    with pytest.raises(ValidationError):
        t.rva_terms_commit(
            OWNER,
            token,
            ticket,
            _packet(bytes(altered), 1534, 0, zeros=True),
            ticket["order_sha256"],
        )
    assert t.rva_terms_export(OWNER, token)["network"] == net


@pytest.mark.parametrize("branch", ("all_invalid_tail", "zero_positive_tail", "all_no_nonterminal"))
def test_b_gradient_branch_contradictions(branch):
    plan = t.reserve_rva_terms(seed=0, mode="B", **OPTIONS)
    packet = _packet(bytes(12 * t.P), 1534, 0, "B")
    tail = plan.rows % 64
    if branch == "all_invalid_tail":
        for i, value in (
            (23, 1534 - tail),
            (24, tail),
            (33, 0),
            (34, tail),
            (35, tail - 2),
            (37, 0),
        ):
            packet = _word(packet, i, value)
    elif branch == "zero_positive_tail":
        packet = _word(packet, 27, 1534 - 50 - (tail - 2))
        packet = _word(packet, 29, tail - 2)
        packet = _word(packet, 35, 0)
        packet = _word(packet, 37, tail - 2)
        packet = _word(packet, 21, 0.0, "f")
        packet = _word(packet, 13, 0.0, "f")
    else:
        packet = _word(packet, 25, 0)
        packet = _word(packet, 26, 1534 - 3)
        packet = _word(packet, 30, 0)
    with pytest.raises(ValidationError, match="hinge/invalid"):
        t._stats(packet, 0, plan, np.frombuffer(packet, dtype="<f4", count=6 * t.P))


def test_b_invalid_loss_allowed_when_gradient_zero():
    # Invalid rows keep the hinge value in the full denominator, not a new
    # mask. A positive hinge on an all-invalid epoch can be nonzero loss.
    plan = t.reserve_rva_terms(seed=0, mode="B", **OPTIONS)
    packet = _packet(bytes(12 * t.P), 1534, 0, "B", zeros=True)
    for i, value in (
        (23, 0),
        (24, 1534),
        (25, 0),
        (26, 0),
        (27, 1484),
        (29, 0),
        (30, 0),
        (33, 0),
        (34, 62),
        (35, 60),
        (37, 0),
    ):
        packet = _word(packet, i, value)
    stats = t._stats(packet, 0, plan, np.frombuffer(packet, dtype="<f4", count=6 * t.P))
    assert stats["b_value"] > 0 and stats["b_gradient_norm"] == 0 and stats["clock"] == 0


@pytest.mark.parametrize("case", ("wrong_order", "not_issued", "bad_buffer", "unresolved_overflow"))
def test_reject_untrusted_packet_after_valid_ticket(profiles, case):
    _, _, token, _, net = _start(profiles[0])
    ticket = t.rva_terms_begin_epoch(OWNER, token)
    if case != "not_issued":
        t.rva_terms_order_bytes(OWNER, token, ticket)
    packet = _packet(net, 1534, 0)
    digest = ticket["order_sha256"]
    if case == "wrong_order":
        digest = "b" * 64
    elif case == "bad_buffer":
        packet = bytearray(packet)
    elif case == "unresolved_overflow":
        packet = _word(packet, 31, 1535)
    with pytest.raises(ValidationError):
        t.rva_terms_commit(OWNER, token, ticket, packet, digest)
    status = t.rva_terms_status(OWNER, token)
    assert status["committed"] == 0 and status["reason"] == "invalid_readback"


def test_source_close_reopen_cannot_reuse_lease(profiles):
    src, _, token, _, _ = _start(profiles[0])
    t.rva_terms_close(OWNER, token)
    source.rvt_close(OWNER, src)
    src2, witness2 = old.open_source(profiles[0])
    assert src2 != src
    with pytest.raises(ValidationError):
        t.begin_rva_terms(
            OWNER,
            src2,
            witness2,
            profiles[0][1]["historical_final_progress"],
            seed=0,
            mode="B",
            **OPTIONS,
        )


@pytest.mark.parametrize(
    "contradiction", ("negative_invalid", "positive_terminal_origin", "mean_bound")
)
def test_impossible_gap_metrics(contradiction):
    plan = t.reserve_rva_terms(seed=0, mode="B", **OPTIONS)
    packet = _packet(bytes(12 * t.P), 1534, 0, "B", zeros=True)
    if contradiction == "negative_invalid":
        # q_invalid=1 and q_teacher<=1 exclude negative gaps.
        for i, value in ((23, 0), (24, 1534), (25, 0), (26, 0), (30, 0), (33, 0), (34, 62)):
            packet = _word(packet, i, value)
    elif contradiction == "positive_terminal_origin":
        for i, value in ((25, 1534 - 3 - 4), (30, 0)):
            packet = _word(packet, i, value)
    else:
        # A single positive contribution <=1 cannot produce mean .125.
        for i, value in ((27, 1), (28, 1533), (29, 0), (32, 1533), (35, 1), (36, 61), (37, 0)):
            packet = _word(packet, i, value)
    with pytest.raises(ValidationError):
        t._stats(packet, 0, plan, np.frombuffer(packet, dtype="<f4", count=6 * t.P))


def test_combined_cancellation_retains_nonzero_prior_moments(profiles):
    _, witness, token, _, initial = _start(profiles[0])
    ticket, _ = _order(token)
    # A structural first epoch with actual nonzero m/v. The F1 contract
    # checks continuity, not the computed Adam step (F9 owns that oracle).
    first_network = bytearray(initial)
    struct.pack_into("<f", first_network, 4 * t.P, 0.25)
    struct.pack_into("<f", first_network, 8 * t.P, 0.5)
    first_network = bytes(first_network)
    first = t.rva_terms_commit(
        OWNER, token, ticket, _packet(first_network, 1534, 0), ticket["order_sha256"]
    )
    assert first["clock"] == 24
    ticket, _ = _order(token)
    final = t.rva_terms_commit(
        OWNER,
        token,
        ticket,
        _packet(first_network, 1534, 24, cancel_grad=True),
        ticket["order_sha256"],
    )
    assert final["clock"] == 24 and final["history"][-1]["updates"] == 0
    assert final["moments_sha256"] == first["moments_sha256"]
    assert final["variances_sha256"] == first["variances_sha256"]
    assert t.rva_terms_finish(OWNER, token, witness)["network_sha256"] == first["network_sha256"]
