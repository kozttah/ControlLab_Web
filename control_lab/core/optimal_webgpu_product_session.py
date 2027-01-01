"""Owner-scoped product VI critic coordinator, not a GPU or quality attestation.

The dedicated Worker performs the numerical training and reads actual buffers.
Only one resident source session is retained per interpreter. The one-shot
actor handoff materializes a passive record only after all actual epoch packs.
Public routing and qualification are separate steps. Historic benchmark
session implementations are unchanged.
"""

from __future__ import annotations

import copy
import math
import secrets
from dataclasses import dataclass
from threading import RLock
from typing import Any, Mapping, cast
from collections.abc import Callable

import numpy as np

from control_lab.core.optimal_webgpu_product_admission import (
    ACTOR_P,
    B,
    CRITIC_P,
    HORIZON,
    N,
    V,
    ProductVIAdmission,
    admit_vi_product_problem,
)
from control_lab.diagnostics import CancelledError, ValidationError, build_provenance
from control_lab.optimization.optimal_control.webgpu_product_inputs import (
    actor_epoch_orders,
    prepare_vi_product_inputs,
)
from control_lab.optimization.optimal_control.webgpu_rvi_reference import initial_parameters

# Reuse the established immutable array, digest and packed-byte ABI primitives;
# none of the roster-bound sessions or private admission paths are invoked.
from . import optimal_webgpu_rvi_session as abi

VERSION = "optimal-webgpu-product-session/1"
SCOPE = "product_vi_structural_unverified"
_F32 = np.dtype("<f4")
_U32 = np.dtype("<u4")
S = N + V
PACK_BYTES = 4 * (3 * CRITIC_P + 2 * S + 1)
ACTOR_PACK_BYTES = 4 * (7 * ACTOR_P + 56)
_ACTOR_FLOAT_WORDS = (8, 9, 10, 13, 14, *range(15, 23), *range(40, 44))
_ABORT_REASONS = (
    "cancelled",
    "device_lost",
    "timeout",
    "invalid_readback",
    "resource_limit",
    "numerically_uncertain",
)
_LOCK = RLock()
_sessions: dict[str, _Session] = {}


def _require(ok: Any, message: str) -> None:
    if not ok:
        raise ValidationError("WebGPU produto: " + message)


def _integer(value: Any, low: int, high: int) -> bool:
    return type(value) is int and low <= value <= high


def _json(tree: Any) -> Any:
    if isinstance(tree, np.ndarray):
        return tree.tolist()
    if isinstance(tree, dict):
        return {k: _json(v) for k, v in tree.items()}
    if isinstance(tree, (tuple, list)):
        return [_json(v) for v in tree]
    return tree


def _raw(value: bytes, count: int, dtype: np.dtype) -> np.ndarray:
    _require(type(value) is bytes and len(value) == count * dtype.itemsize, "tamanho do pacote")
    a = np.frombuffer(value, dtype=dtype)
    _require(np.isfinite(a).all(), "pacote não finito")
    return a


def _targets(scores: np.ndarray, mask: np.ndarray) -> int:
    _require(
        scores.shape == mask.shape
        and np.isfinite(scores).all()
        and np.all((scores >= 0) & (scores <= 1))
        and np.all(mask <= 1)
        and np.all(scores[mask == 0] == 1),
        "máscara/valor do professor",
    )
    return int(mask.sum())


@dataclass
class _Pending:
    ticket: dict[str, Any]
    active: int = 0
    validation: int = 0
    order: np.ndarray | None = None
    rng: np.random.Generator | None = None
    plateau: bool = False


