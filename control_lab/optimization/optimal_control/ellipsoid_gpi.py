"""Conventional GPI: domain integration with a separately evaluated LQR region."""

from time import perf_counter_ns

import numpy as np

from control_lab.core.optimal_rust_contract import compile_expression_graph
from control_lab.diagnostics import ValidationError

from .ellipsoid_vi import checked_domain_hold
from .gpi_batch import GPI_BATCH_ROWS, GPIBatch
from .meshless_model import Transition

ELLIPSOID_RETAIN_BYTES = 2 * 1024**2


class EllipsoidGPI(GPIBatch):
    """Reuse scalar cost and failure semantics while batching admissible holds."""

    _training_method = "gpi"

    def __init__(self, problem, model, kernels, cancel, *, counters=None):
        if (
            getattr(problem, "training_method", None) != self._training_method
            or getattr(problem, "terminal_lqr", None) is None
            or not hasattr(problem.terminal_controller, "boundary_many")
            or hasattr(problem, "dynamics_at")
        ):
            raise ValidationError("Composição GPI Rust requer modelo declarativo e elipse LQR.")
        if not callable(kernels.get("domain_vi_fn")) or kernels.get("retained_rk4") is not True:
            raise ValidationError("Composição GPI LQR requer RK4 retido apenas de domínio.")
        self.model, self.cancel = model, cancel
        self.terminal = problem.terminal_controller
        self.counters: dict[str, int] = {} if counters is None else counters
        self.trace: dict[str, int] | None = {} if kernels.get("trace_breakdown") is True else None
        self.kernel = checked_domain_hold(kernels["domain_vi_fn"], self.counters)
        self.graph = compile_expression_graph(
            problem.dynamics, [v.name for v in (*problem.states, *problem.actions)]
        )
        self.unit_cost = problem.cost is None

    def accepted_hold(self):
        """Hook for consumers requiring evidence of actually used native endpoints."""

    def transitions(self, x, u):
        self.check()
        m = self.model
        if not 0 < len(x) <= 3 * GPI_BATCH_ROWS:
            raise ValidationError("Tamanho inválido do lote elipsoidal GPI.")
        eligible = (
            np.isfinite(x).all(1)
            & ((m.state_lower <= x) & (x <= m.state_upper)).all(1)
            & ((m.action_lower <= u) & (u <= m.action_upper)).all(1)
        )
        ids = np.flatnonzero(eligible)
        rows: list[Transition | None] = [None] * len(x)
        absorbed = self.terminal.contains_many(x[ids]) if len(ids) else np.empty(0, dtype=bool)
        for i in ids[absorbed]:
            rows[i] = Transition(x[i].copy(), 0.0, "ok", True)
        ids = ids[~absorbed]
        width = ELLIPSOID_RETAIN_BYTES // (8 * m.substeps * 4 * len(m.state_lower))
        for begin in range(0, len(ids), width):
            self.check()
            selected = ids[begin : begin + width]
            retained = np.empty((len(selected), m.substeps, 4, len(m.state_lower)))
            t_k0 = perf_counter_ns() if self.trace is not None else 0
            y, _, valid, _ = self.kernel(
                self.graph,
                None,
                x[selected],
                u[selected],
                dt=m.dt,
                substeps=m.substeps,
                x_lo=m.state_lower,
                x_hi=m.state_upper,
                t_lo=m.target_lower,
                t_hi=m.target_upper,
                retained=retained,
            )
            if self.trace is not None:
                self.trace["rust_kernel_ns"] = (
                    self.trace.get("rust_kernel_ns", 0) + perf_counter_ns() - t_k0
                )
            self.record("rust_rk4_batches", 1)
            self.record("rust_rk4_rows", len(selected))
            t_c0 = perf_counter_ns() if self.trace is not None else 0
            endpoint = y[valid]
            hits, close_to_terminal = self.terminal.classify_many(endpoint)
            # Keep the original domain result near machine-rounding faces.
            tol = (
                32
                * np.finfo(float).eps
                * np.maximum(1, np.maximum(abs(m.state_lower), abs(m.state_upper)))
            )
            close_to_domain = (
                (np.abs(endpoint - m.state_lower) <= tol)
                | (np.abs(endpoint - m.state_upper) <= tol)
            ).any(1)
            for i, row, hit, near in zip(
                selected[valid], endpoint, hits, close_to_domain | close_to_terminal, strict=True
            ):
                if near:
                    continue
                if self.unit_cost:
                    rows[i] = Transition(row, m.dt, "ok", bool(hit))
                    self.accepted_hold()
                    continue
                self.record("python_cost_rows", 1)
                try:
                    l0 = m.problem.cost_at(x[i], u[i])
                    l1 = m.problem.cost_at(row, u[i])
                    cost = m.dt * (0.5 * l0 + 0.5 * l1)
                    if (
                        not all(np.isfinite(v) for v in (l0, l1, cost))
                        or l0 <= 0
                        or l1 < 0
                        or (l1 == 0 and not hit)
                        or cost <= 0
                    ):
                        raise ArithmeticError("invalid stage cost")
                except (ValidationError, ArithmeticError, ValueError):
                    rows[i] = Transition(row, None, "invalid_cost", bool(hit))
                else:
                    rows[i] = Transition(row, cost, "ok", bool(hit))
                    self.accepted_hold()
            if self.trace is not None:
                self.trace["classification_cost_ns"] = (
                    self.trace.get("classification_cost_ns", 0) + perf_counter_ns() - t_c0
                )
        for i, row in enumerate(rows):
            if row is None:
                self.check()
                t_c1 = perf_counter_ns() if self.trace is not None else 0
                self.record("python_rk4_classification_rows", 1)
                rows[i] = m.transition(x[i], u[i], cancel_check=self.cancel)
                if self.trace is not None:
                    self.trace["classification_cost_ns"] = (
                        self.trace.get("classification_cost_ns", 0) + perf_counter_ns() - t_c1
                    )
        self.check()
        return rows
