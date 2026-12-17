"""Held-map discrete LQR and numerical nonlinear ellipsoid verification."""

from dataclasses import dataclass

import numpy as np
from scipy.linalg import LinAlgError, solve_discrete_are
from scipy.optimize import minimize

from control_lab.diagnostics import CancelledError, ValidationError

from .terminal_trim import TerminalTrim


@dataclass(frozen=True)
class TerminalLQR:
    trim: TerminalTrim
    P: np.ndarray
    K: np.ndarray
    rho: float
    spectral_radius: float
    riccati_residual: float
    verification: dict

    def value(self, state):
        e = np.asarray(state)[list(self.trim.active)] - self.trim.x[list(self.trim.active)]
        return float(e @ self.P @ e)

    def contains(self, state):
        x = np.asarray(state)
        frozen = sorted(set(range(x.size)) - set(self.trim.active))
        return bool(np.array_equal(x[frozen], self.trim.x[frozen]) and self.value(x) <= self.rho)

    def harmonic_value(self, state, mode):
        if mode == "zero":
            return 0.0
        w = self.value(state)
        return w / (1 + w)

    def bounding_box(self):
        half = np.zeros_like(self.trim.x)
        basis = np.eye(len(self.trim.active))
        support = np.linalg.solve(np.linalg.cholesky(self.P), basis)
        half[list(self.trim.active)] = np.sqrt(self.rho * np.sum(support**2, axis=0))
        return self.trim.x - half, self.trim.x + half

    def action(self, state):
        e = np.asarray(state)[list(self.trim.active)] - self.trim.x[list(self.trim.active)]
        return self.trim.u - self.K @ e


def solve_terminal_lqr(
    trim,
    transition,
    *,
    dt,
    state_lower,
    state_upper,
    action_lower,
    action_upper,
    Q=None,
    R=None,
    seed=0,
    probe_count=64,
    integrator="held-map",
    cancelled=None,
) -> TerminalLQR:
    """Fit a local LQR; return numerical evidence, not an invariance certificate."""
    if not np.isfinite(dt) or dt <= 0 or not 1 <= probe_count <= 2048:
        raise ValidationError("Passo ou orçamento de sondas inválido.")
    A, B, x, u = trim.A, trim.B, trim.x, trim.u
    d, m = B.shape
    ac = list(trim.active)
    xl, xu, ul, uu = [
        np.asarray(a, dtype=float) for a in (state_lower, state_upper, action_lower, action_upper)
    ]
    sx, su = (xu[ac] - xl[ac]) / 2, (uu - ul) / 2

    def weight(value, scale):
        w = np.asarray(value, dtype=float) if value is not None else np.diag(1 / scale**2)
        if (
            w.shape != (len(scale), len(scale))
            or not np.isfinite(w).all()
            or not np.allclose(w, w.T, rtol=1e-12, atol=1e-14)
            or np.linalg.eigvalsh((w + w.T) / 2)[0] <= 0
        ):
            raise ValidationError("Pesos locais devem ser simétricos definidos positivos.")
        return (w + w.T) / 2

    Q, R = weight(Q, sx), weight(R, su)
    Qd = dt / 2 * (Q + A.T @ Q @ A)
    S = dt / 2 * (A.T @ Q @ B)
    Rd = dt * R + dt / 2 * (B.T @ Q @ B)
    try:
        P = solve_discrete_are(A, B, Qd, Rd, s=S)
        L = np.linalg.cholesky(P)
        H = Rd + B.T @ P @ B
        if not np.isfinite(P).all() or np.linalg.cond(H) > 1e12:
            raise ValueError("ill-conditioned Riccati solve")
        G = B.T @ P @ A + S.T
        K = np.linalg.solve(H, G)
    except (ValueError, LinAlgError) as exc:
        raise ValidationError("Riccati discreta não confiável para o regulador local.") from exc
    radius = float(np.max(np.abs(np.linalg.eigvals(A - B @ K))))
    res = float(np.linalg.norm(A.T @ P @ A - P - G.T @ K + Qd, ord=np.inf))
    res /= max(1, float(np.linalg.norm(P, ord=np.inf)))
    if not np.isfinite(res) or res > 1e-7 or not radius < 1 - 1e-8:
        raise ValidationError("Riccati discreta não passou na verificação de resíduo/polos.")

    faces = np.vstack((np.eye(d), -np.eye(d), -K, K))
    room = np.concatenate((xu[ac] - x[ac], x[ac] - xl[ac], uu - u, u - ul))
    if np.any(room <= 0):
        raise ValidationError("O equilíbrio precisa de margem bilateral para formar o alvo.")
    support = np.linalg.norm(np.linalg.solve(L, faces.T).T, axis=1)
    nonzero = support > 0
    rho = 0.81 * float(np.min((room[nonzero] / support[nonzero]) ** 2))
    if not np.isfinite(rho) or rho <= 0:
        raise ValidationError("A região admissível possui raio degenerado.")

    rng = np.random.default_rng(seed)
    v = rng.normal(size=(probe_count, d))
    directions = np.vstack((np.eye(d), -np.eye(d), v / np.linalg.norm(v, axis=1)[:, None]))
    frozen = list(set(range(x.size)) - set(ac))

    def evaluate(direction, radial):
        if cancelled is not None and cancelled():
            raise CancelledError("Verificação da região local cancelada.")
        e = np.linalg.solve(L.T, direction) * (np.sqrt(rho) * radial)
        z = x.copy()
        z[ac] += e
        command = u - K @ e
        if np.any(command < ul) or np.any(command > uu) or np.any(z < xl) or np.any(z > xu):
            return float("inf"), z
        try:
            y = np.asarray(transition(z, command), dtype=float)
        except (ValidationError, ValueError, ArithmeticError):
            return float("inf"), z
        if (
            y.shape != x.shape
            or not np.isfinite(y).all()
            or np.any(y < xl)
            or np.any(y > xu)
            or np.any(y[frozen] != x[frozen])
        ):
            return float("inf"), z
        e_next = y[ac] - x[ac]
        decrease = float(e_next @ P @ e_next - e @ P @ e)
        return decrease / float(e @ e), z

    for attempt in range(12):
        trials = [
            (evaluate(direction, r), direction, r)
            for direction in directions
            for r in (0.01, 0.3, 0.65, 1.0)
        ]
        (worst, state), direction, normalized_radius = max(trials, key=lambda t: t[0][0])
        if worst < -1e-10:

            def cost(v):
                norm = np.linalg.norm(v[:-1])
                if norm <= 1e-10:
                    return 0.0
                value = evaluate(v[:-1] / norm, v[-1])[0]
                return -value if np.isfinite(value) else -1e12

            result = minimize(
                cost,
                np.r_[direction, normalized_radius],
                method="Powell",
                bounds=[(-1, 1)] * d + [(0.01, 1)],
                options={"maxfev": 96},
            )
            if -result.fun > worst:
                worst, state = evaluate(result.x[:-1] / np.linalg.norm(result.x[:-1]), result.x[-1])
            if worst < -1e-10:
                return TerminalLQR(
                    trim,
                    P,
                    K,
                    rho,
                    radius,
                    res,
                    {
                        "method": "sampled_numerical",
                        "integrator": integrator,
                        "dt": dt,
                        "seed": seed,
                        "worst_state": state.tolist(),
                        "worst_normalized_decrease": worst,
                        "sampled_alpha": -worst,
                        "probe_count": len(trials) + result.nfev,
                        "shrink_steps": attempt,
                        "state_command_support_margin": float(
                            np.min(room - np.sqrt(rho) * support)
                        ),
                    },
                )
        rho *= 0.25
    raise ValidationError("Nenhuma região local passou na verificação numérica não linear.")


