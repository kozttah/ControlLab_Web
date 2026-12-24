"""Focused private MP session lifecycle tests; CPU simulation not GPU evidence."""

from copy import deepcopy

import numpy as np
import pytest

from control_lab.core import optimal_webgpu_mp_session as mp
from control_lab.diagnostics import CancelledError, ValidationError
from control_lab.optimization.optimal_control.webgpu_mp_stage import simulate_fp32
from tests.unit.f6.test_webgpu_mp_science import _problem


@pytest.fixture
def active():
    problem = _problem().to_dict()
    token = mp.begin_mp_vi("owner", problem, 32 * 1024**2)
    try:
        yield token
    finally:
        mp.close_mp_vi("owner", token)


def test_exact_ticket_and_copies(active):
    a = mp.next_mp_vi("owner", active)
    assert a["status"] == "group"
    d = a["descriptor"]
    assert d is not None
    assert tuple(a["observation_shape"]) == (d["states"].shape[0], 28)
    r = simulate_fp32(d)
    saved = r.copy()
    d["states"].shape = (d["states"].size,)
    d["model"]["ir"]["nodes"].clear()
    b = mp.resume_mp_vi("owner", active, a["ticket"], r, submitted=True, readback=True)
    assert b["ticket"]["generation"] == a["ticket"]["generation"] + 1
    np.testing.assert_array_equal(r, saved)


def test_owner_and_stale_ticket(active):
    a = mp.next_mp_vi("owner", active)
    with pytest.raises(ValidationError):
        mp.resume_mp_vi("other", active, a["ticket"], None)
    b = mp.resume_mp_vi("owner", active, a["ticket"], None, reason="adapter_unavailable")
    assert b["status"] == "group"
    with pytest.raises(ValidationError):
        mp.resume_mp_vi("owner", active, a["ticket"], None)
    with pytest.raises(ValidationError):
        mp.next_mp_vi("owner", active)


@pytest.mark.parametrize(
    "fault", ["generation", "critic_hash", "stage", "block", "group_digest", "session"]
)
def test_identity_attack_closes(active, fault):
    a = mp.next_mp_vi("owner", active)
    ticket = deepcopy(a["ticket"])
    ticket[fault] = "forged"
    with pytest.raises(ValidationError):
        mp.resume_mp_vi("owner", active, ticket, None)
    with pytest.raises(ValidationError):
        mp.next_mp_vi("owner", active)


@pytest.mark.parametrize("fault", ["dtype", "shape", "marker", "flags", "nan", "untrusted"])
def test_invalid_observation_falls_back(active, fault):
    a = mp.next_mp_vi("owner", active)
    d = a["descriptor"]
    r = simulate_fp32(d).copy()
    if fault == "dtype":
        r = r.astype(np.float64)
    elif fault == "shape":
        r = r[:, :-1].copy()
    elif fault == "marker":
        r[0, 5] = 5
    elif fault == "flags":
        r[0, 3] = 0.5
    elif fault == "nan":
        r[0, 0] = np.nan
    b = mp.resume_mp_vi(
        "owner",
        active,
        a["ticket"],
        r,
        submitted=fault != "untrusted",
        readback=fault != "untrusted",
    )
    assert b["status"] == "group"
    s = mp._sessions[active]
    assert s.gpu_candidates == s.avoided == 0
    assert s.counts.group_replays > 0
    assert s.fallback_reasons == {"invalid_readback": 1}


def test_resource_limit():
    token = mp.begin_mp_vi("small", _problem().to_dict(), 100)
    try:
        a = mp.next_mp_vi("small", token)
        assert a["descriptor"] is None
        assert a["required_fallback"] == "resource_limit"
        b = mp.resume_mp_vi("small", token, a["ticket"], None, reason="resource_limit")
        assert b["status"] == "group"
        assert mp._sessions[token].gpu_candidates == 0
        assert mp._sessions[token].counts.group_replays > 0
    finally:
        mp.close_mp_vi("small", token)


def test_cancel_and_duplicate_next():
    cancelled = False
    token = mp.begin_mp_vi(
        "cancel", _problem().to_dict(), 32 * 1024**2, cancelled=lambda: cancelled
    )
    a = mp.next_mp_vi("cancel", token)
    cancelled = True
    with pytest.raises(CancelledError):
        mp.resume_mp_vi("cancel", token, a["ticket"], None)
    assert token not in mp._sessions
    mp.close_mp_vi("cancel", token)
    token = mp.begin_mp_vi("dup", _problem().to_dict(), 32 * 1024**2)
    mp.next_mp_vi("dup", token)
    with pytest.raises(ValidationError):
        mp.next_mp_vi("dup", token)
    assert token not in mp._sessions


