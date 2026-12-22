"""Internal VI critic composition: domain RK4 + actual LQR boundary."""

import numpy as np

from control_lab.diagnostics import ValidationError

from .harmonic_batch import BatchObjective, Scores


class EllipsoidVI(BatchObjective):
    def __init__(self, *a, terminal, mode, **kw):
        super().__init__(*a, **kw)
        self.terminal, self.mode = terminal, mode

    def target(self, x):
        return self.terminal.contains_many(x)

    def tail(self, x):
        # Parent tail applies the target mask; evaluate the critic only on
        # non-contact rows and use the physical terminal derivative otherwise.
        hit, w, dx = self.terminal.boundary_many(x, self.mode)
        if (~hit).any():
            y, saved, _ = self.network.forward(self.model.normalize_state(x[~hit]))
            p = self.network.params
            b = y * (1 - y)
            for j in range(len(saved) - 1, 0, -1):
                b = (b @ p[2 * j].T) * (saved[j] > 0)
            w[~hit], dx[~hit] = y[:, 0], (b @ p[0].T) / self.scale
        return w, dx

    def evaluate(self, scalar, x, u):
        self.check()
        if len(x) > self.width:
            results = [
                self.evaluate(scalar, x[i : i + self.width], u[i : i + self.width])
                for i in range(0, len(x), self.width)
            ]
            return Scores(*(np.concatenate(a) for a in zip(*results, strict=True)))
        m = self.model
        eligible = ((x >= m.state_lower) & (x <= m.state_upper)).all(1) & (
            (u >= m.action_lower) & (u <= m.action_upper)
        ).all(1)
        indices = np.flatnonzero(eligible)
        eligible[indices] = ~self.target(x[indices]) if len(indices) else False
        indices = np.flatnonzero(eligible)
        val, dx, du = np.ones(len(x)), np.zeros_like(x), np.zeros_like(u)
        valid = np.zeros(len(x), dtype=bool)
        if len(indices):
            out = self.score(x[indices], u[indices])
            val[indices], dx[indices], du[indices], valid[indices] = out
        # Reference remains authoritative on absorbing origins/rejected rows.
        fallback = np.flatnonzero(~valid)
        for i in fallback:
            ref = scalar(x[i], u[i])
            val[i], dx[i], du[i], valid[i] = ref.value, ref.dx, ref.du, ref.valid
        counters = self.rust_context["counters"]
        if len(fallback):
            counters["python_ellipsoid_adjoint_rows"] = counters.get(
                "python_ellipsoid_adjoint_rows", 0
            ) + len(fallback)
        self.check()
        return Scores(val, dx, du, valid)

    def hold(self, x, u, reverse=False):
        """Detached C sampling: domain RK4 and scalar cost/ambiguous-row replay."""
        ctx = self.rust_context
        if not reverse and ctx.get("point_d_active"):
            return self._d_hold(x, u)
        if reverse or not ctx.get("ellipsoid_refit_c"):
            return super().hold(x, u, reverse=reverse)
        self.check()
        m = self.model
        eligible = (
            np.isfinite(x).all(1)
            & ((x >= m.state_lower) & (x <= m.state_upper)).all(1)
            & ((u >= m.action_lower) & (u <= m.action_upper)).all(1)
        )
        ids = np.flatnonzero(eligible)
        y, cost, ok = x.copy(), np.zeros(len(x)), np.zeros(len(x), dtype=bool)
        counters = ctx["counters"]
        if len(ids):
            retained = np.empty((len(ids), m.substeps, 4, self.n), dtype=np.float64)
            endpoint, _, valid, _ = ctx["vi_fn"](
                ctx["dyn_ir"],
                None,
                x[ids],
                u[ids],
                dt=m.dt,
                substeps=m.substeps,
                x_lo=m.state_lower,
                x_hi=m.state_upper,
                t_lo=m.target_lower,
                t_hi=m.target_upper,
                retained=retained,
            )
            hit, grazing = self.terminal.classify_many(endpoint[valid])
            tol = (
                32
                * np.finfo(float).eps
                * np.maximum(1, np.maximum(abs(m.state_lower), abs(m.state_upper)))
            )
            close = (
                (abs(endpoint[valid] - m.state_lower) <= tol)
                | (abs(endpoint[valid] - m.state_upper) <= tol)
            ).any(1)
            for i, row, contact, near in zip(
                ids[valid], endpoint[valid], hit, grazing | close, strict=True
            ):
                if near:
                    continue
                tr = m._finish_transition(x[i], u[i], row, m.dt, bool(contact))
                key = "python_c_visited_cost_rows"
                counters[key] = counters.get(key, 0) + 1
                if tr.status == "ok":
                    y[i], cost[i], ok[i] = tr.x_next, tr.cost, True
        # Preserve the scalar reference's first invalidity/near-contact decision.
        for i in np.flatnonzero(~ok):
            self.check()
            tr = m.transition(x[i], u[i], cancel_check=self.cancel)
            key = "python_c_visited_rechecks"
            counters[key] = counters.get(key, 0) + 1
            if tr.status == "ok":
                y[i], cost[i], ok[i] = tr.x_next, tr.cost, True
        self.check()
        return y, cost, ok, (None, None, None, None, None)

    def _d_hold(self, x, u):
        """D replay must use exactly the same retained forward branch and cost."""
        self.check()
        m = self.model
        retained = np.empty((len(x), m.substeps, 4, self.n), dtype=np.float64)
        y, g, ok, _ = self._rust_forward_batch(x, u, retained)
        classified, grazing = self.terminal.classify_many(y[ok])
        hit = np.zeros(len(x), dtype=bool)
        hit[ok] = classified
        tol = (
            32
            * np.finfo(float).eps
            * np.maximum(1, np.maximum(abs(m.state_lower), abs(m.state_upper)))
        )
        close = ((abs(y[ok] - m.state_lower) <= tol) | (abs(y[ok] - m.state_upper) <= tol)).any(1)
        if (grazing | close).any():
            raise ValidationError("Percurso D LQR ambíguo; repetir bloco escalar.")
        # A rejected native lane is not itself the reference classification.
        counters = self.rust_context["counters"]
        for i in np.flatnonzero(~ok):
            self.check()
            tr = m.transition(x[i], u[i], cancel_check=self.cancel)
            counters["python_d_classification_rows"] = (
                counters.get("python_d_classification_rows", 0) + 1
            )
            if tr.status == "ok":
                raise ValidationError("Classificação D LQR divergente; repetir bloco escalar.")
        self.check()
        return y, g, ok, hit

    def _rust_forward_batch(self, x, u, retained=None):
        if retained is None:
            raise ValidationError("VI elipsoidal requer RK4 retido.")
        return super()._rust_forward_batch(x, u, retained)


def checked_domain_hold(kernel, counters):
    """Check the additive primitive without accepting shape/terminal spoofing."""

    def checked(ir, cost, x, u, **kw):
        y, g, valid, terminal = kernel(ir, cost, x, u, **kw)
        n = len(x)
        if (
            y.shape != x.shape
            or g.shape != (n,)
            or valid.shape != (n,)
            or terminal.shape != (n,)
            or valid.dtype != np.bool_
            or terminal.dtype != np.bool_
            or terminal.any()
            or not np.isfinite(y[valid]).all()
            or not np.isfinite(g[valid]).all()
            or np.any(y[valid] < kw["x_lo"])
            or np.any(y[valid] > kw["x_hi"])
        ):
            raise ValidationError("Resultado inválido de RK4 domínio-only da VI elipsoidal.")
        counters["rust_domain_rk4_batches"] = counters.get("rust_domain_rk4_batches", 0) + 1
        counters["rust_domain_rk4_rows"] = counters.get("rust_domain_rk4_rows", 0) + n
        return y, g, valid, terminal

    return checked
