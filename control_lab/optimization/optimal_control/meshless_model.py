"""Held-step meshless model. Sampled contact, not continuous event detection."""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

import numpy as np

from control_lab.diagnostics import CancelledError, ResourceLimitError, ValidationError


class _Variable(Protocol):
    @property
    def lower(self) -> float: ...
    @property
    def upper(self) -> float: ...


class _Problem(Protocol):
    @property
    def states(self) -> Sequence[_Variable]: ...
    @property
    def actions(self) -> Sequence[_Variable]: ...
    @property
    def target_lower(self) -> Sequence[float]: ...
    @property
    def target_upper(self) -> Sequence[float]: ...
    @property
    def dt(self) -> float: ...
    def dynamics_at(self, x: np.ndarray, u: np.ndarray) -> np.ndarray: ...
    def cost_at(self, x: np.ndarray, u: np.ndarray) -> float: ...


class _DeclarativeProblem:
    """Adapt the F1 DTO without duplicating expression validation."""

    def __init__(self, source: Any) -> None:
        self.source = source
        self.states = source.states
        self.actions = source.actions
        self.target_lower = source.target_lower
        self.target_upper = source.target_upper
        self.dt = source.dt

    def _env(self, x: np.ndarray, u: np.ndarray) -> dict[str, float]:
        return {v.name: float(q) for v, q in zip(self.states + self.actions, (*x, *u), strict=True)}

    def dynamics_at(self, x: np.ndarray, u: np.ndarray) -> np.ndarray:
        from control_lab.fuzzy.symbolic_qlpv import evaluate_scalar

        env = self._env(x, u)
        return np.asarray([evaluate_scalar(e, env) for e in self.source.dynamics], dtype=float)

    def cost_at(self, x: np.ndarray, u: np.ndarray) -> float:
        from control_lab.fuzzy.symbolic_qlpv import evaluate_scalar

        cost = self.source.cost
        if cost is None:
            return 1.0
        if hasattr(cost, "state_reference"):
            ex = x - np.asarray(cost.state_reference)
            eu = u - np.asarray(cost.action_reference)
            return float(
                cost.constant + ex @ np.asarray(cost.q) @ ex + eu @ np.asarray(cost.r) @ eu
            )
        return float(evaluate_scalar(cost, self._env(x, u)))


@dataclass(frozen=True)
class Transition:
    x_next: np.ndarray
    cost: float | None
    status: str
    terminal: bool


def harmonic_transport(w: float | np.ndarray, cost: float | np.ndarray) -> float | np.ndarray:
    """Stable form of H_g(w); 1 is invariant even for very large finite g."""
    w, g = np.asarray(w, dtype=float), np.asarray(cost, dtype=float)
    if np.any(~np.isfinite(w) | (w < 0) | (w > 1)) or np.any(~np.isfinite(g) | (g < 0)):
        raise ValidationError("Transporte harmônico exige w em [0,1] e custo finito não negativo.")
    c = g * (1.0 - w)
    # w/(1+c) + c/(1+c) avoids cancellation close to w=g=0.
    out = np.minimum(1.0, w / (1.0 + c) + c / (1.0 + c))
    return float(out) if out.ndim == 0 else out


def _box(
    lo: Sequence[float], hi: Sequence[float], *, strict: bool
) -> tuple[np.ndarray, np.ndarray]:
    a, b = np.array(lo, dtype=float), np.array(hi, dtype=float)
    if (
        a.ndim != 1
        or a.shape != b.shape
        or not np.all(np.isfinite(a))
        or not np.all(np.isfinite(b))
        or np.any(a > b)
        or (strict and np.any(a == b))
    ):
        raise ValidationError("Caixa finita com limites ordenados esperada.")
    a.setflags(write=False)
    b.setflags(write=False)
    return a, b


