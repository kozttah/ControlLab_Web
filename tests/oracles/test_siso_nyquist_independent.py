"""Independent negative-feedback references for CL-UX-DIR-001 §9.2.1."""

from dataclasses import dataclass
import cmath
import json
import math
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from control_lab.core.models import TransferFunction
from control_lab.core.rpc import dispatch_rpc


@dataclass(frozen=True)
class Case:
    name: str
    num: tuple[float, ...]
    den: tuple[float, ...]
    open_poles: tuple[complex, ...]
    closed_poles: tuple[complex, ...]
    dt: float | None = None
    boundary_poles: tuple[complex, ...] = ()

    def plant(self):
        return TransferFunction(self.num, self.den, id=self.name, revision=1, dt=self.dt).to_dict()

    @property
    def counting_result(self):
        def stability_coordinate(value: complex) -> float:
            return value.real if self.dt is None else abs(value) - 1
        p = sum(stability_coordinate(pole) > 0 for pole in self.open_poles)
        if any(abs(stability_coordinate(pole)) < 1e-14 for pole in self.closed_poles):
            return p, None, None, "inconclusive"
        z = sum(stability_coordinate(pole) > 0 for pole in self.closed_poles)
        return p, z - p, z, "unstable" if z else "stable"


# These are the analytic roots of D and D+B. They were specified before the
# implementation and do not depend on factory examples or solver root output.
DT = 0.2
CASES = (
    Case("ct-stable", (2,), (1, 1), (-1,), (-3,)),
    Case("ct-biproper", (0.2, 1), (1, 2), (-2,), (-2.5,)),
    Case("ct-open-unstable-closed-stable", (2,), (1, -1), (1,), (-1,)),
    Case("ct-open-unstable-closed-unstable", (0.5,), (1, -1), (1,), (0.5,)),
    Case("ct-critical", (1,), (1, -1), (1,), (0,)),
    Case("ct-integrator", (1,), (1, 0), (0,), (-1,), boundary_poles=(0,)),
    Case(
        "ct-damped-resonator", (1, 1), (1, 0, 4), (-2j, 2j),
        ((-1 - 1j * math.sqrt(19)) / 2, (-1 + 1j * math.sqrt(19)) / 2),
        boundary_poles=(-2j, 2j),
    ),
    Case(
        "ct-pure-resonator", (1,), (1, 0, 4), (-2j, 2j),
        (-1j * math.sqrt(5), 1j * math.sqrt(5)), boundary_poles=(-2j, 2j),
    ),
    Case(
        "ct-nonminimum-two-turns", (-2, 2), (1, 1, 0), (-1, 0),
        ((1 - 1j * math.sqrt(7)) / 2, (1 + 1j * math.sqrt(7)) / 2),
        boundary_poles=(0,),
    ),
    Case(
        "ct-nonminimum-zero-turns", (-0.5, 0.5), (1, 1, 0), (-1, 0),
        ((-1 - 1j * math.sqrt(7)) / 4, (-1 + 1j * math.sqrt(7)) / 4),
        boundary_poles=(0,),
    ),
    Case("dt-stable", (0.5,), (1, -0.25), (0.25,), (-0.25,), DT),
    Case("dt-unstable-near-nyquist", (0.665,), (1, 0.383), (-0.383,), (-1.048,), DT),
    Case("dt-indent-at-seam", (-0.5,), (1, 1), (-1,), (-0.5,), DT, (-1,)),
    Case("dt-open-unstable-closed-stable", (0.6,), (1, -1.2), (1.2,), (0.6,), DT),
    Case("dt-open-unstable-closed-unstable", (0.1,), (1, -1.2), (1.2,), (1.1,), DT),
    Case("dt-integrator-stable", (0.5,), (1, -1), (1,), (0.5,), DT, (1,)),
    Case("dt-integrator-unstable", (2.5,), (1, -1), (1,), (-1.5,), DT, (1,)),
    Case("dt-integrator-critical", (2,), (1, -1), (1,), (-1,), DT, (1,)),
    Case(
        "dt-resonator", (-0.5,), (1, 0, 1), (-1j, 1j),
        (-1j / math.sqrt(2), 1j / math.sqrt(2)), DT, (-1j, 1j),
    ),
)


def polynomial(coefficients, x):
    # Sum monomials directly rather than reusing the engine's evaluator.
    return sum(c * x ** (len(coefficients) - i - 1) for i, c in enumerate(coefficients))


def array_data(value):
    if isinstance(value, dict):
        values = value["data"]
        assert value["shape"] == [len(values)]
        return values
    return value


