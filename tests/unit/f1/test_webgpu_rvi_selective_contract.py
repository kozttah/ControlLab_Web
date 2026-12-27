"""P02 private selective descriptor, byte-accounting and ticket lifecycle."""

import hashlib
import importlib.util
import json
from pathlib import Path

import numpy as np
import pytest

from control_lab.core import optimal_webgpu_rvi_selective_session as p
from control_lab.core import optimal_webgpu_rvi_session as base
from control_lab.core.optimal_rust_contract import compile_expression_graph
from control_lab.diagnostics import CancelledError, ResourceLimitError, ValidationError
from control_lab.optimization.optimal_control.meshless_model import MeshlessModel


def fixture(profile, seed):
    # Use the prior accepted immutable DTO fixture; independently recompute
    # expected raw geometry/vector from model and compiler, not P02 output.
    source = Path(__file__).parents[1] / "f6" / "test_webgpu_rvi_reference.py"
    spec = importlib.util.spec_from_file_location("rvsp02_prior_fixture", source)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.fixture(profile, seed)


def raw(profile="ring", seed=0):
    return json.loads(json.dumps(fixture(profile, seed).to_dict()))


def params(seed=0):
    rng = np.random.default_rng(np.random.SeedSequence(seed).spawn(2)[0])
    out = []
    for a, b in ((6, 14), (14, 14), (14, 1)):
        out.extend((rng.normal(0, np.sqrt(2 / (a + b)), (a, b)).astype("<f4"), np.zeros(b, "<f4")))
    return tuple(out)


def limits():
    return dict(
        capacity=256,
        max_bytes=64 * 1024**2,
        max_buffer_size=128 * 1024**2,
        max_storage_binding=128 * 1024**2,
        max_workgroups=65535,
        max_invocations=64,
        max_workgroup_size_x=64,
        max_storage_buffers=6,
    )


def start(profile="ring", seed=0, ord=0, **changes):
    return p.begin_rvsp_session(
        "F7",
        raw(profile, seed),
        params(seed),
        snapshot_ordinal=ord,
        mode="mask_only",
        **(limits() | changes),
    )


def sha(a):
    return hashlib.sha256(a.tobytes(order="C")).hexdigest()


@pytest.mark.parametrize(
    "profile,k,ref,base_total,extra_device,extra_host,total",
    [
        ("ring", 79, 12502976, 56008432, 3803088, 2922352, 62733872),
        ("vant", 70, 12520576, 52486872, 3655488, 2921920, 59064280),
    ],
)
def test_exact_reservation(profile, k, ref, base_total, extra_device, extra_host, total):
    del profile
    config = dict(
        capacity=256,
        graph_nodes=k,
        profile="mobile",
        requested_cap=64 * 1024**2,
        reference_bytes=ref,
        max_buffer_size=128 * 1024**2,
        max_storage_binding=128 * 1024**2,
        max_workgroups=65535,
        max_invocations=64,
        max_workgroup_size_x=64,
        max_storage_buffers=6,
    )
    r = p.reserve_selective(**config)
    assert r.base_reservation.total_bytes == base_total
    assert r.extra_device_bytes == extra_device and r.extra_host_bytes == extra_host
    assert r.total_bytes == total
    assert dict(r.extra_explicit) == {
        "physics_hi_lo": 8 * (k + 46),
        "guard_metadata": 102400,
        "terminal_staging_delta": 102400,
    }
    assert r.staging_bytes == 131072
    assert r.ds_local_modeled == 4 * (k + 128) * 8 * 256
    assert p.reserve_selective(**(config | {"requested_cap": total})).total_bytes == total
    assert r.total_bytes < 64 * 1024**2
    for key, v in (
        ("requested_cap", 0),
        ("requested_cap", total - 1),
        ("max_storage_buffers", 5),
        ("max_invocations", 63),
        ("max_workgroup_size_x", 63),
        ("max_workgroups", 25),
        ("max_storage_binding", 102399),
        ("max_buffer_size", 131071),
    ):
        with pytest.raises(ResourceLimitError):
            p.reserve_selective(**(config | {key: v}))
    for key, v in (
        ("capacity", True),
        ("capacity", 255),
        ("graph_nodes", 256),
        ("profile", "desktop"),
        ("max_storage_buffers", 6.0),
        ("max_invocations", True),
        ("requested_cap", 2**100),
        ("reference_bytes", -1),
    ):
        with pytest.raises(ValidationError):
            p.reserve_selective(**(config | {key: v}))


