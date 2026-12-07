"""Independent Phase 15 RPC oracles from equations, not producer fixtures or outputs."""

from __future__ import annotations

from copy import deepcopy
from math import atan, degrees, log, sqrt
from uuid import uuid4

import numpy as np
import pytest

from control_lab.core import (
    Dataset,
    StateFeedbackController,
    StateSpace,
    TransferFunction,
    TSStateSpace,
    dispatch,
)
from control_lab.io import export_pvm


def rpc(operation, **payload):
    return dispatch(
        {
            "api_version": "1.0",
            "request_id": str(uuid4()),
            "project_id": "f9-phase15",
            "project_revision": 0,
            "operation": operation,
            "payload": payload,
            "options": {},
            "timeout_policy": {"hard_timeout_ms": 30000},
        }
    )


def result(operation, **payload):
    response = rpc(operation, **payload)
    assert response["status"] in ("success", "warning"), response["error"]
    assert response["result"] is not None
    return response["result"]


def array(tensor):
    return np.asarray(tensor["data"]).reshape(tensor["shape"], order=tensor["order"])


def eval_tf(value, s):
    return np.polyval(array(value["num"][0][0]), s) / np.polyval(array(value["den"][0][0]), s)


def test_prbs_maximal_period_clock_and_persistence():
    # An m=5 maximal binary sequence visits all 31 nonzero states. Its
    # ±1 cyclic autocorrelation is exactly [31, -1, ..., -1].
    r = result(
        "identification.generate_prbs",
        n_samples=124,
        dt=0.25,
        amplitude=2,
        register_bits=5,
        clock_period=2,
        seed=1,
    )
    u = np.asarray(r["u"])
    np.testing.assert_array_equal(u[::2], u[1::2])
    np.testing.assert_array_equal(u[:62], u[62:])
    np.testing.assert_array_equal(r["t"], np.arange(124) / 4)
    b = u[:62:2] / 2
    assert set(b) == {-1, 1}
    np.testing.assert_array_equal([b @ np.roll(b, i) for i in range(31)], [31] + [-1] * 30)
    malformed = rpc("identification.generate_prbs", n_samples=100_001, dt=0.25)
    assert malformed["error"]["code"] == "RESOURCE_LIMIT"


def test_arx_order_bic_with_independent_least_squares():
    # Stable ARX(2,1,1), persistently excited; nonzero noise keeps log(RSS)
    # well above floors, and a contiguous record uses no fitted holdout points.
    rng = np.random.default_rng(275)
    u = rng.standard_normal(440)
    disturbance = 0.018 * rng.standard_normal(440)
    y = np.zeros(440)
    for j in range(2, y.size):
        y[j] = 0.61 * y[j - 1] - 0.41 * y[j - 2] + 0.8 * u[j - 1] + disturbance[j]
    ds = Dataset(t=np.arange(440) * 0.1, u=u[:, None], y=y[:, None], dt=0.1)
    r = result(
        "identification.select_model_order",
        dataset=ds.to_dict(),
        family="arx",
        criterion="bic",
        na_range=[1, 2, 3],
        nb_range=[1, 2],
        nk_range=[1],
    )
    scores = {}
    for na in (1, 2, 3):
        for nb in (1, 2):
            start = max(na, nb)
            n = y.size - start
            design = np.asarray(
                [
                    [*[y[j - i] for i in range(1, na + 1)], *[u[j - i] for i in range(1, nb + 1)]]
                    for j in range(start, y.size)
                ]
            )
            errors = y[start:] - design @ np.linalg.lstsq(design, y[start:], rcond=None)[0]
            scores[na, nb] = n * log(float(errors @ errors) / n) + (na + nb) * log(n)
    observed = {(row["na"], row["nb"]): row["bic"] for row in r["candidates"]}
    assert observed == pytest.approx(scores, abs=1e-7)
    assert min(scores, key=scores.get) == (2, 1)
    assert r["best_order"] == {"na": 2, "nb": 1, "nk": 1}


