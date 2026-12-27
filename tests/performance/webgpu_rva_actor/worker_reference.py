"""Independent stock Q01 preparation inside the actual pinned Pyodide worker."""

from __future__ import annotations

import base64
import hashlib
import json
import struct
from dataclasses import replace
from unittest.mock import patch

import numpy as np

from _rva_f9_numeric import GateError, need, sha, verify_epoch

from control_lab.core.meshless import MeshlessProblem
from control_lab.core.actor_loss import ActorLossStage, LossWeights
from control_lab.optimization.optimal_control import actor_loss_train as stock
from control_lab.optimization.optimal_control.harmonic_vi import vi_targets
from control_lab.optimization.optimal_control.meshless_gpi import (
    Network,
    _network_from_weights,
)
from control_lab.optimization.optimal_control.meshless_model import MeshlessModel
from control_lab.optimization.optimal_control.reverse_objective import (
    adjoint_problem_score,
)
from control_lab.optimization.optimal_control.webgpu_rvt_physical_reference import (
    run_cpu_benchmark,
)
from control_lab.core import optimal_webgpu_rva_session as contract

RAW = "e16f4fa97618341e1da4e98820ca220e9aa555c820f8266c07db62323d92759e"
CRITIC = "b2c8e2ced530ac5085e3fc5cab179c333e688d657efd62e56b768e9619635210"
EXPECTED = {
    "teacher64_hash": "850a5e925c99eab8ee151adec63d6d2e076162264a627c2c29801e2b0d07290a",
    "teacher32_hash": "353efcf17c447a5b2f95f902e83e2065b6a4f195848fccd025b3c4fd03196344",
    "orders_hash": "c8944dcb72ce5558b7f1c32c749f24000d9ead0adcd0bd2951714b5a6e0588ff",
    "initial64_hash": "991d253d6b084d28e14b0f2e3f17572d5f56d22ce15af1b20dc07d11b34ee5f4",
    "initial32_hash": "f730369b47092aa89976dac744c4055f65e7bff281f3071796e16b916ae7c681",
    "active_hash": "ee08f07c3063e0970bc88927dc6f967279ab5cac0a5a15ab5ba8a6c5a213668c",
}
_reference = None


