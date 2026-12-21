"""Bounded physical adjoints for box-target direct GPI (internal kernels only)."""

import numpy as np

from control_lab.core.meshless import harmonic_batch_size
from control_lab.diagnostics import ValidationError

from .gpi_batch import GPIBatch
from .harmonic_batch import Scores
from .reverse_objective import adjoint_problem_score, reverse_tapes

# Bound retained RK4 data before making host/cache/bridge copies.
_DIRECT_STAGE_BYTES = 2 * 1024**2


def direct_batch_width(problem, spec):
    n = len(problem.states)
    rows_for_stages = _DIRECT_STAGE_BYTES // (8 * 4 * problem.substeps * n)
    return max(1, min(128, spec.batch_size, rows_for_stages, harmonic_batch_size(problem)))


def direct_workspace_bound(problem, spec):
    rows = direct_batch_width(problem, spec)
    # Retained, gathered retained, bridge input and equal-size safety reserve,
    # plus intermediate arrays and returned physical adjoints.
    return (
        rows
        * 8
        * (
            4 * 4 * problem.substeps * len(problem.states)
            + 32 * (len(problem.states) + len(problem.actions) + 1)
        )
    )


class DirectGPIBatch(GPIBatch):
    """Reuse fixed-policy transport and bind retained Rust VJP for actor updates."""

    _training_method = "direct_gpi"

    def __init__(self, problem, model, kernels, cancel, spec):
        super().__init__(problem, model, kernels, cancel)
        if not all(
            callable(kernels.get(key)) for key in ("vjp_fn", "network_forward", "network_vjp")
        ):
            raise ValidationError("A GPI direta Rust requer VJP RK4 e forward/VJP do ator.")
        if kernels.get("retained_rk4") is not True:
            raise ValidationError("A GPI direta Rust requer RK4 retido.")
        self.problem = problem
        self.width = direct_batch_width(problem, spec)
        self.kernels = kernels
        self.grazing = np.empty(0, dtype=bool)

    def _forward(self, dyn, cost, x, u, **kw):
        self.check()
        retained = kw.get("retained")
        if retained is None or retained.nbytes > _DIRECT_STAGE_BYTES:
            raise ValidationError("RK4 adjunto fora do orçamento retido da GPI direta.")
        y, g, valid, terminal = self.kernel(dyn, cost, x, u, **kw)
        rows = len(x)
        if (
            y.shape != x.shape
            or g.shape != (rows,)
            or valid.shape != (rows,)
            or terminal.shape != (rows,)
            or valid.dtype != np.bool_
            or terminal.dtype != np.bool_
        ):
            raise ValidationError("Saída inválida do RK4 adjunto da GPI direta.")
        active = y[valid]
        m = self.model
        if (
            not np.isfinite(active).all()
            or not np.isfinite(g[valid]).all()
            or np.any(g[valid] < 0.0)
            or np.any(active < m.state_lower)
            or np.any(active > m.state_upper)
            or np.any(
                terminal[valid] != ((m.target_lower <= active) & (active <= m.target_upper)).all(1)
            )
        ):
            raise ValidationError("Sucessor, custo ou contato inválido do RK4 adjunto.")
        self.grazing = np.zeros(rows, dtype=bool)
        for face in self.faces:
            self.grazing[valid] |= (np.abs(active - face) <= self.face_tol).any(1)
        self.check()
        return y, g, valid, terminal

    def _vjp(self, dyn, cost, x, u, sx, cg, **kw):
        self.check()
        retained = kw.get("retained")
        if retained is None or retained.nbytes > _DIRECT_STAGE_BYTES:
            raise ValidationError("VJP RK4 da GPI direta exige fita retida dentro do orçamento.")
        y, g, dx, du, valid = self.kernels["vjp_fn"](dyn, cost, x, u, sx, cg, **kw)
        if (
            y.shape != x.shape
            or g.shape != (len(x),)
            or dx.shape != x.shape
            or du.shape != u.shape
            or valid.shape != (len(x),)
            or valid.dtype != np.bool_
            or not np.isfinite(dx[valid]).all()
            or not np.isfinite(du[valid]).all()
        ):
            raise ValidationError("Saída inválida do VJP RK4 da GPI direta.")
        self.check()
        return y, g, dx, du, valid

    def bind_score(self, critic):
        """Prepare once per training session; forward uses the current frozen weights."""
        from control_lab.core.optimal_rust_contract import compile_expression_graph
        from .harmonic_batch import BatchObjective

        p, m = self.problem, self.model
        cost = p.cost
        quadratic = hasattr(cost, "state_reference")
        symbols = [v.name for v in (*p.states, *p.actions)]
        tape, cost_tape = reverse_tapes(p)
        scalar = adjoint_problem_score(p, m, critic, cancel=self.cancel, tapes=(tape, cost_tape))
        context = {
            "vi_fn": self._forward,
            "vjp_fn": self._vjp,
            "retained_rk4": True,
            "dyn_ir": self.graph,
            "cost_ir": None
            if cost is None or quadratic
            else compile_expression_graph([cost], symbols),
            "is_quadratic_cost": quadratic,
            "counters": self.counters,
        }
        batch = BatchObjective(
            m, critic, tape, cost, cost_tape, self.cancel, self.width, rust_context=context
        )

        def score(x, u):
            x, u = np.asarray(x, dtype=float), np.asarray(u, dtype=float)
            self.check()
            if (
                not 0 < len(x) <= self.width
                or x.shape != (len(x), len(m.state_lower))
                or u.shape != (len(x), len(m.action_lower))
            ):
                raise ValidationError("Dimensões incompatíveis com o lote adjunto da GPI direta.")
            eligible = (
                ((m.state_lower <= x) & (x <= m.state_upper)).all(1)
                & ((m.action_lower <= u) & (u <= m.action_upper)).all(1)
                & ~batch.target(x)
            )
            value = np.ones(len(x), dtype=float)
            dx, du = np.zeros_like(x), np.zeros_like(u)
            valid = np.zeros(len(x), dtype=bool)
            if eligible.any():
                ids = np.flatnonzero(eligible)
                accelerated = batch.score(x[ids], u[ids])
                value[ids], dx[ids], du[ids], valid[ids] = accelerated
                # Keep the reference on discontinuity-sensitive endpoints and
                # invalid rows, which can involve graph/domain branch choices.
                fallback = np.flatnonzero(~eligible)
                scalar_ids = np.sort(np.r_[fallback, ids[self.grazing | ~accelerated.valid]])
            else:
                scalar_ids = np.arange(len(x))
            for i in scalar_ids:
                self.check()
                local = scalar(x[i], u[i])
                value[i], dx[i], du[i], valid[i] = local.value, local.dx, local.du, local.valid
            if len(scalar_ids):
                self.record("python_direct_adjoint_rows", len(scalar_ids))
            return Scores(value, dx, du, valid)

        return score
