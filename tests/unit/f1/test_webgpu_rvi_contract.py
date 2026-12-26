"""RVI02 private session/byte-accounting contract, no GPU execution or attestation."""

import copy
import math

import numpy as np
import pytest

import control_lab.core.optimal_webgpu_rvi_session as session

from control_lab.core.optimal_webgpu_rvi_session import (
    B,
    N,
    P,
    V,
    VERSION,
    SHAPES,
    reserve,
    begin_rvi_session,
    rvi_descriptor,
    rvi_begin_update,
    rvi_permutation,
    rvi_stop,
    rvi_commit,
    rvi_export,
    rvi_validate_import,
    rvi_abort,
    rvi_close,
)
from control_lab.diagnostics import CancelledError, ResourceLimitError, ValidationError


def problem(seed=0):
    return dict(
        version="1.0",
        mode="meshless",
        training_method="harmonic_vi",
        profile="mobile",
        use_gauss_newton=False,
        states=[dict(name=f"x{i}", lower=-1, upper=1) for i in range(6)],
        actions=[dict(name=f"u{i}", lower=-1, upper=1) for i in range(2)],
        dynamics=[
            f"-0.9*x{i}+0.25*x{(i - 1) % 6}-0.1*x{(i + 1) % 6}+0.05*sin(x{(i + 3) % 6})+0.32*u{i % 2}-0.08*u{(i + 1) % 2}"
            for i in range(6)
        ],
        dt=0.18,
        substeps=1,
        cost=None,
        nominal_action=[0, 0],
        target=dict(lower=[-0.3] * 6, upper=[0.3] * 6),
        critic_hidden_layers=[14, 14],
        actor_hidden_layers=[14, 14],
        training=dict(
            points=N,
            validation_points=V,
            batch_size=B,
            block_size=5,
            updates=2,
            warmup=0,
            seed=seed,
        ),
        test_battery=dict(
            arrival_timeout=28,
            post_contact_window=3,
            substeps=3,
            seed=1,
            initial_states=[
                [float(round(0.46 * np.sin((i + 1) * (k + 1)), 8)) for i in range(6)]
                for k in range(4)
            ],
        ),
    )


def limits():
    return dict(
        capacity=64,
        max_bytes=64 * 1024**2,
        max_buffer_size=128 * 1024**2,
        max_storage_binding=128 * 1024**2,
        max_workgroups=65535,
        max_invocations=64,
        max_workgroup_size_x=64,
        max_storage_buffers=4,
    )


@pytest.fixture
def opened():
    token = begin_rvi_session("f7", problem(), **limits())
    try:
        yield token
    finally:
        rvi_close("f7", token)


def test_reservation_precise_cap_and_device_bound():
    config = dict(
        capacity=64,
        graph_nodes=79,
        profile="mobile",
        requested_cap=64 * 1024**2,
        reference_bytes=12502976,
        max_buffer_size=128 * 1024**2,
        max_storage_binding=128 * 1024**2,
        max_workgroups=65535,
        max_invocations=64,
        max_workgroup_size_x=64,
        max_storage_buffers=4,
    )
    r = reserve(**config)
    # Independent hand-computed inventory for 64 rows/79 nodes.
    assert r.device_bytes == 3772176
    assert r.host_bytes == 15932960
    assert r.total_bytes == 32208112
    assert dict(r.gpu_buffers)["greedy_scratch"] == 180 * 64
    assert dict(r.gpu_buffers)["greedy_output"] == 112 * 64
    assert dict(r.gpu_buffers)["model"] == 4 * (79 + 366)
    assert reserve(**(config | {"requested_cap": r.total_bytes})).total_bytes == r.total_bytes
    for key, v in (
        ("requested_cap", r.total_bytes - 1),
        ("requested_cap", 0),
        ("max_storage_binding", 1294335),
        ("max_workgroups", 25),
        ("max_invocations", 63),
        ("max_workgroup_size_x", 63),
        ("max_storage_buffers", 3),
    ):
        with pytest.raises(ResourceLimitError):
            reserve(**(config | {key: v}))
    for key, v in (
        ("capacity", True),
        ("capacity", 2**100),
        ("graph_nodes", 257),
        ("reference_bytes", -1),
        ("max_workgroups", float("inf")),
        ("max_invocations", True),
        ("max_workgroup_size_x", 64.0),
        ("max_storage_buffers", 2**100),
    ):
        with pytest.raises(ValidationError):
            reserve(**(config | {key: v}))


