"""Contagem orientada e geometria do contorno SISO (CL-UX-DIR-001 §9.2.1)."""

import numpy as np
import pytest

from control_lab.core import TransferFunction
from control_lab.frequency.siso import nyquist_contour_siso


def _curve(segment):
    return np.asarray(segment["real"]) + 1j * np.asarray(segment["imag"])


@pytest.mark.parametrize(
    "num,den,dt,expected,poles_on_boundary",
    [
        ([2], [1, -1], None, (1, -1, 0), []),
        ([.5], [1, -1], None, (1, 0, 1), []),
        ([.6], [1, -1.2], .2, (1, -1, 0), []),
        ([.1], [1, -1.2], .2, (1, 0, 1), []),
        ([1], [1, 3], None, (0, 0, 0), []),
        ([.8], [1, 0], None, (0, 0, 0), [0]),
        ([1, .5], [1, 0, 1], None, (0, 0, 0), [-1j, 1j]),
        ([-2, 2], [1, 1, 0], None, (0, 2, 2), [0]),
        ([-.5, .5], [1, 1, 0], None, (0, 0, 0), [0]),
        ([.5], [1, -1], .2, (0, 0, 0), [1]),
        ([2.5], [1, -1], .2, (0, 1, 1), [1]),
        ([-.5], [1, 0, 1], .2, (0, 0, 0), [-1j, 1j]),
        ([-.5], [1, 1], .2, (0, 0, 0), [-1]),
        ([.66489889], [1, .38258949], .2, (0, 1, 1), []),
    ],
)
def test_analytic_poles_and_winding_of_returned_segments(num, den, dt, expected, poles_on_boundary):
    loop = TransferFunction(num=num, den=den, dt=dt)
    for n_points in (28, 144):
        result = nyquist_contour_siso(loop, w_min=.2, w_max=.5, n_points=n_points)
        assert result.status == "success", result.to_dict()["diagnostics"]
        data = result.data
        assert (data["p"], data["n"], data["z"]) == expected
        assert data["conclusion"] == ("stable" if expected[2] == 0 else "unstable")
        assert result.diagnostics["refinements"] > 0
        segments = data["segments"]
        curves = [_curve(segment) for segment in segments]
        np.testing.assert_allclose([c[-1] for c in curves], [c[0] for c in curves[1:] + curves[:1]], atol=2e-10)
        oriented_angle = sum(np.sum(np.angle((curve[1:] + 1) / (curve[:-1] + 1))) for curve in curves)
        assert oriented_angle / (-2 * np.pi) == pytest.approx(expected[1])
        indents = [segment for segment in segments if segment["kind"] == "indentation"]
        assert [complex(segment["pole_real"], segment["pole_imag"]) for segment in indents] == pytest.approx(poles_on_boundary)
        assert bool([segment for segment in segments if segment["kind"] == "outer_arc"]) == (dt is None)
        assert {"frequency", "low_frequency", "high_frequency"} <= {segment["kind"] for segment in segments}


@pytest.mark.parametrize(
    "pole,dt,gain",
    [(0, None, 2), (1, .25, .5), (-1, .25, -.5)],
)
def test_detour_geometry_inverse_first_order(pole, dt, gain):
    loop = TransferFunction(num=[gain], den=[1, -pole], dt=dt)
    result = nyquist_contour_siso(loop, w_min=.1, w_max=1)
    segments = result.data["segments"]
    indent, = [segment for segment in segments if segment["kind"] == "indentation"]
    samples = pole + gain / _curve(indent)
    np.testing.assert_allclose(np.abs(samples - pole), indent["radius"], rtol=1e-12)
    if dt is None:
        assert np.all(samples.real[1:-1] > 0)
        assert samples.imag[0] < 0 < samples.imag[-1]
    else:
        assert np.all(np.abs(samples[1:-1]) > 1)
        assert np.abs(samples[[0, -1]]) == pytest.approx([1, 1])
        departure = np.sin(2 * np.arcsin(indent["radius"] / 2))
        assert np.imag(samples[[0, -1]] / pole) == pytest.approx([-departure, departure])