@pytest.mark.parametrize(
    "changes",
    [
        {"use_gauss_newton": True},
        {"critic_hidden_layers": [13, 14]},
    ],
)
def test_unsupported_begin(changes):
    p = _problem().to_dict()
    p.update(changes)
    with pytest.raises(ValidationError):
        mp.begin_mp_vi("unsupported", p, 32 * 1024**2)
    assert not mp._sessions


def test_combined_cap(monkeypatch):
    from control_lab.core import rpc_meshless

    monkeypatch.setattr(
        rpc_meshless, "budget", lambda *a, **k: {"estimated_bytes": 256 * 1024**2 - 100}
    )
    token = mp.begin_mp_vi("cap", _problem().to_dict(), 32 * 1024**2)
    try:
        a = mp.next_mp_vi("cap", token)
        assert a["descriptor"] is None
        assert a["required_fallback"] == "resource_limit"
        assert mp._sessions[token].max_bytes == 100
    finally:
        mp.close_mp_vi("cap", token)


def test_cancel_callback_reentry():
    token = None
    calls = 0

    def check():
        nonlocal calls
        if token is not None:
            calls += 1
            with pytest.raises(ValidationError):
                mp.next_mp_vi("recursive", token)
        return False

    token = mp.begin_mp_vi("recursive", _problem().to_dict(), 32 * 1024**2, cancelled=check)
    try:
        a = mp.next_mp_vi("recursive", token)
        b = mp.resume_mp_vi("recursive", token, a["ticket"], None, reason="adapter_unavailable")
        assert b["status"] == "group" and calls > 0
    finally:
        mp.close_mp_vi("recursive", token)


def test_terminal_provenance_is_not_device_attestation():
    from control_lab.optimization.optimal_control.webgpu_mp_stage import MPCounts

    counts = MPCounts(proposed=10, observed=10, winner_replays=4, row_replays=3, group_replays=10)
    s = mp._Session("owner", iter(()), counts, None, 100)
    # Dummy closable generator used only for the private serialization test.
    s.driver = (x for x in ())
    s.submitted = 1
    s.reported_readbacks = 1
    s.readbacks = 1
    s.gpu_candidates = 10
    s.avoided = -7
    out = mp._terminal("fake-test", s, {})
    p = out["provenance"]
    assert p["hardware_execution_verified"] is False
    assert p["engine_effective"] is None
    assert p["reported_gpu_submissions"] == p["reported_gpu_readbacks"] == 1
    assert p["accepted_observation_candidates"] == 10
    assert p["net_avoided_f64_candidates"] == -7
    assert p["net_avoided_f64_candidates_in_observed_groups"] == -7


def test_begin_callback_reentry_and_failure():
    def reenter():
        with pytest.raises(ValidationError):
            mp.begin_mp_vi("inner", _problem().to_dict(), 1024**2)
        return False

    token = mp.begin_mp_vi("outer", _problem().to_dict(), 1024**2, cancelled=reenter)
    assert list(mp._sessions) == [token]
    mp.close_mp_vi("outer", token)

    def fail():
        raise RuntimeError("cancel callback")

    with pytest.raises(RuntimeError):
        mp.begin_mp_vi("outer", _problem().to_dict(), 1024**2, cancelled=fail)
    assert not mp._sessions and not mp._opening
    token = mp.begin_mp_vi("retry", _problem().to_dict(), 1024**2)
    mp.close_mp_vi("retry", token)


def test_readback_copy_resource_fallback(active, monkeypatch):
    a = mp.next_mp_vi("owner", active)
    r = simulate_fp32(a["descriptor"])
    original = mp._copy

    def fail_observation_copy(value):
        if value.shape == r.shape:
            raise MemoryError
        return original(value)

    monkeypatch.setattr(mp, "_copy", fail_observation_copy)
    b = mp.resume_mp_vi("owner", active, a["ticket"], r, submitted=True, readback=True)
    assert b["status"] == "group"
    s = mp._sessions[active]
    assert s.readbacks == 0 and s.reported_readbacks == 1
    assert s.fallback_reasons == {"resource_limit": 1}
    assert s.counts.group_replays > 0
