"""Independent cases for low-order paired scaling and weighted LMI K-steps."""

import numpy as np
import pytest

from control_lab.core.models import StateSpace
from control_lab.diagnostics import UnsupportedModelError
from control_lab.frequency.mimo.dk_scaling import DScale, PairedScale, scale_system
from control_lab.frequency.mimo.certified_interconnection import MatrixBound
from control_lab.frequency.mimo.robustness import analyze_uncertainty, synthesize_uncertainty


def _response(system, omega):
    a, b, c, d = [part.x for part in system]
    return c @ np.linalg.solve(1j * omega * np.eye(a.shape[0]) - a, b) + d if a.size else d


def test_dynamic_scale_and_its_exact_inverse_share_the_same_parameters():
    scale = DScale(gain=0.31, zero=4.01, pole=1.07)
    for omega in (0.0, 0.1, 2.0, 1e4):
        exact = 0.31 * (1j * omega + 4.01) / (1j * omega + 1.07)
        np.testing.assert_allclose(_response(scale.bounds(), omega), [[exact]], rtol=2e-14)
        np.testing.assert_allclose(_response(scale.bounds(True), omega), [[1 / exact]], rtol=2e-14)


def test_same_filter_applies_on_both_sides_of_rectangular_blocks():
    x = MatrixBound.exact
    data = np.arange(1, 13, dtype=float).reshape(4, 3)
    # Δ_phys is 1×2 and Δ_perf is 2×2. A sample cannot be modeled as one
    # square similarity on the whole return map.
    scl = PairedScale((DScale(0.5, 2.0, 1.0), DScale(1.0)), (2, 2), (1, 2))
    sys = (x(np.empty((0, 0))), x(np.empty((0, 3))), x(np.empty((4, 0))), x(data))
    scale = scale_system(sys, scl)
    assert scale[0].x.shape == (3, 3)
    for w in [0, 1, 101]:
        d = 0.5 * (1j * w + 2.0) / (1j * w + 1.0)
        ref = np.diag([d, d, 1.0, 1.0]) @ data @ np.diag([1 / d, 1.0, 1.0])
        np.testing.assert_allclose(_response(scale, w), ref)


def test_constant_bound_greater_than_one_but_dynamic_bound_certifies():
    # Return M has M12=2(s+1)/(s+4) and M21=.18(s+4)/(s+1).
    # For any fixed ratio d, peak >= max(2 d, .72/d) >= 1.2.
    # The known dynamic ratio d(s)=.3(s+4)/(s+1) balances both at .6.
    k = StateSpace(
        A=[[-4, 0], [0, -1]], B=[[0, 1], [1, 0]], C=[[-6, 0], [0, 0.54]], D=[[0, 2], [0.18, 0]]
    )
    constant = analyze_uncertainty(np.zeros((2, 2)), k, "additive", 1.0, "diagonal")
    dynamic = analyze_uncertainty(np.zeros((2, 2)), k, "additive", 1.0, "diagonal", "dynamic")
    assert constant["status"] == "not_certified"
    assert constant["upper_bound"] == pytest.approx(1.2, abs=1e-4)
    assert dynamic["status"] == "certified"
    assert 0.6 <= dynamic["upper_bound"] <= 0.62
    assert dynamic["scaling_order"] == dynamic["scaling_order_tried"] == 1
    assert dynamic["dynamic_scale"][0]["zero"] == pytest.approx(4.0, abs=0.03)


def test_full_physical_block_benefits_from_separate_performance_scaling():
    g = StateSpace(A=-np.eye(2), B=np.eye(2), C=-np.eye(2), D=np.diag([2.0, 3.0]))
    good = analyze_uncertainty(g, np.eye(2), "input_multiplicative", 0.25, gamma_target=0.59)
    assert good["status"] == "certified"
    assert good["unscaled_joint_upper_bound"] > 1
    assert good["performance_status"] == "certified"
    assert 0.976 < good["joint_upper_bound"] < 0.978
    bad = analyze_uncertainty(g, np.eye(2), "input_multiplicative", 0.25, gamma_target=0.53)
    assert bad["status"] == "certified"  # robust stability is still true
    assert bad["performance_status"] == "not_certified"
    # Actual accepted perturbation Δ=-I at DC: S_11=1/(1+.75).
    assert np.sqrt(1 + 0.1**2) / 1.75 > 0.53
    assert bad["nominal_performance_upper_bound"] < 0.53