def test_control_pid_lead_lag_transfer_functions():
    p = TransferFunction([4], [1, 2, 1]).to_dict()
    s = 1j * np.array([0.05, 0.6, 3, 37])
    pid = result("frequency.design_pid", Kp=2.5, Ki=0.75, Kd=0.2, N=9)
    np.testing.assert_allclose(eval_tf(pid["controller_tf"], s), 2.5 + 0.75 / s + 1.8 * s / (s + 9))
    lead = result("frequency.design_lead", plant=p, phase_margin_deg=55, wc=3)
    lead_at_crossover = complex(eval_tf(lead["controller_tf"], 3j))
    loop = lead_at_crossover * 4 / (1 + 3j) ** 2
    assert abs(loop) == pytest.approx(1, abs=1e-10)
    plant_pm = 180 - 2 * degrees(atan(3))
    assert degrees(np.angle(lead_at_crossover)) == pytest.approx(55 - plant_pm + 5, abs=1e-8)
    lag = result("frequency.design_lag", plant=p, phase_margin_deg=50, dc_gain_boost=4)
    tf = lag["controller_tf"]
    assert eval_tf(tf, 0) == pytest.approx(4)
    assert np.angle(eval_tf(tf, 1j)) < 0
    assert abs(eval_tf(tf, 1e9j)) < eval_tf(tf, 0)
    lead_lag = result(
        "frequency.design_lead_lag", plant=p, phase_margin_deg=55, dc_gain_boost=3, mode="lead_lag"
    )
    prm = lead_lag["parameters"]
    stage1 = prm["Kc"] * (1 + s * prm["T_lead"]) / (1 + s * prm["alpha"] * prm["T_lead"])
    stage2 = 3 * (1 + s * prm["T_lag"]) / (1 + s * 3 * prm["T_lag"])
    np.testing.assert_allclose(eval_tf(lead_lag["controller_tf"], s), stage1 * stage2)
    assert 0 < prm["alpha"] < 1 and prm["beta"] == 3


@pytest.mark.parametrize("bad_pole,stable", [(-2, True), (2, False)])
def test_pbh_distinguishes_rank_from_unstable_obstruction(bad_pole, stable):
    r = result("statespace.check_pbh", A=[[-1, 0], [0, bad_pole]], B=[[1], [0]], C=[[1, 0]])
    assert r["controllable"] is False and r["observable"] is False
    assert r["stabilizable"] is stable and r["detectable"] is stable
    for mode in ("uncontrollable_modes", "unobservable_modes"):
        assert r[mode] == {"real": [bad_pole], "imag": [0.0]}


def test_gramians_lqi_and_kalman_from_closed_form():
    # ∫ exp(-2t) B B^T exp(-2t) dt = BB^T/4 (similarly for C).
    g = result("statespace.gramians", A=[[-2]], B=[[3]], C=[[4]])
    assert float(array(g["Wc"])[0, 0]) == pytest.approx(9 / 4)
    assert float(array(g["Wo"])[0, 0]) == pytest.approx(16 / 4)
    np.testing.assert_allclose(array(g["hankel_singular_values"]), [3])
    plant = StateSpace([[-1]], [[1]], [[1]], [[0]])
    lqi = result("statespace.design_lqi", plant=plant.to_dict(), Q=[[1]], R=[[1]], Q_i=[[1]])
    # Integral of r-y: A_aug=[[-1,0],[-1,0]], B_aug=[[1],[0]]. This
    # positive definite P satisfies the CARE and the implied feedback is stable.
    np.testing.assert_allclose(array(lqi["P"]), [[1, -1], [-1, 2]], atol=1e-10)
    np.testing.assert_allclose(array(lqi["K"]), [[1, -1]], atol=1e-10)
    k = result("statespace.design_kalman", A=[[-1]], C=[[1]], Qn=[[3]], Rn=[[1]])
    # 0=-2P+3-P² has unique positive root 1; A-LC=-2.
    assert float(array(k["P"])[0, 0]) == pytest.approx(1)
    assert float(array(k["L"])[0, 0]) == pytest.approx(1)
    assert k["observer_poles"]["real"] == pytest.approx([-2])


def test_matrix_equations_care_dare_and_rectangular_sylvester():
    care = result("statespace.solve_care", A=[[-1]], B=[[1]], Q=[[3]], R=[[1]])
    assert float(array(care["P"])[0, 0]) == pytest.approx(1)
    dare = result("statespace.solve_dare", A=[[1]], B=[[1]], Q=[[1]], R=[[1]], dt=0.1)
    phi = (1 + sqrt(5)) / 2
    assert float(array(dare["P"])[0, 0]) == pytest.approx(phi)
    assert float(array(dare["K"])[0, 0]) == pytest.approx(1 / phi)
    lyap = result("statespace.solve_lyapunov", A=[[-2]], Q=[[8]])
    assert float(array(lyap["X"])[0, 0]) == pytest.approx(2)
    # A and B diagonal, hence X_ij = Q_ij / (A_ii + B_jj);
    # rectangular and nonsymmetric Q catches transposition/sign errors.
    a, b = [-2, -4], [-3, -5, -7]
    q = np.array([[-5, 14, -27], [28, -45, 66]])
    sy = result(
        "statespace.solve_sylvester", A=np.diag(a).tolist(), B=np.diag(b).tolist(), Q=q.tolist()
    )
    np.testing.assert_allclose(array(sy["X"]), [[1, -2, 3], [-4, 5, -6]])