class _Session:
    def __init__(self, owner: str, admission: ProductVIAdmission):
        self.admission = admission
        self.inputs = prepare_vi_product_inputs(admission.problem)
        _require(self.inputs["model"]["ir"] == admission.ir, "grafo divergiu da admissão")
        problem = admission.problem
        loss = problem.actor_loss
        assert loss is not None
        schedule = dict(
            updates=problem.training.updates,
            epochs=loss.pretrain.epochs,
            horizon=loss.horizon,
            mode=admission.mode,
            seed=problem.training.seed,
        )
        self.identity = dict(
            version=VERSION,
            scope=SCOPE,
            owner=owner,
            token=secrets.token_hex(24),
            problem_hash=abi._digest(problem.to_dict()),
            inputs_hash=abi._digest(self.inputs),
            admission_hash=abi._digest(admission.to_dict()),
            schedule=schedule,
        )
        self.identity_digest = abi._digest(self.identity)
        rng = np.random.default_rng(np.random.SeedSequence(problem.training.seed).spawn(2)[0])
        init = initial_parameters(rng, _F32)
        _require(
            all(
                np.array_equal(a, b)
                for a, b in zip(init, self.inputs["model"]["params"], strict=True)
            ),
            "inicialização do crítico divergiu",
        )
        self.rng = rng
        p = np.concatenate([a.ravel() for a in init])
        self.network = p.tobytes() + bytes(8 * CRITIC_P)
        self.update = self.clock = self.generation = 0
        self.validation: tuple[np.ndarray, np.ndarray] | None = None
        self.pending: _Pending | None = None
        self.state = "ready"
        self.history: list[dict[str, Any]] = []
        self.actor_orders: Any = None
        self.next_actor_epoch = 0
        self.actor_pending: tuple[int, str] | None = None
        self.actor_history: list[dict[str, Any]] = []
        self.actor_clock = 0
        self.actor_network: bytes | None = None
        self.teacher_seal: dict[str, Any] | None = None
        self.source_released: dict[str, int] | None = None
        self.materialized_result: dict[str, Any] | None = None
        self.checkpoint_digest = self._digest_checkpoint()

    def _digest_checkpoint(self) -> str:
        return abi._digest(
            dict(
                identity=self.identity_digest,
                update=self.update,
                clock=self.clock,
                network_sha=abi._sha(self.network),
                history=self.history,
            )
        )

    def checkpoint(self) -> dict[str, Any]:
        return dict(
            update=self.update,
            clock=self.clock,
            digest=self.checkpoint_digest,
            state=self.state,
            history=copy.deepcopy(self.history),
        )

    def descriptor(self) -> dict[str, Any]:
        admission = self.admission.to_dict()
        return dict(
            identity=copy.deepcopy(self.identity),
            inputs=_json(self.inputs),
            schedule=copy.deepcopy(self.identity["schedule"]),
            reservation=admission["resource_plan"],
            admission=admission,
            resource_plan=admission["resource_plan"],
            checkpoint=self.checkpoint(),
        )

    def begin(self) -> dict[str, Any]:
        _require(self.state == "ready" and self.pending is None, "atualização indisponível")
        self.generation += 1
        ticket = dict(
            generation=self.generation,
            update=self.update + 1,
            prior=self.checkpoint_digest,
            identity_digest=self.identity_digest,
        )
        self.pending = _Pending(ticket)
        self.state = "active"
        return ticket.copy()

    def active(self, ticket: Any) -> _Pending:
        pending = self.pending
        _require(
            self.state == "active" and pending is not None and type(ticket) is dict,
            "sem atualização ativa",
        )
        assert pending is not None
        _require(abi._canonical(ticket) == abi._canonical(pending.ticket), "ticket obsoleto")
        return pending

    def permutation(
        self, ticket: Any, active: int, validation: int, *, validation_unchanged: bool
    ) -> dict[str, Any]:
        pending = self.active(ticket)
        _require(
            pending.order is None
            and not pending.plateau
            and _integer(active, 1, N)
            and _integer(validation, 1, V)
            and type(validation_unchanged) is bool,
            "contagem ou ordem repetida",
        )
        if validation_unchanged:
            _require(self.validation is not None, "parada prematura")
            assert self.validation is not None
            _require(validation == int(self.validation[1].sum()), "validação divergiu")
            pending.validation = validation
            pending.plateau = True
            return dict(status="validation_stop_pending", indices=None, digest=None)
        _require(active > CRITIC_P, "cobertura admissível insuficiente")
        rng = np.random.default_rng()
        rng.bit_generator.state = copy.deepcopy(self.rng.bit_generator.state)
        order = rng.permutation(active).astype(_U32)
        pending.active, pending.validation = active, validation
        pending.order, pending.rng = order, rng
        return dict(status="train", indices=order.tolist(), digest=abi._digest(order))

    def _plateau(self, scores: np.ndarray, mask: np.ndarray) -> bool:
        return self.validation is not None and (
            np.array_equal(mask, self.validation[1])
            and np.array_equal(scores[mask == 1], self.validation[0][mask == 1])
        )

    def commit(
        self, ticket: Any, packed_le: bytes, permutation_hash: str, *, completed: bool
    ) -> dict[str, Any]:
        pending = self.active(ticket)
        _require(
            completed is True
            and pending.order is not None
            and pending.rng is not None
            and permutation_hash == abi._digest(pending.order),
            "ordem ou commit incompleto",
        )
        assert pending.rng is not None
        words = _raw(packed_le, PACK_BYTES // 4, _U32)
        floats = words.view(_F32)
        _require(np.isfinite(floats[: 3 * CRITIC_P + S]).all(), "rede/score não finito")
        _require(np.all(floats[2 * CRITIC_P : 3 * CRITIC_P] >= 0), "variância negativa")
        scores = floats[3 * CRITIC_P : 3 * CRITIC_P + S]
        masks = words[3 * CRITIC_P + S : 3 * CRITIC_P + 2 * S]
        train_active = _targets(scores[:N], masks[:N])
        val_active = _targets(scores[N:], masks[N:])
        new_clock = self.clock + math.ceil(pending.active / B)
        _require(
            (train_active, val_active) == (pending.active, pending.validation)
            and int(words[-1]) == new_clock
            and not self._plateau(scores[N:], masks[N:]),
            "checkpoint divergiu",
        )
        new_network = packed_le[: 12 * CRITIC_P]
        entry = dict(
            update=self.update + 1,
            clock=new_clock,
            active=train_active,
            validation_active=val_active,
            permutation_hash=permutation_hash,
            targets_hash=abi._digest({"scores": scores, "masks": masks}),
            prior=self.checkpoint_digest,
            snapshot_hash=abi._sha(new_network),
        )
        self.history.append(entry)
        self.network, self.clock = new_network, new_clock
        self.validation = (scores[N:].copy(), masks[N:].copy())
        self.update += 1
        self.rng, self.pending = pending.rng, None
        self.state = (
            "complete" if self.update == self.admission.problem.training.updates else "ready"
        )
        self.checkpoint_digest = self._digest_checkpoint()
        return self.checkpoint()

    def stop(self, ticket: Any, validation_le: bytes) -> dict[str, Any]:
        pending = self.active(ticket)
        _require(pending.plateau and pending.order is None, "parada não solicitada")
        vals = _raw(validation_le, 2 * V, _U32)
        scores, mask = vals[:V].view(_F32), vals[V:]
        _require(
            _targets(scores, mask) == pending.validation and self._plateau(scores, mask),
            "parada não comprovada pelo pacote",
        )
        self.pending = None
        self.state = "stopped"
        return self.checkpoint()

    def finalize(
        self,
        rows_le: bytes,
        telemetry_le: bytes,
        metadata_le: bytes,
        witness_le: bytes,
        progress: Mapping[str, Any],
        network_le: bytes,
    ) -> dict[str, Any]:
        from control_lab.optimization.optimal_control.webgpu_product_teacher import (
            compact_vi_product_teacher,
        )

        _require(
            self.state in ("complete", "stopped") and self.pending is None,
            "crítico sem checkpoint final ou professor já entregue",
        )
        _require(
            type(network_le) is bytes and network_le == self.network,
            "rede final divergiu do checkpoint",
        )
        active = progress.get("active")
        _require(_integer(active, ACTOR_P + 1, N), "cobertura do ator insuficiente")
        assert isinstance(active, int)
        count = S if self.state == "stopped" else N
        nval = (
            int(self.validation[1].sum())
            if self.state == "stopped" and self.validation is not None
            else 0
        )
        expected = dict(
            processed=count,
            validation=nval,
            updates=self.update,
            clock=self.clock,
            batches=0,
            error=0,
            unresolved=0,
        )
        _require(
            all(type(progress.get(k)) is int and progress[k] == v for k, v in expected.items()),
            "progresso final incompatível",
        )
        _require(
            progress.get("noProposal") == count - active - nval
            and progress.get("initialVjp") == active + nval
            and progress.get("finalVjp") == active + nval,
            "contagem final do professor",
        )
        rows = _raw(rows_le, count * 24, _F32).reshape((count, 24))
        telemetry = _raw(telemetry_le, count * 4, _F32).reshape((count, 4))
        metadata = _raw(metadata_le, count * 100, _F32).reshape((count, 100))
        witness = _raw(witness_le, count * 9, _U32).reshape((count, 9))
        _require(
            np.all(telemetry == np.floor(telemetry))
            and np.all((telemetry[:, 0] >= 1) & (telemetry[:, 0] <= 5))
            and np.all((telemetry[:, 1] >= 0) & (telemetry[:, 1] <= 3))
            and np.array_equal(telemetry[:, 2], rows[:, 1])
            and np.array_equal(telemetry[:, 3], rows[:, 1])
            and int(telemetry[:, 0].sum()) == progress.get("initial")
            and int(telemetry[:, 1].sum()) == progress.get("descent"),
            "telemetria final incompatível",
        )
        status = metadata[:, 0]
        _require(
            np.all(np.isin(status, (0, 1, 2, 3)))
            and np.all(metadata[:, 97:100] == 0)
            and np.array_equal(status > 0, rows[:, 1] == 1)
            and np.array_equal(status == 1, rows[:, 2] == 1)
            and all(
                int(np.count_nonzero(status == i)) == progress.get(name)
                for i, name in enumerate(("noProposal", "terminal", "unguarded", "resolved"))
            ),
            "metadados finais incompatíveis",
        )
        # A resolved mixed-precision sign correction may legitimately differ
        # from the preliminary FP32 activation mask; it is not unresolved.
        # Reconcile the reported count against the exact status/mask predicate
        # used by the native selective trainer, not a fixture-specific zero.
        disagreement = progress.get("disagreement")
        mask_changed = (metadata[:, 9] != metadata[:, 11]) | (metadata[:, 10] != metadata[:, 12])
        _require(
            _integer(disagreement, 0, int(np.count_nonzero(status == 3)))
            and disagreement == int(np.count_nonzero((status == 3) & mask_changed)),
            "contagem de divergências resolvidas incompatível",
        )
        lane_scores = witness[:, :8].view(_F32)
        lane_bits = witness[:, 8]
        _require(
            np.isfinite(lane_scores).all()
            and np.all((lane_scores >= 0) & (lane_scores <= 1))
            and np.all((lane_bits >> 24) == 0)
            and np.all(lane_bits & 1),
            "testemunho final incompatível",
        )
        if count == S:
            val = rows[N:]
            _require(np.all((val[:, 1] == 0) | (val[:, 1] == 1)), "máscara final de validação")
            mask = val[:, 1].astype(_U32)
            _require(
                _targets(val[:, 0], mask) == nval and self._plateau(val[:, 0], mask),
                "professor de validação divergiu",
            )
        teacher = compact_vi_product_teacher(
            self.admission.problem, self.inputs["split"]["train"], rows[:N].tobytes(), active
        )
        _require(teacher["active_rows"] == active, "compactação incompatível")
        loss = self.admission.problem.actor_loss
        assert loss is not None
        self.actor_orders = actor_epoch_orders(self.admission.problem, active, loss.pretrain.epochs)
        receipt = dict(
            scope=SCOPE,
            source_identity=copy.deepcopy(self.identity),
            source_checkpoint_digest=self.checkpoint_digest,
            source_network_sha256=abi._sha(self.network),
            raw_teacher_telemetry_sha256=abi._sha(telemetry_le),
            raw_teacher_metadata_sha256=abi._sha(metadata_le),
            raw_teacher_witness_sha256=abi._sha(witness_le),
            handoff="validated_host_readback",
            gpu_execution_attested=False,
            **teacher,
            actor_params=_json(self.inputs["actor_params"]),
            actor_epochs=loss.pretrain.epochs,
            critic_params=np.frombuffer(self.network, dtype=_F32)[:CRITIC_P].tolist(),
        )
        self.teacher_seal = {
            key: receipt[key]
            for key in (
                "teacher_hash",
                "active_sha256",
                "active_rows",
                "source_checkpoint_digest",
                "source_network_sha256",
                "handoff",
            )
        }
        actor_initial = np.concatenate([p.ravel() for p in self.inputs["actor_params"]])
        self.actor_network = actor_initial.astype(_F32).tobytes() + bytes(8 * ACTOR_P)
        self.state = "teacher_sealed"
        return receipt

    def source_closed(
        self, kernel_created: int, kernel_destroyed: int, critic_created: int, critic_destroyed: int
    ) -> None:
        # The trusted Worker checks the actual close counters only after the
        # finalized source runner returns from both GPU destructors. This is a
        # structural release acknowledgment, not an independent memory metric.
        _require(
            self.state == "teacher_sealed" and self.source_released is None,
            "professor ausente ou liberação repetida",
        )
        _require(self.admission.mode == "C", "ator produto inicial somente C")
        _require(
            all(
                type(v) is int
                for v in (kernel_created, kernel_destroyed, critic_created, critic_destroyed)
            )
            and kernel_created == kernel_destroyed == 7
            and critic_created == critic_destroyed == 14,
            "liberação integral da fonte obrigatória",
        )
        self.source_released = dict(
            kernel_created=kernel_created,
            kernel_destroyed=kernel_destroyed,
            critic_created=critic_created,
            critic_destroyed=critic_destroyed,
        )
        self.state = "actor_ready"

    def actor_order(self, epoch: int) -> dict[str, Any]:
        loss = self.admission.problem.actor_loss
        assert loss is not None
        _require(
            self.state == "actor_ready"
            and self.source_released is not None
            and self.actor_orders is not None
            and self.actor_pending is None
            and _integer(epoch, 0, loss.pretrain.epochs - 1)
            and epoch == self.next_actor_epoch,
            "época do ator repetida ou obsoleta",
        )
        order = next(self.actor_orders)
        digest = abi._digest(order)
        self.actor_pending = (epoch, digest)
        self.state = "actor_active"
        return dict(epoch=epoch, indices=order.tolist(), digest=digest)

    def actor_commit(self, epoch: int, packed_le: bytes, order_digest: str) -> dict[str, Any]:
        _require(
            self.state == "actor_active"
            and self.actor_pending is not None
            and type(epoch) is int
            and self.actor_pending == (epoch, order_digest)
            and self.teacher_seal is not None,
            "época/ordem do ator incompatível",
        )
        assert self.teacher_seal is not None
        assert self.actor_network is not None
        try:
            data = _raw(packed_le, ACTOR_PACK_BYTES // 4, _U32)
            numeric, words = data[: 7 * ACTOR_P].view(_F32), data[7 * ACTOR_P :]
            floats = words.view(_F32)
            rows = self.teacher_seal["active_rows"]
            batches = math.ceil(rows / B)
            _require(
                np.isfinite(numeric).all()
                and np.all(numeric[2 * ACTOR_P : 3 * ACTOR_P] >= 0)
                and all(np.isfinite(floats[i]) and floats[i] >= 0 for i in _ACTOR_FLOAT_WORDS),
                "pack ator não finito/variância negativa",
            )
            _require(
                int(words[0]) == int(words[1]) == rows
                and int(words[3]) == self.actor_clock
                and int(words[5]) == batches
                and int(words[6]) + int(words[7]) == batches
                and int(words[2]) == self.actor_clock + int(words[6])
                and all(words[i] == 0 for i in (4, 12, 31, 39, 51))
                and int(words[38]) == 3,
                "contadores do ator incompatíveis",
            )
            _require(
                numeric[4 * ACTOR_P : 6 * ACTOR_P].tobytes() == bytes(8 * ACTOR_P)
                and np.all(words[15:38] == 0)
                and np.array_equal(
                    numeric[3 * ACTOR_P : 4 * ACTOR_P], numeric[6 * ACTOR_P : 7 * ACTOR_P]
                ),
                "pack não corresponde exclusivamente à perda C",
            )
            visits, origin_stop, invalid_stop, terminal_stop, horizon_stop = (
                int(words[i]) for i in (44, 52, 53, 54, 55)
            )
            _require(
                0 < visits <= (rows - origin_stop) * HORIZON
                and origin_stop + invalid_stop + terminal_stop + horizon_stop == rows
                and invalid_stop == int(words[48])
                and terminal_stop == int(words[49])
                and visits >= rows - origin_stop + (HORIZON - 1) * horizon_stop
                and 0 < int(words[45]) <= int(words[47]) <= int(words[46]) <= B * HORIZON
                and int(words[47]) <= (rows - (batches - 1) * B) * HORIZON
                and float(floats[40]) <= 1.00001
                and float(floats[42]) <= 1.00001,
                "visitas/objetivo do ator incompatíveis",
            )
            _require(
                (int(words[6]) == 0) == (float(floats[9]) == 0), "gradiente médio/clock incoerente"
            )
            new_network = packed_le[: 12 * ACTOR_P]
            if words[6] == 0:
                _require(new_network == self.actor_network, "época sem gradiente alterou pesos/m/v")
            entry = dict(
                epoch=epoch,
                phase="pretrain",
                clock=int(words[2]),
                updates=int(words[6]),
                skipped=int(words[7]),
                batches=batches,
                visits=visits,
                loss=float(floats[8]),
                gradient_norm=float(floats[9]),
                c_value=float(floats[40]),
                order_hash=order_digest,
                pack_sha256=abi._sha(packed_le),
                source_checkpoint_digest=self.checkpoint_digest,
                source_teacher_hash=self.teacher_seal["teacher_hash"],
            )
        except ValidationError:
            self.actor_pending = None
            self.state = "aborted"
            raise
        self.actor_clock = entry["clock"]
        self.actor_network = new_network
        self.actor_history.append(entry)
        self.actor_pending = None
        self.next_actor_epoch += 1
        loss = self.admission.problem.actor_loss
        assert loss is not None
        self.state = (
            "actor_complete" if self.next_actor_epoch == loss.pretrain.epochs else "actor_ready"
        )
        return dict(
            epoch=epoch, clock=self.actor_clock, digest=abi._digest(entry), state=self.state
        )

    def finalize_actor(self, cancelled: Callable[[], bool] | None = None) -> dict[str, Any]:
        from control_lab.io.meshless import validate_meshless_record
        from control_lab.optimization.optimal_control.meshless_gpi import (
            diagnose_meshless_policy,
            meshless_actor,
        )

        _require(
            self.state == "actor_complete"
            and self.actor_pending is None
            and self.actor_network is not None
            and self.teacher_seal is not None,
            "ator sem todos os checkpoints",
        )
        assert self.actor_network is not None
        if cancelled is not None and cancelled():
            raise CancelledError("Diagnóstico produto cancelado.")
        problem = self.admission.problem
        weights = dict(
            synthesis_hash=problem.synthesis_hash,
            actor=_public_network(self.actor_network, 2),
            critic=_public_network(self.network, 1),
            history=copy.deepcopy(self.actor_history),
            vi_history=copy.deepcopy(self.history),
        )
        record = validate_meshless_record({"problem": problem.to_dict(), "snapshot": weights})
        snapshot = record["snapshot"]
        _require(snapshot is not None, "snapshot do ator incompatível")
        weights_hash = snapshot["weights_hash"]
        diagnostic = diagnose_meshless_policy(
            problem,
            meshless_actor(problem, snapshot["actor"]),
            snapshot["critic"],
            cancelled=cancelled,
        )
        if (cancelled is not None and cancelled()) or any(
            run.get("reason") == "cancelled" for run in diagnostic.get("runs", [])
        ):
            raise CancelledError("Diagnóstico produto cancelado.")
        battery_hash = problem.battery_hash(weights_hash)
        diagnostic = {
            **{k: v for k, v in diagnostic.items() if k not in {"rows", "runs"}},
            "battery_hash": battery_hash,
            "runs": [
                {**run, "uninterrupted": run.get("uninterrupted", run.get("stayed", False))}
                for run in diagnostic.get("runs", [])
            ],
        }
        compact = dict(
            battery_hash=battery_hash,
            status=diagnostic["status"],
            runs=[
                {k: v for k, v in run.items() if k not in {"times", "states", "actions"}}
                for run in diagnostic["runs"]
            ],
        )
        record = validate_meshless_record(
            {"problem": problem.to_dict(), "snapshot": snapshot, "diagnostic": compact}
        )
        provenance = dict(
            scope=SCOPE,
            gpu_execution_attested=False,
            source_release=copy.deepcopy(self.source_released),
            critic_checkpoint_digest=self.checkpoint_digest,
            critic_network_sha256=abi._sha(self.network),
            teacher_seal=copy.deepcopy(self.teacher_seal),
            actor_network_sha256=abi._sha(self.actor_network),
            actor_epochs=self.next_actor_epoch,
            actor_clock=self.actor_clock,
            simulation_engine="python",
        )
        result = dict(
            problem=problem.to_dict(),
            weights=snapshot,
            weights_hash=weights_hash,
            diagnostic=diagnostic,
            diagnostic_hash=battery_hash,
            history=snapshot["history"],
            vi_history=snapshot["vi_history"],
            workspace_snapshot=record,
            product_provenance=provenance,
        )
        self.materialized_result = result
        self.state = "materialized"
        return copy.deepcopy(result)


def _public_network(network: bytes, outputs: int) -> dict[str, Any]:
    """Convert actual committed parameter bytes to the public passive shape."""
    params = np.frombuffer(network, dtype=_F32, count=ACTOR_P if outputs == 2 else CRITIC_P)
    inputs = (6, 14, 14)
    targets = (14, 14, outputs)
    offset = 0
    weights, biases = [], []
    for a, b in zip(inputs, targets, strict=True):
        n = a * b
        weights.append(params[offset : offset + n].reshape((a, b)).tolist())
        offset += n
        biases.append(params[offset : offset + b].tolist())
        offset += b
    _require(offset == len(params), "layout público inválido")
    return dict(weights=weights, biases=biases)


def _get(owner: str, token: str) -> _Session:
    _require(type(token) is str and token in _sessions, "sessão ausente")
    session = _sessions[token]
    _require(type(owner) is str and owner == session.identity["owner"], "sessão alheia")
    return session


def begin_product_session(
    owner: str, raw: Any, *, max_bytes: int, device_limits: Mapping[str, int]
) -> str:
    """Perform admission/materialization once; return the cleanup token first.

    A separate descriptor read lets the Worker retain a scalar lease token
    before attempting the potentially large Python-to-JS conversion.
    """
    _require(type(owner) is str and 0 < len(owner) <= 128, "owner inválido")
    _require(device_limits is not None, "limites reais do dispositivo obrigatórios")
    with _LOCK:
        _require(not _sessions, "uma sessão produto por Worker")
        admission = admit_vi_product_problem(
            raw, requested_cap=max_bytes, device_limits=device_limits
        )
        session = _Session(owner, admission)
        token = cast(str, session.identity["token"])
        _sessions[token] = session
        return token


def product_descriptor(owner: str, token: str) -> dict[str, Any]:
    """Read descriptor only after the caller has captured the cleanup token."""
    with _LOCK:
        return _get(owner, token).descriptor()


def product_begin_update(owner: str, token: str) -> dict[str, Any]:
    with _LOCK:
        return _get(owner, token).begin()


def product_permutation(
    owner: str, token: str, ticket: Any, active: int, validation: int, *, validation_unchanged: bool
) -> dict[str, Any]:
    with _LOCK:
        return _get(owner, token).permutation(
            ticket, active, validation, validation_unchanged=validation_unchanged
        )


def product_commit(
    owner: str,
    token: str,
    ticket: Any,
    packed_le: bytes,
    permutation_hash: str,
    *,
    completed: bool = True,
) -> dict[str, Any]:
    with _LOCK:
        return _get(owner, token).commit(ticket, packed_le, permutation_hash, completed=completed)


def product_stop(owner: str, token: str, ticket: Any, validation_le: bytes) -> dict[str, Any]:
    with _LOCK:
        return _get(owner, token).stop(ticket, validation_le)


def product_finalize_critic(
    owner: str,
    token: str,
    rows_le: bytes,
    telemetry_le: bytes,
    metadata_le: bytes,
    witness_le: bytes,
    progress: Mapping[str, Any],
    network_le: bytes,
) -> dict[str, Any]:
    with _LOCK:
        return _get(owner, token).finalize(
            rows_le, telemetry_le, metadata_le, witness_le, progress, network_le
        )


def product_status(owner: str, token: str) -> dict[str, Any]:
    with _LOCK:
        return _get(owner, token).checkpoint()


def product_abort(owner: str, token: str, reason: str) -> None:
    with _LOCK:
        session = _get(owner, token)
        _require(type(reason) is str and reason in _ABORT_REASONS, "motivo inválido")
        session.pending = None
        session.state = "aborted"
        if reason == "cancelled":
            raise CancelledError("Sessão produto cancelada.")


def product_confirm_source_closed(
    owner: str,
    token: str,
    kernel_created: int,
    kernel_destroyed: int,
    critic_created: int,
    critic_destroyed: int,
) -> None:
    with _LOCK:
        _get(owner, token).source_closed(
            kernel_created, kernel_destroyed, critic_created, critic_destroyed
        )


def product_actor_order(owner: str, token: str, epoch: int) -> dict[str, Any]:
    with _LOCK:
        return _get(owner, token).actor_order(epoch)


def product_actor_commit(
    owner: str, token: str, epoch: int, packed_le: bytes, order_digest: str
) -> dict[str, Any]:
    with _LOCK:
        return _get(owner, token).actor_commit(epoch, packed_le, order_digest)


def product_finalize_actor(
    owner: str, token: str, *, cancelled: Callable[[], bool] | None = None
) -> dict[str, Any]:
    with _LOCK:
        return _get(owner, token).finalize_actor(cancelled)


def product_webgpu_train_response(
    owner: str, token: str, request: Any, observations: Any
) -> dict[str, Any]:
    """One-shot Worker-only envelope after validated native source/actor completion.

    Observations are supplied by the trusted actual Worker, never RPC payload.
    Structural checks bind them to the committed counts and release counters.
    A physical-adapter candidate is not a hardware attestation.
    """
    from control_lab.core.rpc import _validate_request_envelope
    from control_lab.core.rpc_webgpu_product import TRAIN
    from control_lab.core.meshless import MeshlessProblem
    from control_lab.core.optimal_control import _object
    from control_lab.core.rpc_support import _build_rpc_response

    with _LOCK:
        session = _get(owner, token)
        _require(
            session.state == "materialized" and session.materialized_result is not None,
            "resultado do produto indisponível",
        )
        req, _ = _validate_request_envelope(request, None)
        _require(req["operation"] == TRAIN, "operação produto inválida")
        payload = _object(req["payload"], "payload", {"problem"})
        problem = MeshlessProblem.from_dict(payload.get("problem"))
        _require(
            abi._digest(problem.to_dict()) == session.identity["problem_hash"],
            "problema do RPC não corresponde à sessão",
        )
        row = _object(observations, "observations", {"adapter", "kernel", "critic", "actor"})
        _require(
            row.get("adapter") == "hardware_candidate", "adaptador físico candidato obrigatório"
        )
        # Copy only relevant counters, no identifying adapter metadata.
        wanted = {
            "kernel": ("buffersCreated", "buffersDestroyed", "dispatches"),
            "critic": (
                "buffersCreated",
                "buffersDestroyed",
                "dispatches",
                "teacherDispatches",
                "minibatches",
            ),
            "actor": (
                "buffersCreated",
                "buffersDestroyed",
                "dispatches",
                "epochs",
                "updates",
                "batches",
                "skipped",
                "teacherUploads",
            ),
        }
        native: dict[str, dict[str, int]] = {}
        for stage, keys in wanted.items():
            counters = row.get(stage)
            _require(isinstance(counters, Mapping), "contadores ausentes")
            assert isinstance(counters, Mapping)
            _require(
                all(_integer(counters.get(k), 0, (1 << 53) - 1) for k in keys),
                "contadores inválidos",
            )
            native[stage] = {k: int(counters[k]) for k in keys}
        k, c, a = (native[name] for name in ("kernel", "critic", "actor"))
        _require(
            session.source_released is not None
            and k["buffersCreated"] == k["buffersDestroyed"] == 7
            and c["buffersCreated"] == c["buffersDestroyed"] == 14
            and c["dispatches"] > 0
            and c["teacherDispatches"] > 0
            and c["minibatches"] == session.clock > 0,
            "execução nativa do crítico não comprovada estruturalmente",
        )
        batches = sum(v["batches"] for v in session.actor_history)
        skipped = sum(v["skipped"] for v in session.actor_history)
        _require(
            a["buffersCreated"] == a["buffersDestroyed"] == 18
            and a["dispatches"] > 0
            and a["teacherUploads"] == 1
            and a["epochs"] == session.next_actor_epoch > 0
            and a["updates"] == session.actor_clock
            and a["batches"] == batches
            and a["skipped"] == skipped,
            "execução nativa do ator não comprovada estruturalmente",
        )
        assert session.materialized_result is not None
        result = session.materialized_result
        product = {
            **result["product_provenance"],
            "engine_requested": "webgpu",
            "engine_effective": "webgpu",
            "adapter": "hardware_candidate",
            "physical_gpu_attested": False,
            "native_counters": native,
            "execution_observation": "worker_native_counters_validated",
        }
        # Do not modify legacy portable engine-selection/provenance fields.
        response = _build_rpc_response(
            request_id=req["request_id"],
            project_id=req["project_id"],
            project_revision=req["project_revision"],
            status="inconclusive" if result["diagnostic"]["status"] == "incomplete" else "warning",
            result={
                **result,
                "product_provenance": product,
                "engine_requested": "webgpu",
                "engine_effective": "webgpu",
            },
            assumptions={
                "model_based": True,
                "approximation": True,
                "stability_certified": False,
                "physical_gpu_attested": False,
            },
            diagnostics={},
            provenance=build_provenance(TRAIN, model_revision=problem.model_revision),
            warnings=["meshless_approximation", "webgpu_experimental"],
            error=None,
            fallback_algorithm=TRAIN,
        )
        session.materialized_result = None
        session.state = "exported"
        return response


def product_close(owner: str, token: str) -> None:
    with _LOCK:
        _get(owner, token)
        del _sessions[token]