@pytest.mark.parametrize("profile", ["ring", "vant"])
@pytest.mark.parametrize("seed", [0, 9, 17])
def test_physical_identity_and_layout(profile, seed):
    problem = fixture(profile, seed)
    model = MeshlessModel.from_problem(problem)
    ir = compile_expression_graph(
        problem.dynamics, [v.name for v in (*problem.states, *problem.actions)]
    )
    expected = np.array(
        [
            *(float(node["c"]) if node["opcode"] == 0 else 0.0 for node in ir["nodes"]),
            *model.state_lower,
            *model.state_upper,
            *model.target_lower,
            *model.target_upper,
            *((model.state_lower + model.state_upper) / 2),
            *((model.state_upper - model.state_lower) / 2),
            *model.action_lower,
            *model.action_upper,
            *problem.nominal_action,
            model.dt,
            0.5,
            1 / 3,
            1 / 6,
        ],
        dtype="<f8",
    )
    hi = expected.astype("<f4")
    lo = (expected - hi.astype("<f8")).astype("<f4")
    resid = expected - (hi.astype("<f8") + lo.astype("<f8"))
    token = start(profile, seed)
    try:
        d = p.rvsp_descriptor("F7", token)
        np.testing.assert_array_equal(d["physical_raw"], expected)
        np.testing.assert_array_equal(d["physics_hi_lo"], np.stack((hi, lo)))
        assert np.array_equal(d["physical_raw"].view("<u8"), expected.view("<u8"))
        assert np.array_equal(d["physics_residual"].view("<u8"), resid.view("<u8"))
        assert d["representation_residual_max"] == np.max(np.abs(resid))
        assert d["physics_hi_lo"].dtype == np.dtype("<f4")
        assert d["physical_raw"].dtype == np.dtype("<f8")
        np.testing.assert_array_equal(d["represented"], hi.astype("<f8"))
        assert d["represented"].tobytes(order="C") == hi.astype("<f8").tobytes(order="C")
        assert d["identity"]["physical_hash"] == sha(expected)
        assert d["identity"]["represented_hash"] == sha(hi.astype("<f8"))
        assert d["identity"]["residual_hash"] == sha(resid)
        assert d["identity"]["physical_hash"] != d["identity"]["represented_hash"]
        assert d["identity"]["mode"] == "mask_only" and d["identity"]["guard_threshold"] == 1e-4
        assert d["identity"]["scope"] == "private_selective_structural_unverified"
        assert d["identity"]["seed"] == seed and d["identity"]["profile"] == profile
        assert d["physics_hi_lo"].shape == (2, len(ir["nodes"]) + 46)
        layout = {name: (off, n) for name, off, n in d["physics_layout"]}
        assert layout["ir_constants"] == (0, len(ir["nodes"]))
        assert layout["quadrature"] == (len(ir["nodes"]) + 43, 3)
        assert layout["dt"] == (len(ir["nodes"]) + 42, 1)
        assert d["physics_binding"] == 4 and d["metadata_binding"] == 5
        assert d["metadata_words"] == 100 and d["terminal_words"] == 128
        assert dict(d["status_codes"])["unresolved"] == 4
        assert [x[0] for x in d["metadata_layout"]][-1] == "reserved_zero"
        for a, b in zip(d["model"]["params"], params(seed), strict=True):
            np.testing.assert_array_equal(a, b)
        for key, n in (("train", 1536), ("validation", 96), ("test", 1)):
            assert d["split"][key].shape == (n, 6)
            np.testing.assert_array_equal(
                d["split"][key], model.sample_splits(1536, 96, 1, seed)[key].astype("<f4")
            )
        for a in (
            d["physical_raw"],
            d["physics_hi_lo"],
            d["represented"],
            d["model"]["params"][0],
            d["split"]["train"],
        ):
            with pytest.raises(ValueError):
                a.setflags(write=True)
        with pytest.raises(ValidationError):
            p.rvsp_descriptor("F7", token)
    finally:
        p.rvsp_close("F7", token)


def test_descriptor_storage_and_metadata_detached():
    token = start()
    try:
        session = p._get("F7", token)
        descriptor = p.rvsp_descriptor("F7", token)

        def pairs(original, detached):
            if type(original) is dict:
                for key, value in original.items():
                    yield from pairs(value, detached[key])
            elif type(original) in (tuple, list):
                for value, copy in zip(original, detached, strict=True):
                    yield from pairs(value, copy)
            elif type(original) is np.ndarray:
                yield original, detached

        array_pairs = list(pairs(session._data, descriptor))
        assert len(array_pairs) > 10
        baseline = []
        for original, copy in array_pairs:
            assert not np.shares_memory(original, copy)
            assert original.base is not copy.base
            baseline.append((original, original.shape, original.dtype, original.tobytes()))
            with pytest.raises(ValueError):
                copy.setflags(write=True)

        for key in ("physical_raw", "represented", "physics_hi_lo"):
            copy = descriptor[key]
            original = session._data[key]
            assert type(copy.base) is np.ndarray
            # This was sufficient to mutate the internal backing metadata in V1.
            copy.base.shape = (1, copy.size)
            copy.base.dtype = np.dtype("u1")
            assert original.base.shape != copy.base.shape
            assert original.base.dtype != copy.base.dtype

        for original, shape, dtype, raw_bytes in baseline:
            assert original.shape == shape and original.dtype == dtype
            assert original.tobytes() == raw_bytes
        assert p.rvsp_status("F7", token)["state"] == "ready"
    finally:
        p.rvsp_close("F7", token)

    # The detached result is still readable after the owner closes the session.
    for original, copy in array_pairs:
        assert original.tobytes() == copy.tobytes()
        assert not copy.flags.writeable


