"""Trusted injected terminal evaluation shared by grid and meshless controllers."""

import numpy as np

from control_lab.diagnostics import ValidationError

from .terminal_lqr import TerminalLQR


class RuntimeTerminalLQR:
    """Keep the validated Python controller for geometry and ambiguous boundaries."""

    def __init__(self, reference: TerminalLQR, kernel, lower, upper, report=None):
        self.reference = reference
        self.kernel = kernel
        self.lower = np.asarray(lower, dtype=float)
        self.upper = np.asarray(upper, dtype=float)
        self.report = report
        self._key = None
        self._result = None

    def __getattr__(self, name):
        return getattr(self.reference, name)

    def _batch(self, x):
        r = self.reference
        meta, action, gradient = (
            np.asarray(a)
            for a in self.kernel(
                x, r.trim.x, r.trim.u, r.trim.active, r.P, r.K, self.lower, self.upper, r.rho, True
            )
        )
        n = len(x)
        if (
            meta.shape != (n, 4)
            or action.shape != (n, len(self.lower))
            or gradient.shape != x.shape
            or not all(
                a.dtype.kind == "f" and np.isfinite(a).all() for a in (meta, action, gradient)
            )
            or np.any((meta[:, 1] < 0) | (meta[:, 1] > 1))
            or not np.isin(meta[:, 2:], (-1, 0, 1)).all()
        ):
            raise ValidationError("Resultado inválido do kernel terminal Rust.")
        frozen = sorted(set(range(x.shape[1])) - set(r.trim.active))
        fixed_ok = np.all(x[:, frozen] == r.trim.x[frozen], axis=1)
        valid = np.all((self.lower <= action) & (action <= self.upper), axis=1)
        if (
            np.any(~fixed_ok & (meta[:, 2] != 0))
            or np.any(gradient[:, frozen] != 0)
            or np.any((meta[:, 3] >= 0) & (meta[:, 3].astype(bool) != valid))
        ):
            raise ValidationError("Fronteira ou comando incoerente no kernel terminal Rust.")
        if self.report is not None:
            self.report["rust_terminal_batches"] = self.report.get("rust_terminal_batches", 0) + 1
            self.report["rust_terminal_rows"] = self.report.get("rust_terminal_rows", 0) + n
        return meta, action, gradient

    def _one(self, state):
        x = np.asarray(state, dtype=float)
        key = x.tobytes()
        if self._key != key:
            result = self._batch(x[None, :])
            self._result = tuple(a[0].copy() for a in result)
            self._key = key
        return self._result

    def classify_many(self, states):
        """Membership plus rows close enough to warrant replay of the approach."""
        x = np.asarray(states, dtype=float)
        result = np.empty(len(x), dtype=bool)
        ambiguous = np.empty(len(x), dtype=bool)
        for start in range(0, len(x), 8192):
            rows = x[start : start + 8192]
            meta = self._batch(rows)[0]
            result[start : start + len(rows)] = meta[:, 2] == 1
            grazing = meta[:, 2] < 0
            ambiguous[start : start + len(rows)] = grazing
            for j in np.flatnonzero(grazing):
                result[start + j] = self.reference.contains(rows[j])
                self._ambiguous()
        return result, ambiguous

    def contains_many(self, states):
        return self.classify_many(states)[0]

    def boundary_many(self, states, mode):
        """Return ellipsoid membership and physical terminal value/gradient."""
        x = np.asarray(states, dtype=float)
        meta, _, gradient = self._batch(x)
        hit = meta[:, 2] == 1
        values = meta[:, 1].copy()
        for i in np.flatnonzero(meta[:, 2] < 0):
            self._ambiguous()
            hit[i] = self.reference.contains(x[i])
            if hit[i] and mode == "quadratic":
                r = self.reference
                active = list(r.trim.active)
                error = x[i, active] - r.trim.x[active]
                raw = error @ r.P @ error
                values[i] = raw / (1 + raw)
                gradient[i, active] = 2 * (r.P @ error) / (1 + raw) ** 2
        if mode == "zero":
            values.fill(0.0)
            gradient = np.zeros_like(x)
        return hit, values, gradient

    def _ambiguous(self):
        if self.report is not None:
            self.report["terminal_reference_rechecks"] = (
                self.report.get("terminal_reference_rechecks", 0) + 1
            )

    def contains(self, x):
        flag = self._one(x)[0][2]
        if flag < 0:
            self._ambiguous()
            return self.reference.contains(x)
        return bool(flag)

    def harmonic_value(self, x, mode):
        return 0.0 if mode == "zero" else float(self._one(x)[0][1])

    def harmonic_value_and_gradient(self, x, mode):
        if mode == "zero":
            return 0.0, np.zeros_like(x)
        meta, _, gradient = self._one(x)
        return float(meta[1]), gradient.copy()

    def action(self, x):
        meta, action, _ = self._one(x)
        if meta[3] < 0:
            self._ambiguous()
            return self.reference.action(x)
        return action.copy()
