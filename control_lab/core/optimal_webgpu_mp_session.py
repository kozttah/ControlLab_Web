"""Private MP02 session boundary; not registered in public RPC."""

from __future__ import annotations

import hashlib
import json
import math
import secrets
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from control_lab.diagnostics import CancelledError, ResourceLimitError, ValidationError
from .optimal_rust_contract import validate_expression_graph

VERSION = "optimal-webgpu-mp-session/1.0"
_MAX_BYTES = 256 * 1024**2
_MAX_ROWS = 1 << 24
# Match the reviewed MP11 preflight model; any changed bound requires re-review.
_HOLD_TRANSIENT_V1 = 2 * 1024**2
_REASONS = frozenset(
    {
        "adapter_unavailable",
        "unsupported_profile",
        "resource_limit",
        "device_lost",
        "timeout",
        "invalid_readback",
        "numerically_uncertain",
    }
)
_FIELDS = {
    "stage",
    "critic_hash",
    "block",
    "row_ids",
    "slot_ordinals",
    "states",
    "commands",
    "model",
}
_MODEL = {
    "ir",
    "dt",
    "substeps",
    "state_lower",
    "state_upper",
    "action_lower",
    "action_upper",
    "target_lower",
    "target_upper",
    "center",
    "scale",
    "params",
}


def _require(ok: bool, message: str) -> None:
    if not ok:
        raise ValidationError(message)


def _is_hex(value: Any) -> bool:
    return type(value) is str and len(value) == 64 and all(c in "0123456789abcdef" for c in value)


def _integer(value: Any, limit: int) -> bool:
    return type(value) is int and 0 <= value <= limit


