"""Canonical RPC integration for the optional SISO Nyquist contour."""

import pytest

from control_lab.core import TransferFunction, dispatch


def _request(payload, *, options=None, store=None):
    return dispatch(
        dict(
            api_version="1.0",
            request_id="nyquist-rpc",
            project_id="nyquist-project",
            project_revision=1,
            operation="frequency.eval_response",
            payload=payload,
            options=options or {},
            timeout_policy={"hard_timeout_ms": 30000},
        ),
        store=store,
    )


def test_contour_opt_in_with_model_reference_and_positive_feedback():
    model = TransferFunction([2.0], [1.0, 1.0], id="compensated-loop", revision=3)
    store = {("nyquist-project", model.id, model.revision): model.to_dict()}
    payload = {
        "plant_ref": {"id": model.id, "revision": model.revision},
        "omega": [0.7, 0.9, 1.1],
    }
    ordinary = _request(payload, store=store)
    extended = _request(
        payload,
        options={"include_nyquist_contour": True, "feedback_sign": "positive"},
        store=store,
    )
    assert extended["status"] == ordinary["status"] == "success", extended
    data = extended["result"]
    contour = data.pop("nyquist_contour")
    assert data == ordinary["result"]
    assert contour["critical_point"] == {"real": 1.0, "imag": 0.0}
    # The characteristic polynomial for positive feedback is s - 1.
    assert (contour["p"], contour["n"], contour["z"], contour["conclusion"]) == (0, 1, 1, "unstable")
    assert any(seg["kind"] == "outer_arc" for seg in contour["segments"])
    assert contour["provenance"]["algorithm"] == "frequency.siso.nyquist_contour_siso"
    assert "refinements" in contour["diagnostics"]


@pytest.mark.parametrize("frequency", [0.0, 0.7])
def test_singleton_frequency_grid_preserves_the_sample_and_counts_the_full_contour(frequency):
    model = TransferFunction([0.4], [1.0, 1.0])
    response = _request({
        "plant": model.to_dict(),
        "omega": [frequency],
        "include_nyquist_contour": True,
    })
    assert response["status"] == "success", response
    assert response["result"]["omega"]["data"] == [frequency]
    contour = response["result"]["nyquist_contour"]
    assert (contour["p"], contour["n"], contour["z"], contour["conclusion"]) == (0, 0, 0, "stable")


@pytest.mark.parametrize("use_pade", [False, True])
def test_contour_reuses_delay_representation_without_losing_frequency_response(use_pade):
    model = TransferFunction([0.4], [1.0, 1.0])
    payload = {"plant": model.to_dict(), "delay": 0.25, "use_pade": use_pade}
    ordinary = _request(payload)
    extended = _request({**payload, "include_nyquist_contour": True})
    assert extended["status"] == ordinary["status"], extended
    data = extended["result"]
    contour = data.pop("nyquist_contour")
    assert data == ordinary["result"]
    if use_pade:
        # With first-order Padé the characteristic polynomial has all positive coefficients.
        assert (contour["p"], contour["n"], contour["z"], contour["conclusion"]) == (0, 0, 0, "stable")
    else:
        assert contour["conclusion"] == "inconclusive"
        assert contour["reason"]
        assert contour["n"] is None