@pytest.mark.parametrize("dt", [None, .25])
def test_frequency_extensions_and_semicircle_use_actual_response(dt):
    result = nyquist_contour_siso(TransferFunction(num=[1, 0], den=[1, 2], dt=dt), w_min=.1, w_max=.2)
    segments = result.data["segments"]
    frequencies = []
    for segment in segments:
        if segment["kind"] == "outer_arc":
            image = _curve(segment)
            s = 2 * image / (1 - image)
            np.testing.assert_allclose(np.abs(s), segment["radius"], rtol=1e-13)
            assert np.all(s.real[1:-1] > 0)
            assert s.imag[0] > 0 > s.imag[-1]
        else:
            omega = np.asarray(segment["omega"])
            sample = 1j * omega if dt is None else np.exp(1j * omega * dt)
            np.testing.assert_allclose(_curve(segment), sample / (sample + 2), atol=1e-13)
            frequencies.extend(omega)
    assert 0 in frequencies
    if dt is not None:
        assert min(frequencies) == pytest.approx(-np.pi / dt)
        assert max(frequencies) == pytest.approx(np.pi / dt)


@pytest.mark.parametrize(
    "num,den,dt",
    [([1], [1, -1], None), ([1], [1, 0, 1], None), ([2], [1, -1], .2)],
)
def test_crossing_critical_point_is_inconclusive(num, den, dt):
    result = nyquist_contour_siso(TransferFunction(num=num, den=den, dt=dt), w_min=.1, w_max=.2)
    data = result.data
    assert result.status == data["conclusion"] == "inconclusive"
    assert data["reason_code"] == "closed_loop_boundary"
    assert data["n"] is data["z"] is None
    assert min(np.min(np.abs(_curve(segment) + 1)) for segment in data["segments"]) < 1e-12


def test_checks_positive_feedback_at_its_own_critical_point():
    loop = TransferFunction(num=[2], den=[1, 1])
    result = nyquist_contour_siso(loop, feedback_sign="positive")
    assert result.data["critical_point"] == {"real": 1, "imag": 0}
    assert (result.data["p"], result.data["n"], result.data["z"]) == (0, 1, 1)


@pytest.mark.parametrize(
    "num,den,kwargs,reason",
    [
        ([1], [1, 1], {"delay": 1}, "exact_delay"),
        ([1, -1], [1, 0, -1], {}, "near_cancellation"),
        ([0], [1, -1], {}, "near_cancellation"),
        ([1], [1, 1e-10], {}, "unresolved_indentation"),
        ([1], [1, 0, 2, 0, 1], {}, "unresolved_indentation"),
        ([1, 1], [1], {}, "improper_loop"),
        ([-1, .1], [1, 1], {}, "critical_at_infinity"),
    ],
)
def test_limits_remain_qualified(num, den, kwargs, reason):
    result = nyquist_contour_siso(TransferFunction(num=num, den=den), **kwargs)
    assert result.status == "inconclusive"
    assert result.data["reason_code"] == reason
    assert result.data["n"] is result.data["z"] is None
    assert result.data["reason"]


def test_pade_reports_approximated_stability():
    result = nyquist_contour_siso(TransferFunction(num=[1], den=[1, 2]), delay=.1, use_pade=True)
    assert result.status == "warning"
    assert result.assumptions["delay_representation"] == "pade"
    assert result.data["conclusion"] == "stable"
    assert any(warning.code == "PADE_APPROXIMATION_APPLIED" for warning in result.warnings)



def test_static_zero_loop_has_no_hidden_modes():
    result = nyquist_contour_siso(TransferFunction(num=[0], den=[1]))
    assert result.status == "success"
    assert (result.data["p"], result.data["n"], result.data["z"]) == (0, 0, 0)


def test_dedup_boundary_poles_clusters_continuous_deterministically():
    from control_lab.frequency.siso.nyquist import _ROOT_TOL, _dedup_boundary_poles

    projected = np.array([1j * (1.0 + 4e-10), 2e-10j, -2e-10j, 1j], dtype=np.complex128)
    reversed_projected = projected[::-1]

    poles_a, centers_a = _dedup_boundary_poles(projected, dt=None, tol=_ROOT_TOL)
    poles_b, centers_b = _dedup_boundary_poles(reversed_projected, dt=None, tol=_ROOT_TOL)

    assert poles_a == pytest.approx([0j, 1j * (1.0 + 2e-10)], abs=1e-15)
    assert poles_b == pytest.approx(poles_a, abs=1e-15)
    assert len(centers_a) == projected.size
    assert centers_a[1] == centers_a[2] == poles_a[0]
    assert centers_a[0] == centers_a[3] == poles_a[1]

    separated = np.array([1j, 1j * (1.0 + 2e-8)], dtype=np.complex128)
    poles_sep, _ = _dedup_boundary_poles(separated, dt=None, tol=_ROOT_TOL)
    assert len(poles_sep) == 2


