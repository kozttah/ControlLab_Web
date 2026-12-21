"""Faixa automática para Bode e margens de estabilidade."""

import math

import numpy as np
import pytest

from control_lab.core import TransferFunction, tensor_to_array
from control_lab.frequency import bode, stability_margins


@pytest.mark.parametrize("a", [1e-7, 1e-4, 1e3, 1e6])
def test_first_order_scale(a):
    plant = TransferFunction([2 * a], [1, a])
    data = stability_margins(plant).data
    assert data["omega_gc_all"] == pytest.approx([math.sqrt(3) * a], rel=1e-10)
    assert data["phase_margins_deg"] == pytest.approx([120])


@pytest.mark.parametrize("gain", [1e-8, 1e8])
def test_integrator_range(gain):
    plant = TransferFunction([gain], [1, 0])
    w = tensor_to_array(bode(plant).data["omega"], expected_ndim=1)
    assert w[0] <= gain <= w[-1]
    assert stability_margins(plant).data["omega_gc_all"] == pytest.approx([gain])


def test_narrow_peak_and_double_crossover():
    plant = TransferFunction([4e-6], [1, 2e-6, 1])
    data = bode(plant, n_points=100).data
    w = tensor_to_array(data["omega"], expected_ndim=1)
    assert w.size == 100 and np.all(np.diff(w) > 0)
    assert max(tensor_to_array(data["mag"], expected_ndim=1)) == pytest.approx(2)
    lower, upper = stability_margins(plant).data["omega_gc_all"]
    assert lower < 1 < upper


def test_manual_grid_last_endpoint():
    plant = TransferFunction([1], [1, 0])
    data = stability_margins(plant, omega=[0.1, 0.5, 1]).data
    assert data["omega_gc_all"] == [1]
    assert data["phase_margins_deg"] == [90]


def test_discrete_auto_cap_and_manual_override():
    plant = TransferFunction([1], [1, -0.99], dt=0.1)
    data = bode(plant).data
    assert data["omega"]["data"][-1] == pytest.approx(math.pi / 0.1)
    manual = bode(plant, omega_min=0.01, omega_max=2, n_points=25)
    np.testing.assert_allclose(manual.data["omega"]["data"], np.geomspace(0.01, 2, 25))


def test_partial_limits():
    plant = TransferFunction([1], [1, 1])
    assert bode(plant, omega_min=100).data["omega"]["data"][0] == pytest.approx(100)
    assert bode(plant, omega_max=0.001).data["omega"]["data"][-1] == pytest.approx(0.001)


@pytest.mark.parametrize(
    "plant",
    [
        TransferFunction([1], [1, 0], dt=0.1),
        TransferFunction([1, -1], [1, 1]),
    ],
)
def test_unity_allpass_has_no_isolated_gain_crossings(plant):
    result = stability_margins(plant)
    assert result.data["gain_crossovers"] == []
    assert result.data["critical_phase_margin_deg"] is None
    assert not result.diagnostics["infinite_phase_margin"]
    assert any(w.code == "NON_ISOLATED_GAIN_CROSSOVERS" for w in result.warnings)
