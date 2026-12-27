"""Private Q01 physical benchmark adapter for the existing CPU critic trainer.

No registration with public RPC, no resource-policy override, no substitute
optimizer or teacher. Only the historically accepted seed-0 raw/typed DTO is
admitted. Python's public resource refusal remains mandatory. The caller must
be an isolated private benchmark Worker and externally verify actual WASM
bridge counters; Python-side provenance alone is not device attestation.
"""

from __future__ import annotations

import math
from threading import Lock
from time import perf_counter
from unittest.mock import patch

import numpy as np

from control_lab.core.meshless import MeshlessProblem
from control_lab.core.optimal_webgpu_rvi_selective_train_session import (
    _audit_public_budget,
)
from control_lab.core.optimal_webgpu_rvi_session import _raw_bytes
from control_lab.diagnostics import ValidationError

from . import actor_loss_train
from .harmonic_vi import frozen_critic
from .meshless_gpi import Network
from .meshless_model import MeshlessModel
from .webgpu_rvi_selective_train_reference import (
    B,
    N,
    V,
    digest,
    quality_reference,
    reference_inputs,
    roster_identity,
    sha_bytes,
)
from .webgpu_rvi_reference import SHAPES

RAW_HASH = "e16f4fa97618341e1da4e98820ca220e9aa555c820f8266c07db62323d92759e"
TYPED_HASH = "a9069316b53fccc3d49bd6918446398078a82dfd51627aa5e2131f677b0a682e"
Q01_CANDIDATES = 469422
Q01_ORIGINS = 66816
Q01_ACTIVE_TRAIN = 1534
Q01_WORK = 4817664
Q01_BYTES = 12430976
_LOCK = Lock()


def _require(condition, text):
    if not condition:
        raise ValidationError("RVT physical reference: " + text)


def _prepare(raw, expected_raw_hash):
    _require(type(raw) is dict and expected_raw_hash == RAW_HASH, "unfrozen raw identity")
    _require(sha_bytes(_raw_bytes(raw)) == RAW_HASH, "raw fixture mismatch")
    problem = MeshlessProblem.from_dict(raw)
    meta = roster_identity(problem)
    _require(
        (
            meta["profile"],
            meta["seed"],
            meta["updates"],
            meta["graph_nodes"],
            meta["typed_hash"],
        )
        == ("q01", 0, 40, 90, TYPED_HASH),
        "unfrozen Q01 physical workload",
    )
    # This does not relax budget(), mutate a DTO, or grant public admission.
    admission = _audit_public_budget(problem, q01=True)
    _require(
        admission["public_status"] == "resource_limit"
        and admission["public_profile"] == "mobile"
        and admission["public_work_cap"] == 4_000_000
        and admission["estimated_work_units"] == admission["work_cap"] == Q01_WORK
        and admission["estimated_bytes"] == Q01_BYTES
        and admission["private_research"] is True,
        "public refusal or private envelope mismatch",
    )
    inputs = reference_inputs(problem, raw=raw)
    return problem, inputs, admission


def prepare_cpu_benchmark(raw, *, expected_raw_hash):
    """Read-only preparation evidence; not an execution or timing receipt."""
    _, inputs, admission = _prepare(raw, expected_raw_hash)
    return {"inputs": inputs["identity"], "admission": admission}


def _kernel_contract(engine, rust_kernels):
    _require(engine in ("python", "rust_wasm"), "explicit engine required")
    if engine == "python":
        _require(rust_kernels is None, "Python arm cannot contain Rust kernels")
    else:
        _require(
            type(rust_kernels) is dict
            and rust_kernels.get("retained_rk4") is True
            and all(
                callable(rust_kernels.get(k))
                for k in ("vi_fn", "vjp_fn", "greedy_fn", "compose_fn")
            ),
            "Rust arm requires the complete trusted Worker bridge",
        )
        _require(
            not any(
                rust_kernels.get(k)
                for k in (
                    "ellipsoid_joint_vi",
                    "ellipsoid_refit_rb",
                    "ellipsoid_refit_c",
                    "ellipsoid_refit_d",
                    "ellipsoid_refit_e",
                )
            ),
            "incompatible terminal/refit kernels",
        )


