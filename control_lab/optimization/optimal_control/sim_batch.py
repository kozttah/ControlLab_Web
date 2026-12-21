"""Host contracts for bounded native simulation. The Python integrators stay independent."""

from dataclasses import dataclass
from typing import Any

import numpy as np

from control_lab.diagnostics import CancelledError, InternalError, ValidationError

from .meshless_model import Transition

SIM_ROWS = 128
SIM_STEP_ROWS = 1024


@dataclass
class SimulationBatch:
    """Only integrated dynamics is credited; terminal/cost/policy remain on the host."""

    kernel: Any
    cancel: Any
    graph: Any
    bounds: np.ndarray
    counters: dict

    @classmethod
    def bind(cls, problem, kernels, cancel):
        from control_lab.core.optimal_rust_contract import compile_expression_graph

        kernel = kernels.get("sim_fn")
        if not callable(kernel):
            raise ValidationError("Simulação Rust requer a ABI de RK4 em lote.")
        symbols = [v.name for v in (*problem.states, *problem.actions)]
        bounds = np.asarray(
            [
                *(v.lower for v in problem.states),
                *(v.upper for v in problem.states),
                *(v.lower for v in problem.actions),
                *(v.upper for v in problem.actions),
            ],
            dtype=float,
        )
        return cls(
            kernel,
            cancel,
            compile_expression_graph(problem.dynamics, symbols),
            bounds,
            kernels.setdefault("counters", {}),
        )

    def check(self):
        if self.cancel is not None and self.cancel():
            raise CancelledError("Simulação cancelada.")

    def advance(self, x, u, duration, *, mode, substeps):
        self.check()
        if not 1 <= substeps <= 256:
            raise ValidationError("Subpassos fora do perfil Rust de simulação.")
        n = len(x)
        width = min(SIM_ROWS, SIM_STEP_ROWS // substeps)
        if not 1 <= n <= width:
            raise ValidationError("Lote fora do perfil Rust de simulação.")
        d = x.shape[1]
        y, stages, status = self.kernel(
            self.graph, x, u, duration, mode=mode, substeps=substeps, bounds=self.bounds
        )
        self.check()
        if (
            not all(isinstance(v, np.ndarray) for v in (y, stages, status))
            or y.shape != x.shape
            or stages.shape != (n, 4 if mode == 0 else 0, d)
            or status.shape != (n,)
            or status.dtype.kind not in "iu"
            or y.dtype.kind != "f"
            or stages.dtype.kind != "f"
        ):
            raise InternalError("Buffers inválidos do RK4 Rust para simulação.")
        ok = status == 0
        lo, hi = self.bounds[:d], self.bounds[d : 2 * d]
        origin_in_box = (np.isfinite(x) & (x >= lo) & (x <= hi)).all(axis=1)
        u_lo, u_hi = np.split(self.bounds[2 * d :], 2)
        action_ok = (np.isfinite(u) & (u >= u_lo) & (u <= u_hi)).all(axis=1)
        if (
            np.any((status < 0) | (status > 3))
            or np.any(ok & ~(origin_in_box & action_ok))
            or np.any((status == 3) & ~(origin_in_box & ~action_ok))
            or not np.all(np.isfinite(y[ok]) & (y[ok] >= lo) & (y[ok] <= hi))
            or not np.all(np.isfinite(stages[ok]) & (stages[ok] >= lo) & (stages[ok] <= hi))
            or (mode == 0 and not np.array_equal(stages[ok, 0], x[ok]))
        ):
            raise InternalError("Saída inválida do RK4 Rust para simulação.")
        self.counters["rust_sim_batches"] = self.counters.get("rust_sim_batches", 0) + 1
        self.counters["rust_sim_rows"] = self.counters.get("rust_sim_rows", 0) + n
        self.counters["rust_sim_ok_rows"] = self.counters.get("rust_sim_ok_rows", 0) + int(
            np.count_nonzero(ok)
        )
        return y, stages, status

    def meshless(self, model, x, commands, duration, substeps, accumulate_cost):
        """Bound catalog batches without changing order or host cost checking."""
        result = []
        if not 1 <= substeps <= 256:
            raise ValidationError("Subpassos fora do perfil Rust de simulação.")
        width = min(SIM_ROWS, SIM_STEP_ROWS // substeps)
        for start in range(0, len(commands), width):
            actions = np.asarray(commands[start : start + width], dtype=float)
            origins = np.repeat(x[None, :], len(actions), axis=0)
            y, _, status = self.advance(
                origins,
                actions,
                np.full(len(actions), duration),
                mode=1,
                substeps=substeps,
            )
            for endpoint, u, code in zip(y, actions, status, strict=True):
                self.check()
                if code != 0:
                    reason = ("ok", "domain_exit", "numerical_failure", "invalid_action")[code]
                    result.append(Transition(x.copy(), None, reason, False))
                    continue
                terminal = model.contains_target(endpoint)
                if not accumulate_cost:
                    result.append(Transition(endpoint, 0.0, "ok", terminal))
                    continue
                result.append(model._finish_transition(x, u, endpoint, duration, terminal))
        return result
