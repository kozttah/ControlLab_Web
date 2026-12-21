"""Generalized Nyquist via triangular determinants and signed ray crossings."""

import numpy as np
import pytest

from control_lab.core.models import StateSpace
from control_lab.frequency.mimo import nyquist_generalized


def check_contour(data, determinant, poles, discrete, expected_cw):
    pieces = data["contour_segments"]
    assert pieces
    detours = [s for s in pieces if s["kind"] == "indentation"]
    assert len(detours) == len(poles)
    assert sum(s["kind"] == "outer_arc" for s in pieces) == int(not discrete)
    previous = pieces[-1]
    cw = 0
    for piece in pieces:

        def coordinates(prefix):
            x = np.asarray(piece[prefix + "real"])
            y = np.asarray(piece[prefix + "imag"])
            assert x.shape == y.shape and x.size >= 2
            assert np.isfinite(x).all() and np.isfinite(y).all()
            for key in (prefix + "real", prefix + "imag"):
                assert previous[key][-1] == pytest.approx(piece[key][0], rel=1e-6, abs=1e-7)
            return x + 1j * y

        domain = coordinates("domain_")
        image = coordinates("")
        assert image.shape == domain.shape
        np.testing.assert_allclose(image, determinant(domain), rtol=1e-6, atol=1e-8)
        if piece["kind"] == "indentation":
            center = min(poles, key=lambda p: abs(domain[0] - p))
            np.testing.assert_allclose(abs(domain - center), piece["radius"], rtol=1e-6)
            outside = abs(domain) - 1 if discrete else domain.real
            assert min(outside) >= -1e-9 and max(outside) > 0.5 * piece["radius"]
        elif piece["kind"] != "outer_arc":
            np.testing.assert_allclose(
                abs(domain) if discrete else domain.real, 1 if discrete else 0, atol=1e-10
            )

        # Intersect a rotated positive ray to avoid real endpoints at the seams.
        rotated = image * (1 + 0.37j)
        for a, b in zip(rotated[:-1], rotated[1:]):
            if (a.imag > 0) != (b.imag > 0):
                if a.real - a.imag * (b.real - a.real) / (b.imag - a.imag) > 0:
                    cw += 1 if a.imag > 0 else -1
        previous = piece
    assert cw == expected_cw


@pytest.mark.parametrize(
    "dt,a,g,p,z,boundary",
    [
        (None, 0, 1, 0, 0, True),
        (None, 0, -1, 0, 1, True),
        (None, 1, 2, 1, 0, False),
        (None, -1, -2, 0, 1, False),
        (0.1, 1, 0.5, 0, 0, True),
        (0.1, -1, -0.5, 0, 0, True),
        (0.1, 1.4, 0.6, 1, 0, False),
        (0.1, 0.5, -0.8, 0, 1, False),
    ],
)
def test_triangular_feedback_independent_winding(dt, a, g, p, z, boundary):
    # Upper triangular coupling leaves exact closed poles a-g and b-h.
    b, h = (-2, 1) if dt is None else (0.4, 0.2)
    plant = StateSpace(
        A=np.diag([a, b]), B=np.eye(2), C=[[g, 0.7], [0, h]], D=np.zeros((2, 2)), dt=dt
    )
    result = nyquist_generalized(plant, omega=np.geomspace(0.01, 30, 301), raise_on_error=True)
    data = result.data
    assert result.status in {"success", "warning"}
    assert data["n_open_loop_unstable_poles"] == p
    assert data["cw_encirclements_of_origin"] == z - p
    assert data["estimated_closed_loop_unstable_poles"] == z
    assert data["stability_verdict"] == ("unstable" if z else "stable") + "_under_nyquist_criterion"

    def determinant(x):
        return (1 + g / (x - a)) * (1 + h / (x - b))

    check_contour(data, determinant, [a] if boundary else [], dt is not None, z - p)


def test_oscillator_maps_both_boundary_detours():
    plant = StateSpace(A=[[0, -4], [4, 0]], B=np.eye(2), C=np.eye(2), D=np.zeros((2, 2)))
    data = nyquist_generalized(plant, omega=np.geomspace(0.01, 100, 401), raise_on_error=True).data
    assert data["stability_verdict"] == "stable_under_nyquist_criterion"
    check_contour(data, lambda s: ((s + 1) ** 2 + 16) / (s**2 + 16), [-4j, 4j], False, 0)


def test_closed_boundary_zero_does_not_indent():
    plant = StateSpace(A=-np.eye(2), B=np.eye(2), C=np.diag([-1, 1]), D=np.zeros((2, 2)))
    result = nyquist_generalized(plant, omega=np.geomspace(0.01, 100, 301))
    assert result.status == "inconclusive"
    assert result.data["cw_encirclements_of_origin"] is None
    assert not any(s["kind"] == "indentation" for s in result.data["contour_segments"])


@pytest.mark.parametrize("a,g,n", [(1, 2, -2), (-1, -2, 2)])
def test_two_turns_even_when_both_endpoints_are_positive(a, g, n):
    # Repeated all-pass channels. A sign comparison at DC and infinity misses both turns.
    plant = StateSpace(A=a * np.eye(2), B=np.eye(2), C=g * np.eye(2), D=np.zeros((2, 2)))
    result = nyquist_generalized(plant, omega=np.geomspace(0.01, 100, 301))
    assert result.data["cw_encirclements_of_origin"] == n
    check_contour(result.data, lambda s: ((s - a + g) / (s - a)) ** 2, [], False, n)