def checkpoint(token, ticket, *, active=800, validation=40):
    p = rvi_export("f7", token)
    perm = rvi_permutation("f7", token, ticket, active, validation, validation_unchanged=False)
    tr = np.ones(N, "f4")
    tr[:active] = 0.5
    va = np.ones(V, "f4")
    va[:validation] = 0.4 + 0.01 * p["update"]
    tm = np.zeros(N, "u4")
    tm[:active] = 1
    vm = np.zeros(V, "u4")
    vm[:validation] = 1
    return dict(
        params=p["params"],
        moments=p["moments"],
        variances=p["variances"],
        train=dict(scores=tr, mask=tm),
        validation=dict(scores=va, mask=vm),
        clock=p["clock"] + math.ceil(active / B),
        completed=True,
        permutation_hash=perm["digest"],
    ), perm


def test_full_update_permutation_and_descriptor_immutability(opened):
    token = opened
    d = rvi_descriptor("f7", token)
    assert d["identity"]["version"] == VERSION and d["identity"]["precision"] == "fp32"
    assert d["split"]["train"].shape == (N, 6) and d["split"]["validation"].shape == (V, 6)
    assert d["identity"]["raw_hash"] != d["identity"]["typed_hash"]
    # Byte-backed arrays cannot become writeable, view shape edits not internal.
    for a in (d["split"]["train"], d["model"]["state_lower"], d["checkpoint"]["params"][0]):
        with pytest.raises(ValueError):
            a.setflags(write=True)
    d["model"]["state_lower"].shape = (2, 3)
    d["identity"]["seed"] = 99
    assert rvi_descriptor("f7", token)["model"]["state_lower"].shape == (6,)
    assert rvi_descriptor("f7", token)["identity"]["seed"] == 0
    rng = np.random.default_rng(np.random.SeedSequence(0).spawn(2)[0])
    for a, b in ((6, 14), (14, 14), (14, 1)):
        rng.normal(0, np.sqrt(2 / (a + b)), (a, b))
    last = rvi_export("f7", token)
    for j, active in enumerate((800, 801), 1):
        ticket = rvi_begin_update("f7", token)
        rr, perm = checkpoint(token, ticket, active=active)
        np.testing.assert_array_equal(perm["indices"], rng.permutation(active))
        assert last["digest"] == rvi_export("f7", token)["digest"]
        last = rvi_commit("f7", token, ticket, rr)
        rr["train"]["scores"][0] = 0.9
        assert last["targets"]["train"]["scores"][0] == 0.5
        assert last["update"] == j
        assert rvi_validate_import("f7", token, last)["digest"] == last["digest"]
        with pytest.raises(ValidationError):
            rvi_commit("f7", token, ticket, rr)
    with pytest.raises(ValidationError):
        rvi_begin_update("f7", token)


