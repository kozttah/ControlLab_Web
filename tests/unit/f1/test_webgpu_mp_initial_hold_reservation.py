"""Private MP12 modeled capacity; no GPU, science or RSS claim."""

from copy import deepcopy
from pathlib import Path

import pytest

from control_lab.core import optimal_webgpu_mp_session as mp
from control_lab.core.meshless import MeshlessProblem
from control_lab.core.rpc_meshless import budget
from control_lab.diagnostics import CancelledError, ValidationError
from control_lab.optimization.optimal_control import actor_loss_train
from tests.unit.f6.test_webgpu_mp_science import _problem

MIB = 1024**2


def _frozen_vant_short():
    """Load the browser benchmark's frozen 6D case without importing Playwright."""
    import json

    root = Path(__file__).resolve().parents[3]
    p = json.loads(
        (root / "docs/audits/FASE_13_PERF_RUST.md")
        .read_text()
        .split("```json\n")[1]
        .split("```")[0]
    )
    p.update(training_method="harmonic_vi", use_gauss_newton=False)
    p["training"].update(updates=2, warmup=0, seed=0)
    return p


def raw6():
    p = _problem().to_dict()
    p.update(
        states=p["states"][:6],
        actions=p["actions"][:2],
        dynamics=[
            f"-0.15*x{i}+0.36*x{(i - 1) % 6}-0.18*x{(i + 1) % 6}+0.95*u{i % 2}" for i in range(6)
        ],
        target={"lower": [-0.16] * 6, "upper": [0.16] * 6},
        nominal_action=[0] * 2,
    )
    p["test_battery"]["initial_states"] = [v[:6] for v in p["test_battery"]["initial_states"]]
    return p


def test_reservation_exact_static_bound_and_limits():
    from control_lab.core.optimal_rust_contract import (
        compile_expression_graph,
        validate_expression_graph,
    )
    import json
    from control_lab.optimization.optimal_control.webgpu_initial_hold_cache import (
        INITIAL_HOLD_TRANSIENT_BUDGET,
    )

    p = MeshlessProblem.from_dict(raw6())
    ref = budget(p, critic_only=True)["estimated_bytes"]
    ir = validate_expression_graph(
        compile_expression_graph(p.dynamics, [v.name for v in (*p.states, *p.actions)])
    )
    graph = len(json.dumps(ir, sort_keys=True, separators=(",", ":"), allow_nan=False).encode())
    # Derive from shapes independently: 2,560 rows times 10 f32 entries,
    # vectors 40 and (84+14+196+14+14+1) parameters. Readback 14 f32/row.
    one = 8 * (4 * (2560 * 10 + 40 + 323) + graph + 2560 * 14 * 4 + 2560 * 32) + 4096
    scratch = 32 * 512 * 8 * 16 * 8
    transient = 2 * MIB
    assert INITIAL_HOLD_TRANSIENT_BUDGET == transient
    full = ref + 2 * 64 * MIB + 2 * one + scratch + 16 * MIB + 512 + transient
    expected = (256 * MIB - full) // 2
    assert expected > 0
    assert mp._hold_cache_reservation(p, ref, 256 * MIB, 64 * MIB, 256 * MIB) == expected
    assert mp._hold_cache_reservation(p, ref, 256 * MIB, 64 * MIB, 1) == 1
    assert mp._hold_cache_reservation(p, ref, full - 1, 64 * MIB, 256 * MIB) == 0
    assert mp._hold_cache_reservation(p, ref, full, 64 * MIB, 256 * MIB) == 0
    assert mp._hold_cache_reservation(p, ref, full + 1, 64 * MIB, 256 * MIB) == 0
    assert mp._hold_cache_reservation(p, ref, full + 2, 64 * MIB, 256 * MIB) == 1
    # Never spend the reserved bridge allowance on cache, even if clipping
    # the Python transport cap would otherwise appear to leave spare bytes.
    assert mp._hold_cache_reservation(p, ref, 256 * MIB, 256 * MIB, 256 * MIB) == 0


@pytest.fixture
def record_driver(monkeypatch):
    """Record only the private opt-in seam, then run the original driver."""
    calls = []
    original = actor_loss_train.harmonic_vi_mp_training

    def record(*args, **kwargs):
        calls.append(dict(kwargs))
        kwargs.pop("initial_hold_cache_bytes", None)
        return original(*args, **kwargs)

    monkeypatch.setattr(actor_loss_train, "harmonic_vi_mp_training", record)
    return calls


