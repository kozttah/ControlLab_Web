"""Versioned input contract for the approximate meshless route."""

from __future__ import annotations

import hashlib
import itertools
import math
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from typing import TYPE_CHECKING, Any

import numpy as np

from control_lab.core.actor_loss import ActorLoss
from control_lab.core.optimal_control import (
    TerminalLqrTarget,
    Variable,
    _count,
    _expression,
    _invalid,
    _list,
    _number,
    _object,
    _parse_target,
)
from control_lab.diagnostics import ResourceLimitError, strict_json_dumps

if TYPE_CHECKING:
    from control_lab.fuzzy.symbolic_qlpv import ParsedExpression

VERSION = "1.0"
DEFAULT_HIDDEN_LAYERS = (32, 32)


def _vector(raw: Any, field: str, n: int) -> tuple[float, ...]:
    return tuple(_number(v, f"{field}[{i}]") for i, v in enumerate(_list(raw, field, n)))


def _hidden_layers(raw: Any, field: str) -> tuple[int, ...]:
    if not isinstance(raw, (list, tuple)) or not 1 <= len(raw) <= 3:
        raise _invalid(field, "Informe de 1 a 3 camadas ocultas.")
    return tuple(_count(width, f"{field}[{i}]", 1, 128) for i, width in enumerate(raw))


def _positive(raw: Any, field: str) -> float:
    out = _number(raw, field)
    if out <= 0:
        raise _invalid(field, "Informe um valor positivo.")
    return out


