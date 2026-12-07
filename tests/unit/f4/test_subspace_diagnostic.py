"""An optional predictor fallback must not hide a defective identification routine."""

import numpy as np
import pytest
import scipy.linalg

from control_lab.core.models import Dataset
from control_lab.core.tensors import tensor_to_array
from control_lab.diagnostics import InternalError
from control_lab.identification.subspace import fit_subspace


def _noisy_stable_plant() -> Dataset:
    rng = np.random.default_rng(314)
    n = 220
    u = rng.normal(size=n)
    a = np.array([[0.8, -0.5], [0.5, 0.8]])
    b = np.array([1.0, 0.2])
    c = np.array([1.0, 0.5])
    x = np.zeros(2)
    y = np.empty(n)
    for i, sample in enumerate(u):
        y[i] = c @ x + 0.01 * rng.normal()
        x = a @ x + b * sample
    return Dataset(t=np.arange(n) * 0.1, u=u, y=y, dt=0.1)


def test_subspace_numeric_dare_failure_reports_zero_gain_without_discarding_plant(monkeypatch):
    def failure(*_, **__):
        raise np.linalg.LinAlgError("QZ failed")

    monkeypatch.setattr(scipy.linalg, "solve_discrete_are", failure)
    r = fit_subspace(_noisy_stable_plant(), order=2, horizon=8, method="moesp")
    assert r.status == "warning" and r.data is not None
    assert "KALMAN_GAIN_NOT_ESTIMATED" in {w.code for w in r.warnings}
    gain = tensor_to_array(r.data["state_space"]["provenance"]["model_structure"]["kalman_gain"])
    np.testing.assert_array_equal(gain, np.zeros((2, 1)))


def test_subspace_unexpected_solver_failure_is_not_swallowed(monkeypatch):
    def failure(*_, **__):
        raise RuntimeError("broken adapter")

    monkeypatch.setattr(scipy.linalg, "solve_discrete_are", failure)
    r = fit_subspace(_noisy_stable_plant(), order=2, horizon=8, method="moesp")
    assert r.status == "failure" and r.data is None
    assert r.error is not None and r.error.code == "INTERNAL_ERROR"
    with pytest.raises(InternalError, match="Falha interna") as e:
        fit_subspace(_noisy_stable_plant(), order=2, horizon=8, method="moesp", raise_on_error=True)
    assert isinstance(e.value.__cause__, RuntimeError)