def canonical(v):
    return json.dumps(
        v, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode()


def digest(v):
    """Independent reimplementation of the frozen recursive byte digest."""
    h = hashlib.sha256()

    def write(a):
        if type(a) is np.ndarray:
            h.update(canonical({"array": a.dtype.str, "shape": a.shape}))
            h.update(a.tobytes(order="C"))
        elif type(a) is dict:
            h.update(b"{")
            for key in sorted(a):
                h.update(canonical(key))
                write(a[key])
            h.update(b"}")
        elif type(a) in (tuple, list):
            h.update(b"[")
            for item in a:
                write(item)
            h.update(b"]")
        else:
            h.update(canonical(a))
            h.update(b";")

    write(v)
    return h.hexdigest()


def encode(b):
    return base64.b64encode(b).decode("ascii")


def decode(s):
    return base64.b64decode(s, validate=True)


def j(v):
    return json.dumps(v, allow_nan=False, separators=(",", ":"))


def prepare(raw_json):
    global _reference
    need(_reference is None, "ref_reinit")
    raw = json.loads(raw_json)
    need(hashlib.sha256(canonical(raw)).hexdigest() == RAW, "bridge_raw_identity")
    problem = MeshlessProblem.from_dict(raw)
    # Existing F9-accepted reference actual Python critic, no training reduction.
    trained = run_cpu_benchmark(raw, RAW, engine="python")
    receipt = trained["receipt"]
    need(
        receipt["checkpoint_sha"] == CRITIC
        and (
            receipt["actual_updates"],
            receipt["clock"],
            receipt["actual_teachers"],
            receipt["origins"],
            receipt["candidates"],
        )
        == (40, 960, 81, 66816, 469422),
        "stock_critic_counts",
    )
    params = tuple(np.asarray(v, dtype="<f8", order="C") for v in trained["params"])
    h = hashlib.sha256(b"ControlLab frozen harmonic critic v1\0")
    h.update(struct.pack("<Q", len(params)))
    for a in params:
        h.update(struct.pack("<Q", a.ndim))
        for d in a.shape:
            h.update(struct.pack("<Q", d))
        h.update(a.tobytes())
    need(h.hexdigest() == CRITIC, "stock_critic_independent_hash")
    model = MeshlessModel.from_problem(problem)
    split = model.sample_splits(1536, 96, 1, 0)

    def objective(weights):
        network = _network_from_weights(
            problem, model, "critic", {"weights": weights[::2], "biases": weights[1::2]}
        )
        return adjoint_problem_score(problem, model, network, batched=True, cancel=lambda: False)

    teacher = vi_targets(
        split["train"],
        model.action_lower,
        model.action_upper,
        np.asarray(problem.nominal_action),
        params,
        objective,
        evaluation_budget=1536 * 9,
        cancel_check=lambda: False,
    )
    need(
        teacher.critic_hash == CRITIC and teacher.evaluations == 10782,
        "fresh_stock_teacher",
    )
    active = np.flatnonzero(teacher.admissible).astype("<u4")
    need(active.shape == (1534,), "stock_teacher_active")
    data = {
        "states": np.ascontiguousarray(model.normalize_state(split["train"][active]), dtype="<f8"),
        "actions": np.ascontiguousarray(
            model.normalize_action(teacher.actions[active]), dtype="<f8"
        ),
        "scores": np.ascontiguousarray(teacher.scores[active], dtype="<f8"),
    }
    f32 = {k: v.astype("<f4") for k, v in data.items()}
    rng = np.random.default_rng(np.random.SeedSequence(0).spawn(2)[1])
    actor = []
    sizes = (6, 14, 14, 2)
    for a, b in zip(sizes[:-1], sizes[1:], strict=True):
        actor.extend((rng.normal(0, np.sqrt(2 / (a + b)), (a, b)), np.zeros(b)))
    p32 = tuple(v.astype("<f4") for v in actor)
    orders = np.stack([rng.permutation(1534) for _ in range(2)]).astype("<u4")
    evidence = dict(
        teacher64_hash=digest(data),
        teacher32_hash=digest(f32),
        orders_hash=digest(orders),
        initial64_hash=digest(actor),
        initial32_hash=digest(p32),
        active_hash=digest(active),
    )
    need(evidence == EXPECTED, "independent_actor_input_identity")
    initial = b"".join(a.tobytes() for a in p32)
    network = initial + bytes(2 * len(initial))
    critic = b"".join(a.tobytes() for a in params)
    # Actual stock actor reference, explicit actor-only policy. No quality
    # claim from short R2, no critic enumeration or alternate policy.
    critic_weights = {
        "weights": [v.tolist() for v in params[::2]],
        "biases": [v.tolist() for v in params[1::2]],
    }
    derived = replace(
        problem,
        test_battery=replace(problem.test_battery, action_selection="actor"),
        actor_loss=replace(
            problem.actor_loss,
            pretrain=ActorLossStage(2, LossWeights(1, 0, 0, 0, 0)),
            refinement=ActorLossStage(0, LossWeights(0, 0, 0, 0, 0)),
        ),
    )
    ticks = []
    last = []
    old = Network.apply_gradients

    def observe(net, grad):
        need(net.actor and any(np.any(g) for g in grad), "stock_actor_update")
        result = old(net, grad)
        ticks.append(net.t)
        if net.t == 48:
            last.extend(v.copy() for v in (*net.params, *net.m, *net.v))
        return result

    with patch.object(Network, "apply_gradients", observe):
        actor_stock = stock.train_harmonic_vi(
            derived, critic_weights=critic_weights, engine="python"
        )
    need(
        ticks == list(range(1, 49)) and len(last) == 18 and actor_stock["status"] == "completed",
        "stock_actor_clock",
    )
    need(
        actor_stock["vi_history"][0]["critic_hash"] == CRITIC,
        "stock_actor_no_critic_retrain",
    )
    final64 = np.concatenate([a.ravel() for a in last])
    _reference = {
        "raw": raw,
        "data": data,
        "f32": f32,
        "orders": orders,
        "critic": critic,
        "network": network,
        "initial": initial,
        "final64": final64,
    }
    return j(
        {
            "identity": evidence,
            "critic_hash": CRITIC,
            "critic_work": [40, 960, 81, 66816, 469422],
            "actor_clock": 48,
            "teacher_rows": [1536, 1534, 10782],
            "diagnostic_status": actor_stock["diagnostic"]["status"],
            "stock_loss": [h["terms"]["R"]["value"] for h in actor_stock["history"]],
            "stock_norm": [h["terms"]["R"]["gradient_norm"] for h in actor_stock["history"]],
            "initial_network_sha": sha(network),
            "initial_p_sha": sha(initial),
            "teacher_upload_sha": sha(
                np.concatenate((f32["states"], f32["actions"], f32["scores"][:, None]), axis=1)
                .astype("<f4")
                .tobytes()
            ),
            "order_sha": [sha(a.tobytes()) for a in orders],
        }
    )


def py_begin(owner, limits_json, cap, audited):
    limits = json.loads(limits_json)
    return contract.begin_rva_session(
        owner,
        _reference["raw"],
        _reference["critic"],
        max_bytes=cap,
        audit=audited,
        **limits,
    )


def py_descriptor(owner, token):
    return j(contract.rva_descriptor(owner, token))


def py_inputs(owner, token):
    payload = contract.rva_input_bytes(owner, token)
    need(
        payload["params"] + payload["moments"] + payload["variances"] == _reference["network"],
        "actual_initial_input_bytes",
    )
    for key in ("states", "actions", "scores"):
        need(
            payload[key] == _reference["f32"][key].tobytes(order="C"),
            "actual_teacher_input_bytes",
        )
    return j({k: encode(v) for k, v in payload.items()})


def py_epoch(owner, token):
    return j(contract.rva_begin_epoch(owner, token))


def py_order(owner, token, ticket_json):
    t = json.loads(ticket_json)
    order = contract.rva_order_bytes(owner, token, t)
    need(
        order == _reference["orders"][t["epoch"] - 1].tobytes(order="C"),
        "actual_order_bytes",
    )
    return encode(order)


def py_commit(owner, token, ticket_json, pack64, audit64):
    t = json.loads(ticket_json)
    pack = decode(pack64)
    previous = contract.rva_export(owner, token)["network"]
    scientific = None
    ah = None
    if audit64:
        actual = decode(audit64)
        try:
            scientific = verify_epoch(
                _reference["data"]["states"],
                _reference["data"]["actions"],
                _reference["data"]["scores"],
                _reference["orders"][t["epoch"] - 1],
                previous,
                pack,
                actual,
                epoch=t["epoch"],
            )
        except GateError as err:
            return j({"science_failure": str(err), "metrics": err.metrics})
        ah = sha(actual)
    commit = contract.rva_commit(owner, token, t, pack, t["order_sha256"], audit_sha256=ah)
    need(
        commit["epoch"] == t["epoch"] and commit["clock"] == t["epoch"] * 24,
        "actual_f1_commit",
    )
    need(
        commit["history"][-1]["pack_sha256"] == sha(pack)
        and commit["history"][-1]["audit_sha256"] == ah,
        "f1_witness_link",
    )
    exported = contract.rva_export(owner, token)
    need(
        exported["network"] == pack[: 12 * 338] and exported["checkpoint"] == commit,
        "f1_export_commit",
    )
    status = contract.rva_status(owner, token)
    need(
        status["committed"] == t["epoch"] and status["clock"] == t["epoch"] * 24,
        "f1_status",
    )
    drift = None
    if t["epoch"] == 2:
        drift = float(
            np.max(
                abs(
                    np.frombuffer(exported["network"], dtype="<f4").astype("<f8")
                    - _reference["final64"]
                )
            )
        )
    return j(
        dict(
            commit={k: commit[k] for k in ("epoch", "clock", "network_sha256", "digest")},
            pack_sha256=sha(pack),
            audit_sha256=ah,
            scientific=scientific,
            drift=drift,
        )
    )


def py_abort(owner, token, ticket_json, reason):
    from control_lab.diagnostics import CancelledError

    t = json.loads(ticket_json)
    try:
        contract.rva_abort(owner, token, t, reason)
    except CancelledError:
        need(reason == "cancelled", "abort_reason")
    export = contract.rva_export(owner, token)
    status = contract.rva_status(owner, token)
    need(
        status["state"] == "aborted" and status["reason"] == reason,
        "actual_abort_state",
    )
    return j(
        dict(
            epoch=export["checkpoint"]["epoch"],
            clock=export["checkpoint"]["clock"],
            digest=export["checkpoint"]["digest"],
            network_sha=sha(export["network"]),
            reason=status["reason"],
        )
    )


def py_status(owner, token):
    return j(contract.rva_status(owner, token))


def py_close(owner, token):
    contract.rva_close(owner, token)
    return py_empty()


def py_empty():
    return not contract._sessions and not contract._opening and contract._other_registries_idle()


def py_ticket_negatives(owner, token, ticket_json):
    from control_lab.diagnostics import ValidationError

    ticket = json.loads(ticket_json)
    prior = contract.rva_status(owner, token)
    exported = contract.rva_export(owner, token)
    stale = {**ticket, "generation": ticket["generation"] - 1}
    attempts = (
        ("stale", lambda: contract.rva_order_bytes(owner, token, stale)),
        ("foreign", lambda: contract.rva_order_bytes(owner + "-foreign", token, ticket)),
        (
            "parallel",
            lambda: contract.begin_rva_session(
                owner + "-parallel",
                _reference["raw"],
                _reference["critic"],
                max_bytes=16 * 1024**2,
                max_buffer_size=2**25,
                max_storage_binding=2**25,
                max_workgroups=65535,
                max_invocations=256,
                max_workgroup_size_x=256,
                max_storage_buffers=8,
            ),
        ),
    )
    result = {}
    for label, f in attempts:
        try:
            f()
        except ValidationError:
            result[label] = True
        else:
            need(False, "bad_ticket_accepted")
        need(
            contract.rva_status(owner, token) == prior
            and contract.rva_export(owner, token) == exported,
            "bad_ticket_mutation",
        )
    return j(result)