def build_terminal_lqr(problem, *, cancelled=None):
    """Resolve a parsed point target through the owning engine's held map."""
    from .meshless_model import MeshlessModel
    from .terminal_trim import solve_terminal_trim
    from .transport import implicit_trapezoidal_step

    target = getattr(problem, "terminal_lqr", None)
    if target is None:
        return None
    bounds = {
        f"{kind}_{side}": [getattr(v, side) for v in variables]
        for kind, variables in (("state", problem.states), ("action", problem.actions))
        for side in ("lower", "upper")
    }
    if hasattr(problem, "training"):
        model = MeshlessModel.from_problem(problem)
        dynamics = model.problem.dynamics_at
        integrator = f"RK4 ({model.substeps} subpassos)"

        def transition(x, u):
            tr = model.transition(
                x, u, stop_at_target=False, accumulate_cost=False, cancel_check=cancelled
            )
            if tr.status != "ok":
                raise ValidationError(f"Transição local inválida: {tr.status}.")
            return tr.x_next
    else:
        dynamics = problem.dynamics_at
        integrator = "trapézio implícito"

        def transition(x, u):
            return implicit_trapezoidal_step(problem, x, u)

    trim = solve_terminal_trim(
        dynamics,
        transition,
        target=target.point,
        **bounds,
        nominal_action=getattr(problem, "nominal_action", None),
        frozen_indices=target.constant_indices,
        dt=problem.dt,
        cancelled=cancelled,
    )
    q = r = None
    compatible_quadratic = False
    cost = problem.cost
    if hasattr(cost, "state_reference"):
        compatible_quadratic = np.allclose(trim.x, cost.state_reference, rtol=0, atol=1e-8) and (
            np.allclose(trim.u, cost.action_reference, rtol=0, atol=1e-8)
        )
        if compatible_quadratic:
            q = np.asarray(cost.q)[np.ix_(trim.active, trim.active)]
            r = cost.r
    elif isinstance(cost, tuple) and np.all(abs(trim.x) <= 1e-8) and np.all(abs(trim.u) <= 1e-8):
        compatible_quadratic = True
        q = np.diag(cost[1])[np.ix_(trim.active, trim.active)]
        r = cost[2]
    if target.terminal_value == "quadratic" and not compatible_quadratic:
        raise ValidationError("Valor terminal quadrático requer custo centrado na trimagem.")
    return solve_terminal_lqr(
        trim,
        transition,
        dt=problem.dt,
        **bounds,
        Q=q,
        R=r,
        integrator=integrator,
        cancelled=cancelled,
    )


def terminal_lqr_evidence(result):
    """JSON-compatible diagnostic shared by both RPC routes."""
    if result is None:
        return None
    trim = result.trim
    return {
        "x": trim.x.tolist(),
        "u": trim.u.tolist(),
        "active": list(trim.active),
        "a": trim.A.tolist(),
        "b": trim.B.tolist(),
        "p": result.P.tolist(),
        "k": result.K.tolist(),
        "rho": result.rho,
        "dynamics_residual": trim.dynamics_residual,
        "map_residual": trim.map_residual,
        "riccati_residual": result.riccati_residual,
        "spectral_radius": result.spectral_radius,
        "verification": result.verification,
    }