def test_atomic_failure_and_forged_receipt(opened):
    token = opened
    prior = rvi_export("f7", token)["digest"]
    ticket = rvi_begin_update("f7", token)
    rr, perm = checkpoint(token, ticket)
    for update in (
        {"completed": 1},
        {"clock": 13.0},
        {"clock": 14},
        {"permutation_hash": "0" * 64},
        {"executed_in_gpu": True},
        {"params": [np.zeros(sh, "f8") for sh in SHAPES]},
        {"variances": [-np.ones(sh, "f4") for sh in SHAPES]},
    ):
        with pytest.raises(ValidationError):
            rvi_commit("f7", token, ticket, rr | update)
        assert rvi_export("f7", token)["digest"] == prior
    for bad in (np.zeros(N, "f4"), np.full(N, 2, "u4"), np.zeros(N - 1, "u4")):
        with pytest.raises(ValidationError):
            rvi_commit(
                "f7", token, ticket, rr | {"train": {"scores": rr["train"]["scores"], "mask": bad}}
            )
    wrong = copy.deepcopy(rr)
    wrong["train"]["scores"][0] = np.nan
    with pytest.raises(ValidationError):
        rvi_commit("f7", token, ticket, wrong)
    wrong = copy.deepcopy(rr)
    wrong["train"]["scores"][-1] = 0.4
    with pytest.raises(ValidationError):
        rvi_commit("f7", token, ticket, wrong)
    with pytest.raises(ValidationError):
        rvi_permutation("f7", token, ticket, 800, 40, validation_unchanged=False)
    good = rvi_commit("f7", token, ticket, rr)
    forged = {**good, "clock": good["clock"] + 1}
    with pytest.raises(ValidationError):
        rvi_validate_import("f7", token, forged)
    with pytest.raises(ValidationError):
        rvi_validate_import("f7", token, {**good, "gpu": True})
    assert rvi_export("f7", token)["digest"] == good["digest"]


@pytest.mark.parametrize(
    "reason", ["cancelled", "device_lost", "timeout", "invalid_readback", "resource_limit"]
)
def test_abort_retains_last_valid_update(opened, reason):
    token = opened
    t = rvi_begin_update("f7", token)
    rr, _ = checkpoint(token, t)
    prior = rvi_commit("f7", token, t, rr)
    t = rvi_begin_update("f7", token)
    rr, _ = checkpoint(token, t)
    if reason == "cancelled":
        with pytest.raises(CancelledError):
            rvi_abort("f7", token, t, reason)
    else:
        rvi_abort("f7", token, t, reason)
    assert rvi_export("f7", token)["digest"] == prior["digest"]
    with pytest.raises(ValidationError):
        rvi_commit("f7", token, t, rr)
    with pytest.raises(ValidationError):
        rvi_begin_update("f7", token)


def test_identity_and_concurrent_guard(opened):
    token = opened
    t = rvi_begin_update("f7", token)
    for owner, tk, ticket in (
        ("other", token, t),
        ("f7", "wrong", t),
        ("f7", token, t | {"generation": True}),
        ("f7", token, t | {"generation": t["generation"] + 1}),
        ("f7", token, t | {"prior": "0" * 64}),
    ):
        with pytest.raises(ValidationError):
            rvi_permutation(owner, tk, ticket, 800, 40, validation_unchanged=False)
    with pytest.raises(ValidationError):
        begin_rvi_session("other", problem(), **limits())
    with pytest.raises(ValidationError):
        rvi_permutation("f7", token, t, True, 40, validation_unchanged=False)
    with pytest.raises(ValidationError):
        rvi_permutation("f7", token, t, P, 40, validation_unchanged=False)
    with pytest.raises(ValidationError):
        rvi_permutation("f7", token, t, 800, 0, validation_unchanged=False)


def test_type_scope_and_no_reuse_after_close():
    for key, value in (
        ("substeps", True),
        ("substeps", 1.0),
        ("training_method", "gpi"),
        ("use_gauss_newton", True),
        ("critic_hidden_layers", [14, 15]),
        ("dt", float("nan")),
        ("cost", {}),
    ):
        with pytest.raises(ValidationError):
            begin_rvi_session("f7", problem() | {key: value}, **limits())
    for value in (False, 1, 0.0, 0):
        with pytest.raises((ResourceLimitError, ValidationError)):
            begin_rvi_session("f7", problem(), **(limits() | {"max_bytes": value}))
    raw = problem()
    token = begin_rvi_session("f7", raw, **limits())
    d = rvi_descriptor("f7", token)
    raw["training"]["seed"] = 9
    assert rvi_descriptor("f7", token)["raw"]["training"]["seed"] == 0
    rvi_close("f7", token)
    with pytest.raises(ValidationError):
        rvi_export("f7", token)
    other = begin_rvi_session("f7", problem(), **limits())
    try:
        e = rvi_descriptor("f7", other)
        assert e["identity"]["split_hash"] == d["identity"]["split_hash"]
        assert other != token
        with pytest.raises(ValidationError):
            rvi_validate_import("f7", other, d["checkpoint"])
    finally:
        rvi_close("f7", other)