def test_split_signed_zero_and_overflow():
    raw64 = np.array([-0.0, 0.0, 0.18, 1 / 3, 1e-50], dtype="<f8")
    hi_lo, resid, rep = p._split_physics(raw64)
    assert np.signbit(hi_lo[0, 0]) and not np.signbit(hi_lo[0, 1])
    assert np.signbit(rep[0]) and not np.signbit(rep[1])
    assert resid[-1] == raw64[-1]  # explicit residual, not false exactness
    with pytest.raises(ValidationError):
        p._split_physics(np.array([1e40], dtype="<f8"))
    with pytest.raises(ValidationError):
        p._split_physics(np.array([np.nan], dtype="<f8"))
    with pytest.raises(ValidationError):
        p._split_physics(np.array([1], dtype="<f4"))


def test_exact_bytes_snapshot_and_input_isolation():
    model_raw = raw()
    a = params()
    a[0][0, 0] = -0.0
    expected = tuple(x.copy() for x in a)
    packed = b"".join(x.tobytes(order="C") for x in a)
    restored = p.unpack_rvsp_params(packed)
    for x, y in zip(restored, a, strict=True):
        assert x.tobytes() == y.tobytes()
    with pytest.raises(ValidationError):
        p.unpack_rvsp_params(bytearray(packed))
    with pytest.raises(ValidationError):
        p.unpack_rvsp_params(packed[:-1])
    bad = np.frombuffer(packed, dtype="<f4").copy()
    bad[0] = np.inf
    with pytest.raises(ValidationError):
        p.unpack_rvsp_params(bad.tobytes())
    token = p.begin_rvsp_session(
        "F7", model_raw, a, snapshot_ordinal=0, mode="mask_only", **limits()
    )
    try:
        a[0][:] = 99
        model_raw["training"]["seed"] = 17
        d = p.rvsp_descriptor("F7", token)
        assert d["raw"]["training"]["seed"] == 0
        for x, y in zip(d["model"]["params"], expected, strict=True):
            assert x.tobytes() == y.tobytes()
    finally:
        p.rvsp_close("F7", token)


@pytest.mark.parametrize("ordinal", [0, 1, 2])
def test_complete_schedule_and_ticket_guard(ordinal):
    token = start(ord=ordinal)
    try:
        with pytest.raises(ValidationError):
            p.rvsp_begin_chunk("F7", token, "train", 0, 256)
        d = p.rvsp_descriptor("F7", token)
        assert d["identity"]["snapshot_ordinal"] == ordinal
        sequence = [("train", j, 256) for j in range(0, 1536, 256)]
        if ordinal < 2:
            sequence.append(("validation", 0, 96))
        for i, (split, offset, count) in enumerate(sequence):
            for args in (
                (split, offset, 1),
                (split, offset + 1, count),
                (split, float(offset), count),
            ):
                with pytest.raises(ValidationError):
                    p.rvsp_begin_chunk("F7", token, *args)
            t = p.rvsp_begin_chunk("F7", token, split, offset, count)
            assert t["generation"] == i + 1 and t["index"] == i
            for owner, tk, ticket in (
                ("foreign", token, t),
                ("F7", "0" * 64, t),
                ("F7", token, t | {"generation": True}),
                ("F7", token, t | {"offset": offset + 1}),
                ("F7", token, t | {"count": count - 1}),
            ):
                with pytest.raises(ValidationError):
                    p.rvsp_finish_chunk(owner, tk, ticket, {"completed": True, "rows": count})
            with pytest.raises(ValidationError):
                p.rvsp_begin_chunk("F7", token, split, offset, count)
            for obs in (
                {"completed": 1, "rows": count},
                {"completed": True, "rows": count - 1},
                {"completed": True, "rows": float(count)},
                {"completed": True, "rows": count, "gpu": True},
            ):
                with pytest.raises(ValidationError):
                    p.rvsp_finish_chunk("F7", token, t, obs)
            assert p.rvsp_status("F7", token)["completed_chunks"] == i
            receipt = p.rvsp_finish_chunk("F7", token, t, {"completed": True, "rows": count})
            assert receipt["completed_chunks"] == i + 1
            with pytest.raises(ValidationError):
                p.rvsp_finish_chunk("F7", token, t, {"completed": True, "rows": count})
        assert p.rvsp_status("F7", token) == dict(
            scope=p.SCOPE,
            state="complete",
            completed_chunks=len(sequence),
            planned_chunks=len(sequence),
            generation=len(sequence),
        )
        with pytest.raises(ValidationError):
            p.rvsp_begin_chunk("F7", token, "train", 0, 256)
    finally:
        p.rvsp_close("F7", token)