def test_dedup_boundary_poles_clusters_discrete_unit_circle_and_seam():
    from control_lab.frequency.siso.nyquist import _ROOT_TOL, _dedup_boundary_poles

    eps = 2e-10
    projected = np.array(
        [
            np.exp(1j * (np.pi - eps)),
            np.exp(-1j * eps),
            np.exp(1j * (-np.pi + eps)),
            np.exp(1j * eps),
        ],
        dtype=np.complex128,
    )
    poles_a, centers_a = _dedup_boundary_poles(projected, dt=0.2, tol=_ROOT_TOL)
    poles_b, _ = _dedup_boundary_poles(projected[::-1], dt=0.2, tol=_ROOT_TOL)

    assert poles_a == pytest.approx([1.0 + 0j, -1.0 + 0j], abs=1e-15)
    assert poles_b == pytest.approx(poles_a, abs=1e-15)
    assert all(abs(p) == pytest.approx(1.0, abs=1e-15) for p in poles_a)
    assert centers_a[1] == centers_a[3] == poles_a[0]
    assert centers_a[0] == centers_a[2] == poles_a[1]

    separated = np.array([1.0 + 0j, np.exp(1j * 2e-8)], dtype=np.complex128)
    poles_sep, _ = _dedup_boundary_poles(separated, dt=0.2, tol=_ROOT_TOL)
    assert len(poles_sep) == 2


def test_nearly_coincident_continuous_boundary_poles_cluster_and_preserve_conservative_fallback():
    eps_cluster = 2e-10
    loop_clustered = TransferFunction(num=[1.0, 1.0], den=[1.0, 0.0, eps_cluster**2])
    res_clustered = nyquist_contour_siso(loop_clustered, w_min=0.2, w_max=0.5)
    assert res_clustered.status in ("success", "warning")
    assert (res_clustered.data["p"], res_clustered.data["n"], res_clustered.data["z"]) == (0, 0, 0)
    assert res_clustered.data["conclusion"] == "stable"
    assert res_clustered.diagnostics["boundary_pole_count"] == 1
    indents = [seg for seg in res_clustered.data["segments"] if seg["kind"] == "indentation"]
    assert len(indents) == 1
    assert complex(indents[0]["pole_real"], indents[0]["pole_imag"]) == pytest.approx(0j, abs=1e-15)

    eps_separate = 2e-8
    loop_separate = TransferFunction(num=[1.0, 1.0], den=[1.0, 0.0, eps_separate**2])
    res_separate = nyquist_contour_siso(loop_separate, w_min=0.2, w_max=0.5)
    assert res_separate.status == "inconclusive"
    assert res_separate.data["reason_code"] == "unresolved_indentation"
    assert res_separate.diagnostics["boundary_pole_count"] == 2


@pytest.mark.parametrize(
    "num,den,perturbed_poles,expected_center",
    [
        (
            [0.5, -0.25],
            [1.0, -2.0, 1.0],
            np.array([np.exp(1j * 2e-10), np.exp(-1j * 2e-10)], dtype=np.complex128),
            1.0 + 0j,
        ),
        (
            [-0.5, -0.25],
            [1.0, 2.0, 1.0],
            np.array([np.exp(1j * (np.pi - 2e-10)), np.exp(1j * (-np.pi + 2e-10))], dtype=np.complex128),
            -1.0 + 0j,
        ),
    ],
)
def test_nearly_coincident_discrete_boundary_poles_cluster_deterministically(
    monkeypatch, num, den, perturbed_poles, expected_center
):
    from control_lab.frequency.siso import nyquist as nyquist_mod

    orig_pzk = nyquist_mod.compute_poles_zeros_gain

    def _patched_pzk(n_arr, d_arr):
        out = orig_pzk(n_arr, d_arr)
        out["poles"] = perturbed_poles.copy()
        return out

    monkeypatch.setattr(nyquist_mod, "compute_poles_zeros_gain", _patched_pzk)

    loop = TransferFunction(num=num, den=den, dt=0.2)
    result = nyquist_contour_siso(loop, w_min=0.2, w_max=0.5)
    assert result.status == "success", result.to_dict()["diagnostics"]
    assert (result.data["p"], result.data["n"], result.data["z"]) == (0, 0, 0)
    assert result.data["conclusion"] == "stable"
    assert result.diagnostics["boundary_pole_count"] == 1
    indents = [seg for seg in result.data["segments"] if seg["kind"] == "indentation"]
    assert len(indents) == 1
    assert complex(indents[0]["pole_real"], indents[0]["pole_imag"]) == pytest.approx(expected_center, abs=1e-12)
