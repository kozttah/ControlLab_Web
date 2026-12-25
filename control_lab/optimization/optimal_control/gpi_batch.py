"""Internal, bounded Rust adapter for the conventional GPI held-step schedule."""

from time import perf_counter_ns

import numpy as np

from control_lab.core.optimal_rust_contract import compile_expression_graph
from control_lab.diagnostics import CancelledError, ValidationError

from .meshless_model import Transition

GPI_BATCH_ROWS = 128


class GPIBatch:
    """Accelerate admissible holds; preserve scalar failure classifications on rejects."""

    _training_method = "gpi"

    def __init__(self, problem, model, kernels, cancel):
        if (
            getattr(problem, "training_method", "gpi") != self._training_method
            or getattr(problem, "terminal_lqr", None) is not None
            or hasattr(problem, "dynamics_at")
        ):
            raise ValidationError(
                f"GPI Rust em lotes ({self._training_method}) requer modelo declarativo e alvo caixa."
            )
        self.model = model
        self.cancel = cancel
        self.kernel = kernels.get("vi_fn")
        self._gn_observer = kernels.get("vi_gpi_gn_observed")
        if not callable(self.kernel):
            raise ValidationError("Kernel RK4 ausente na GPI Rust.")
        self.graph = compile_expression_graph(
            problem.dynamics, [v.name for v in (*problem.states, *problem.actions)]
        )
        self.unit_cost = problem.cost is None
        self.counters: dict[str, int] = {}
        self.trace: dict[str, int] | None = {} if kernels.get("trace_breakdown") is True else None
        faces = (model.target_lower, model.target_upper, model.state_lower, model.state_upper)
        self.faces = np.asarray(faces)
        self.face_tol = (
            32
            * np.finfo(float).eps
            * np.maximum(1.0, np.maximum(abs(model.state_lower), abs(model.state_upper)))
        )

    def record(self, key, delta):
        self.counters[key] = self.counters.get(key, 0) + delta

    def check(self):
        if self.cancel():
            raise CancelledError("Lote GPI cancelado.")

    def transitions(self, x, u, *, gn_trial_or_stencil: bool = False):
        self.check()
        m = self.model
        if not 0 < len(x) <= 3 * GPI_BATCH_ROWS:
            raise ValidationError("Tamanho inválido do lote RK4 da GPI.")
        eligible = (
            np.isfinite(x).all(1)
            & ((m.state_lower <= x) & (x <= m.state_upper)).all(1)
            & ((m.action_lower <= u) & (u <= m.action_upper)).all(1)
        )
        ids = np.flatnonzero(eligible)
        results: list[Transition | None] = [None] * len(x)
        if len(ids):
            kernel = self.kernel
            observed = self._gn_observer
            if gn_trial_or_stencil is True and callable(observed):
                kernel = observed
            t_k0 = perf_counter_ns() if self.trace is not None else 0
            y, _, valid, terminal = kernel(
                self.graph,
                None,  # Keep the conventional GPI's scalar cost evaluator for nonunit costs.
                x[ids],
                u[ids],
                dt=m.dt,
                substeps=m.substeps,
                x_lo=m.state_lower,
                x_hi=m.state_upper,
                t_lo=m.target_lower,
                t_hi=m.target_upper,
            )
            if self.trace is not None:
                self.trace["rust_kernel_ns"] = (
                    self.trace.get("rust_kernel_ns", 0) + perf_counter_ns() - t_k0
                )
            if (
                y.shape != x[ids].shape
                or valid.shape != (len(ids),)
                or terminal.shape != valid.shape
                or valid.dtype != np.bool_
                or terminal.dtype != np.bool_
            ):
                raise ValidationError("Saída inválida do RK4 Rust da GPI.")
            active = y[valid]
            if (
                not np.isfinite(active).all()
                or np.any(active < m.state_lower)
                or np.any(active > m.state_upper)
                or np.any(
                    terminal[valid]
                    != ((m.target_lower <= active) & (active <= m.target_upper)).all(1)
                )
            ):
                raise ValidationError("Sucessor ou contato inválido do RK4 Rust da GPI.")
            self.record("rust_rk4_batches", 1)
            self.record("rust_rk4_rows", len(ids))
            # Roundoff in compiled expressions must not decide a grazing
            # terminal/domain endpoint. Batch face screening is conservative.
            t_c0 = perf_counter_ns() if self.trace is not None else 0
            edge = np.zeros(len(ids), dtype=bool)
            for face in self.faces:
                edge |= (np.abs(y - face) <= self.face_tol).any(1)
            for i, row, admissible, hit, grazing in zip(ids, y, valid, terminal, edge, strict=True):
                if not admissible:
                    continue
                if m.contains_target(x[i]):
                    # Reference: absorbing *origin* has no cost.
                    if not hit or not np.array_equal(x[i], row):
                        raise ValidationError("Origem absorvente alterada pelo RK4 Rust da GPI.")
                    results[i] = Transition(row, 0.0, "ok", True)
                elif grazing:
                    continue
                elif self.unit_cost:
                    results[i] = Transition(row, m.dt, "ok", bool(hit))
                else:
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
                        results[i] = Transition(row, None, "invalid_cost", bool(hit))
                    else:
                        results[i] = Transition(row, cost, "ok", bool(hit))
            if self.trace is not None:
                self.trace["classification_cost_ns"] = (
                    self.trace.get("classification_cost_ns", 0) + perf_counter_ns() - t_c0
                )
        for i, result in enumerate(results):
            if result is None:
                self.check()
                t_c1 = perf_counter_ns() if self.trace is not None else 0
                self.record("python_rk4_classification_rows", 1)
                results[i] = m.transition(x[i], u[i], cancel_check=self.cancel)
                if self.trace is not None:
                    self.trace["classification_cost_ns"] = (
                        self.trace.get("classification_cost_ns", 0) + perf_counter_ns() - t_c1
                    )
        self.check()
        return results
