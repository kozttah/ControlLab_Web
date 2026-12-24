"""Bounded batches for harmonic VI with box targets. Scalar code remains the oracle."""

from typing import NamedTuple

import numpy as np

from control_lab.diagnostics import CancelledError, ValidationError


class Scores(NamedTuple):
    value: np.ndarray
    dx: np.ndarray
    du: np.ndarray
    valid: np.ndarray


class BatchObjective:
    """Reuse the expression tapes. No RK stages survive a call to score()."""

    def __init__(self, model, network, tape, cost, cost_tape, cancel, width, *, rust_context=None):
        self.model = model
        self.network = network
        self.tape = tape
        self.cost = cost
        self.cost_tape = cost_tape
        self.cancel = cancel
        self.width = width
        self.n = len(model.state_lower)
        self.scale = (model.state_upper - model.state_lower) / 2
        self.rust_context = rust_context

    def check(self):
        if self.cancel is not None and self.cancel():
            raise CancelledError("Lote harmônico cancelado.")

    def target(self, x):
        m = self.model
        return ((x >= m.target_lower) & (x <= m.target_upper)).all(axis=1)

    def tail(self, x):
        if self.rust_context is not None:
            counters = self.rust_context["counters"]
            counters["python_mlp_evals"] = counters.get("python_mlp_evals", 0) + 1
        w, saved, _ = self.network.forward(self.model.normalize_state(x))
        w = np.where(self.target(x)[:, None], 0.0, w)
        b = w * (1 - w)
        p = self.network.params
        for j in range(len(saved) - 1, 0, -1):
            b = (b @ p[2 * j].T) * (saved[j] > 0)
        return w[:, 0], (b @ p[0].T) / self.scale

    def running(self, x, u, reverse):
        c = self.cost
        if c is None:
            return np.ones(len(x)), np.zeros_like(x), np.zeros_like(u)
        if self.cost_tape is not None:
            v, t = self.cost_tape.forward(np.column_stack((x, u)))
            if not reverse:
                return v[:, 0], None, None
            g = self.cost_tape.backward(t, np.ones_like(v))
            return v[:, 0], g[:, : self.n], g[:, self.n :]
        x = x - c.state_reference
        u = u - c.action_reference
        q = x @ np.asarray(c.q).T
        r = u @ np.asarray(c.r).T
        v = c.constant + (x * q).sum(1) + (u * r).sum(1)
        return v, 2 * q, 2 * r

    def _rust_forward_batch(self, x, u, retained=None):
        ctx = self.rust_context
        m = self.model
        ok = ((m.action_lower <= u) & (u <= m.action_upper)).all(1)
        y, g_rust, adm_rust, _term = ctx["vi_fn"](
            ctx["dyn_ir"],
            ctx["cost_ir"],
            x,
            u,
            dt=m.dt,
            substeps=m.substeps,
            x_lo=m.state_lower,
            x_hi=m.state_upper,
            t_lo=m.target_lower,
            t_hi=m.target_upper,
            **({"retained": retained} if retained is not None else {}),
        )
        counters = ctx["counters"]
        counters["rust_vi_batches"] = counters.get("rust_vi_batches", 0) + 1
        counters["rust_vi_rows"] = counters.get("rust_vi_rows", 0) + len(x)
        ok &= adm_rust
        y = np.where(ok[:, None], y, x)
        if ctx["is_quadratic_cost"]:
            l0, x0, u0 = self.running(x, u, True)
            l1, x1, u1 = self.running(y, u, True)
            g = m.dt * (l0 / 2 + l1 / 2)
            ok &= (l0 > 0) & ((l1 > 0) | ((l1 == 0) & self.target(y))) & (g > 0) & np.isfinite(g)
            return y, np.where(ok, g, 0.0), ok, (x0, u0, x1, u1)
        if ctx["cost_ir"] is not None:
            l0, _, _ = self.running(x, u, False)
            l1, _, _ = self.running(y, u, False)
            ok &= (l0 > 0) & ((l1 > 0) | ((l1 == 0) & self.target(y))) & (g_rust > 0)
            ok &= np.isfinite(g_rust)
        else:
            ok &= (g_rust > 0) & np.isfinite(g_rust)
        # Inadmissible Rust rows may carry +inf; keep the mask, not that cost.
        return y, np.where(ok, g_rust, 0.0), ok, None

    def hold(self, x, u, reverse=False):
        """Hold one command. Reject a row before evaluating any out-of-box stage."""
        if self.rust_context is not None and not reverse:
            self.check()
            y, g, ok, _ = self._rust_forward_batch(x, u)
            return y, g, ok, (None, None, None, None, None)
        m = self.model
        h = m.dt / m.substeps
        ok = ((m.action_lower <= u) & (u <= m.action_upper)).all(1)
        saved = []

        def inside(z):
            return ((m.state_lower <= z) & (z <= m.state_upper)).all(1)

        def f(z):
            ok[:] &= inside(z)
            # Substitute an in-domain origin for dead lanes. Its values are discarded.
            return self.tape.forward(np.column_stack((np.where(ok[:, None], z, x), u)))

        y = x
        for _ in range(m.substeps):
            self.check()
            k1, t1 = f(y)
            k2, t2 = f(y + h / 2 * k1)
            k3, t3 = f(y + h / 2 * k2)
            k4, t4 = f(y + h * k3)
            y = y + h * (k1 / 6 + k2 / 3 + k3 / 3 + k4 / 6)
            ok &= inside(y)
            if reverse:
                saved.append((t1, t2, t3, t4))
        y = np.where(ok[:, None], y, x)
        l0, x0, u0 = self.running(x, u, reverse)
        l1, x1, u1 = self.running(y, u, reverse)
        g = m.dt * (l0 / 2 + l1 / 2)
        ok &= (l0 > 0) & ((l1 > 0) | ((l1 == 0) & self.target(y))) & (g > 0)
        ok &= np.isfinite(g)
        return y, g, ok, (saved, x0, u0, x1, u1)

    def rollout(self, actor, origins, horizon):
        """Keep only the sampled states, controls and stage costs for replay."""
        x = np.array(origins, dtype=float, copy=True)
        valid = np.ones(len(x), dtype=bool)
        path = []
        point_d = self.rust_context is not None and self.rust_context.get("point_d_active") is True
        active = ~self.target(x) if point_d else None
        for _ in range(horizon):
            self.check()
            ids = np.flatnonzero(valid & (active if point_d else ~self.target(x)))
            if not len(ids):
                break
            state = x[ids]
            if point_d:
                from .actor_network import checked_point_d_forward

                y, _, signature = checked_point_d_forward(
                    actor, self.model.normalize_state(state), self.rust_context["counters"]
                )
            else:
                y = actor.forward(self.model.normalize_state(state))[0]
            cmd = self.model.denormalize_action(y)
            successor, stage, ok, info = self.hold(state, cmd)
            if point_d:
                path.append((ids, state, cmd, stage, successor.copy(), info.copy(), signature))
                active[ids] &= ~info
            else:
                path.append((ids, state, cmd, stage))
            valid[ids] &= ok
            x[ids] = successor
        return x, valid, path

    def score(self, x, u, tail=None, *, _hold_request=None):
        """Physical adjoints for nonterminal origins, including any supplied future VJP."""
        if self.rust_context is not None:
            return self._score_rust(x, u, tail=tail)
        if _hold_request is None or getattr(_hold_request, "batch", None) is not self:
            y, g, ok, (saved, x0, u0, x1, u1) = self.hold(x, u, reverse=True)
        else:
            y, g, ok, (saved, x0, u0, x1, u1) = _hold_request.hold(x, u)
        w, b = self.tail(y) if tail is None else tail
        inv = 1 / (1 + g * (1 - w))
        weight = (((1 - w) * inv) ** 2 * (self.model.dt / 2))[:, None]
        lam = b * inv[:, None] ** 2 + weight * x1
        du = weight * (u0 + u1)
        h = self.model.dt / self.model.substeps
        n = self.n
        for t1, t2, t3, t4 in reversed(saved):
            self.check()
            q4 = self.tape.backward(t4, h / 6 * lam)
            q3 = self.tape.backward(t3, h / 3 * lam + h * q4[:, :n])
            q2 = self.tape.backward(t2, h / 3 * lam + h / 2 * q3[:, :n])
            q1 = self.tape.backward(t1, h / 6 * lam + h / 2 * q2[:, :n])
            v = q1 + q2 + q3 + q4
            lam = lam + v[:, :n]
            du += v[:, n:]
        dx = lam + weight * x0
        val = (w + g * (1 - w)) * inv
        ok &= (w >= 0) & (w <= 1) & np.isfinite(dx).all(1) & np.isfinite(du).all(1)
        return Scores(
            np.where(ok, val, 1.0),
            np.where(ok[:, None], dx, 0.0),
            np.where(ok[:, None], du, 0.0),
            ok,
        )

    def _score_rust(self, x, u, tail=None, *, expected=None):
        ctx = self.rust_context
        self.check()
        retained = None
        if ctx.get("retained_rk4"):
            shape = (len(x), self.model.substeps, 4, self.n)
            if len(x) * self.model.substeps * 4 * self.n <= 1_048_576:
                retained = np.empty(shape, dtype=np.float64)
        y, g, ok, quad_grads = self._rust_forward_batch(x, u, retained)
        if expected is not None:
            endpoint, stage, hit = expected
            if (
                not ok.all()
                or y.tobytes() != endpoint.tobytes()
                or g.tobytes() != stage.tobytes()
                or not np.array_equal(self.target(y), hit)
            ):
                raise ValidationError("Repropagação D não coincide com a trajetória.")
        w, b = self.tail(y) if tail is None else tail
        counters = ctx["counters"]
        compose = ctx.get("compose_fn")
        if compose is not None:
            val, scale_x, cot_g = compose(g, w)
            counters["rust_vi_compose_rows"] = counters.get("rust_vi_compose_rows", 0) + len(x)
        else:
            inv = 1.0 / (1.0 + g * (1.0 - w))
            val = (w + g * (1.0 - w)) * inv
            scale_x = inv**2
            cot_g = ((1.0 - w) * inv) ** 2
        cot_x = b * scale_x[:, None]
        if quad_grads is not None:
            x0_g, u0_g, x1_g, u1_g = quad_grads
            weight = (cot_g * (self.model.dt / 2.0))[:, None]
            cot_x_eff = cot_x + weight * x1_g
            cot_g_eff = np.zeros(len(x), dtype=np.float64)
        else:
            x0_g = u0_g = u1_g = weight = None
            cot_x_eff = cot_x
            cot_g_eff = cot_g

        # The forward sweep already rejected dead rows; their physical
        # adjoints are ignored. Do not integrate those rows a second time.
        live = np.flatnonzero(ok & (w >= 0) & (w <= 1))
        dx = np.zeros_like(x)
        du = np.zeros_like(u)
        vjp_ok = np.zeros(len(x), dtype=bool)
        counters["vjp_rejected_rows"] = counters.get("vjp_rejected_rows", 0) + (len(x) - len(live))
        if len(live):
            extra = {}
            if retained is not None:
                extra = {"endpoint": y[live], "retained": retained[live]}
            _y2, _g2, dx_live, du_live, valid = ctx["vjp_fn"](
                ctx["dyn_ir"],
                ctx["cost_ir"],
                x[live],
                u[live],
                cot_x_eff[live],
                cot_g_eff[live],
                dt=self.model.dt,
                substeps=self.model.substeps,
                **extra,
            )
            if expected is not None and (_y2.tobytes() != y[live].tobytes() or not valid.all()):
                raise ValidationError("Adjunto retido D não coincide com o endpoint.")
            if retained is not None:
                counters["rust_saved_rk4_rows"] = counters.get("rust_saved_rk4_rows", 0) + len(live)
            dx[live], du[live], vjp_ok[live] = dx_live, du_live, valid
            counters["rust_actor_vjp_batches"] = counters.get("rust_actor_vjp_batches", 0) + 1
            counters["rust_actor_vjp_rows"] = counters.get("rust_actor_vjp_rows", 0) + len(live)
        if quad_grads is not None:
            dx = dx + weight * x0_g
            du = du + weight * (u0_g + u1_g)
        ok &= vjp_ok & (w >= 0) & (w <= 1) & np.isfinite(dx).all(1) & np.isfinite(du).all(1)
        return Scores(
            np.where(ok, val, 1.0),
            np.where(ok[:, None], dx, 0.0),
            np.where(ok[:, None], du, 0.0),
            ok,
        )

    def evaluate(self, scalar, x, u, *, _hold_request=None):
        """Isolate expression singularities and preserve scalar terminal semantics."""
        self.check()
        if len(x) > self.width:
            parts = [
                self.evaluate(scalar, x[i : i + self.width], u[i : i + self.width])
                for i in range(0, len(x), self.width)
            ]
            return Scores(*(np.concatenate(a) for a in zip(*parts, strict=True)))
        m = self.model
        inside = ((x >= m.state_lower) & (x <= m.state_upper)).all()
        legal = ((u >= m.action_lower) & (u <= m.action_upper)).all()
        eligible = inside and legal and not self.target(x).any()
        if _hold_request is not None and getattr(_hold_request, "batch", None) is not self:
            _hold_request = None
        if eligible:
            try:
                with np.errstate(over="raise", invalid="raise", divide="raise"):
                    if _hold_request is None:
                        return self.score(x, u)
                    success = False
                    try:
                        result = self.score(x, u, _hold_request=_hold_request)
                        success = True
                        return result
                    finally:
                        _hold_request.finish(success)
            except CancelledError:
                raise
            except (ValidationError, ArithmeticError, ValueError):
                if self.rust_context is not None:
                    counters = self.rust_context["counters"]
                    counters["python_scalar_fallbacks"] = counters.get(
                        "python_scalar_fallbacks", 0
                    ) + len(x)
        if self.rust_context is not None and not eligible:
            counters = self.rust_context["counters"]
            counters["python_scalar_boundary_rows"] = counters.get(
                "python_scalar_boundary_rows", 0
            ) + len(x)
        rows = [scalar(state, cmd) for state, cmd in zip(x, u, strict=True)]
        return Scores(*(np.asarray([getattr(r, k) for r in rows]) for k in Scores._fields))


