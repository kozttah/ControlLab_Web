"""RVT01 structural tests; packed synthetic receipts are not native training evidence."""

from __future__ import annotations

import copy
import importlib.util
import json
import math
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pytest

from control_lab.core import optimal_webgpu_rvi_session as base
from control_lab.core import optimal_webgpu_rvi_selective_session as selective
from control_lab.core import optimal_webgpu_rvi_selective_train_session as r
from control_lab.core.rpc_meshless import budget
from control_lab.diagnostics import CancelledError, ResourceLimitError, ValidationError
from control_lab.optimization.optimal_control.meshless_model import MeshlessModel

F32, U32 = np.dtype("<f4"), np.dtype("<u4")
S, N, V, P = 1632, 1536, 96, 323
OWNER = "isolated-f7"


def _module(name):
    spec = importlib.util.spec_from_file_location(
        name, Path(__file__).parents[1] / "f6" / f"test_webgpu_rvi_{name}.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def problem(profile, seed):
    if profile == "q01":
        return _module("quality_reference").quality_fixture(seed, final=seed in (7, 23, 41))[0]
    return _module("reference").fixture(profile, seed)


def dto(profile, seed):
    return json.loads(json.dumps(problem(profile, seed).to_dict()))


def limits(profile, **changes):
    return (
        dict(
            capacity=256,
            max_bytes=(96 if profile == "q01" else 64) * 1024**2,
            max_buffer_size=128 * 1024**2,
            max_storage_binding=128 * 1024**2,
            max_workgroups=65535,
            max_invocations=64,
            max_workgroup_size_x=64,
            max_storage_buffers=8,
        )
        | changes
    )


def begin(profile="ring", seed=0, **changes):
    return r.begin_rvt_session(OWNER, dto(profile, seed), **limits(profile, **changes))


@pytest.fixture(autouse=True)
def isolated_registry():
    assert not r._sessions and not r._opening
    yield
    for token in tuple(r._sessions):
        r.rvt_close(OWNER, token)
    assert not r._sessions and not r._opening


def initial_reference(seed):
    rng = np.random.default_rng(np.random.SeedSequence(seed).spawn(2)[0])
    params = []
    for n, m in ((6, 14), (14, 14), (14, 1)):
        params.extend((rng.normal(0, np.sqrt(2 / (n + m)), (n, m)).astype(F32), np.zeros(m, F32)))
    return params, rng


def packed(ordinal, clock, *, nt=N, nv=V):
    # Synthetic passive checkpoint; varies target values each update to avoid plateau.
    network = np.arange(3 * P, dtype=F32) / np.float32(10_000)
    network[0] = -0.0
    network[P] = -0.0
    network[2 * P] = -0.0
    scores = np.ones(S, F32)
    masks = np.zeros(S, U32)
    scores[:nt] = np.float32(ordinal / 100)
    scores[N : N + nv] = np.float32(ordinal / 100)
    scores[0] = -0.0
    masks[:nt] = 1
    masks[N : N + nv] = 1
    out = network.tobytes() + scores.tobytes() + masks.tobytes() + np.array([clock], U32).tobytes()
    assert len(out) == 16_936
    return out


def digest_check(checkpoint):
    assert checkpoint["digest"] == base._digest(
        {k: v for k, v in checkpoint.items() if k != "digest"}
    )


@pytest.mark.parametrize(
    "profile,seed",
    [(p, s) for p in ("ring", "vant") for s in (0, 9, 17)]
    + [("q01", s) for s in (0, 9, 17, 7, 23, 41)],
)
def test_exact_roster_continuation(profile, seed):
    raw = dto(profile, seed)
    token = r.begin_rvt_session(OWNER, raw, **limits(profile))
    d = r.rvt_descriptor(OWNER, token)
    assert d["identity"]["profile"] == profile
    expected_updates = 40 if profile == "q01" else 2
    assert d["identity"]["updates"] == expected_updates
    assert d["identity"]["seed"] == seed
    assert d["identity"]["typed_hash"] == base._sha(
        base._canonical(problem(profile, seed).to_dict())
    )
    assert d["identity"]["raw_hash"] == base._sha(base._raw_bytes(raw))
    assert d["identity"]["scope"] == r.SCOPE
    assert "gpu" not in d["admission"]
    assert d["typed"]["profile"] == "mobile"
    params, rng = initial_reference(seed)
    exact_network = b"".join(x.tobytes() for x in params) + bytes(8 * P)
    assert r.rvt_network_bytes(OWNER, token) == exact_network
    splits = MeshlessModel.from_problem(problem(profile, seed)).sample_splits(N, V, 1, seed)
    assert r.rvt_split_bytes(OWNER, token) == b"".join(
        splits[k].astype(F32).tobytes() for k in ("train", "validation")
    )
    assert d["identity"]["split_hash"] == base._digest(
        {k: v.astype(F32) for k, v in splits.items()}
    )
    assert r.rvt_physics_bytes(OWNER, token) == d["physics_hi_lo"].tobytes()
    assert (
        d["physical_raw"].tobytes() == d["physics_hi_lo"][0].astype("<f8").tobytes()
        or np.max(abs(d["physics_residual"])) < 1e-10
    )
    digest_check(d["checkpoint"])
    reservation = d["reservation"]
    assert (
        reservation["total_bytes"]
        == {"ring": 67_003_184, "vant": 63_333_592, "q01": 71_437_752}[profile]
    )
    assert reservation["profile_cap"] == limits(profile)["max_bytes"]
    assert reservation["base_reservation"]["profile_cap"] == reservation["profile_cap"]
    assert reservation["pack_bytes"] == 16_936
    assert dict(reservation["extra_explicit"])["metadata_current"] == 652_800
    assert dict(reservation["extra_explicit"])["lane_witness"] == 58_752
    assert reservation["boundary_bytes"] <= 2 * 1024**2
    assert reservation["boundary_bytes"] * 41 <= 64 * 1024**2
    if profile == "q01":
        assert d["admission"]["public_status"] == "resource_limit"
        assert d["admission"]["estimated_work_units"] == 4_817_664
        assert d["admission"]["estimated_bytes"] == 12_430_976
        with pytest.raises(ResourceLimitError):
            budget(problem(profile, seed), critic_only=True)
    else:
        assert d["admission"]["public_status"] == "accepted"
    # Mutating returned descriptor and original DTO cannot affect held data.
    raw["states"][0]["name"] = "changed"
    d["identity"]["seed"] = 100
    d["model"]["params"][0].base.shape = (84,)
    d["physics_hi_lo"].base.shape = (2 * (reservation["graph_nodes"] + 46),)
    assert r.rvt_network_bytes(OWNER, token) == exact_network
    with pytest.raises(ValidationError):
        r.rvt_descriptor(OWNER, token)
    previous = r.rvt_export(OWNER, token)
    clock = 0
    for u in range(1, expected_updates + 1):
        ticket = r.rvt_begin_update(OWNER, token)
        assert (
            ticket["prior"] == previous["digest"] and ticket["generation"] == ticket["update"] == u
        )
        nt, nv = N if u % 2 else N - 3, V if u % 2 else V - 1
        p = r.rvt_permutation(OWNER, token, ticket, nt, nv, validation_unchanged=False)
        np.testing.assert_array_equal(p["indices"], rng.permutation(nt).astype(U32))
        # Fresh storage prevents mutation of pending permutation metadata.
        p["indices"].base.shape = (1, nt)
        clock += math.ceil(nt / 64)
        raw_le = packed(u, clock, nt=nt, nv=nv)
        current = r.rvt_commit(OWNER, token, ticket, raw_le, p["digest"])
        assert current["clock"] == clock
        assert current["update"] == u and len(current["history"]) == u
        assert current["history"][-1]["prior"] == previous["digest"]
        assert current["history"][-1]["snapshot_hash"] == base._digest(current["params"])
        digest_check(current)
        expected_network = raw_le[: 12 * P]
        assert r.rvt_network_bytes(OWNER, token) == expected_network
        assert np.signbit(current["params"][0][0, 0])
        assert np.signbit(current["moments"][0][0, 0])
        assert np.signbit(current["variances"][0][0, 0])
        assert np.signbit(current["targets"]["train"]["scores"][0])
        # Reflect mutation only in detached client array base, not the checkpoint.
        current["params"][0].base.shape = (84,)
        current["history"][-1]["clock"] = -1
        previous = r.rvt_export(OWNER, token)
        assert previous["history"][-1]["clock"] == clock
        with pytest.raises(ValidationError):
            r.rvt_commit(OWNER, token, ticket, raw_le, p["digest"])
    assert r.rvt_status(OWNER, token)["state"] == "complete"
    assert clock == expected_updates * 24
    with pytest.raises(ValidationError):
        r.rvt_begin_update(OWNER, token)
    r.rvt_close(OWNER, token)


@pytest.mark.parametrize(
    "profile,total", [("ring", 67_003_184), ("vant", 63_333_592), ("q01", 71_437_752)]
)
def test_exact_cap_and_no_sampling_on_refusal(profile, total):
    # Reserve before generating any points.
    with patch.object(
        MeshlessModel, "sample_splits", side_effect=AssertionError("allocation before cap")
    ):
        with pytest.raises(ResourceLimitError):
            begin(profile, max_bytes=total - 1)
        with pytest.raises(ResourceLimitError):
            begin(profile, max_bytes=0)
    token = begin(profile, max_bytes=total)
    assert r.rvt_descriptor(OWNER, token)["reservation"]["total_bytes"] == total


@pytest.mark.parametrize(
    "change",
    [
        {"max_storage_buffers": 7},
        {"max_workgroups": 66},
        {"max_invocations": 63},
        {"max_workgroup_size_x": 63},
        {"max_buffer_size": 1024},
        {"max_storage_binding": 1024},
        {"max_bytes": 64 * 1024**2 + 1},
    ],
)
def test_actual_device_cap_guards(change):
    with pytest.raises(ResourceLimitError):
        begin(**change)


@pytest.mark.parametrize(
    "change", [{"capacity": 128}, {"capacity": True}, {"max_bytes": True}, {"mode": "auto"}]
)
def test_wrong_types_and_mode(change):
    with pytest.raises(ValidationError):
        begin(**change)


def test_q01_not_mobile_admitted_and_roster_changes_refused():
    with pytest.raises(ResourceLimitError):
        begin("q01", max_bytes=64 * 1024**2)
    original = dto("q01", 7)
    for mutate in (
        lambda x: x["training"].update(seed=8),
        lambda x: x["training"].update(updates=39),
        lambda x: x.update(profile="desktop"),
        lambda x: x.update(dt=0.17),
        lambda x: x["test_battery"].update(initial_states=x["test_battery"]["initial_states"][:4]),
    ):
        other = copy.deepcopy(original)
        mutate(other)
        with pytest.raises(ValidationError):
            r.begin_rvt_session(OWNER, other, **limits("q01"))


def test_atomic_commit_and_forgery_rejections():
    token = begin()
    d = r.rvt_descriptor(OWNER, token)
    with pytest.raises(ValidationError):
        r.rvt_descriptor("foreign", token)
    with pytest.raises(ValidationError):
        begin()
    ticket = r.rvt_begin_update(OWNER, token)
    with pytest.raises(ValidationError):
        r.rvt_begin_update(OWNER, token)
    forged = copy.deepcopy(ticket)
    forged["generation"] = True
    for bad in (forged, {**ticket, "prior": "0" * 64}, {**ticket, "update": 2}):
        with pytest.raises(ValidationError):
            r.rvt_permutation(OWNER, token, bad, N, V, validation_unchanged=False)
    for active, validation, unchanged in [
        (True, V, False),
        (P, V, False),
        (N, 0, False),
        (N, V, True),
    ]:
        with pytest.raises(ValidationError):
            r.rvt_permutation(
                OWNER, token, ticket, active, validation, validation_unchanged=unchanged
            )
    p = r.rvt_permutation(OWNER, token, ticket, N, V, validation_unchanged=False)
    with pytest.raises(ValidationError):
        r.rvt_permutation(OWNER, token, ticket, N, V, validation_unchanged=False)
    good = packed(1, 24)

    def change_word(pos, word):
        a = np.frombuffer(good, U32).copy()
        a[pos] = word
        return a.tobytes()

    corruptions = [
        b"",
        bytearray(good),
        memoryview(good),
        good + b"x",
        change_word(0, 0x7FC00000),
        change_word(P, 0x7F800000),
        change_word(2 * P, 0xBF800000),
        change_word(3 * P + 1, 0x40000000),
        change_word(3 * P + S, 2),
        change_word(3 * P + S, 0),
        change_word(r.PACK_WORDS - 1, 25),
    ]
    for bad in corruptions:
        with pytest.raises(ValidationError):
            r.rvt_commit(OWNER, token, ticket, bad, p["digest"])
        assert r.rvt_export(OWNER, token)["digest"] == d["checkpoint"]["digest"]
    for bad_digest, completed in [(p["digest"], False), ("wrong", True), (p["digest"], 1)]:
        with pytest.raises(ValidationError):
            r.rvt_commit(OWNER, token, ticket, good, bad_digest, completed=completed)
    committed = r.rvt_commit(OWNER, token, ticket, good, p["digest"])
    assert committed["clock"] == 24
    assert r.rvt_export(OWNER, token)["digest"] == committed["digest"]


def test_plateau_no_partial_false_claim_or_clock_increment():
    token = begin()
    r.rvt_descriptor(OWNER, token)
    t1 = r.rvt_begin_update(OWNER, token)
    p1 = r.rvt_permutation(OWNER, token, t1, N, V, validation_unchanged=False)
    prior = r.rvt_commit(OWNER, token, t1, packed(1, 24), p1["digest"])
    t2 = r.rvt_begin_update(OWNER, token)
    assert (
        r.rvt_permutation(OWNER, token, t2, N, V, validation_unchanged=True)["status"]
        == "validation_stop_pending"
    )
    malformed = np.zeros(V, F32).tobytes() + np.ones(V, U32).tobytes()
    with pytest.raises(ValidationError):
        r.rvt_stop(OWNER, token, t2, malformed)
    validation = prior["targets"]["validation"]
    stop = r.rvt_stop(
        OWNER, token, t2, validation["scores"].tobytes() + validation["mask"].tobytes()
    )
    assert stop["checkpoint"]["digest"] == prior["digest"]
    assert r.rvt_status(OWNER, token)["clock"] == 24
    assert r.rvt_status(OWNER, token)["state"] == "stopped"


@pytest.mark.parametrize("reason", r._ABORT)
def test_abort_keeps_last_commit_and_cleanup(reason):
    token = begin()
    r.rvt_descriptor(OWNER, token)
    t = r.rvt_begin_update(OWNER, token)
    p = r.rvt_permutation(OWNER, token, t, N, V, validation_unchanged=False)
    prior = r.rvt_commit(OWNER, token, t, packed(1, 24), p["digest"])
    t2 = r.rvt_begin_update(OWNER, token)
    p2 = r.rvt_permutation(OWNER, token, t2, N, V, validation_unchanged=False)
    if reason == "cancelled":
        with pytest.raises(CancelledError):
            r.rvt_abort(OWNER, token, t2, reason)
    else:
        r.rvt_abort(OWNER, token, t2, reason)
    assert r.rvt_status(OWNER, token)["state"] == "aborted"
    assert r.rvt_export(OWNER, token)["digest"] == prior["digest"]
    with pytest.raises(ValidationError):
        r.rvt_commit(OWNER, token, t2, packed(2, 48), p2["digest"])
    r.rvt_close(OWNER, token)
    fresh = begin()
    assert r.rvt_descriptor(OWNER, fresh)["checkpoint"]["clock"] == 0


@pytest.mark.parametrize("module", [base, selective])
def test_legacy_registry_collision_never_mutated(module):
    sentinel = object()
    with patch.dict(module._sessions, {"legacy": sentinel}):
        with pytest.raises(ValidationError):
            begin()
        assert module._sessions["legacy"] is sentinel
    token = begin()
    r.rvt_descriptor(OWNER, token)
    t = r.rvt_begin_update(OWNER, token)
    with patch.dict(module._sessions, {"legacy": sentinel}):
        with pytest.raises(ValidationError):
            r.rvt_permutation(OWNER, token, t, N, V, validation_unchanged=False)
        # Cleanup remains available if another caller violated isolation.
        r.rvt_abort(OWNER, token, t, "device_lost")
        r.rvt_close(OWNER, token)
        assert module._sessions["legacy"] is sentinel