@pytest.mark.parametrize(
    "requested,caller",
    [
        (0, 64 * MIB),
        (1, 64 * MIB),
        (256 * MIB, 64 * MIB),
        (256 * MIB, 256 * MIB),
        (256 * MIB, 20),
        (0, 20),
    ],
)
def test_private_reservation_never_changes_transport_admission(requested, caller, record_driver):
    raw = raw6()
    p = MeshlessProblem.from_dict(raw)
    ref = budget(p, critic_only=True)["estimated_bytes"]
    expected = mp._hold_cache_reservation(p, ref, 256 * MIB, caller, requested)
    results = []
    for cap in (0, requested):
        token = mp.begin_mp_vi("owner", deepcopy(raw), caller, initial_hold_cache_bytes=cap)
        try:
            session = mp._sessions[token]
            assert session.max_bytes == min(caller, 256 * MIB - ref)
            assert session.initial_hold_cache_bytes == (expected if cap else 0)
            a = mp.next_mp_vi("owner", token)
            results.append(
                (a["estimated_transport_bytes"], a["required_fallback"], a["observation_shape"])
            )
            if cap and expected:
                assert record_driver[-1]["initial_hold_cache_bytes"] == expected
            else:
                assert "initial_hold_cache_bytes" not in record_driver[-1]
        finally:
            mp.close_mp_vi("owner", token)
    assert results[0] == results[1]
    assert not mp._sessions


def test_off_if_unsupported_profile_or_model_estimate_fails(record_driver, monkeypatch):
    for raw in (_problem().to_dict(), {**raw6(), "profile": "mobile"}):
        token = mp.begin_mp_vi("owner", raw, 64 * MIB, initial_hold_cache_bytes=MIB)
        try:
            assert mp._sessions[token].initial_hold_cache_bytes == 0
            assert "initial_hold_cache_bytes" not in record_driver[-1]
        finally:
            mp.close_mp_vi("owner", token)
    from control_lab.core import optimal_rust_contract

    def fail(*args):
        raise MemoryError()

    monkeypatch.setattr(optimal_rust_contract, "compile_expression_graph", fail)
    token = mp.begin_mp_vi("owner", raw6(), 64 * MIB, initial_hold_cache_bytes=MIB)
    try:
        assert mp._sessions[token].initial_hold_cache_bytes == 0
        assert "initial_hold_cache_bytes" not in record_driver[-1]
    finally:
        mp.close_mp_vi("owner", token)


@pytest.mark.parametrize("bad", [True, -1, 1.5, 256 * MIB + 1, "4096", None])
def test_bad_private_cache_request_refused_without_session(bad):
    with pytest.raises(ValidationError):
        mp.begin_mp_vi("owner", raw6(), 64 * MIB, initial_hold_cache_bytes=bad)
    assert not mp._sessions


def test_private_cap_owner_and_cancellation(record_driver):
    cancelled = False
    token = mp.begin_mp_vi(
        "owner", raw6(), 64 * MIB, cancelled=lambda: cancelled, initial_hold_cache_bytes=MIB
    )
    a = mp.next_mp_vi("owner", token)
    assert mp._sessions[token].initial_hold_cache_bytes == MIB
    with pytest.raises(ValidationError):
        mp.close_mp_vi("other", token)
    cancelled = True
    with pytest.raises(CancelledError):
        mp.resume_mp_vi("owner", token, a["ticket"], None)
    assert token not in mp._sessions
    token2 = mp.begin_mp_vi("owner", raw6(), 64 * MIB)
    try:
        assert mp._sessions[token2].initial_hold_cache_bytes == 0
    finally:
        mp.close_mp_vi("owner", token2)


def test_frozen_vant_all_descriptors_fit_static_worst_case(record_driver):
    """Witness real first, tail, and descent descriptor sizes, not GPU execution."""
    import json

    from control_lab.core.optimal_rust_contract import (
        compile_expression_graph,
        validate_expression_graph,
    )

    raw = _frozen_vant_short()
    p = MeshlessProblem.from_dict(raw)
    ir = validate_expression_graph(
        compile_expression_graph(p.dynamics, [v.name for v in (*p.states, *p.actions)])
    )
    graph = len(json.dumps(ir, sort_keys=True, separators=(",", ":"), allow_nan=False).encode())
    upper = 8 * (4 * (2560 * 10 + 40 + 323) + graph + 2560 * 14 * 4 + 2560 * 32) + 4096
    token = mp.begin_mp_vi("frozen", raw, 64 * MIB, initial_hold_cache_bytes=MIB)
    observed = {"initial": [], "descent": []}
    try:
        stage = mp.next_mp_vi("frozen", token)
        while stage["status"] == "group":
            assert stage["descriptor"] is not None
            assert 0 < stage["estimated_transport_bytes"] <= upper
            observed[stage["ticket"]["stage"]].append(stage["observation_shape"][0])
            stage = mp.resume_mp_vi(
                "frozen", token, stage["ticket"], None, reason="adapter_unavailable"
            )
        assert stage["status"] == "done"
        assert all(observed.values()) and len(observed["initial"]) > 1
        assert max(observed["initial"]) <= 2560
        assert max(observed["descent"]) <= 1536
        assert min(observed["initial"]) < max(observed["initial"])
        assert not mp._sessions
    finally:
        mp.close_mp_vi("frozen", token)