def test_rectangular_lmi_weighting_zero_output_and_strictly_proper_effort():
    g = StateSpace(
        A=[[-1.0, 0.0], [0.0, -2.0]],
        B=np.eye(2),
        C=[[1.0, 0.0], [0.0, 1.0], [1.0, 1.0]],
        D=np.zeros((3, 2)),
    )
    we = {"channels": [{"dc_gain": 1.0, "hf_gain": 0.1, "corner": 1.0}, 0.0, 0.5]}
    wu = {"channels": [{"dc_gain": 0.15, "hf_gain": 0.0, "corner": 2.0}, 0.1]}
    gamma = 1.5
    k, result = synthesize_uncertainty(g, "additive", 0.08, "full", we, wu, gamma, "dynamic")
    assert k is not None and k.D.shape == (2, 3)
    assert result["status"] == "certified" and result["joint_upper_bound"] < 1
    rng = np.random.default_rng(124)
    for w in [0.0, 0.11, 0.9, 3.1, 17.0, 100.0]:
        jw = 1j * w
        gn = g.C @ np.linalg.solve(jw * np.eye(2) - g.A, g.B)
        kc = k.C @ np.linalg.solve(jw * np.eye(k.n_states) - k.A, k.B) + k.D
        de = rng.normal(size=(3, 2)) + 1j * rng.normal(size=(3, 2))
        gp = gn + 0.08 * de / np.linalg.norm(de, 2)
        s = np.linalg.solve(np.eye(3) + gp @ kc, np.eye(3))
        wz = np.vstack(
            [
                np.diag([(0.1 * jw + 1) / (jw + 1), 0, 0.5]) @ s,
                np.diag([0.3 / (jw + 2), 0.1]) @ kc @ s,
            ]
        )
        assert np.linalg.norm(wz, 2) < gamma


def test_weight_tf_conversion_not_allowed_for_audited_robust_path():
    from control_lab.core.models import TransferFunction

    with pytest.raises(UnsupportedModelError):
        analyze_uncertainty(
            [[1.0]],
            [[1.0]],
            "additive",
            0.1,
            gamma_target=1.2,
            effort_weight=TransferFunction([1.0], [1.0, 1.0]),
        )


def test_robust_lmi_integrates_only_selected_outputs_and_reregulates_perturbed_dc():
    a = np.diag([-1.0, -2.0])
    b = np.eye(2)
    c = np.array([[1.0, 0.0], [0.0, 1.0], [1.0, 1.0]])
    g = StateSpace(A=a, B=b, C=c, D=np.zeros((3, 2)))
    k, result = synthesize_uncertainty(
        g,
        "additive",
        0.03,
        "full",
        error_weight={"channels": [1.0, 0.0, 1.0]},
        gamma_target=2.5,
        integral_outputs=(0, 2),
    )
    assert k is not None and result["status"] == "certified"
    assert result["integral_outputs"] == [0, 2]
    # Use independent augmented equilibrium equations for a nonzero constant
    # matrix Δ with norm <=1. The appended output integrators belong to K,
    # rather than to the open performance map.
    delta = np.array([[0.20, -0.31], [0.17, 0.10], [0.31, 0.51]])
    assert np.linalg.norm(delta, 2) < 1
    d = 0.03 * delta
    h = np.linalg.inv(np.eye(2) + k.D @ d)
    kc, kd = h @ k.C, h @ k.D
    acl = np.block(
        [[a - b @ kd @ c, b @ kc], [-k.B @ (np.eye(3) - d @ kd) @ c, k.A - k.B @ d @ kc]]
    )
    bc = np.vstack([b @ kd, k.B @ (np.eye(3) - d @ kd)])
    r = np.array([0.2, 0.31, -0.27])
    state = np.linalg.solve(-acl, bc @ r)
    xp, xk = state[:2], state[2:]
    u = kc @ xk + kd @ (r - c @ xp)
    error = r - c @ xp - d @ u
    assert np.max(np.linalg.eigvals(acl).real) < 0
    np.testing.assert_allclose(error[[0, 2]], 0, atol=1e-9)
    assert abs(error[1]) > 0.05