def _json(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def _copy(value: np.ndarray) -> np.ndarray:
    return np.frombuffer(value.tobytes(order="C"), dtype=value.dtype).reshape(value.shape)


def _array(value: Any, dtype: Any, shape: tuple[int, ...]) -> bool:
    return (
        type(value) is np.ndarray
        and value.dtype == dtype
        and value.shape == shape
        and value.flags.c_contiguous
    )


def _transport_estimate(raw_bytes: int, rows: int, nx: int) -> int:
    return 8 * (raw_bytes + rows * (8 + nx) * 4 + rows * 32) + 4096


def _hold_cache_reservation(
    parsed: Any, reference_bytes: int, limit: int, caller_transport_bytes: int, requested: int
) -> int:
    """Modeled additional retained bytes, never a measurement or a route decision.

    Reserve the original (unclipped) bridge allowance twice for old and new
    stages coexisting through resume, including persistent native buffers.
    Reserve two worst structural descriptors as well: export happens before
    the transport guard and an oversized export must retain its old fallback.
    The independent scratch allowance covers flattened f64 slots, masks,
    seen/candidate/score arrays and their transient copies for both stages.
    Ledger allowance follows the unchanged F7 receipt cap, plus one receipt.
    The reference budget includes the ordinary live reverse tape, so the F6
    retained cache must fit independently, even during a fresh hold miss.
    Reserve the MP11-owned bound for transient key construction/validation,
    accounting and masks, separately from committed retained bytes. Reserve
    another full cache cap for admission and dictionary resize coexistence.
    Without a valid version-matched bound do not enable the experiment.
    These are modeled conservative byte terms, not a physical heap/RSS bound.
    """
    if (
        not requested
        or parsed.profile != "desktop"
        or (len(parsed.states), len(parsed.actions)) != (6, 2)
        or parsed.substeps != 1
        or not 0 < parsed.dt <= 1
    ):
        return 0
    from .optimal_rust_contract import compile_expression_graph

    # The original harmonic width is bounded by 512, regardless of graph.
    width = min(512, max(parsed.training.points, parsed.training.validation_points))
    try:
        from control_lab.optimization.optimal_control.webgpu_initial_hold_cache import (
            INITIAL_HOLD_TRANSIENT_BUDGET,
            initial_hold_cache_transient_bytes,
        )

        transient = initial_hold_cache_transient_bytes(parsed, width)
        if (
            type(INITIAL_HOLD_TRANSIENT_BUDGET) is not int
            or INITIAL_HOLD_TRANSIENT_BUDGET != _HOLD_TRANSIENT_V1
            or type(transient) is not int
            or transient != _HOLD_TRANSIENT_V1
        ):
            return 0
        symbols = [v.name for v in (*parsed.states, *parsed.actions)]
        ir = validate_expression_graph(compile_expression_graph(parsed.dynamics, symbols))
        ir_bytes = len(_json(ir))
    except (
        ImportError,
        ResourceLimitError,
        ValidationError,
        MemoryError,
        TypeError,
        ValueError,
        OverflowError,
    ):
        # The cache is optional; unsupported estimation cannot change admission.
        return 0
    nx, nu = 6, 2
    # The original harmonic width is <=512; five initial and three descent
    # slots can each contain every row, independent of duplicates/validity.
    rows = width * max(1 + 2 * nu, 3)
    parameter_elements = nx * 14 + 14 + 14 * 14 + 14 + 14 + 1
    raw_bytes = 4 * (rows * (nx + nu + 2) + 6 * nx + 2 * nu + parameter_elements) + ir_bytes
    descriptor = _transport_estimate(raw_bytes, rows, nx)
    stage_scratch = 32 * width * (1 + 2 * nu + 3) * (nx + nu + 8) * 8
    ledger = min(100_000 * 512, caller_transport_bytes // 4 + 512)
    residual = limit - (
        reference_bytes
        + 2 * caller_transport_bytes
        + 2 * descriptor
        + stage_scratch
        + ledger
        + transient
    )
    return min(requested, max(0, residual // 2))


def _snapshot(raw: dict[str, Any], max_bytes: int) -> tuple[dict[str, Any], int, str]:
    _require(type(raw) is dict and set(raw) == _FIELDS, "Descritor MP inválido.")
    x, u = raw["states"], raw["commands"]
    _require(
        type(x) is np.ndarray and x.ndim == 2 and type(u) is np.ndarray and u.ndim == 2,
        "Dimensões MP inválidas.",
    )
    n, nx = x.shape
    nu = u.shape[1]
    _require(
        0 < n <= _MAX_ROWS and (nx, nu) in {(6, 2), (12, 4), (20, 8)}, "Perfil MP indisponível."
    )
    _require(
        _array(x, np.float32, (n, nx)) and _array(u, np.float32, (n, nu)), "Buffers MP inválidos."
    )
    _require(
        raw["stage"] in ("initial", "descent")
        and _integer(raw["block"], (1 << 53) - 1)
        and _is_hex(raw["critic_hash"]),
        "Identidade MP inválida.",
    )
    row, slot = raw["row_ids"], raw["slot_ordinals"]
    _require(
        _array(row, np.uint32, (n,)) and _array(slot, np.uint32, (n,)), "Mapeamento MP inválido."
    )
    model = raw["model"]
    _require(type(model) is dict and set(model) == _MODEL, "Modelo MP inválido.")
    _require(
        type(model["dt"]) in (int, float)
        and math.isfinite(model["dt"])
        and 0 < model["dt"] <= 1
        and type(model["substeps"]) is int
        and model["substeps"] == 1,
        "Integração MP inválida.",
    )
    vector_dims = {
        k: (nu if k.startswith("action") else nx)
        for k in (
            "state_lower",
            "state_upper",
            "action_lower",
            "action_upper",
            "target_lower",
            "target_upper",
            "center",
            "scale",
        )
    }
    arrays = [x, u, row, slot]
    for k, d in vector_dims.items():
        _require(_array(model[k], np.float32, (d,)), "Vetor MP inválido.")
        arrays.append(model[k])
    params = model["params"]
    shapes = ((nx, 14), (14,), (14, 14), (14,), (14, 1), (1,))
    _require(type(params) is tuple and len(params) == 6, "Parâmetros MP inválidos.")
    for p, shape in zip(params, shapes):
        _require(_array(p, np.float32, shape), "Parâmetros MP inválidos.")
        arrays.append(p)
    ir = validate_expression_graph(model["ir"])
    _require(
        len(ir["symbols"]) == nx + nu
        and len(ir["outputs"]) == nx
        and all(v["opcode"] in (0, 1, 2, 3, 4, 5, 6, 7, 9) for v in ir["nodes"]),
        "Grafo MP indisponível.",
    )
    _require(
        all(
            v["op"] != "/"
            or (ir["nodes"][v["b"]]["op"] == "const" and ir["nodes"][v["b"]]["c"] != 0)
            for v in ir["nodes"]
        ),
        "Divisão MP não suportada.",
    )
    ir_bytes = _json(ir)
    # Explicit conservative transport plan: resident descriptor, export copies,
    # JS/GPU/staging buffers, readback copies and validation scratch. Not RSS.
    raw_bytes = sum(a.nbytes for a in arrays) + len(ir_bytes)
    estimated = _transport_estimate(raw_bytes, n, nx)
    if estimated > max_bytes:
        raise ResourceLimitError(
            "Limite de transporte MP excedido.", parameters={"estimated_bytes": estimated}
        )
    _require(all(np.isfinite(a).all() for a in arrays), "Entrada MP não finita.")
    _require(
        bool(np.all(slot[1:] >= slot[:-1]))
        and bool(np.all((slot[1:] != slot[:-1]) | (row[1:] > row[:-1]))),
        "Ordem MP inválida.",
    )
    _require(bool((model["scale"] > 0).all()), "Escala MP inválida.")
    for k in ("state", "action", "target"):
        _require(bool((model[k + "_lower"] <= model[k + "_upper"]).all()), "Limites MP inválidos.")
    out = dict(raw)
    out.update(states=_copy(x), commands=_copy(u), row_ids=_copy(row), slot_ordinals=_copy(slot))
    m = dict(model)
    m.update({k: _copy(model[k]) for k in vector_dims})
    m.update(params=tuple(_copy(p) for p in params), ir=ir)
    out["model"] = m
    digest = hashlib.sha256(_json({k: raw[k] for k in ("stage", "critic_hash", "block")}))
    digest.update(ir_bytes)
    digest.update(_json({"dt": model["dt"], "substeps": model["substeps"]}))
    for a in arrays:
        digest.update(_json({"shape": a.shape, "dtype": str(a.dtype)}))
        digest.update(a.tobytes())
    return out, estimated, digest.hexdigest()


@dataclass
class _Session:
    owner: str
    driver: Any
    counts: Any
    cancelled: Any
    max_bytes: int
    generation: int = 0
    group: Any = None
    ticket: dict[str, Any] | None = None
    shape: tuple[int, int] | None = None
    busy: bool = False
    started: bool = False
    submitted: int = 0
    reported_readbacks: int = 0
    readbacks: int = 0
    gpu_candidates: int = 0
    avoided: int = 0
    _accepted_readback: bool = False
    fallback_reasons: dict[str, int] = field(default_factory=dict)
    initial_hold_cache_bytes: int = 0


_sessions: dict[str, _Session] = {}
_opening = False


def _get(owner: str, session: str) -> _Session:
    _require(type(owner) is str and type(session) is str, "Identidade de sessão MP inválida.")
    s = _sessions.get(session)
    _require(s is not None and s.owner == owner, "Sessão MP ausente ou de outro proprietário.")
    assert s is not None
    return s


def _close(session: str, s: _Session) -> None:
    _sessions.pop(session, None)
    s.ticket = None
    s.group = None
    s.driver.close()


def _cancel(session: str, s: _Session) -> None:
    if s.cancelled is not None and s.cancelled():
        _close(session, s)
        raise CancelledError("Sessão MP cancelada.")


def begin_mp_vi(
    owner: str,
    problem: dict[str, Any],
    max_bytes: int,
    progress: Any = None,
    cancelled: Any = None,
    *,
    initial_hold_cache_bytes: int = 0,
) -> str:
    """Trusted private Worker call, not a RPC preference or GPU attestation."""
    from .meshless import MeshlessProblem
    from .rpc_meshless import budget
    from control_lab.optimization.optimal_control.actor_loss_train import harmonic_vi_mp_training
    from control_lab.optimization.optimal_control.webgpu_mp_stage import MPCounts

    global _opening
    _require(type(owner) is str and 0 < len(owner) <= 128, "Proprietário MP inválido.")
    _require(not _sessions and not _opening, "Já existe uma sessão MP ativa.")
    _require(_integer(max_bytes, _MAX_BYTES) and max_bytes > 0, "Limite MP inválido.")
    _require(_integer(initial_hold_cache_bytes, _MAX_BYTES), "Limite privado do cache MP inválido.")
    caller_transport_bytes = max_bytes
    _opening = True
    try:
        if cancelled is not None and cancelled():
            raise CancelledError("Sessão MP cancelada.")
        parsed = MeshlessProblem.from_dict(problem)
        _require(
            parsed.training_method == "harmonic_vi"
            and not parsed.use_gauss_newton
            and parsed.terminal_lqr is None
            and parsed.cost is None
            and (len(parsed.states), len(parsed.actions)) in {(6, 2), (12, 4), (20, 8)}
            and parsed.critic_hidden_layers == (14, 14),
            "Perfil MP não suportado.",
        )
        reference = budget(parsed, critic_only=True)
        limit = (64 if parsed.profile == "mobile" else 256) * 1024**2
        reference_bytes = int(reference["estimated_bytes"])
        max_bytes = min(max_bytes, max(0, limit - reference_bytes))
        cache_bytes = _hold_cache_reservation(
            parsed, reference_bytes, limit, caller_transport_bytes, initial_hold_cache_bytes
        )
        counts = MPCounts()
        driver = harmonic_vi_mp_training(
            parsed,
            counts,
            progress=progress,
            cancelled=cancelled,
            **({"initial_hold_cache_bytes": cache_bytes} if cache_bytes else {}),
        )
        token = secrets.token_hex(32)
        _sessions[token] = _Session(
            owner, driver, counts, cancelled, max_bytes, initial_hold_cache_bytes=cache_bytes
        )
        return token
    finally:
        _opening = False


def _terminal(session: str, s: _Session, result: Any) -> dict[str, Any]:
    _cancel(session, s)
    c = s.counts
    provenance = dict(
        version=VERSION,
        engine_requested="webgpu_mp",
        engine_effective=None if s.readbacks else "python",
        observation_origin="private_caller_unverified",
        hardware_execution_verified=False,
        precision="f32_observations_f64_replay_adam" if s.readbacks else "f64_reference",
        reported_gpu_submissions=s.submitted,
        reported_gpu_readbacks=s.reported_readbacks,
        accepted_observation_readbacks=s.readbacks,
        accepted_observation_candidates=s.gpu_candidates,
        net_avoided_f64_candidates=int(c.avoided),
        net_avoided_f64_candidates_in_observed_groups=s.avoided,
        proposed=c.proposed,
        winner_replays=c.winner_replays,
        row_replays=c.row_replays,
        group_replays=c.group_replays,
        row_fallbacks=c.row_fallbacks,
        group_fallbacks=c.group_fallbacks,
        reasons=dict(c.reasons),
        transport_fallback_reasons=dict(s.fallback_reasons),
    )
    _close(session, s)
    return dict(status="done", result=result, provenance=provenance)


def _advance(session: str, s: _Session, resume: bool) -> dict[str, Any]:
    prev = (s.counts.winner_replays, s.counts.row_replays, s.counts.group_replays)
    group = s.group
    n = s.shape[0] if s.shape else 0
    observed = s._accepted_readback
    s.busy = True
    completed = False
    result: Any = None
    try:
        _cancel(session, s)
        try:
            nxt = s.driver.send(group) if resume else next(s.driver)
        except StopIteration as done:
            nxt = None
            result = done.value
        _cancel(session, s)
        if resume and observed:
            spent = sum(
                a - b
                for a, b in zip(
                    (s.counts.winner_replays, s.counts.row_replays, s.counts.group_replays), prev
                )
            )
            s.avoided += n - spent
        if nxt is None:
            terminal = _terminal(session, s, result)
            completed = True
            return terminal
        s.group = nxt
        s.generation += 1
        descriptor = None
        estimate = 0
        digest = hashlib.sha256(
            _json([nxt.stage, nxt.snapshot, nxt.slots[0].block_start])
        ).hexdigest()
        fallback = "unsupported_profile"
        try:
            raw = nxt.export_descriptor()
        except MemoryError:
            raw = None
            fallback = "resource_limit"
        if raw is not None:
            try:
                _require(
                    type(raw) is dict
                    and set(raw) == _FIELDS
                    and raw["stage"] == nxt.stage
                    and raw["critic_hash"] == nxt.snapshot
                    and raw["block"] == nxt.slots[0].block_start,
                    "Identidade do descritor MP inválida.",
                )
                descriptor, estimate, digest = _snapshot(raw, s.max_bytes)
            except (ResourceLimitError, MemoryError):
                fallback = "resource_limit"
            except (ValidationError, TypeError, ValueError, OverflowError):
                fallback = "invalid_readback"
        s.shape = (
            None
            if descriptor is None
            else (descriptor["states"].shape[0], 8 + descriptor["states"].shape[1])
        )
        s.ticket = dict(
            version=VERSION,
            session=session,
            generation=s.generation,
            stage=nxt.stage,
            block=nxt.slots[0].block_start,
            critic_hash=nxt.snapshot,
            group_digest=digest,
        )
        output = dict(
            status="group",
            ticket=dict(s.ticket),
            descriptor=descriptor,
            estimated_transport_bytes=estimate,
            observation_shape=s.shape,
            required_fallback=fallback if descriptor is None else None,
        )
        completed = True
        return output
    except MemoryError as error:
        raise ResourceLimitError("Memória MP insuficiente.") from error
    finally:
        s.busy = False
        if not completed:
            _close(session, s)


def next_mp_vi(owner: str, session: str) -> dict[str, Any]:
    s = _get(owner, session)
    _require(not s.busy, "Sessão MP ocupada.")
    if s.started:
        _close(session, s)
        raise ValidationError("Sessão MP já iniciada.")
    s.started = True
    return _advance(session, s, False)


def resume_mp_vi(
    owner: str,
    session: str,
    ticket: dict[str, Any],
    observation: np.ndarray | None,
    *,
    reason: str | None = None,
    submitted: bool = False,
    readback: bool = False,
) -> dict[str, Any]:
    s = _get(owner, session)
    _require(not s.busy, "Sessão MP ocupada.")
    completed = False
    s.busy = True
    try:
        _cancel(session, s)
        try:
            ticket_ok = (
                s.ticket is not None and type(ticket) is dict and _json(ticket) == _json(s.ticket)
            )
        except (TypeError, ValueError, OverflowError):
            ticket_ok = False
        _require(
            ticket_ok,
            "Ticket MP obsoleto ou inválido.",
        )
        _require(
            type(submitted) is bool and type(readback) is bool and (not readback or submitted),
            "Telemetria MP inválida.",
        )
        s.ticket = None
        shape = s.shape
        valid = (
            shape is not None
            and reason is None
            and submitted
            and readback
            and _array(observation, np.float32, shape)
        )
        try:
            if valid:
                assert observation is not None and shape is not None
                # Nonfinite data is never admitted here; F6 handles numeric
                # discrepancy and semantic flagged rows after structural checks.
                valid = bool(
                    np.isfinite(observation).all()
                    and np.isin(observation[:, 3:5], [0, 1]).all()
                    and not np.any((observation[:, 3] == 1) & (observation[:, 4] == 0))
                    and np.array_equal(observation[:, 5], np.arange(shape[0]))
                )
        except MemoryError:
            valid = False
            reason = "resource_limit"
        if submitted:
            s.submitted += 1
        if readback:
            s.reported_readbacks += 1
        value = None
        if valid:
            assert observation is not None and shape is not None
            try:
                value = _copy(observation)
            except MemoryError:
                valid = False
                reason = "resource_limit"
        if valid:
            assert shape is not None
            s.readbacks += 1
            s.gpu_candidates += shape[0]
        else:
            value = None
            key = reason if type(reason) is str and reason in _REASONS else "invalid_readback"
            s.fallback_reasons[key] = s.fallback_reasons.get(key, 0) + 1
        # Keep attribution separate from the numerical result.
        s._accepted_readback = bool(valid)
        s.group.resume(value)
        result = _advance(session, s, True)
        completed = True
        return result
    except MemoryError as error:
        raise ResourceLimitError("Memória MP insuficiente.") from error
    finally:
        s.busy = False
        if not completed and session in _sessions:
            _close(session, s)


def close_mp_vi(owner: str, session: str) -> None:
    _require(type(owner) is str and type(session) is str, "Identidade de sessão MP inválida.")
    if session not in _sessions:
        return
    s = _get(owner, session)
    _require(not s.busy, "Sessão MP ocupada.")
    _close(session, s)
