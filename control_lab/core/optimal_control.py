"""Versioned, declarative stationary exit-time problem for the harmonic bench."""

from __future__ import annotations

import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

import numpy as np

from control_lab.diagnostics import ResourceLimitError, ValidationError

if TYPE_CHECKING:
    from control_lab.fuzzy.symbolic_qlpv import ExprNode, ParsedExpression

CONTRACT_VERSION = "1.0"
Vector = Sequence[float] | np.ndarray
# Nodes, joint actions, state/action pairs, numerical-storage bytes.
GRID_LIMITS = {
    "desktop": (100_000, 125, 1_000_000, 384 * 1024**2),
    "mobile": (25_000, 49, 200_000, 96 * 1024**2),
}


def _invalid(field: str, message: str) -> ValidationError:
    return ValidationError(message, parameters={"field": field})


def _object(value: Any, field: str, allowed: set[str]) -> Mapping[str, Any]:
    if not isinstance(value, Mapping) or any(k not in allowed for k in value):
        raise _invalid(field, "Objeto ausente ou com campo não admitido.")
    return value


def _list(value: Any, field: str, n: int) -> Sequence[Any]:
    if not isinstance(value, (list, tuple)) or len(value) != n:
        raise _invalid(field, f"Informe exatamente {n} elementos.")
    return value


def _number(value: Any, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (float, int)):
        raise _invalid(field, "Informe um número finito.")
    try:
        v = float(value)
    except OverflowError as exc:
        raise _invalid(field, "Informe um número finito.") from exc
    if not math.isfinite(v):
        raise _invalid(field, "Informe um número finito.")
    return v


def _count(value: Any, field: str, low: int, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise _invalid(field, f"Informe um inteiro entre {low} e {high}.")
    return value


def _text(value: Any, field: str, size: int, *, blank: bool = False) -> str:
    if not isinstance(value, str) or len(value) > size or (not blank and not value.strip()):
        raise _invalid(field, f"Informe um texto válido com até {size} caracteres.")
    return value.strip()


@dataclass(frozen=True)
class Variable:
    name: str
    lower: float
    upper: float
    unit: str = ""

    @classmethod
    def from_dict(cls, value: Any, field: str) -> Variable:
        from control_lab.fuzzy.symbolic_qlpv import (
            RESERVED_CONSTANTS,
            SUPPORTED_FUNCTIONS,
            parse_expression,
        )

        d = _object(value, field, {"name", "lower", "upper", "unit"})
        name = _text(d.get("name"), f"{field}.name", 32)
        if (
            not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", name)
            or name in RESERVED_CONSTANTS
            or name in SUPPORTED_FUNCTIONS
        ):
            raise _invalid(f"{field}.name", "Nome inválido ou reservado.")
        try:
            parse_expression(name)
        except ValidationError as exc:
            raise _invalid(f"{field}.name", "Nome inválido ou reservado.") from exc
        lo = _number(d.get("lower"), f"{field}.lower")
        hi = _number(d.get("upper"), f"{field}.upper")
        if lo >= hi or not math.isfinite(hi - lo):
            raise _invalid(field, "Limites devem formar um intervalo finito e crescente.")
        return cls(name, lo, hi, _text(d.get("unit", ""), f"{field}.unit", 32, blank=True))

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "lower": self.lower, "upper": self.upper, "unit": self.unit}


def _expression(value: Any, field: str, names: set[str]) -> ParsedExpression:
    from control_lab.fuzzy.symbolic_qlpv import parse_expression

    s = _text(value, field, 4096)
    # A DSL sem separador de argumentos usa vírgula exclusivamente como decimal.
    s = re.sub(r"(?<=[0-9]),(?=[0-9])", ".", s)
    try:
        expr = parse_expression(s)
    except (ValidationError, RecursionError) as exc:
        raise _invalid(field, f"Expressão inválida: {exc}") from exc
    unknown = set(expr.active_variables) - names
    if unknown:
        raise _invalid(field, f"Símbolos não declarados: {', '.join(sorted(unknown))}.")
    return expr


@dataclass(frozen=True)
class TerminalLqrTarget:
    point: tuple[float, ...]
    constant_indices: tuple[int, ...]
    terminal_value: str = "zero"
    use_local_lqr: bool = True

    def to_dict(self, states: Sequence[Variable]) -> dict[str, Any]:
        return {
            "kind": "point_lqr",
            "point": list(self.point),
            "constant_references": [states[i].name for i in self.constant_indices],
            "terminal_value": self.terminal_value,
            "use_local_lqr": self.use_local_lqr,
        }