def _engine_evidence(engine, report, evaluations):
    _require(
        report["engine_requested"] == engine and report["fallback_reason"] is None,
        "wrong engine or fallback",
    )
    _require(set(report["stages"]) == {"critic_vi"}, "not a critic-only stage")
    counters = report["stages"]["critic_vi"]
    _require(
        type(counters) is dict and all(type(v) is int and v >= 0 for v in counters.values()),
        "invalid observed counters",
    )
    if engine == "python":
        _require(
            report["engine_effective"] == "python"
            and report["executed_in_rust"] is False
            and not counters,
            "unexpected Python arm Rust work",
        )
    else:
        _require(
            report["engine_effective"] == "hybrid"
            and report["executed_in_rust"] is True
            and counters.get("rust_greedy_calls", 0) > 0
            and counters.get("rust_greedy_candidates", 0) == evaluations
            and counters.get("rust_vi_rows", 0) == evaluations
            and counters.get("rust_vi_compose_rows", 0) == evaluations
            and counters.get("rust_actor_vjp_rows", 0) > 0
            and counters.get("rust_saved_rk4_rows", 0) == counters["rust_actor_vjp_rows"]
            and counters.get("python_scalar_fallbacks", 0) == 0
            and counters.get("python_scalar_boundary_rows", 0) == 0,
            "main Rust teacher not fully evidenced (no fallback allowed on frozen Q01)",
        )