def _digest(body: Any) -> str:
    # JSON.stringify normalizes -0 to 0. Preserve a weight/config identity
    # when the same mathematical value crosses the browser boundary.
    def canonical(value: Any) -> Any:
        if isinstance(value, float) and value == 0:
            return 0.0
        if isinstance(value, dict):
            return {k: canonical(v) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [canonical(v) for v in value]
        return value

    return hashlib.sha256(strict_json_dumps(canonical(body), sort_keys=True).encode()).hexdigest()


def _matrix(raw: Any, field: str, n: int) -> tuple[tuple[float, ...], ...]:
    rows = tuple(_vector(row, field, n) for row in _list(raw, field, n))
    mat = np.asarray(rows)
    if not np.array_equal(mat, mat.T):
        raise _invalid(field, "Exija matriz simétrica.")
    if np.linalg.eigvalsh(mat / max(1.0, float(np.max(np.abs(mat))))).min() < 0:
        raise _invalid(field, "Exija matriz semidefinida positiva.")
    return rows


@dataclass(frozen=True)
class QuadraticCost:
    constant: float
    q: tuple[tuple[float, ...], ...]
    r: tuple[tuple[float, ...], ...]
    state_reference: tuple[float, ...]
    action_reference: tuple[float, ...]


@dataclass(frozen=True)
class Training:
    points: int
    validation_points: int
    updates: int
    warmup: int
    block_size: int
    batch_size: int
    seed: int


@dataclass(frozen=True)
class TestBattery:
    initial_states: tuple[tuple[float, ...], ...]
    arrival_timeout: float
    post_contact_window: float
    substeps: int
    seed: int
    action_selection: str = "actor"
    action_points: int = 3

    def to_dict(self) -> dict[str, Any]:
        out = asdict(self)
        if self.action_selection == "actor":
            # Actor-only records retain their historical diagnostic identity.
            del out["action_selection"], out["action_points"]
        return out


@dataclass(frozen=True)
class MeshlessProblem:
    states: tuple[Variable, ...]
    actions: tuple[Variable, ...]
    dynamics: tuple[ParsedExpression, ...]
    target_lower: tuple[float, ...]
    target_upper: tuple[float, ...]
    dt: float
    substeps: int
    nominal_action: tuple[float, ...]
    cost: QuadraticCost | ParsedExpression | None
    use_gauss_newton: bool
    training: Training
    test_battery: TestBattery
    profile: str
    model_revision: int
    actor_hidden_layers: tuple[int, ...] = DEFAULT_HIDDEN_LAYERS
    critic_hidden_layers: tuple[int, ...] = DEFAULT_HIDDEN_LAYERS
    terminal_lqr: TerminalLqrTarget | None = None
    training_method: str = "gpi"
    actor_loss: ActorLoss | None = None

    @classmethod
    def from_dict(cls, value: Any) -> MeshlessProblem:
        d = _object(
            value,
            "problem",
            {
                "version",
                "mode",
                "states",
                "actions",
                "dynamics",
                "target",
                "dt",
                "substeps",
                "nominal_action",
                "cost",
                "use_gauss_newton",
                "training",
                "training_method",
                "actor_loss",
                "test_battery",
                "profile",
                "model_revision",
                "actor_hidden_layers",
                "critic_hidden_layers",
            },
        )
        if d.get("version", VERSION) != VERSION or d.get("mode") != "meshless":
            raise _invalid("mode/version", "Exija um problema sem malha de versão 1.0.")
        method = d.get("training_method", "gpi")
        if method not in ("gpi", "direct_gpi", "harmonic_vi"):
            raise _invalid("training_method", "Informe gpi, direct_gpi ou harmonic_vi.")
        direct = method == "direct_gpi"
        vi = method == "harmonic_vi"
        raw_x, raw_u = d.get("states"), d.get("actions")
        if not isinstance(raw_x, (list, tuple)) or not 6 <= len(raw_x) <= 20:
            raise _invalid("states", "O modo sem malha exige de 6 a 20 estados.")
        action_limit = 8 if direct or vi else 4
        if not isinstance(raw_u, (list, tuple)) or not 1 <= len(raw_u) <= action_limit:
            raise _invalid("actions", f"Declare de 1 a {action_limit} ações.")
        n, m = len(raw_x), len(raw_u)
        states = tuple(Variable.from_dict(v, f"states[{i}]") for i, v in enumerate(raw_x))
        actions = tuple(Variable.from_dict(v, f"actions[{i}]") for i, v in enumerate(raw_u))
        names = {v.name for v in states + actions}
        if len(names) != n + m:
            raise _invalid("states/actions", "Nomes de estados e ações devem ser únicos.")
        if any(0.5 * (v.upper - v.lower) <= 0 for v in states + actions):
            raise _invalid("states/actions", "Intervalo pequeno demais para normalização.")
        lo, hi, terminal_lqr = _parse_target(d.get("target"), states)
        nominal = _vector(
            d.get("nominal_action", [v.lower + 0.5 * (v.upper - v.lower) for v in actions]),
            "nominal_action",
            m,
        )
        if any(not v.lower <= u <= v.upper for v, u in zip(actions, nominal, strict=True)):
            raise _invalid("nominal_action", "A ação nominal deve estar na caixa admissível.")
        dt = _positive(d.get("dt"), "dt")
        substeps = _count(d.get("substeps", 1), "substeps", 1, 64)
        if dt / substeps <= 0:
            raise _invalid("dt", "O passo integrado não é representável.")
        use_gn = d.get("use_gauss_newton", False)
        if type(use_gn) is not bool:
            raise _invalid("use_gauss_newton", "Informe um booleano.")
        profile = d.get("profile", "desktop")
        if profile not in ("desktop", "mobile"):
            raise _invalid("profile", "Perfil deve ser desktop ou mobile.")
        if direct and use_gn:
            raise _invalid("use_gauss_newton", "O GPI direto não combina com Gauss–Newton.")
        defaults = {
            "points": (3072, 1, 4096 if profile == "mobile" else 16384),
            "validation_points": (512, 1, 2048),
            "updates": (160 if vi else 40 if direct else 64, 1, 256),
            "warmup": (0 if direct or vi else 8, 0, 64),
            "block_size": (1 if direct else 8, 1, 64),
            "batch_size": (128, 1, 512),
            "seed": (0, 0, 2**32 - 1),
        }
        raw_t = _object(d.get("training", {}), "training", set(defaults))
        training = Training(
            **{
                key: _count(raw_t.get(key, value), f"training.{key}", lower, upper)
                for key, (value, lower, upper) in defaults.items()
            }
        )
        if (direct or vi) and training.warmup != 0:
            raise _invalid("training.warmup", "Este método exige aquecimento do crítico zero.")
        if direct and training.block_size not in (1, 5):
            raise _invalid("training.block_size", "O GPI direto exige blocos de 1 ou 5 épocas.")
        topology = {
            field: _hidden_layers(d.get(field, DEFAULT_HIDDEN_LAYERS), field)
            for field in ("actor_hidden_layers", "critic_hidden_layers")
        }
        counts = (
            parameter_count(n, m, topology["actor_hidden_layers"]),
            parameter_count(n, 1, topology["critic_hidden_layers"]),
        )
        if training.points <= max(counts):
            raise _invalid("training.points", "Exija mais pontos que parâmetros por rede.")
        if training.warmup > training.updates:
            raise _invalid("training.warmup", "O aquecimento excede o orçamento de atualizações.")
        if training.batch_size > training.points:
            raise _invalid("training.batch_size", "O lote excede os pontos de treino.")
        b = _object(
            d.get("test_battery"),
            "test_battery",
            {
                "initial_states",
                "arrival_timeout",
                "post_contact_window",
                "substeps",
                "seed",
                "action_selection",
                "action_points",
            },
        )
        initial = b.get("initial_states")
        if not isinstance(initial, (list, tuple)) or not 2 <= len(initial) <= 32:
            raise _invalid("test_battery.initial_states", "Informe de 2 a 32 partidas.")
        xs = tuple(
            _vector(x, f"test_battery.initial_states[{i}]", n) for i, x in enumerate(initial)
        )
        if len(set(xs)) != len(xs) or any(
            any(not v.lower <= y <= v.upper for v, y in zip(states, x, strict=True))
            or (
                terminal_lqr is None and all(a <= y <= c for a, y, c in zip(lo, x, hi, strict=True))
            )
            or (
                terminal_lqr is not None
                and any(x[i] != terminal_lqr.point[i] for i in terminal_lqr.constant_indices)
            )
            for x in xs
        ):
            raise _invalid(
                "test_battery.initial_states", "Partidas distintas no domínio e fora do alvo."
            )
        selection = b.get("action_selection", "actor")
        if selection not in ("actor", "enumeration"):
            raise _invalid("test_battery.action_selection", "Informe actor ou enumeration.")
        points = _count(b.get("action_points", 3), "test_battery.action_points", 3, 5)
        if points == 4:
            raise _invalid("test_battery.action_points", "Informe 3 ou 5 pontos por atuador.")
        if selection == "enumeration" and points**m > 81:
            raise ResourceLimitError(
                "A enumeração aceita até 81 ações conjuntas. Reduza os pontos por atuador.",
                parameters={"joint_actions": points**m, "max_joint_actions": 81},
            )
        battery = TestBattery(
            xs,
            _positive(b.get("arrival_timeout"), "test_battery.arrival_timeout"),
            _positive(b.get("post_contact_window"), "test_battery.post_contact_window"),
            _count(b.get("substeps", max(4, substeps)), "test_battery.substeps", 1, 64),
            _count(b.get("seed", 1), "test_battery.seed", 0, 2**32 - 1),
            selection,
            points if selection == "enumeration" else 3,
        )
        ratios = (battery.arrival_timeout / dt, battery.post_contact_window / dt)
        if (
            dt / battery.substeps <= 0
            or any(not math.isfinite(r) or r > 4096 for r in ratios)
            or (sum(map(math.ceil, ratios)) * battery.substeps * len(xs) > 131_072)
        ):
            raise ResourceLimitError("A bateria sem malha excede o orçamento de integração.")
        revision = _count(d.get("model_revision", 0), "model_revision", 0, 2**53 - 1)
        dynamics = tuple(
            _expression(expr, f"dynamics[{i}]", names)
            for i, expr in enumerate(_list(d.get("dynamics"), "dynamics", n))
        )
        raw_c = d.get("cost")
        cost: QuadraticCost | ParsedExpression | None
        if isinstance(raw_c, dict):
            c = _object(
                raw_c, "cost", {"constant", "q", "r", "state_reference", "action_reference"}
            )
            cost = QuadraticCost(
                _positive(c.get("constant"), "cost.constant"),
                _matrix(c.get("q"), "cost.q", n),
                _matrix(c.get("r"), "cost.r", m),
                _vector(c.get("state_reference"), "cost.state_reference", n),
                _vector(c.get("action_reference"), "cost.action_reference", m),
            )
        else:
            cost = None if raw_c is None else _expression(raw_c, "cost", names)
        if (
            terminal_lqr
            and terminal_lqr.terminal_value == "quadratic"
            and not isinstance(cost, QuadraticCost)
        ):
            raise _invalid(
                "target.terminal_value", "O valor terminal quadrático exige custo quadrático."
            )
        actor_loss = None
        if vi:
            actor_loss = ActorLoss.from_dict(
                d.get("actor_loss", {}), quadratic_cost=isinstance(cost, QuadraticCost)
            )
        elif "actor_loss" in d:
            raise _invalid("actor_loss", "A perda personalizável é exclusiva de harmonic_vi.")
        return cls(
            states,
            actions,
            dynamics,
            lo,
            hi,
            dt,
            substeps,
            nominal,
            cost,
            use_gn,
            training,
            battery,
            profile,
            revision,
            topology["actor_hidden_layers"],
            topology["critic_hidden_layers"],
            terminal_lqr,
            method,
            actor_loss,
        )

    def to_dict(self) -> dict[str, Any]:
        cost = (
            asdict(self.cost)
            if isinstance(self.cost, QuadraticCost)
            else (None if self.cost is None else self.cost.source)
        )
        # Omit the legacy default so existing archives and hashes stay compatible.
        topology = {
            field: list(layers)
            for field, layers in (
                ("actor_hidden_layers", self.actor_hidden_layers),
                ("critic_hidden_layers", self.critic_hidden_layers),
            )
            if layers != DEFAULT_HIDDEN_LAYERS
        }
        return {
            "version": VERSION,
            "mode": "meshless",
            "states": [v.to_dict() for v in self.states],
            "actions": [v.to_dict() for v in self.actions],
            "dynamics": [expr.source for expr in self.dynamics],
            "target": (
                self.terminal_lqr.to_dict(self.states)
                if self.terminal_lqr
                else {"lower": self.target_lower, "upper": self.target_upper}
            ),
            "dt": self.dt,
            "substeps": self.substeps,
            "nominal_action": self.nominal_action,
            "cost": cost,
            "use_gauss_newton": self.use_gauss_newton,
            "training": asdict(self.training),
            **({"training_method": self.training_method} if self.training_method != "gpi" else {}),
            "test_battery": self.test_battery.to_dict(),
            **({"actor_loss": asdict(self.actor_loss)} if self.actor_loss is not None else {}),
            "profile": self.profile,
            "model_revision": self.model_revision,
            **topology,
        }

    @property
    def synthesis_hash(self) -> str:
        d = self.to_dict()
        del d["test_battery"]
        if self.terminal_lqr is not None:
            del d["target"]["use_local_lqr"]
        return _digest(d)

    @property
    def critic_config_hash(self) -> str | None:
        if self.training_method != "harmonic_vi":
            return None
        data = self.to_dict()
        for key in ("test_battery", "actor_loss", "actor_hidden_layers"):
            data.pop(key, None)
        if self.terminal_lqr is not None:
            del data["target"]["use_local_lqr"]
        return _digest(data)

    def battery_hash(self, weights_hash: str) -> str:
        data = self.test_battery.to_dict()
        if self.terminal_lqr is not None:
            data["use_local_lqr"] = self.terminal_lqr.use_local_lqr
        return _digest([self.synthesis_hash, weights_hash, data])


def harmonic_tape_bytes_per_row(problem: MeshlessProblem) -> int:
    """Estimate one reverse RK4 tape using source lengths to bound DSL nodes."""
    nodes = sum(len(expr.source) for expr in problem.dynamics)
    nodes += len(getattr(problem.cost, "source", ""))
    slots = nodes + len(problem.states) + len(problem.actions) + 1
    return slots * 8 * (32 * problem.substeps + 8)


def harmonic_batch_size(problem: MeshlessProblem) -> int:
    """Bound VI tape blocks independently of Adam. One row means scalar fallback."""
    if problem.terminal_lqr is not None:
        return 1
    return max(1, min(512, (8 * 1024**2) // harmonic_tape_bytes_per_row(problem)))


def parameter_count(d: int, p: int, hidden_layers: Sequence[int] = DEFAULT_HIDDEN_LAYERS) -> int:
    """Count trainable affine weights and biases, including the output layer."""
    widths = (d, *hidden_layers, p)
    return sum((a + 1) * b for a, b in itertools.pairwise(widths))