@pytest.mark.parametrize(
    "reason",
    [
        "cancelled",
        "device_lost",
        "timeout",
        "invalid_readback",
        "resource_limit",
        "numerically_uncertain",
    ],
)
def test_abort_no_partial_and_reopen(reason):
    token = start()
    try:
        d = p.rvsp_descriptor("F7", token)
        t = p.rvsp_begin_chunk("F7", token, "train", 0, 256)
        p.rvsp_finish_chunk("F7", token, t, {"completed": True, "rows": 256})
        pending = p.rvsp_begin_chunk("F7", token, "train", 256, 256)
        if reason == "cancelled":
            with pytest.raises(CancelledError):
                p.rvsp_abort("F7", token, pending, reason)
        else:
            p.rvsp_abort("F7", token, pending, reason)
        st = p.rvsp_status("F7", token)
        assert st["state"] == "aborted" and st["completed_chunks"] == 1
        with pytest.raises(ValidationError):
            p.rvsp_finish_chunk("F7", token, pending, {"completed": True, "rows": 256})
        with pytest.raises(ValidationError):
            p.rvsp_begin_chunk("F7", token, "train", 256, 256)
        with pytest.raises(ValidationError):
            start()
        assert d["identity"]["scope"] == p.SCOPE
    finally:
        p.rvsp_close("F7", token)
    with pytest.raises(ValidationError):
        p.rvsp_status("F7", token)
    other = start()
    try:
        assert other != token
        p.rvsp_descriptor("F7", other)
        t = p.rvsp_begin_chunk("F7", other, "train", 0, 256)
        with pytest.raises(ValidationError):
            p.rvsp_finish_chunk("F7", other, pending, {"completed": True, "rows": 256})
        p.rvsp_finish_chunk("F7", other, t, {"completed": True, "rows": 256})
    finally:
        p.rvsp_close("F7", other)


def test_legacy_overlap_and_preflight_invalid(monkeypatch):
    # Simulate a private legacy registry already live (out-of-band caller);
    # selective code must not mutate it, and cleanup still possible.
    sentinel = object()
    with monkeypatch.context() as patch:
        patch.setitem(base._sessions, "legacy", sentinel)
        with pytest.raises(ValidationError):
            start()
        assert base._sessions["legacy"] is sentinel
    token = start()
    try:
        with monkeypatch.context() as patch:
            patch.setitem(base._sessions, "legacy", sentinel)
            with pytest.raises(ValidationError):
                p.rvsp_descriptor("F7", token)
            p.rvsp_close("F7", token)
            token = None
            assert base._sessions["legacy"] is sentinel
    finally:
        if token is not None:
            p.rvsp_close("F7", token)
    for change in ({"capacity": 255}, {"max_bytes": 0}, {"max_storage_buffers": 5}):
        with pytest.raises((ValidationError, ResourceLimitError)):
            start(**change)
    a = params()
    invalid = [
        a[:-1],
        tuple(x.astype("<f8") for x in a),
        (np.asfortranarray(a[0]), *a[1:]),
        (np.full(a[0].shape, np.nan, dtype="<f4"), *a[1:]),
    ]
    for x in invalid:
        with pytest.raises(ValidationError):
            p.begin_rvsp_session("F7", raw(), x, snapshot_ordinal=0, mode="mask_only", **limits())
    for mode, ordinal in (("auto", 0), ("full_vjp", 0), ("mask_only", True), ("mask_only", 3)):
        with pytest.raises(ValidationError):
            p.begin_rvsp_session("F7", raw(), a, snapshot_ordinal=ordinal, mode=mode, **limits())
    malformed = raw()
    malformed["dt"] = 0.2
    with pytest.raises(ValidationError):
        p.begin_rvsp_session("F7", malformed, a, snapshot_ordinal=0, mode="mask_only", **limits())
    with pytest.raises(ValidationError):
        p.begin_rvsp_session(
            "F7", raw() | {"dt": float("nan")}, a, snapshot_ordinal=0, mode="mask_only", **limits()
        )