def test_commit_copy_failure_before_publish(opened, monkeypatch):
    token = opened
    ticket = rvi_begin_update("f7", token)
    rr, _ = checkpoint(token, ticket)
    prior = rvi_export("f7", token)
    real_copy = session._copy_tree

    def failed_copy(x):
        if type(x) is dict and x.get("update") == 1 and "params" in x:
            raise MemoryError("injected detached result failure")
        return real_copy(x)

    with monkeypatch.context() as patch:
        patch.setattr(session, "_copy_tree", failed_copy)
        with pytest.raises(MemoryError):
            rvi_commit("f7", token, ticket, rr)
    assert rvi_export("f7", token)["digest"] == prior["digest"]
    good = rvi_commit("f7", token, ticket, rr)
    assert good["update"] == 1 and good["clock"] == 13


def test_plateau_stops_before_permutation_and_retains_prior(opened):
    token = opened
    ticket = rvi_begin_update("f7", token)
    with pytest.raises(ValidationError):
        rvi_permutation("f7", token, ticket, 800, 40, validation_unchanged=True)
    rr, _ = checkpoint(token, ticket)
    prior = rvi_commit("f7", token, ticket, rr)
    ticket = rvi_begin_update("f7", token)
    with pytest.raises(ValidationError):
        rvi_permutation("f7", token, ticket, 800, 40, validation_unchanged=1)
    with pytest.raises(ValidationError):
        rvi_permutation("f7", token, ticket, 800, 39, validation_unchanged=True)
    with pytest.raises(ValidationError):
        rvi_permutation("f7", token, ticket, 0, 40, validation_unchanged=True)
    # A positive but underdetermined active count is allowed for an exact plateau:
    # the production method stops before the >P regression coverage guard.
    stop = rvi_permutation("f7", token, ticket, 1, 40, validation_unchanged=True)
    assert stop == {"status": "validation_stop_pending", "indices": None, "digest": None}
    with pytest.raises(ValidationError):
        rvi_permutation("f7", token, ticket, 800, 40, validation_unchanged=False)
    with pytest.raises(ValidationError):
        rvi_commit("f7", token, ticket, rr)
    wrong = copy.deepcopy(rr["validation"])
    wrong["scores"][0] = 0.6
    with pytest.raises(ValidationError):
        rvi_stop("f7", token, ticket, wrong)
    assert rvi_export("f7", token)["digest"] == prior["digest"]
    stop = rvi_stop("f7", token, ticket, rr["validation"])
    assert stop["status"] == "validation_target_tolerance"
    assert stop["checkpoint"]["digest"] == prior["digest"]
    with pytest.raises(ValidationError):
        rvi_begin_update("f7", token)


def test_false_plateau_flag_cannot_publish_post_plateau_update(opened):
    token = opened
    ticket = rvi_begin_update("f7", token)
    rr, _ = checkpoint(token, ticket)
    prior = rvi_commit("f7", token, ticket, rr)
    ticket = rvi_begin_update("f7", token)
    next_result, _ = checkpoint(token, ticket)
    next_result["validation"] = rr["validation"]
    with pytest.raises(ValidationError, match="validation_target_tolerance"):
        rvi_commit("f7", token, ticket, next_result)
    assert rvi_export("f7", token)["digest"] == prior["digest"]
    rvi_abort("f7", token, ticket, "invalid_readback")
