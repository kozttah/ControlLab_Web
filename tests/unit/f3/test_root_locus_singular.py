"""Regressões analíticas do lugar das raízes."""

import numpy as np
import pytest

from control_lab.core import TransferFunction
from control_lab.diagnostics import ValidationError
from control_lab.frequency import root_locus


@pytest.mark.parametrize("middle", [[], [1.0]])
def test_singular_gain_between_samples(middle):
    plant = TransferFunction(num=[-1, 0], den=[1, -0.5], dt=0.1)
    result = root_locus(plant, gains=[0, 0.99, *middle, 1.01, 2], raise_on_error=True)
    data = result.data
    assert data["break_before"] == [2]
    assert data["singular_gains"] == [1]
    np.testing.assert_allclose(data["roots"]["real"], 0.5 / (1 - np.asarray(data["gains"]["data"])))
    assert [c["gain_K"] for c in data["stability_crossings"]] == pytest.approx([0.5, 1.5])
    with pytest.raises(ValidationError):
        root_locus(plant, gains=[1], raise_on_error=True)


@pytest.mark.parametrize("scale, gains", [(1, [5, 7]), (100, None)])
def test_complex_crossings(scale, gains):
    plant = TransferFunction(num=[1], den=[1, 3 * scale, 2 * scale**2, 0])
    data = root_locus(plant, gains=gains, raise_on_error=True).data
    crossings = data["stability_crossings"]
    assert len(crossings) == 2
    for crossing in crossings:
        assert crossing["gain_K"] == pytest.approx(6 * scale**3)
        assert abs(crossing["pole_imag"]) == pytest.approx(np.sqrt(2) * scale)
        assert abs(crossing["pole_real"]) < 1e-9