def samples(segment):
    real, imag = array_data(segment["real"]), array_data(segment["imag"])
    assert len(real) == len(imag) >= 2
    points = [complex(x, y) for x, y in zip(real, imag)]
    assert all(math.isfinite(abs(point)) for point in points)
    return points


def clockwise_winding(points):
    # Intersections of the polygon with the ray (-infinity, -1) are counted
    # with a half-open condition to handle vertices lying on the real axis.
    count = 0
    for a, b in zip(points, points[1:] + points[:1]):
        upward = a.imag <= 0 < b.imag
        downward = b.imag <= 0 < a.imag
        if upward or downward:
            crossing = a.real + (b.real - a.real) * (-a.imag) / (b.imag - a.imag)
            if crossing < -1:
                count += 1 if upward else -1
    return count


def check_contour(case, contour, visible_band):
    p, n, z, conclusion = case.counting_result
    assert contour["critical_point"] == {"real": -1, "imag": 0}
    assert (contour["p"], contour["n"], contour["z"], contour["conclusion"]) == (p, n, z, conclusion)
    assert bool(contour["reason"]) == (conclusion == "inconclusive")

    segments = contour["segments"]
    indents = [segment for segment in segments if segment["kind"] == "indentation"]
    centers = [complex(i["pole_real"], i["pole_imag"]) for i in indents]
    def order(pole: complex) -> tuple[float, float]:
        return (pole.imag, pole.real)
    assert sorted(centers, key=order) == pytest.approx(
        sorted(case.boundary_poles, key=order), abs=1e-10
    )
    assert sum(s["kind"] == "outer_arc" for s in segments) == (1 if case.dt is None else 0)
    required = {"frequency", "low_frequency"}
    if case.dt is not None or n is not None:
        required.add("high_frequency")
    assert required <= {s["kind"] for s in segments}

    all_points = [samples(segment) for segment in segments]
    loop = []
    for i, points in enumerate(all_points):
        assert points[-1] == pytest.approx(all_points[(i + 1) % len(all_points)][0], rel=1e-8, abs=1e-8)
        loop.extend(points)

    if n is not None:
        assert clockwise_winding(loop) == n

    # Every point with an imaginary-axis/unit-circle frequency is compared to
    # the defining rational equation in physical rad/s, across both branches.
    frequencies = []
    for segment, points in zip(segments, all_points):
        if segment["kind"] in {"indentation", "outer_arc"}:
            continue
        omega = array_data(segment["omega"])
        assert omega == sorted(omega) and len(omega) == len(points)
        frequencies.extend(omega)
        if segment["kind"] == "frequency":
            assert min(map(abs, omega)) >= visible_band[0] - 1e-10
            assert max(map(abs, omega)) <= visible_band[1] + 1e-10
        for w, response in zip(omega, points):
            x = 1j * w if case.dt is None else cmath.exp(1j * w * case.dt)
            assert response == pytest.approx(
                polynomial(case.num, x) / polynomial(case.den, x), rel=1e-8, abs=1e-8
            )
    if case.dt and -1 not in case.boundary_poles:
        assert min(frequencies) == pytest.approx(-math.pi / case.dt)
        assert max(frequencies) == pytest.approx(math.pi / case.dt)
    if 0 not in case.boundary_poles and 1 not in case.boundary_poles:
        assert any(abs(w) < 1e-12 for w in frequencies)

    # Invert the first-order Möbius map for the arc and first-order indents. This proves the
    # dotted samples come from the specified semicircle rather than a chord.
    if len(case.den) == 2 and len(case.num) <= 2:
        direct, bias = ((0,) + case.num)[-2:]
        pole = case.open_poles[0]
        for segment in (s for s in segments if s["kind"] in {"indentation", "outer_arc"}):
            x = [(bias + pole * response) / (response - direct) for response in samples(segment)]
            center = pole if segment["kind"] == "indentation" else 0
            radii = [abs(point - center) for point in x]
            assert radii == pytest.approx([radii[0]] * len(radii), rel=1e-7)
            if case.dt is None:
                assert min(point.real for point in x) >= -1e-9
                assert sum(a.imag > b.imag for a, b in zip(x, x[1:])) == (
                    len(x) - 1 if segment["kind"] == "outer_arc" else 0
                )
            else:
                assert min(map(abs, x)) >= 1 - 1e-9
                assert max(map(abs, x)) > 1 + radii[0] / 2