def _parse_target(
    raw: Any, states: Sequence[Variable]
) -> tuple[tuple[float, ...], tuple[float, ...], TerminalLqrTarget | None]:
    def vector(raw_values: Any, field: str) -> tuple[float, ...]:
        return tuple(
            _number(x, f"{field}[{i}]") for i, x in enumerate(_list(raw_values, field, len(states)))
        )

    if isinstance(raw, Mapping) and raw.get("kind") == "point_lqr":
        t = _object(
            raw,
            "target",
            {"kind", "point", "constant_references", "terminal_value", "use_local_lqr"},
        )
        point = vector(t.get("point"), "target.point")
        if any(not x.lower <= a <= x.upper for x, a in zip(states, point, strict=True)):
            raise _invalid("target.point", "O ponto deve estar no domínio.")
        refs = t.get("constant_references", [])
        names = {v.name for v in states}
        if (
            not isinstance(refs, (list, tuple))
            or len(refs) >= len(states)
            or any(not isinstance(r, str) or r not in names for r in refs)
            or len(set(refs)) != len(refs)
        ):
            raise _invalid(
                "target.constant_references",
                "Declare referências distintas dentre os estados, preservando ao menos um estado físico.",
            )
        indices = tuple(i for i, v in enumerate(states) if v.name in refs)
        terminal = t.get("terminal_value", "zero")
        if terminal not in ("zero", "quadratic"):
            raise _invalid("target.terminal_value", "Informe zero ou quadratic.")
        local = t.get("use_local_lqr", True)
        if type(local) is not bool:
            raise _invalid("target.use_local_lqr", "Informe um booleano.")
        return point, point, TerminalLqrTarget(point, indices, terminal, local)

    target = _object(raw, "target", {"lower", "upper"})
    lo = vector(target.get("lower"), "target.lower")
    hi = vector(target.get("upper"), "target.upper")
    if any(not v.lower <= a <= b <= v.upper for a, b, v in zip(lo, hi, states, strict=True)):
        raise _invalid("target", "O alvo deve ser uma caixa fechada dentro do domínio.")
    return lo, hi, None