@pytest.mark.parametrize(
    "bad",
    [
        False,
        None,
        {"channels": [1.0, 0.0]},
        {"gain": 10**500},
        {"dc_gain": 1.0, "hf_gain": 0.0, "corner": 0.0},
    ],
)
def test_bad_weight_profiles_are_typed_rejections(bad):
    from control_lab.diagnostics import ValidationError

    with pytest.raises(ValidationError):
        analyze_uncertainty(
            [[1.0]],
            [[1.0]],
            "additive",
            0.1,
            gamma_target=1.2,
            error_weight=bad,
        )


@pytest.mark.parametrize("bad", [False, 10**500, 1e-320])
def test_gamma_requires_positive_representable_numeric_level(bad):
    from control_lab.diagnostics import ValidationError

    with pytest.raises(ValidationError):
        analyze_uncertainty([[1.0]], [[1.0]], "additive", 0.1, gamma_target=bad)


@pytest.mark.parametrize("exact_peak", [0.7, 0.85])
def test_scale_search_raises_order_only_when_needed(exact_peak):
    from scipy.signal import tf2ss

    # Let d=.3(s+1)(s+7)/(s+sqrt(7))^2, M12=beta/d, M21=beta*d.
    # The exact order-two scale gives peak beta. Any first-order
    # magnitude is monotone, so cannot beat beta*sqrt(8/(2*sqrt(7))).
    # At beta=.70 the constant candidate certifies but grid fit still
    # triggers escalation; at .85 no first-order candidate can certify.
    p = np.sqrt(7.0)
    a, b, c, d = tf2ss(exact_peak / 0.3 * np.array([1.0, 2 * p, 7]), [1, 8, 7])
    e, f, g, h = tf2ss(exact_peak * 0.3 * np.array([1.0, 8, 7]), [1, 2 * p, 7])
    k = StateSpace(
        np.block([[a, np.zeros((2, 2))], [np.zeros((2, 2)), e]]),
        np.block([[np.zeros((2, 1)), b], [f, np.zeros((2, 1))]]),
        np.block([[c, np.zeros((1, 2))], [np.zeros((1, 2)), g]]),
        [[0.0, d.item()], [h.item(), 0.0]],
    )
    args = (np.zeros((2, 2)), k, "additive", 1.0, "diagonal", "dynamic")
    low = analyze_uncertainty(*args, scaling_max_order=1)
    higher = analyze_uncertainty(*args, scaling_max_order=3)
    assert low["status"] == ("not_certified" if exact_peak == 0.85 else "certified")
    assert low["scaling_order_tried"] == 1
    assert higher["status"] == "certified"
    assert higher["scaling_order"] == higher["scaling_order_tried"] == 2
    assert exact_peak <= higher["upper_bound"] < exact_peak + 0.05


def test_second_order_inverse_uses_all_the_same_factors():
    section = DScale(gain=0.3, zero=1.0, pole=10.0, sections=((100.0, 10.0),))
    assert section.order == 2
    for w in (0.0, 1.0, 10.0, 100.0, 1e6):
        expected = 0.3 * (1j * w + 1) * (1j * w + 100) / (1j * w + 10) ** 2
        np.testing.assert_allclose(_response(section.bounds(), w), [[expected]])
        np.testing.assert_allclose(_response(section.bounds(True), w), [[1 / expected]])


@pytest.mark.parametrize("order", [0, 5, True, 2.5])
def test_invalid_maximum_scale_order_is_rejected(order):
    from control_lab.diagnostics import ValidationError

    with pytest.raises(ValidationError, match="Ordem máxima"):
        analyze_uncertainty([[1.0]], [[1.0]], "additive", 0.1, scaling_max_order=order)