class MeshlessModel:
    def __init__(self, problem: _Problem, *, substeps: int = 1) -> None:
        # Dimension gate before allocating any vectors.
        if not 6 <= len(problem.states) <= 20 or not problem.actions:
            raise ValidationError("O modelo sem malha requer 6–20 estados e ao menos uma ação.")
        self.problem = problem
        source = getattr(problem, "source", problem)
        battery = getattr(source, "test_battery", None)
        self._reserved = tuple(tuple(row) for row in getattr(battery, "initial_states", ()))
        self.dt = float(problem.dt)
        if not math.isfinite(self.dt) or self.dt <= 0:
            raise ValidationError("Passo deve ser positivo e finito.")
        self.substeps = self._substeps(substeps)
        self.state_lower, self.state_upper = _box(
            [v.lower for v in problem.states],
            [v.upper for v in problem.states],
            strict=True,
        )
        self.action_lower, self.action_upper = _box(
            [v.lower for v in problem.actions],
            [v.upper for v in problem.actions],
            strict=True,
        )
        self.target_lower, self.target_upper = _box(
            problem.target_lower, problem.target_upper, strict=False
        )
        if (
            self.target_lower.shape != self.state_lower.shape
            or np.any(self.target_lower < self.state_lower)
            or np.any(self.target_upper > self.state_upper)
            or (
                np.array_equal(self.target_lower, self.state_lower)
                and np.array_equal(self.target_upper, self.state_upper)
            )
        ):
            raise ValidationError("O alvo deve ser subconjunto próprio da caixa dos estados.")
        self._xc = self.state_lower * 0.5 + self.state_upper * 0.5
        self._xs = self.state_upper * 0.5 - self.state_lower * 0.5
        self._uc = self.action_lower * 0.5 + self.action_upper * 0.5
        self._us = self.action_upper * 0.5 - self.action_lower * 0.5
        if np.any(self._xs <= 0) or np.any(self._us <= 0):
            raise ValidationError("Semi-amplitude não representável na escala do domínio.")

    @classmethod
    def from_problem(cls, problem: Any, *, substeps: int | None = None) -> MeshlessModel:
        resolved = getattr(problem, "substeps", 1) if substeps is None else substeps
        applied = problem if hasattr(problem, "dynamics_at") else _DeclarativeProblem(problem)
        return cls(applied, substeps=resolved)

    @staticmethod
    def _substeps(n: int) -> int:
        if type(n) is not int or not 1 <= n <= 64:
            raise ValidationError("RK4 requer de 1 a 64 subpassos.")
        return n

    def normalize_state(self, x: np.ndarray) -> np.ndarray:
        return (np.asarray(x) - self._xc) / self._xs

    def normalize_action(self, u: np.ndarray) -> np.ndarray:
        return (np.asarray(u) - self._uc) / self._us

    def denormalize_action(self, u: np.ndarray) -> np.ndarray:
        u = np.asarray(u)
        return np.where(
            u == -1, self.action_lower, np.where(u == 1, self.action_upper, self._uc + self._us * u)
        )

    def contains_target(self, x: np.ndarray) -> bool:
        source = getattr(self.problem, "source", self.problem)
        terminal = getattr(source, "terminal_controller", None)
        if terminal is not None:
            return terminal.contains(x)
        return bool(np.all((self.target_lower <= x) & (x <= self.target_upper)))

    def _inside(self, x: np.ndarray) -> bool:
        return bool(np.all((self.state_lower <= x) & (x <= self.state_upper)))

    def transition(
        self,
        x: np.ndarray,
        u: np.ndarray,
        *,
        substeps: int | None = None,
        stop_at_target: bool = True,
        cancel_check: Callable[[], bool] | None = None,
        accumulate_cost: bool = True,
        duration: float | None = None,
    ) -> Transition:
        """Hold u over one interval; validate RK4 stages before evaluating f.

        Contact is evaluated at the boundaries of the hold, not at RK stages.
        A final partial hold can be requested for diagnostics.
        """
        x, u = np.asarray(x, dtype=float), np.asarray(u, dtype=float)
        if x.shape != self.state_lower.shape or u.shape != self.action_lower.shape:
            raise ValidationError("Dimensões incompatíveis com o modelo sem malha.")
        if not np.all(np.isfinite(x)):
            return Transition(x.copy(), None, "numerical_failure", False)
        if not self._inside(x):
            return Transition(x.copy(), None, "domain_exit", False)
        if not np.all((self.action_lower <= u) & (u <= self.action_upper)):
            return Transition(x.copy(), None, "invalid_action", False)
        if stop_at_target and self.contains_target(x):
            return Transition(x.copy(), 0.0, "ok", True)
        n = self.substeps if substeps is None else self._substeps(substeps)
        hold = self.dt if duration is None else float(duration)
        if not math.isfinite(hold) or not 0 < hold <= self.dt:
            raise ValidationError("Duração da retenção deve pertencer a (0, h].")
        h = hold / n
        if h <= 0:
            return Transition(x.copy(), None, "numerical_failure", False)

        def f(z: np.ndarray) -> np.ndarray:
            if not np.all(np.isfinite(z)):
                raise ArithmeticError("nonfinite RK stage")
            if not self._inside(z):
                raise _Exit(z)
            rate = np.asarray(self.problem.dynamics_at(z, u), dtype=float)
            if rate.shape != z.shape or not np.all(np.isfinite(rate)):
                raise ArithmeticError("invalid dynamics")
            return rate

        y = x.copy()
        try:
            with np.errstate(over="raise", invalid="raise"):
                for _ in range(n):
                    if cancel_check is not None and cancel_check():
                        raise CancelledError("Transição RK4 cancelada.")
                    k1 = f(y)
                    k2 = f(y + (h * 0.5) * k1)
                    k3 = f(y + (h * 0.5) * k2)
                    k4 = f(y + h * k3)
                    y = y + h * (k1 / 6 + k2 / 3 + k3 / 3 + k4 / 6)
                    if not np.all(np.isfinite(y)):
                        raise ArithmeticError("nonfinite RK endpoint")
                    if not self._inside(y):
                        raise _Exit(y)
        except _Exit as e:
            return Transition(e.state, None, "domain_exit", False)
        except (ValidationError, ArithmeticError, ValueError):
            return Transition(y, None, "numerical_failure", False)

        terminal = self.contains_target(y)
        if not accumulate_cost:
            return Transition(y, 0.0, "ok", terminal)
        return self._finish_transition(x, u, y, hold, terminal)

    def _finish_transition(
        self, x: np.ndarray, u: np.ndarray, y: np.ndarray, hold: float, terminal: bool
    ) -> Transition:
        """Check the original endpoint trapezoid independently of the dynamics engine."""
        try:
            l0, l1 = self.problem.cost_at(x, u), self.problem.cost_at(y, u)
            cost = hold * (0.5 * l0 + 0.5 * l1)
            if (
                not all(math.isfinite(v) and v >= 0 for v in (l0, l1, cost))
                or (l0 <= 0 and not self.contains_target(x))
                or (l1 <= 0 and not terminal)
                or (cost <= 0 and not self.contains_target(x))
            ):
                raise ArithmeticError("invalid stage cost")
        except (ValidationError, ArithmeticError, ValueError):
            return Transition(y, None, "invalid_cost", terminal)
        return Transition(y, cost, "ok", terminal)

    def sample_splits(
        self, train: int, validation: int, test: int, seed: int
    ) -> dict[str, np.ndarray]:
        """Disjoint, seeded near-target/interior/face strata, all outside target."""
        sizes = train, validation, test
        if any(type(n) is not int or n < 1 for n in sizes) or type(seed) is not int or seed < 0:
            raise ValidationError(
                "Amostras exigem tamanhos positivos e semente inteira não negativa."
            )
        if sum(sizes) > 65_536:
            raise ResourceLimitError("Limite de 65536 pontos de colocação.")
        lower, upper = self.state_lower, self.state_upper
        a, b = self.target_lower, self.target_upper
        source = getattr(self.problem, "source", self.problem)
        terminal = getattr(source, "terminal_controller", None)
        fixed = (
            ()
            if terminal is None
            else tuple(i for i in range(len(a)) if i not in terminal.trim.active)
        )
        sides = [
            (i, side)
            for i in range(len(a))
            for side in (-1, 1)
            if i not in fixed and (a[i] > lower[i] if side < 0 else b[i] < upper[i])
        ]
        seen: set[tuple[float, ...]] = set(self._reserved)
        result: dict[str, np.ndarray] = {}
        for name, size, child in zip(
            ("train", "validation", "test"),
            sizes,
            np.random.SeedSequence(seed).spawn(3),
            strict=True,
        ):
            rng = np.random.default_rng(child)
            rows = []
            for j in range(size):
                for _ in range(64):
                    row = lower * (t := rng.random(len(a))) + upper * (1 - t)
                    axis, side = sides[int(rng.integers(len(sides)))]
                    edge, face = (a[axis], lower[axis]) if side < 0 else (b[axis], upper[axis])
                    if j % 3 == 0:
                        # Other coordinates on the target cross section.
                        t = rng.random(len(a))
                        row = a * t + b * (1 - t)
                        z = rng.uniform(0.005, 0.15)
                        row[axis] = (1 - z) * edge + z * face
                        if row[axis] == edge:
                            row[axis] = np.nextafter(edge, face)
                    elif j % 3 == 1 and self.contains_target(row):
                        z = rng.uniform(0.01, 0.99)
                        row[axis] = (1 - z) * edge + z * face
                    elif j % 3 == 2:
                        row[axis] = face
                    if terminal is not None and fixed:
                        row[list(fixed)] = terminal.trim.x[list(fixed)]
                    row = np.clip(row, lower, upper)
                    key = tuple(row)
                    if not self.contains_target(row) and key not in seen:
                        seen.add(key)
                        rows.append(row)
                        break
                else:
                    raise ValidationError(
                        "Não foi possível amostrar pontos externos disjuntos nessa caixa."
                    )
            result[name] = np.asarray(rows)
        return result


class _Exit(Exception):
    def __init__(self, state: np.ndarray) -> None:
        super().__init__("RK4 stage outside domain")
        self.state = state
