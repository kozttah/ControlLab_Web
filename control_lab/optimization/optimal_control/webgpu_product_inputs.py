"""Read-only preparation for the initial configurable WebGPU VI profile.

This layer does not admit work, allocate device resources, or train a network.
The public admission gate must run before materializing these inputs. The
historical 6D/2-input shaders still constrain the architecture and geometry;
no private experiment roster, seed whitelist, or special budget is applied.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import numpy as np

from control_lab.core.meshless import MeshlessProblem, parameter_count
from control_lab.diagnostics import ValidationError

from .meshless_gpi import Network
from .meshless_model import MeshlessModel
from .webgpu_rvi_reference import initial_parameters, reference_model

_N, _V, _B = 1536, 96, 64
_F32: np.dtype[np.float32] = np.dtype("<f4")
_F64: np.dtype[np.float64] = np.dtype("<f8")
_GEOMETRY = (
    ("state_lower", 6),
    ("state_upper", 6),
    ("target_lower", 6),
    ("target_upper", 6),
    ("center", 6),
    ("scale", 6),
    ("action_lower", 2),
    ("action_upper", 2),
)


def _require(ok: Any, msg: str) -> None:
    if not ok:
        raise ValidationError("WebGPU: " + msg)


def _readonly(a: np.ndarray) -> np.ndarray:
    # Detached immutable copies: setflags cannot re-enable writing.
    return np.frombuffer(a.tobytes(order="C"), dtype=a.dtype).reshape(a.shape)


def _actor_rng(problem: MeshlessProblem) -> tuple[Network, np.random.Generator]:
    rng = np.random.default_rng(np.random.SeedSequence(problem.training.seed).spawn(2)[1])
    actor = Network(6, 2, rng, actor=True, hidden_layers=(14, 14))
    return actor, rng


def _physical_vector(model: dict[str, Any], nominal: tuple[float, ...]):
    """Independent product packing, with the same existing model geometry ABI."""
    nodes = model["ir"]["nodes"]
    values = [float(n["c"]) if n["opcode"] == 0 else 0.0 for n in nodes]
    layout = [("ir_constants", 0, len(values))]
    for key, count in _GEOMETRY:
        a = model[key]
        _require(a.shape == (count,) and a.dtype == _F64, "geometria física incompatível")
        layout.append((key, len(values), count))
        values.extend(a.tolist())
    for key, data in (
        ("nominal", nominal),
        ("dt", (model["dt"],)),
        ("quadrature", (1 / 2, 1 / 3, 1 / 6)),
    ):
        layout.append((key, len(values), len(data)))
        values.extend(data)
    physical = np.asarray(values, dtype=_F64)
    _require(physical.shape == (len(nodes) + 46,), "layout físico incompatível")
    _require(np.isfinite(physical).all(), "parâmetros físicos não finitos")
    return _readonly(physical), tuple(layout)


def _split_physical(physical: np.ndarray):
    with np.errstate(over="ignore", invalid="ignore", under="ignore"):
        hi: np.ndarray = physical.astype(_F32)
        lo = (physical - hi.astype(_F64)).astype(_F32)
        represented: np.ndarray = hi.astype(_F64)
        residual = physical - (represented + lo.astype(_F64))
    _require(
        np.isfinite(hi).all() and np.isfinite(lo).all() and np.isfinite(residual).all(),
        "parâmetros físicos não representáveis em precisão mista",
    )
    return _readonly(np.stack((hi, lo))), _readonly(residual), _readonly(represented)


def _check_profile_shape(problem: MeshlessProblem) -> None:
    t = problem.training
    _require(
        len(problem.states) == 6
        and len(problem.actions) == 2
        and tuple(problem.actor_hidden_layers) == tuple(problem.critic_hidden_layers) == (14, 14)
        and (t.points, t.validation_points, t.batch_size) == (_N, _V, _B),
        "topologia/amostragem não suportada pelo perfil inicial",
    )


def prepare_vi_product_inputs(problem: MeshlessProblem) -> dict[str, Any]:
    """Materialize only the configured profile's mathematical input and RNG split.

    Reuses exactly the existing model/critic initialization and physical sampling
    primitives, not the private Q01 hashes. All arrays crossing the device ABI
    are detached, read-only, and little-endian; reject collisions or target/domain
    violations created by rounding physical collocation points to fp32.
    """
    _check_profile_shape(problem)
    t = problem.training
    critic_rng = np.random.default_rng(np.random.SeedSequence(t.seed).spawn(2)[0])
    params = initial_parameters(critic_rng, np.float32)
    model32 = reference_model(problem, params, np.float32)
    model64 = reference_model(problem, tuple(a.astype(_F64) for a in params), np.float64)
    ir = model32["ir"]
    _require(ir == model64["ir"] and 1 <= len(ir["nodes"]) <= 256, "grafo de dinâmica incompatível")
    physical, layout = _physical_vector(model64, problem.nominal_action)
    hi_lo, residual, represented = _split_physical(physical)
    model_rounded = dict(model32)
    for key, _ in _GEOMETRY:
        model_rounded[key] = model32[key].astype(_F64)
    rounded_raw, rounded_layout = _physical_vector(model_rounded, problem.nominal_action)
    _require(
        rounded_layout == layout
        and np.array_equal(rounded_raw.astype(_F32).astype(_F64), represented),
        "representação de geometria divergente",
    )
    nominal = np.asarray(problem.nominal_action, dtype=_F32)
    _require(
        nominal.shape == (2,)
        and np.isfinite(nominal).all()
        and np.all(nominal >= model32["action_lower"])
        and np.all(nominal <= model32["action_upper"]),
        "ação nominal não representável",
    )
    model = MeshlessModel.from_problem(problem)
    splits = model.sample_splits(t.points, t.validation_points, 1, t.seed)
    split32 = {key: _readonly(np.asarray(split, dtype=_F32)) for key, split in splits.items()}
    rows = np.concatenate(tuple(split32.values()))
    _require(
        np.isfinite(rows).all()
        and np.all(rows >= model32["state_lower"])
        and np.all(rows <= model32["state_upper"])
        and not np.any(
            np.all((rows >= model32["target_lower"]) & (rows <= model32["target_upper"]), axis=1)
        )
        and len(np.unique(rows, axis=0)) == t.points + t.validation_points + 1,
        "colisão/contato de alvo ou domínio após arredondamento das amostras",
    )
    actor, _ = _actor_rng(problem)
    actor_params = tuple(_readonly(np.asarray(a, dtype=_F32)) for a in actor.params)
    model32 = {
        **model32,
        **{key: _readonly(np.asarray(model32[key], dtype=_F32)) for key, _ in _GEOMETRY},
        "params": tuple(_readonly(np.asarray(a, dtype=_F32)) for a in params),
        "substeps": 1,
    }
    return {
        "model": model32,
        "split": split32,
        "nominal": _readonly(nominal),
        "physical_raw": physical,
        "physics_layout": layout,
        "physics_hi_lo": hi_lo,
        "physics_residual": residual,
        "represented": represented,
        "representation_residual_max": float(np.max(np.abs(residual), initial=0)),
        "actor_params": actor_params,
    }


def actor_epoch_orders(
    problem: MeshlessProblem, active_rows: int, epochs: int
) -> Iterator[np.ndarray]:
    """One deterministic permutation per epoch, no seed-specific active count.

    Active rows are the compacted teacher roster, not a user-defined sample
    count. The same actor RNG is advanced by initial parameter generation before
    permutations (as in the stock trainer). The consumer must validate the
    teacher roster and use its actual count before calling this helper.
    """
    _check_profile_shape(problem)
    _require(
        type(active_rows) is int
        and parameter_count(6, 2, problem.actor_hidden_layers) < active_rows <= _N,
        "cobertura efetiva de linhas ativas inválida",
    )
    _require(type(epochs) is int and 1 <= epochs <= 80, "épocas fora do perfil inicial")
    _, rng = _actor_rng(problem)
    for _ in range(epochs):
        yield _readonly(rng.permutation(active_rows).astype("<u4"))