@dataclass(frozen=True)
class OptimalControlProblem:
    states: tuple[Variable, ...]
    actions: tuple[Variable, ...]
    dynamics: tuple[ParsedExpression, ...]
    target_lower: tuple[float, ...]
    target_upper: tuple[float, ...]
    cost: ParsedExpression | tuple[float, tuple[float, ...], tuple[tuple[float, ...], ...]] | None
    dt: float
    grid_kind: str
    points: tuple[int, ...]
    action_points: tuple[int, ...]
    profile: str
    tolerance: float
    max_policy_iterations: int
    max_value_iterations: int
    adaptive_tolerance: float
    max_refinements: int | None
    model_revision: int
    terminal_lqr: TerminalLqrTarget | None = None

    @classmethod
    def from_dict(cls, value: Any) -> OptimalControlProblem:
        d = _object(
            value,
            "problem",
            {
                "version",
                "states",
                "actions",
                "dynamics",
                "target",
                "cost",
                "dt",
                "grid",
                "options",
                "model_revision",
            },
        )
        if d.get("version", CONTRACT_VERSION) != CONTRACT_VERSION:
            raise _invalid("version", "Versão de problema não suportada.")
        variables: list[tuple[Variable, ...]] = []
        for field in ("states", "actions"):
            items = d.get(field)
            limit = 5 if field == "states" else 4
            if not isinstance(items, (list, tuple)) or not 1 <= len(items) <= limit:
                raise _invalid(field, f"Declare entre 1 e {limit} variáveis.")
            variables.append(
                tuple(Variable.from_dict(item, f"{field}[{i}]") for i, item in enumerate(items))
            )
        states, actions = variables
        n, m = len(states), len(actions)
        names = {v.name for v in states + actions}
        if len(names) != n + m:
            raise _invalid("states/actions", "Nomes de estados e ações devem ser únicos.")
        dynamics = tuple(
            _expression(s, f"dynamics[{i}]", names)
            for i, s in enumerate(_list(d.get("dynamics"), "dynamics", n))
        )
        lo, hi, terminal_lqr = _parse_target(d.get("target"), states)
        raw_cost = d.get("cost")
        cost: (
            ParsedExpression | tuple[float, tuple[float, ...], tuple[tuple[float, ...], ...]] | None
        ) = None
        if isinstance(raw_cost, Mapping):
            c = _object(raw_cost, "cost", {"constant", "state_weights", "action_matrix"})
            constant = _number(c.get("constant"), "cost.constant")
            weights = tuple(
                _number(x, f"cost.state_weights[{i}]")
                for i, x in enumerate(_list(c.get("state_weights"), "cost.state_weights", n))
            )
            rows = _list(c.get("action_matrix"), "cost.action_matrix", m)
            matrix = tuple(
                tuple(
                    _number(x, f"cost.action_matrix[{i}][{j}]")
                    for j, x in enumerate(_list(row, f"cost.action_matrix[{i}]", m))
                )
                for i, row in enumerate(rows)
            )
            mat = np.asarray(matrix)
            normalized = mat / max(1.0, float(np.max(np.abs(mat))))
            if (
                constant <= 0
                or min(weights) < 0
                or not np.array_equal(mat, mat.T)
                or np.linalg.eigvalsh(normalized).min() < 0
            ):
                raise _invalid(
                    "cost",
                    "Exija constante positiva, pesos de estado não negativos e matriz de ação simétrica semidefinida positiva.",
                )
            cost = (constant, weights, matrix)
        elif raw_cost is not None and not (isinstance(raw_cost, str) and not raw_cost.strip()):
            cost = _expression(raw_cost, "cost", names)
        dt = _number(d.get("dt"), "dt")
        if dt <= 0:
            raise _invalid("dt", "O passo de síntese deve ser positivo.")
        grid = _object(d.get("grid"), "grid", {"kind", "points", "action_points", "profile"})
        kind = grid.get("kind", "uniform")
        profile = grid.get("profile", "desktop")
        if kind not in ("uniform", "adaptive"):
            raise _invalid("grid.kind", "Selecione malha uniforme ou adaptativa.")
        if kind == "adaptive" and n > 3:
            raise _invalid("grid.kind", "A malha adaptativa está disponível para 1 a 3 estados.")
        if profile not in ("desktop", "mobile"):
            raise _invalid("grid.profile", "Perfil de orçamento inválido.")
        pts = tuple(
            _count(x, f"grid.points[{i}]", 2, 1001)
            for i, x in enumerate(_list(grid.get("points"), "grid.points", n))
        )
        acts = tuple(
            _count(x, f"grid.action_points[{i}]", 1, 125)
            for i, x in enumerate(_list(grid.get("action_points"), "grid.action_points", m))
        )
        options = _object(
            d.get("options", {}),
            "options",
            {
                "tolerance",
                "max_policy_iterations",
                "max_value_iterations",
                "adaptive_tolerance",
                "max_refinements",
            },
        )
        tol = _number(options.get("tolerance", 1e-8), "options.tolerance")
        adapt_tol = _number(options.get("adaptive_tolerance", 1e-3), "options.adaptive_tolerance")
        if not 0 < tol < 1:
            raise _invalid("options.tolerance", "A tolerância deve estar em (0, 1).")
        if not 0 < adapt_tol < 1:
            raise _invalid(
                "options.adaptive_tolerance", "A tolerância adaptativa deve estar em (0, 1)."
            )
        refinements_raw = options.get("max_refinements", 2)
        max_refinements = None
        if refinements_raw is None:
            if kind != "adaptive":
                raise _invalid(
                    "options.max_refinements", "O refinamento por orçamento exige malha adaptativa."
                )
        else:
            max_refinements = _count(refinements_raw, "options.max_refinements", 0, 2**53 - 1)
        problem = cls(
            states,
            actions,
            dynamics,
            lo,
            hi,
            cost,
            dt,
            kind,
            pts,
            acts,
            profile,
            tol,
            _count(
                options.get("max_policy_iterations", 100), "options.max_policy_iterations", 1, 1000
            ),
            _count(
                options.get("max_value_iterations", 10_000),
                "options.max_value_iterations",
                1,
                100_000,
            ),
            adapt_tol,
            max_refinements,
            _count(d.get("model_revision", 0), "model_revision", 0, 2**53 - 1),
            terminal_lqr,
        )
        if (
            terminal_lqr
            and terminal_lqr.terminal_value == "quadratic"
            and not isinstance(cost, tuple)
        ):
            raise _invalid(
                "target.terminal_value", "O valor terminal quadrático exige custo quadrático."
            )
        problem.grid_budget()
        for i, axis in enumerate(problem.state_axes()):
            if not np.all(axis[1:] > axis[:-1]):
                raise _invalid(f"grid.points[{i}]", "A resolução excede a precisão dos limites.")
            if terminal_lqr is None and not np.any((axis >= lo[i]) & (axis <= hi[i])):
                raise _invalid(f"target[{i}]", "A malha inicial não contém nenhum nó no alvo.")
        for i, axis in enumerate(problem.action_axes()):
            if not np.all(axis[1:] > axis[:-1]):
                raise _invalid(
                    f"grid.action_points[{i}]", "A resolução excede a precisão dos limites."
                )
        problem._sample()
        return problem

    def grid_budget(self, points: Sequence[int] | None = None) -> dict[str, int]:
        counts = self.points if points is None else tuple(points)
        n, m = len(self.states), len(self.actions)
        if len(counts) != n or any(
            isinstance(x, bool) or not isinstance(x, int) or x < 2 for x in counts
        ):
            raise _invalid("grid.points", "Contagens de malha inválidas.")
        nodes, actions = math.prod(counts), math.prod(self.action_points)
        pairs, stencil = nodes * actions, n + 1
        estimate = 2 * (pairs * (stencil * 16 + 40) + nodes * (n * 8 + 64) + actions * m * 8)
        for value, limit in zip(
            (nodes, actions, pairs, estimate), GRID_LIMITS[self.profile], strict=True
        ):
            if value > limit:
                raise ResourceLimitError(
                    "Reduza a malha ou a grade de ações antes de calcular.",
                    parameters={
                        "field": "grid",
                        "nodes": nodes,
                        "actions": actions,
                        "pairs": pairs,
                        "estimated_bytes": estimate,
                    },
                )
        return {
            "nodes": nodes,
            "actions": actions,
            "pairs": pairs,
            "stencil_width": stencil,
            "estimated_bytes": estimate,
        }

    def state_axes(self) -> tuple[np.ndarray, ...]:
        axes = []
        for v, count, lo, hi in zip(
            self.states, self.points, self.target_lower, self.target_upper, strict=True
        ):
            axis = np.linspace(v.lower, v.upper, count)
            # Canonicalize the roundoff of a mathematically aligned point target.
            # At most two ULPs of the axis scale and well below a grid cell.
            if lo == hi:
                j = int(np.argmin(np.abs(axis - lo)))
                limit = min(
                    2 * math.ulp(max(abs(v.lower), abs(v.upper))),
                    (v.upper - v.lower) / (8 * (count - 1)),
                )
                if abs(float(axis[j]) - lo) <= limit:
                    axis[j] = lo
            axes.append(axis)
        return tuple(axes)

    def action_axes(self) -> tuple[np.ndarray, ...]:
        return tuple(
            np.asarray([v.lower / 2 + v.upper / 2]) if p == 1 else np.linspace(v.lower, v.upper, p)
            for v, p in zip(self.actions, self.action_points, strict=True)
        )

    def contains_target(self, x: Vector) -> bool:
        return all(
            a <= y <= b for y, a, b in zip(x, self.target_lower, self.target_upper, strict=True)
        )

    def _env(self, x: Vector, u: Vector) -> dict[str, float]:
        if len(x) != len(self.states) or len(u) != len(self.actions):
            raise _invalid("x/u", "Dimensões incompatíveis com o problema.")
        return {v.name: float(y) for v, y in zip(self.states + self.actions, (*x, *u), strict=True)}

    def dynamics_at(self, x: Vector, u: Vector) -> np.ndarray:
        env = self._env(x, u)
        return np.asarray(
            [self._eval(e, env, f"dynamics[{i}]") for i, e in enumerate(self.dynamics)]
        )

    def cost_at(self, x: Vector, u: Vector) -> float:
        env = self._env(x, u)
        if self.cost is None:
            return 1.0
        if isinstance(self.cost, tuple):
            c, q, r = self.cost
            with np.errstate(over="ignore", invalid="ignore"):
                value = float(
                    c + np.dot(q, np.square(x)) + np.asarray(u) @ np.asarray(r) @ np.asarray(u)
                )
        else:
            value = self._eval(self.cost, env, "cost")
        if not math.isfinite(value) or (not self.contains_target(x) and value <= 0):
            raise _invalid(
                "cost",
                f"Custo deve ser finito e positivo fora do alvo (x={tuple(x)}, u={tuple(u)}).",
            )
        return value

    @staticmethod
    def _eval(e: ParsedExpression, env: Mapping[str, float], field: str) -> float:
        from control_lab.fuzzy.symbolic_qlpv import evaluate_scalar

        try:
            value = evaluate_scalar(e, env)
        except (ValidationError, ArithmeticError, ValueError, RecursionError) as exc:
            raise _invalid(
                field, f"Expressão fora do domínio numérico no ponto {dict(env)}."
            ) from exc
        if not math.isfinite(value):
            raise _invalid(field, f"Expressão não finita no ponto {dict(env)}.")
        return value

    @property
    def dynamics_is_affine_in_actions(self) -> bool:
        """Conservative AST classification, not a Lipschitz/convergence certificate."""
        from control_lab.fuzzy.symbolic_qlpv import (
            BinaryOpNode,
            CallNode,
            NumberNode,
            UnaryOpNode,
            VarNode,
        )

        names = {v.name for v in self.actions}

        def degree(node: ExprNode) -> int:
            if isinstance(node, VarNode):
                return int(node.name in names)
            if isinstance(node, UnaryOpNode):
                return degree(node.operand)
            if isinstance(node, CallNode):
                return 2 if degree(node.arg) else 0
            if isinstance(node, BinaryOpNode):
                a, b = degree(node.left), degree(node.right)
                if not (a or b):
                    return 0
                if node.op in ("+", "-"):
                    return max(a, b)
                if node.op == "*":
                    return min(2, a + b)
                if node.op == "/" and not b:
                    return a
                if node.op in ("^", "**") and isinstance(node.right, NumberNode):
                    if node.right.value == 0:
                        return 0
                    if node.right.value == 1:
                        return a
                return 2
            return 0

        return all(degree(e.ast) <= 1 for e in self.dynamics)

    @property
    def cost_assurance(self) -> str:
        return (
            "time_minimum"
            if self.cost is None
            else "structured_positive_convex"
            if isinstance(self.cost, tuple)
            else "user_declared_not_certified"
        )

    def _sample(self) -> None:
        mid_x = tuple(v.lower / 2 + v.upper / 2 for v in self.states)
        mid_u = tuple(v.lower / 2 + v.upper / 2 for v in self.actions)
        xs = (tuple(v.lower for v in self.states), mid_x, tuple(v.upper for v in self.states))
        us = (tuple(v.lower for v in self.actions), mid_u, tuple(v.upper for v in self.actions))
        for x in xs:
            for u in us:
                self.dynamics_at(x, u)
                self.cost_at(x, u)
            if self.cost_assurance == "user_declared_not_certified" and not self.contains_target(x):
                # Midpoint checks along each input separately and across the box diagonal.
                pairs = [(us[0], us[2])]
                for i, v in enumerate(self.actions):
                    pairs.append(
                        (
                            mid_u[:i] + (v.lower,) + mid_u[i + 1 :],
                            mid_u[:i] + (v.upper,) + mid_u[i + 1 :],
                        )
                    )
                for a, b in pairs:
                    lhs = self.cost_at(x, mid_u)
                    rhs = self.cost_at(x, a) / 2 + self.cost_at(x, b) / 2
                    if lhs > rhs + 1e-10 * max(1.0, abs(lhs), abs(rhs)):
                        raise _invalid(
                            "cost",
                            f"Contraexemplo de convexidade no ponto x={x}, entre u={a} e u={b}.",
                        )

    def to_dict(self) -> dict[str, Any]:
        cost: Any = None
        if isinstance(self.cost, tuple):
            c, q, r = self.cost
            cost = {
                "constant": c,
                "state_weights": list(q),
                "action_matrix": [list(row) for row in r],
            }
        elif self.cost is not None:
            cost = self.cost.source
        return {
            "version": CONTRACT_VERSION,
            "states": [v.to_dict() for v in self.states],
            "actions": [v.to_dict() for v in self.actions],
            "dynamics": [e.source for e in self.dynamics],
            "target": (
                self.terminal_lqr.to_dict(self.states)
                if self.terminal_lqr
                else {"lower": list(self.target_lower), "upper": list(self.target_upper)}
            ),
            "cost": cost,
            "dt": self.dt,
            "grid": {
                "kind": self.grid_kind,
                "points": list(self.points),
                "action_points": list(self.action_points),
                "profile": self.profile,
            },
            "options": {
                "tolerance": self.tolerance,
                "max_policy_iterations": self.max_policy_iterations,
                "max_value_iterations": self.max_value_iterations,
                "adaptive_tolerance": self.adaptive_tolerance,
                "max_refinements": self.max_refinements,
            },
            "model_revision": self.model_revision,
        }