def _slot_rows(u, enabled, seen):
    """Original per-row deduplication, retaining order of each eligible lane."""
    take = enabled.copy()
    for earlier in seen:
        take &= (u != earlier).any(1)
    seen.append(np.where(enabled[:, None], u, np.nan))
    return np.flatnonzero(take)


def _apply_slot(r, u, rows, ids, best_du, outputs):
    """Original strict tie order, mask and accepted-gradient update."""
    actions, values, gradients, admissible = outputs
    dest = ids[rows]
    better = r.valid & (r.value >= 0) & (r.value <= 1)
    better &= ~admissible[dest] | (r.value < values[dest])
    idx = dest[better]
    actions[idx] = u[better]
    values[idx] = r.value[better]
    gradients[idx] = r.dx[better]
    best_du[rows[better]] = r.du[better]
    admissible[idx] = True


def greedy_batch(score, batch, x, lo, hi, nominal, steps, gn, cancel, outputs):
    """Same tie order, per-row deduplication and frozen descent base as scalar VI."""
    actions, values, gradients, admissible = outputs
    rust_greedy = batch.rust_context.get("greedy_fn") if batch.rust_context is not None else None
    if rust_greedy is not None:
        counters = batch.rust_context["counters"]
        count = 0
        for first in range(0, len(x), batch.width):
            block = slice(first, first + batch.width)
            n = rust_greedy(
                lambda states, commands: batch.evaluate(score, states, commands),
                None
                if gn is None
                else lambda states, commands: _proposals(gn, batch, states, commands),
                cancel,
                x[block],
                lo,
                hi,
                nominal,
                steps,
                tuple(out[block] for out in outputs),
            )
            counters["rust_greedy_calls"] = counters.get("rust_greedy_calls", 0) + 1
            counters["rust_greedy_candidates"] = counters.get("rust_greedy_candidates", 0) + n
            count += n
        return count
    midpoint, half = hi / 2 + lo / 2, hi / 2 - lo / 2
    count = 0
    for start in range(0, len(x), batch.width):
        states = x[start : start + batch.width]
        ids = np.arange(start, start + len(states))
        best_du = np.zeros((len(ids), len(lo)))
        seen = []

        def consider(u, enabled, seen=seen, states=states, ids=ids, best_du=best_du):
            nonlocal count
            if cancel is not None and cancel():
                raise CancelledError("Busca VI cancelada.")
            rows = _slot_rows(u, enabled, seen)
            if not rows.size:
                return
            r = batch.evaluate(score, states[rows], u[rows])
            count += len(rows)
            _apply_slot(r, u[rows], rows, ids, best_du, outputs)

        all_rows = np.ones(len(ids), dtype=bool)
        initial = np.broadcast_to(nominal, best_du.shape)
        consider(initial, all_rows)
        for j in range(len(lo)):
            for edge in (lo[j], hi[j]):
                candidate = initial.copy()
                candidate[:, j] = edge
                consider(candidate, all_rows)
        with np.errstate(over="ignore", invalid="ignore"):
            base = np.clip((actions[ids] - midpoint) / half, -1.0, 1.0)
            direction = -best_du * half
            scale = np.max(np.abs(direction), axis=1)
            active = admissible[ids] & np.isfinite(scale) & (scale > 0)
            for step in steps:
                if step:
                    z = np.clip(
                        base + step * direction / np.where(active, scale, 1)[:, None], -1, 1
                    )
                    consider(np.clip(midpoint + z * half, lo, hi), active)
        if gn is not None:
            candidate = initial.copy()
            live = np.flatnonzero(admissible[ids])
            if not len(live):
                continue
            z = _proposals(gn, batch, states[live], actions[ids[live]])
            candidate[live] = np.clip(midpoint + np.clip(z, -1, 1) * half, lo, hi)
            consider(candidate, admissible[ids])
    return count


