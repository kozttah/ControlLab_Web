"""Node Pyodide actual stock reference + structural F1 proof (no WebGPU)."""

from __future__ import annotations

import hashlib
import json
import struct
import sys

import numpy as np

from control_lab.core import optimal_webgpu_rva_compose_session as compose
from control_lab.core import optimal_webgpu_rva_session as actor
from control_lab.core import optimal_webgpu_rvi_selective_train_session as source
from control_lab.core import optimal_webgpu_rvi_session as base
from control_lab.core.meshless import MeshlessProblem
from control_lab.optimization.optimal_control.actor_loss_train import train_harmonic_vi
from control_lab.optimization.optimal_control.webgpu_rva_reference import actor_reference_inputs


LIMITS = dict(
    max_buffer_size=1 << 25,
    max_storage_binding=1 << 25,
    max_workgroups=65_535,
    max_invocations=256,
    max_workgroup_size_x=256,
    max_storage_buffers=8,
)
OWNER = "private-node-rva-portability"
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
    loss=0,
    noProposal=2,
    terminal=500,
    unguarded=1029,
    resolved=5,
    unresolved=0,
    disagreement=0,
)


def packet(network, start):
    # Synthetic all-zero structural proof only: no optimizer or device claim.
    stats = bytearray(64)
    for i, value in {0: 1534, 1: 1534, 2: start, 3: start, 5: 24, 7: 24}.items():
        struct.pack_into("<I", stats, i * 4, value)
    struct.pack_into("<f", stats, 40, 0.01)
    return network + bytes(4 * 338) + stats


