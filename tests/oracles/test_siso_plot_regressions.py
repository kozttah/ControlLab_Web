"""Analytic SISO references exercised through the public JSON boundary."""

import json
import math
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from control_lab.core.models import TransferFunction
from control_lab.core.rpc import dispatch_rpc


@pytest.fixture(scope="module")
def evaluate():
    schemas = Path(__file__).resolve().parents[2] / "contracts" / "schemas"
    result = json.loads((schemas / "result.schema.json").read_text())
    registry = Registry().with_resource(result["$id"], Resource.from_contents(result))
    response = json.loads((schemas / "rpc_response.schema.json").read_text())
    validator = Draft202012Validator(response, registry=registry)

    def call(operation, num, den, dt=None, expected_warning=None, **payload):
        plant = TransferFunction(num, den, id="oracle", revision=1, dt=dt)
        reply = dispatch_rpc(
            {
                "api_version": "1.0",
                "request_id": "oracle",
                "project_id": "f9-siso-plots",
                "project_revision": 0,
                "operation": "frequency." + operation,
                "timeout_policy": {"hard_timeout_ms": 30000},
                "payload": {"plant": plant.to_dict(), **payload},
                "options": {"include_nyquist_contour": True}
                if operation == "eval_response"
                else {},
            }
        )
        validator.validate(reply)
        assert reply["status"] in {"success", "warning"}
        if expected_warning:
            assert expected_warning in {w["code"] for w in reply["warnings"]}
        return json.loads(json.dumps(reply["result"], allow_nan=False))

    return call


@pytest.mark.parametrize("sample_singularity", [True, False])
def test_degree_loss_does_not_create_fake_stability_crossings(evaluate, sample_singularity):
    # (1-K)z - 1/2 = 0. The pole travels through infinity between +1 and -1.
    finite = [0, 0.5, 0.99, 1.01, 1.5, 2]
    gains = sorted(finite + [1]) if sample_singularity else finite
    locus = evaluate("root_locus", [-1, 0], [1, -0.5], dt=0.1, gains=gains)
    assert locus["gains"]["data"] == finite
    assert locus["singular_gains"] == [1]
    assert locus["break_before"] == [3]
    assert locus["roots"]["shape"] == [len(finite), 1]
    assert locus["roots"]["real"] == pytest.approx([0.5 / (1 - k) for k in finite])
    assert locus["roots"]["imag"] == [0] * len(finite)
    crossings = locus["stability_crossings"]
    assert [c["gain_K"] for c in crossings] == pytest.approx([0.5, 1.5])
    assert [c["direction"] for c in crossings] == ["destabilizing", "stabilizing"]


@pytest.mark.parametrize("a", [1e-4, 1e3])
def test_automatic_band_finds_scaled_first_order_crossover(evaluate, a):
    response = evaluate("eval_response", [2 * a], [1, a])
    omega = response["omega"]["data"]
    expected = math.sqrt(3) * a
    assert omega[0] < expected < omega[-1]
    margins = evaluate("stability_margins", [2 * a], [1, a])
    assert margins["omega_gc_all"] == pytest.approx([expected])
    assert margins["phase_margins_deg"] == pytest.approx([120])


def test_gain_crossover_at_final_sample(evaluate):
    margins = evaluate("stability_margins", [1], [1, 0], omega=[0.1, 0.5, 1])
    assert margins["omega_gc_all"] == pytest.approx([1])
    assert margins["phase_margins_deg"] == pytest.approx([90])


@pytest.mark.parametrize(
    "num,den,dt,indents",
    [
        ([1], [1, 1e-4], None, 0),
        ([1, 0], [1, 1], None, 0),
        ([-1], [1, 1], None, 0),
        ([1], [1, 0], None, 1),
        ([1], [1, -1], 0.1, 1),
        ([1], [1, 1], 0.1, 1),
    ],
)
def test_nyquist_closed_domain_maps_pointwise(evaluate, num, den, dt, indents):
    contour = evaluate("eval_response", num, den, dt)["nyquist_contour"]
    segments = contour["segments"]
    assert segments
    assert sum(s["kind"] == "indentation" for s in segments) == indents
    previous = segments[-1]
    for segment in segments:
        for key in ("domain_real", "domain_imag", "real", "imag"):
            assert previous[key][-1] == pytest.approx(segment[key][0], abs=1e-8)
        previous = segment
        for x, y, u, v in zip(
            segment["domain_real"],
            segment["domain_imag"],
            segment["real"],
            segment["imag"],
            strict=True,
        ):
            point = complex(x, y)
            value = complex(u, v)
            numerator = point if len(num) == 2 else num[0]
            assert value == pytest.approx(numerator / (point + den[1]), rel=1e-9)
            if den[1] == 1e-4 and segment["kind"] != "outer_arc":
                assert abs(value - 5000) == pytest.approx(5000)
    if num == [-1]:
        assert contour["reason_code"] == "closed_loop_boundary"


def test_discrete_large_gain_keeps_real_unit_circle_crossing(evaluate):
    # z(K) = 0.8 - K enters the left exterior of the disk at z = -1.
    locus = evaluate("root_locus", [1], [1, -0.8], dt=0.1, k_max=10000)
    assert locus["stability_boundary"] == "unit_circle"
    assert locus["gains"]["data"][-1] == pytest.approx(10000)
    assert locus["roots"]["real"][-1] == pytest.approx(-9999.2)
    (crossing,) = locus["stability_crossings"]
    assert crossing["gain_K"] == pytest.approx(1.8)
    assert crossing["pole_real"] == pytest.approx(-1)
    assert crossing["direction"] == "destabilizing"


@pytest.mark.parametrize("num,den,dt", [([1], [1, 0], 0.1), ([1, -1], [1, 1], None)])
def test_allpass_roundoff_does_not_invent_isolated_crossings(evaluate, num, den, dt):
    margins = evaluate(
        "stability_margins", num, den, dt, expected_warning="NON_ISOLATED_GAIN_CROSSOVERS"
    )
    assert margins["omega_gc_all"] == []
    assert margins["gain_crossovers"] == []