def _proposals(gn, batch, states, commands):
    counters = batch.rust_context["counters"] if batch.rust_context is not None else None
    rust_gn = batch.rust_context.get("gn_fn") if batch.rust_context is not None else None
    native = rust_gn or getattr(gn, "propose_batch", None)
    if native is not None and not batch.target(states).any():
        try:
            with np.errstate(over="raise", invalid="raise", divide="raise"):
                physical = native(batch, states, commands)
                z = batch.model.normalize_action(physical)
                if z.shape == commands.shape and np.isfinite(z).all():
                    if rust_gn is not None:
                        counters["rust_gn_proposal_calls"] = (
                            counters.get("rust_gn_proposal_calls", 0) + 1
                        )
                    return z
        except CancelledError:
            raise
        except (ValidationError, ArithmeticError, ValueError, np.linalg.LinAlgError):
            pass
    if counters is not None:
        counters["python_scalar_gn_rows"] = counters.get("python_scalar_gn_rows", 0) + len(states)
    proposals = []
    for x, u in zip(states, commands, strict=True):
        batch.check()
        z = np.asarray(gn(x, u.copy()), dtype=float)
        if z.shape != u.shape or not np.isfinite(z).all():
            raise ValidationError("Proposta Gauss–Newton inválida para VI.")
        proposals.append(z)
    return np.asarray(proposals)