def test_private_session_uses_real_mp11_cache_and_preserves_transport_science():
    """Integration witness; MP11 is a prerequisite of this MP12 gate."""
    raw = _frozen_vant_short()
    outputs = []
    ledger = []
    for ask in (0, 256 * MIB):
        token = mp.begin_mp_vi("real", deepcopy(raw), 64 * MIB, initial_hold_cache_bytes=ask)
        session = mp._sessions[token]
        try:
            stage = mp.next_mp_vi("real", token)
            cache = session.counts._initial_hold_cache
            assert bool(cache) is bool(ask)
            if cache is not None:
                assert cache.cap == session.initial_hold_cache_bytes < ask
            rows = []
            while stage["status"] == "group":
                ticket = stage["ticket"]
                rows.append(
                    (
                        ticket["stage"],
                        ticket["critic_hash"],
                        ticket["group_digest"],
                        stage["estimated_transport_bytes"],
                        stage["required_fallback"],
                    )
                )
                stage = mp.resume_mp_vi("real", token, ticket, None, reason="adapter_unavailable")
                if cache is not None:
                    assert 0 <= cache.retained_bytes <= cache.peak_bytes <= cache.cap
            assert session.counts._initial_hold_cache is None and token not in mp._sessions
            if cache is not None:
                assert cache.hits > 0 and cache.skipped_rows > 0
                assert cache._closed and cache.retained_bytes == 0
            stage["result"].pop("training_seconds")
            ledger.append(rows)
            outputs.append(stage)
        finally:
            mp.close_mp_vi("real", token)
    assert ledger[0] == ledger[1]
    assert outputs[0] == outputs[1]


def test_real_mp11_cache_cancel_releases_ownership():
    cancelled = False
    token = mp.begin_mp_vi(
        "cancel", raw6(), 64 * MIB, cancelled=lambda: cancelled, initial_hold_cache_bytes=4 * MIB
    )
    session = mp._sessions[token]
    stage = mp.next_mp_vi("cancel", token)
    cache = session.counts._initial_hold_cache
    assert cache is not None
    stage = mp.resume_mp_vi("cancel", token, stage["ticket"], None, reason="adapter_unavailable")
    assert cache.retained_bytes > 0
    cancelled = True
    with pytest.raises(CancelledError):
        mp.resume_mp_vi("cancel", token, stage["ticket"], None)
    assert cache._closed and cache.retained_bytes == 0
    assert session.counts._initial_hold_cache is None
    assert token not in mp._sessions


def test_cache_request_cannot_come_from_problem_dto():
    p = raw6()
    p["initial_hold_cache_bytes"] = MIB
    with pytest.raises(ValidationError):
        mp.begin_mp_vi("serialized", p, 64 * MIB)
    assert not mp._sessions


@pytest.mark.parametrize(
    "invalid", [None, 0, -1, True, 1.25, 1, MIB, 2 * MIB + 1, 256 * MIB + 1, "64"]
)
def test_missing_or_invalid_transient_bound_disables_only_cache(
    invalid, monkeypatch, record_driver
):
    from control_lab.optimization.optimal_control import webgpu_initial_hold_cache as module

    monkeypatch.setattr(module, "INITIAL_HOLD_TRANSIENT_BUDGET", invalid)
    raw = raw6()
    ref = budget(MeshlessProblem.from_dict(raw), critic_only=True)["estimated_bytes"]
    token = mp.begin_mp_vi("off", raw, 64 * MIB, initial_hold_cache_bytes=256 * MIB)
    try:
        session = mp._sessions[token]
        assert session.initial_hold_cache_bytes == 0
        assert session.max_bytes == min(64 * MIB, 256 * MIB - ref)
        assert "initial_hold_cache_bytes" not in record_driver[-1]
        stage = mp.next_mp_vi("off", token)
        assert stage["descriptor"] is not None
    finally:
        mp.close_mp_vi("off", token)


def test_absent_mp11_transient_version_keeps_original_transport(record_driver, monkeypatch):
    from control_lab.optimization.optimal_control import webgpu_initial_hold_cache as module

    monkeypatch.delattr(module, "INITIAL_HOLD_TRANSIENT_BUDGET")
    raw = raw6()
    token = mp.begin_mp_vi("missing", raw, 64 * MIB, initial_hold_cache_bytes=256 * MIB)
    try:
        assert mp._sessions[token].initial_hold_cache_bytes == 0
        assert "initial_hold_cache_bytes" not in record_driver[-1]
        assert mp.next_mp_vi("missing", token)["descriptor"] is not None
    finally:
        mp.close_mp_vi("missing", token)


@pytest.mark.parametrize("bound", [0, None, False, 1, 2 * MIB + 1])
def test_mp11_preflight_refusal_disables_cache_before_driver(bound, monkeypatch, record_driver):
    from control_lab.optimization.optimal_control import webgpu_initial_hold_cache as module

    monkeypatch.setattr(module, "initial_hold_cache_transient_bytes", lambda *_: bound)
    token = mp.begin_mp_vi("decline", raw6(), 64 * MIB, initial_hold_cache_bytes=256 * MIB)
    try:
        assert mp._sessions[token].initial_hold_cache_bytes == 0
        assert "initial_hold_cache_bytes" not in record_driver[-1]
        assert mp.next_mp_vi("decline", token)["descriptor"] is not None
    finally:
        mp.close_mp_vi("decline", token)