def test_core_interconnection_and_pvm_structural_extraction_not_code():
    plant = StateSpace([[-2]], [[3]], [[4]], [[0]])
    controller = StateFeedbackController([[2]], feedback_sign="negative")
    response = result("core.interconnect", plant=plant.to_dict(), controller=controller.to_dict())
    c = response["closed_loop"]["matrices"]
    # A-BK=-8 and y=4x; closed-loop control uses the nominal input channel.
    assert float(array(c["A"])[0, 0]) == pytest.approx(-8)
    np.testing.assert_allclose(array(c["C"]), [[4]])
    # Only the input format uses the product emitter. The expected matrices
    # below are the authored plant and never come from that emitter.
    made = export_pvm(plant, name="phase15-f9-passive")
    assert made.data is not None
    pvm = deepcopy(made.data["pvm"])
    pvm["codeContext"]["code"] = "raise RuntimeError('F9: imported code must remain inert')"
    out = rpc("io.extract_lti_from_pvm", pvm=pvm)
    assert out["status"] == "warning"
    assert out["result"]["code_executed"] is False
    model = out["result"]["model"]["matrices"]
    for key, expected in {"A": [[-2]], "B": [[3]], "C": [[4]], "D": [[0]]}.items():
        np.testing.assert_allclose(array(model[key]), expected)


def test_ts_base_and_joint_perturbations_from_authored_four_rules():
    # Order 00, 01, 10, 11: first index measured. The conditional means
    # and componentwise differences can be obtained by hand for each group.
    def authored_plant(input_gains):
        return TSStateSpace(
            kind="ts_partially_observed",
            dt=None,
            id="f9-authored-ts",
            vertices=[
                {"vertex_id": f"v{i}", "A": [[a]], "B": [[b]], "C": [[c]], "D": [[0]]}
                for i, (a, b, c) in enumerate(zip((-4, -2, -8, -6), input_gains, (2, 4, 6, 8), strict=True))
            ],
            membership_spec={
                "version": "1.0.0",
                "premise_variables": ["z", "w"],
                "sum_to_one_domain": True,
                "functions": [{"bits": [i // 2, i % 2]} for i in range(4)],
            },
            premise_availability={
                "mode": "partially_observed",
                "measured_premises": ["z"],
                "unmeasured_premises": ["w"],
            },
            domain={"bounds": {"z": [-1, 1], "w": [-1, 1]}},
            state_names=["w"],
        )

    # Input gain can depend on measured z, but is constant across each
    # unmeasured w group. The A/C means and deviations remain independent.
    plant = authored_plant((2, 2, 6, 6))
    r = result(
        "fuzzy.derive_ts_unmeasured_observer_spec",
        ts_model=plant.to_dict(),
        method="dmvt_nonlinearity",
    )
    assert r["n_measured_rules"] == 2 and r["n_plant_rules"] == 4
    assert r["measured_premises"] == ["z"] and r["unmeasured_premises"] == ["w"]
    np.testing.assert_array_equal(r["measured_A_vertices"], [[[-3]], [[-7]]])
    np.testing.assert_array_equal(r["measured_B_vertices"], [[[2]], [[6]]])
    np.testing.assert_array_equal(r["measured_C_vertices"], [[[3]], [[7]]])
    # The differential-mean-value hyperrectangle includes all four
    # combinations, not just the two paired deviations in the raw vertices.
    deltas = {
        (a[0][0], c[0][0])
        for a, c in zip(r["delta_A_vertices"], r["delta_C_vertices"], strict=True)
    }
    assert deltas == {(-1, -1), (-1, 1), (1, -1), (1, 1)}

    # These have the very same conditional means, but B(x)u now varies
    # with the unmeasured coordinate. An A/C-only box is insufficient.
    rejected = rpc(
        "fuzzy.derive_ts_unmeasured_observer_spec",
        ts_model=authored_plant((1, 3, 5, 7)).to_dict(),
        method="dmvt_nonlinearity",
    )
    assert rejected["status"] == "failure"
    assert rejected["error"]["code"] == "UNSUPPORTED_MODEL"
    assert "B(x)u" in rejected["error"]["message"]
