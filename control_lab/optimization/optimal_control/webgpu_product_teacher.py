"""Passive seal of an observed product VI final-teacher handoff.

The native GPU compactor must verify every source valid-mask cell and transfer
its ordered active rows to the actor without host substitution or recomputation.
This helper independently checks the bounded witness at the session boundary;
it does not generate labels, rescan policy decisions, or qualify its precision.
"""

from __future__ import annotations

import hashlib
import struct

import numpy as np

from control_lab.core.meshless import MeshlessProblem, parameter_count
from control_lab.diagnostics import ValidationError

_N = 1536
_CRITIC_PARAMS = 323
_F32: np.dtype[np.float32] = np.dtype("<f4")
_U32: np.dtype[np.uint32] = np.dtype("<u4")


def _require(ok: bool, message: str) -> None:
    if not ok:
        raise ValidationError("WebGPU teacher: " + message)


def _sha(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _check_inputs(problem: MeshlessProblem, split_train: np.ndarray, active_rows: int) -> None:
    _require(
        len(problem.states) == 6
        and len(problem.actions) == 2
        and tuple(problem.actor_hidden_layers) == (14, 14)
        and tuple(problem.critic_hidden_layers) == (14, 14)
        and problem.training.points == _N,
        "topologia não suportada",
    )
    actor_params = parameter_count(6, 2, problem.actor_hidden_layers)
    _require(
        type(active_rows) is int and actor_params < active_rows <= _N,
        "cobertura efetiva insuficiente ou contagem de linhas inválida",
    )
    # The strict lower bound is the same guard as stock VI; a sparse teacher
    # cannot be advertised as a valid trainable actor.
    _require(
        type(split_train) is np.ndarray
        and split_train.shape == (_N, 6)
        and split_train.dtype == _F32
        and bool(np.isfinite(split_train).all()),
        "split de treinamento incompatível",
    )


def seal_vi_product_teacher(
    problem: MeshlessProblem,
    split_train: np.ndarray,
    critic_network_le: bytes,
    witness_le: bytes,
    active_rows: int,
) -> dict[str, str]:
    """Validate and hash actual compact physical teacher rows and source state.

    The witness format is the existing native handoff byte ABI:
    ``[A×(physical X[6], physical U[2], Q), A active uint32 IDs,
    critic parameter/moment/variance pack, frozen critic params, 8 status uint32]``.
    Only the actual active count varies, never a seed-pinned count. The source
    split and network must be the session's own immutable committed values.
    Q is the observed fresh final Bellman score in harmonic coordinates.
    """
    _check_inputs(problem, split_train, active_rows)
    a, p = active_rows, _CRITIC_PARAMS
    _require(
        type(critic_network_le) is bytes and len(critic_network_le) == 12 * p,
        "checkpoint do crítico incompatível",
    )
    _require(
        type(witness_le) is bytes and len(witness_le) == 40 * a + 16 * p + 32,
        "comprimento do testemunho incompatível",
    )
    teacher = witness_le[: 36 * a]
    active_le = witness_le[36 * a : 40 * a]
    off = 40 * a
    network = witness_le[off : off + 12 * p]
    frozen = witness_le[off + 12 * p : off + 16 * p]
    status_le = witness_le[off + 16 * p :]
    status = struct.unpack("<8I", status_le)
    _require(status == (_N, a, a, p, 3 * p, 0, _N - a, 0), "status native inválido")
    _require(
        network == critic_network_le and frozen == critic_network_le[: 4 * p],
        "crítico congelado não corresponde ao checkpoint comprometido",
    )
    values = np.frombuffer(network, dtype=_F32)
    _require(
        bool(np.isfinite(values).all() and np.all(values[2 * p :] >= 0)),
        "checkpoint do crítico não finito ou variância negativa",
    )
    active = np.frombuffer(active_le, dtype=_U32)
    _require(
        bool(np.all(active[1:] > active[:-1])) and int(active[-1]) < _N,
        "índices ativos inválidos ou fora da ordem original",
    )
    rows = np.frombuffer(teacher, dtype=_F32).reshape((a, 9))
    lower = np.asarray([v.lower for v in problem.actions], dtype=_F32)
    upper = np.asarray([v.upper for v in problem.actions], dtype=_F32)
    states_lower = np.asarray([v.lower for v in problem.states], dtype=_F32)
    states_upper = np.asarray([v.upper for v in problem.states], dtype=_F32)
    _require(
        bool(
            np.isfinite(rows).all()
            and np.all((rows[:, :6] >= states_lower) & (rows[:, :6] <= states_upper))
            and np.all((rows[:, 6:8] >= lower) & (rows[:, 6:8] <= upper))
            and np.all((rows[:, 8] >= 0) & (rows[:, 8] <= 1))
        )
        and rows[:, :6].tobytes(order="C") == split_train[active].tobytes(order="C"),
        "teacher físico fora de domínio ou diferente do split ordenado",
    )
    return {
        "witness_sha256": _sha(witness_le),
        "teacher_hash": _sha(teacher),
        "critic_hash": _sha(frozen),
        "active_sha256": _sha(active_le),
        "source_network_sha256": _sha(network),
        "frozen_model_sha256": _sha(frozen),
        "split_sha256": _sha(split_train.tobytes(order="C")),
        "status_sha256": _sha(status_le),
    }


def compact_vi_product_teacher(
    problem: MeshlessProblem,
    split_train: np.ndarray,
    rows_le: bytes,
    active_rows: int,
) -> dict[str, object]:
    """Validate and compact a *host-readback* fresh final teacher boundary.

    This explicit transfer route copies 24-word final source rows; the actor
    must upload the resulting physical A×9 row buffer. It must not report a
    zero-copy lease. The session separately verifies source progress, freshness,
    owner and committed critic. No CPU evaluation of candidate scores is done.
    """
    _check_inputs(problem, split_train, active_rows)
    _require(
        type(rows_le) is bytes and len(rows_le) == _N * 24 * 4, "readback de teacher incompatível"
    )
    rows = np.frombuffer(rows_le, dtype=_F32).reshape((_N, 24))
    lower = np.asarray([v.lower for v in problem.actions], dtype=_F32)
    upper = np.asarray([v.upper for v in problem.actions], dtype=_F32)
    states_lower = np.asarray([v.lower for v in problem.states], dtype=_F32)
    states_upper = np.asarray([v.upper for v in problem.states], dtype=_F32)
    nominal = np.asarray(problem.nominal_action, dtype=_F32)
    score, mask, terminal, finite = (rows[:, k] for k in (0, 1, 2, 3))
    _require(
        bool(
            np.isfinite(rows).all()
            and np.all((split_train >= states_lower) & (split_train <= states_upper))
            and np.all((rows[:, 1:4] == 0) | (rows[:, 1:4] == 1))
            and np.all((score >= 0) & (score <= 1))
            and np.all(rows[:, 23] == 0)
        ),
        "readback não finito ou flags/guardas inválidas",
    )
    active = mask == 1
    inactive = ~active
    _require(
        int(np.count_nonzero(active)) == active_rows
        and bool(
            np.all(finite[active] == 1)
            and np.all(terminal[inactive] == 0)
            and np.all(score[inactive] == 1)
            and np.all(rows[inactive, 4:10] == split_train[inactive])
            and np.all(rows[inactive, 21:23] == nominal)
            and np.all(rows[inactive | (terminal == 1), 10:18] == 0)
            and np.all((rows[active, 21:23] >= lower) & (rows[active, 21:23] <= upper))
        ),
        "máscara ativa não corresponde ao teacher final válido",
    )
    ids = np.flatnonzero(active).astype(_U32)
    teacher = np.column_stack((split_train[active], rows[active, 21:23], score[active])).astype(
        _F32
    )
    teacher_le, active_le = teacher.tobytes(order="C"), ids.tobytes(order="C")
    return {
        "teacher_le": teacher_le,
        "active_le": active_le,
        "teacher_hash": _sha(teacher_le),
        "active_sha256": _sha(active_le),
        "raw_rows_sha256": _sha(rows_le),
        "split_sha256": _sha(split_train.tobytes(order="C")),
        "active_rows": active_rows,
    }