def run(raw):
    assert sys.platform == "emscripten" and np.__version__ == "2.0.2"
    assert base._sha(base._canonical(raw)) == actor._RAW_SHA
    assert not actor._sessions and not compose._sessions and not source._sessions
    problem = MeshlessProblem.from_dict(raw)
    stock = train_harmonic_vi(problem, engine="python", critic_only=True)
    learned = stock["critic"]
    params = tuple(
        np.asarray(a, dtype="<f8", order="C")
        for pair in zip(learned["weights"], learned["biases"], strict=True)
        for a in pair
    )
    prepared = actor_reference_inputs(problem, params)
    identity = prepared["identity"]
    assert stock["vi_history"][-1]["final_critic_hash"] == identity["critic_hash"]
    assert identity["critic_hash"] == actor._CRITIC_SHA["pyodide"]
    assert identity["teacher64_hash"] == actor._TEACHER64_SHA["pyodide"]
    assert all(identity[k] == v for k, v in actor._COMMON_HASHES.items())
    critic_le = b"".join(a.tobytes() for a in params)
    # Actual F6 called by the unmodified F1 admission, not substituted.
    token = actor.begin_rva_session(OWNER, raw, critic_le, max_bytes=actor.PROFILE_CAP, **LIMITS)
    try:
        d = actor.rva_descriptor(OWNER, token)
        assert d["identity"]["critic_hash"] == identity["critic_hash"]
        assert d["identity"]["teacher64_hash"] == identity["teacher64_hash"]
        inp = actor.rva_input_bytes(OWNER, token)
        represented = prepared["represented"]
        assert all(inp[k] == represented[k].tobytes() for k in ("states", "actions", "scores"))
        assert all(
            inp[k] == b"".join(v.tobytes() for v in represented[k])
            for k in ("params", "moments", "variances")
        )
        net = b"".join(inp[k] for k in ("params", "moments", "variances"))
        for i in (1, 2):
            ticket = actor.rva_begin_epoch(OWNER, token)
            order = actor.rva_order_bytes(OWNER, token, ticket)
            assert order == prepared["orders"][i - 1].tobytes()
            assert hashlib.sha256(order).hexdigest() == ticket["order_sha256"]
            cp = actor.rva_commit(OWNER, token, ticket, packet(net, 0), ticket["order_sha256"])
            assert cp["epoch"] == i and cp["clock"] == 0
        assert actor.rva_status(OWNER, token)["state"] == "complete"
        assert actor.rva_export(OWNER, token)["network"] == net
    finally:
        actor.rva_close(OWNER, token)

    # Same actual stock snapshot, real RVT registry, synthetic source packs.
    p32 = b"".join(a.astype("<f4").tobytes() for a in params)
    network = p32 + bytes(compose.SOURCE_NETWORK_BYTES - len(p32))
    limits = dict(max_bytes=compose.PROFILE_CAP, **LIMITS)
    src = source.begin_rvt_session(OWNER, raw, capacity=256, **limits)
    ctoken = None
    try:
        source.rvt_descriptor(OWNER, src)
        mask = np.zeros(source.N + source.V, dtype="<u4")
        mask[prepared["active"]] = 1
        mask[source.N :] = 1
        scores = np.ones(source.N + source.V, dtype="<f4")
        scores[prepared["active"]] = represented["scores"]
        for i in range(1, 41):
            ticket = source.rvt_begin_update(OWNER, src)
            order = source.rvt_permutation(
                OWNER, src, ticket, compose.N, source.V, validation_unchanged=False
            )
            scores[source.N :] = np.float32(i / 100)
            pack = network + scores.tobytes() + mask.tobytes() + struct.pack("<I", 24 * i)
            source.rvt_commit(OWNER, src, ticket, pack, order["digest"])
        assert source.rvt_status(OWNER, src)["state"] == "complete"
        teacher = np.column_stack(
            (represented["states"], represented["actions"], represented["scores"])
        ).astype("<f4")
        witness = (
            teacher.tobytes()
            + prepared["active"].tobytes()
            + network
            + p32
            + struct.pack("<8I", *compose._STATUS)
        )
        assert len(witness) == 66560
        ctoken = compose.begin_rva_compose(OWNER, src, witness, PROGRESS, **limits)
        desc = compose.rva_compose_descriptor(OWNER, ctoken)
        payload = compose.rva_compose_input_bytes(OWNER, ctoken)
        assert (
            set(payload) == {"params", "moments", "variances"}
            and sum(map(len, payload.values())) == 4056
        )
        net = b"".join(payload[k] for k in ("params", "moments", "variances"))
        for i in (1, 2):
            ticket = compose.rva_compose_begin_epoch(OWNER, ctoken)
            order = compose.rva_compose_order_bytes(OWNER, ctoken, ticket)
            assert order == prepared["orders"][i - 1].tobytes()
            result = compose.rva_compose_commit(
                OWNER, ctoken, ticket, packet(net, 0), ticket["order_sha256"]
            )
            assert result["epoch"] == i and result["clock"] == 0
        pre = compose.rva_compose_status(OWNER, ctoken)
        assert pre["state"] == "awaiting_post_seal" and pre["committed"] == 1
        final = compose.rva_compose_finish(OWNER, ctoken, witness)
        assert final["epoch"] == 2 and final["clock"] == 0
        assert compose.rva_compose_export(OWNER, ctoken)["network"] == net
        assert source.rvt_status(OWNER, src)["state"] == "complete"
    finally:
        if ctoken is not None:
            compose.rva_compose_close(OWNER, ctoken)
        source.rvt_close(OWNER, src)
    assert not actor._sessions and not compose._sessions and not source._sessions
    return json.dumps(
        dict(
            scope="actual_stock_node_pyodide_structural_synthetic_packets_no_gpu",
            runtime=sys.platform,
            numpy=np.__version__,
            critic_hash=identity["critic_hash"],
            teacher64_hash=identity["teacher64_hash"],
            teacher32_hash=identity["teacher32_hash"],
            active_hash=identity["active_hash"],
            orders_hash=identity["orders_hash"],
            composed_teacher_hash=desc["identity"]["teacher_hash"],
            reserved=desc["reservation"]["total_bytes"],
            source_generation=40,
            structural_epochs=2,
            synthetic_clock=0,
            cleanup=True,
        ),
        allow_nan=False,
        sort_keys=True,
    )