def check_quadratic_indents(case, contour):
    # Solve L(x)D(x)-B(x)=0 independently and pick its root at the detour.
    indents = [segment for segment in contour["segments"] if segment["kind"] == "indentation"]
    n1, n0 = ((0,) + case.num)[-2:]
    d2, d1, d0 = case.den
    for indent in indents:
        center = complex(indent["pole_real"], indent["pole_imag"])
        inverse = []
        for response in samples(indent):
            a = response * d2
            b = response * d1 - n1
            c = response * d0 - n0
            discriminant = cmath.sqrt(b * b - 4 * a * c)
            branches = ((-b + discriminant) / (2 * a), (-b - discriminant) / (2 * a))
            inverse.append(min(branches, key=lambda point: abs(point - center)))
        radii = [abs(point - center) for point in inverse]
        assert radii == pytest.approx([radii[0]] * len(radii), rel=1e-7)
        if case.dt is None:
            assert min(point.real for point in inverse) >= -1e-9
            assert inverse[0].imag < center.imag < inverse[-1].imag
            assert max(point.real for point in inverse) > radii[0] / 2
        else:
            assert min(map(abs, inverse)) >= 1 - 1e-9
            assert max(map(abs, inverse)) > 1 + radii[0] / 2


def rpc(case, band=(0.3, 5.0), n_points=49, **options):
    return dispatch_rpc({
        "api_version": "1.0",
        "request_id": case.name,
        "project_id": "f9-nyquist-oracle",
        "project_revision": 0,
        "operation": "frequency.eval_response",
        "timeout_policy": {"hard_timeout_ms": 30000},
        "payload": {"plant": case.plant(), "w_min": band[0], "w_max": band[1], "n_points": n_points},
        "options": {"include_nyquist_contour": True, **options},
    })


@pytest.fixture(scope="module")
def rpc_response_schema():
    schemas = Path(__file__).resolve().parents[2] / "contracts" / "schemas"
    result = json.loads((schemas / "result.schema.json").read_text())
    registry = Registry().with_resource(result["$id"], Resource.from_contents(result))
    response = json.loads((schemas / "rpc_response.schema.json").read_text())
    return Draft202012Validator(response, registry=registry)


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.name)
def test_nyquist_rpc_matches_analytic_poles_and_polygon_direction(case, rpc_response_schema):
    for pole in case.open_poles:
        assert polynomial(case.den, pole) == pytest.approx(0, abs=1e-12)
    for pole in case.closed_poles:
        assert polynomial(case.den, pole) + polynomial(case.num, pole) == pytest.approx(0, abs=1e-12)
    for band, n_points in [((0.3, 5.0), 49), ((0.45, 3.1), 501)]:
        result = rpc(case, band, n_points)
        rpc_response_schema.validate(result)
        assert result["status"] in {"success", "warning"}
        contour = result["result"]["nyquist_contour"]
        assert contour["provenance"]["algorithm"].endswith("nyquist_contour_siso")
        assert contour["provenance"]["model_revision"] == 1
        if contour["conclusion"] == "inconclusive":
            assert contour["reason_code"] == "closed_loop_boundary"
        else:
            assert contour["diagnostics"]["refinements"] >= 1
        check_contour(case, contour, band)
        if len(case.den) == 3:
            check_quadratic_indents(case, contour)


@pytest.mark.parametrize(
    ("case", "options"),
    (
        (CASES[0], {"delay": 0.25}),
        (Case("ct-improper", (1, 0, 0), (1, 1), (-1,), ()), {}),
        (Case("dt-improper", (1, 0, 0), (1, 0), (0,), (), DT), {}),
        (Case("ct-hidden-mode", (1, -1), (1, 0, -1), (-1, 1), ()), {}),
        (Case("dt-hidden-mode", (1, -2), (1, -2.1, 0.2), (0.1, 2), (), DT), {}),
        (Case("ct-direct-feedthrough-singularity", (-1, 0), (1, 1), (-1,), ()), {}),
        (Case("dt-direct-feedthrough-singularity", (-1, 0), (1, 0.1), (-0.1,), (), DT), {}),
    ),
    ids=lambda item: item.name if isinstance(item, Case) else None,
)
def test_nyquist_unsupported_and_singular_cases_report_no_certificate(case, options):
    result = rpc(case, **options)
    assert result["status"] in {"success", "warning"}
    assert "omega" in result["result"]  # Frequency response stays available.
    contour = result["result"]["nyquist_contour"]
    assert contour["conclusion"] == "inconclusive"
    assert contour["n"] is None and contour["z"] is None
    assert contour["reason"]
