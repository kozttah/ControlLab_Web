"""Direct-GPI actor adjoints retain the actual LQR endpoint value and cotangent."""

import numpy as np

from control_lab.core.optimal_rust_contract import compile_expression_graph
from control_lab.diagnostics import ValidationError

from .direct_gpi_batch import direct_workspace_bound
from .ellipsoid_gpi import ELLIPSOID_RETAIN_BYTES, EllipsoidGPI
from .ellipsoid_vi import EllipsoidVI, checked_domain_hold
from .reverse_objective import adjoint_problem_score, reverse_tapes


class _DirectAdjointBatch(EllipsoidVI):
    """Reject grazing endpoints from the batch for full scalar replay."""

    def _rust_forward_batch(self, x, u, retained=None):
        y, g, ok, cost_grad = super()._rust_forward_batch(x, u, retained)
        ids = np.flatnonzero(ok)
        if len(ids):
            endpoints = y[ids]
            _, grazing = self.terminal.classify_many(endpoints)
            m = self.model
            tol = (
                32
                * np.finfo(float).eps
                * np.maximum(1.0, np.maximum(abs(m.state_lower), abs(m.state_upper)))
            )
            near_domain = (
                (abs(endpoints - m.state_lower) <= tol) | (abs(endpoints - m.state_upper) <= tol)
            ).any(1)
            ok[ids[grazing | near_domain]] = False
        return y, g, ok, cost_grad


class EllipsoidDirect(EllipsoidGPI):
    _training_method = "direct_gpi"

    def __init__(self, problem, model, kernels, cancel, spec):
        super().__init__(problem, model, kernels, cancel)
        if not callable(kernels.get("vjp_fn")):
            raise ValidationError("Composição GPI direta LQR requer adjunto RK4 retido.")
        self.width = max(
            1,
            min(
                128,
                spec.batch_size,
                ELLIPSOID_RETAIN_BYTES // (8 * 4 * model.substeps * len(model.state_lower)),
            ),
        )
        self.problem, self.kernels = problem, kernels
        self.actor_counters: dict[str, int] = {}
        self.actor_terminal: dict[str, int] = {}

    def bind_score(self, critic):
        p, m = self.problem, self.model
        cost = p.cost
        quadratic = hasattr(cost, "state_reference")
        tapes = reverse_tapes(p)
        symbols = [v.name for v in (*p.states, *p.actions)]
        scalar = adjoint_problem_score(p, m, critic, cancel=self.cancel, tapes=tapes)
        domain_hold = checked_domain_hold(self.kernels["domain_vi_fn"], self.actor_counters)

        def vjp(ir, cost_ir, x, u, sx, cg, **kw):
            self.check()
            retained = kw.get("retained")
            if retained is None or retained.nbytes > ELLIPSOID_RETAIN_BYTES:
                raise ValidationError("Adjunto LQR da GPI direta exige buffer RK4 retido.")
            y, g, dx, du, valid = self.kernels["vjp_fn"](ir, cost_ir, x, u, sx, cg, **kw)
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
                raise ValidationError("Saída inválida do VJP retido LQR da GPI direta.")
            self.check()
            return y, g, dx, du, valid

        ctx = {
            "vi_fn": domain_hold,
            "vjp_fn": vjp,
            "retained_rk4": True,
            "dyn_ir": self.graph,
            "cost_ir": None
            if cost is None or quadratic
            else compile_expression_graph([cost], symbols),
            "is_quadratic_cost": quadratic,
            "counters": self.actor_counters,
        }
        batch = _DirectAdjointBatch(
            m,
            critic,
            tapes[0],
            cost,
            tapes[1],
            self.cancel,
            self.width,
            rust_context=ctx,
            terminal=self.terminal,
            mode=p.terminal_lqr.terminal_value,
        )

        def score(x, u):
            # Terminal lookups during adjoint evaluation belong only to the actor.
            report = self.terminal.report
            self.terminal.report = self.actor_terminal
            try:
                return batch.evaluate(
                    scalar, np.asarray(x, dtype=float), np.asarray(u, dtype=float)
                )
            finally:
                self.terminal.report = report

        return score


def ellipsoid_direct_workspace_bound(problem, spec):
    return max(direct_workspace_bound(problem, spec), 5 * ELLIPSOID_RETAIN_BYTES)