def run_cpu_benchmark(
    raw, expected_raw_hash, *, engine, rust_kernels=None, progress=None, cancelled=None
):
    """Run the actual complete stock critic once; private params never in public receipt.

    Only the train_harmonic_vi call is timed by train_wall_seconds. Validation,
    hashing, setup and quality are outside. During training the wrappers record
    only call/row/clock counters and immutable references to sample arrays; no
    reference replay, independent teacher, copy of optimizer history or extra
    random numbers. A fresh model/optimizer/RNG are constructed by stock code.
    """
    _kernel_contract(engine, rust_kernels)
    at = perf_counter()
    problem, inputs, admission = _prepare(raw, expected_raw_hash)
    if not _LOCK.acquire(blocking=False):
        raise ValidationError("RVT physical reference: concurrent private benchmark")
    try:
        teacher_rows = []
        epochs = []
        splits = []
        last_optimizer = None
        original_teacher = actor_loss_train.vi_targets
        original_epoch = Network.epoch
        original_split = MeshlessModel.sample_splits

        def sample(self, *args, **kwargs):
            result = original_split(self, *args, **kwargs)
            splits.append(result)
            return result

        def teacher(x, *args, **kwargs):
            out = original_teacher(x, *args, **kwargs)
            teacher_rows.append(
                (
                    x,
                    out.critic_hash,
                    out.evaluations,
                    int(out.admissible.sum()),
                    len(x),
                )
            )
            return out

        def epoch(net, x, target, batch, rng, cancel):
            nonlocal last_optimizer
            prior = net.t
            ok = original_epoch(net, x, target, batch, rng, cancel)
            epochs.append((prior, net.t, len(x), batch, net.actor, ok))
            last_optimizer = net
            return ok

        setup_seconds = perf_counter() - at
        with (
            patch.object(actor_loss_train, "vi_targets", teacher),
            patch.object(Network, "epoch", epoch),
            patch.object(MeshlessModel, "sample_splits", sample),
        ):
            first = perf_counter()
            result = actor_loss_train.train_harmonic_vi(
                problem,
                critic_only=True,
                engine=engine,
                rust_kernels=rust_kernels,
                progress=progress,
                cancelled=cancelled,
            )
            train_wall_seconds = perf_counter() - first
        validation_at = perf_counter()
        expected_splits = inputs["split64"]
        _require(
            len(splits) == 1 and digest(splits[0]) == inputs["identity"]["split64_hash"],
            "actual sample split mismatch",
        )
        _require(len(epochs) == 40 and len(teacher_rows) == 81, "incomplete critic training")
        _require(
            all(
                e == (i * 24, (i + 1) * 24, Q01_ACTIVE_TRAIN, B, False, True)
                for i, e in enumerate(epochs)
            ),
            "actual Adam clock/mask mismatch",
        )
        _require(
            all(
                np.array_equal(x, expected_splits["train" if i % 2 == 0 else "validation"])
                and count == (N if i % 2 == 0 else V)
                and active == (Q01_ACTIVE_TRAIN if i % 2 == 0 else V)
                and count <= evaluations <= 8 * count
                for i, (x, _, evaluations, active, count) in enumerate(teacher_rows)
            ),
            "actual teacher split/mask/count mismatch",
        )
        _require(sum(r[-1] for r in teacher_rows) == Q01_ORIGINS, "actual origin count")
        total = sum(r[2] for r in teacher_rows)
        _require(
            total == result["validation"]["vi_evaluations"] == Q01_CANDIDATES,
            "actual candidate count differs from frozen Q01",
        )
        history = result["vi_history"]
        _require(
            len(history) == 40
            and history[-1]["stop_reason"] == "epoch_limit"
            and all(
                r["epoch"] == i + 1
                and r["critic_hash"] == teacher_rows[2 * i][1] == teacher_rows[2 * i + 1][1]
                and r["train_evaluations"] == teacher_rows[2 * i][2]
                and r["validation_evaluations"] == teacher_rows[2 * i + 1][2]
                and r["train_unsupported"] == N - Q01_ACTIVE_TRAIN
                and r["validation_unsupported"] == 0
                for i, r in enumerate(history)
            )
            and history[-1]["final_teacher_evaluations"] == teacher_rows[-1][2],
            "stock teacher history mismatch",
        )
        p = tuple(
            np.asarray(a, dtype="<f8")
            for pair in zip(result["critic"]["weights"], result["critic"]["biases"], strict=True)
            for a in pair
        )
        _require(tuple(a.shape for a in p) == SHAPES, "critic parameter shape")
        _, final_hash = frozen_critic(p)
        _require(
            teacher_rows[0][1] == frozen_critic(inputs["initial64"])[1]
            and history[-1]["final_critic_hash"] == teacher_rows[-1][1] == final_hash
            and last_optimizer is not None
            and last_optimizer.t == 960
            and frozen_critic(last_optimizer.params)[1] == final_hash,
            "actual initialization or fresh final critic mismatch",
        )
        _engine_evidence(engine, result["engine_report"], total)
        _require(
            all(
                math.isfinite(t) and t >= 0
                for t in (train_wall_seconds, setup_seconds, result["training_seconds"])
            ),
            "invalid timer",
        )
        receipt = {
            "scope": "private_q01_complete_critic_cpu",
            "inputs": inputs["identity"],
            "admission": admission,
            "engine_report": result["engine_report"],
            "clock": last_optimizer.t,
            "actual_updates": len(epochs),
            "actual_teachers": len(teacher_rows),
            "origins": Q01_ORIGINS,
            "candidates": total,
            "stop_reason": history[-1]["stop_reason"],
            "checkpoint_sha": final_hash,
            "params_hash": digest(p),
            "moments_hash": digest(tuple(last_optimizer.m)),
            "variances_hash": digest(tuple(last_optimizer.v)),
            "history_hash": digest(history),
            "teacher_counts": [r[2] for r in teacher_rows],
            "teacher_active": [r[3] for r in teacher_rows],
            "setup_seconds": setup_seconds,
            "train_wall_seconds": train_wall_seconds,
            "stock_training_seconds": result["training_seconds"],
        }
        receipt["post_validation_seconds"] = perf_counter() - validation_at
        return {"receipt": receipt, "params": [a.tolist() for a in p]}
    finally:
        _LOCK.release()


def evaluate_cpu_benchmark_quality(raw, expected_raw_hash, params_by_arm, *, candidate_name):
    """Separate post-timer FP64 enumeration of the exact, unmodified policy.

    Parameters are supplied by the completed benchmark arms, never fitted or
    changed here. Returns only the frozen quality reference's sanitized rows.
    """
    problem, _, _ = _prepare(raw, expected_raw_hash)
    _require(
        type(params_by_arm) is dict
        and "python" in params_by_arm
        and candidate_name in ("rust_wasm", "webgpu", "webgpu_audited")
        and candidate_name in params_by_arm
        and set(params_by_arm) <= {"python", "rust_wasm", "webgpu", "webgpu_audited"},
        "quality arm identity",
    )
    params = {
        name: tuple(np.asarray(a, dtype="<f8") for a in pack)
        for name, pack in params_by_arm.items()
    }
    return quality_reference(
        problem, params, reference_name="python", candidate_name=candidate_name
    )
