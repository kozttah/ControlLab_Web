"""R-07/R-26, T-FREQ-01/02 and T-UI-01 on the built Pyodide application."""

import math
import os
import re
from time import perf_counter

import pytest

from scripts.gatecd_browser import mount_ui
from tests.oracles.test_siso_nyquist_independent import CASES, Case, check_contour


VISIBLE_BAND = (0.3, 5.0)


@pytest.fixture(scope="module")
def siso_page(browser_harness):
    page = mount_ui(browser_harness, "e2e-nyquist-full-contour")
    page.locator('button[data-tab-id="siso_frequency"]').click()
    page.locator("#siso-workspace-panel").wait_for(state="visible")
    page.locator("#siso-w-min").fill(str(VISIBLE_BAND[0]))
    page.locator("#siso-w-max").fill(str(VISIBLE_BAND[1]))
    page.locator("#siso-n-points").fill("49")
    return page


def select_plant(page, plant):
    page.evaluate("""async (dto) => {
        const typed = app.shell.getTypedWorkspace();
        const knownPlants = window.nyquistTestPlants ??= new Set();
        if (knownPlants.has(dto.id)) {
            typed.selectRef('frequencyPlant', {id: dto.id, revision: dto.revision});
        } else {
            await typed.registerTypedObject(dto, {
                selectRole: 'frequencyPlant', persistToIndexedDB: true,
            });
            knownPlants.add(dto.id);
        }
    }""", plant)


def evaluate_nyquist(page, plant_id):
    page.evaluate("() => window.previousNyquist = app.shell.getSisoWorkspace().getNyquistChartModel()")
    page.locator("#btn-siso-eval-bode").press("Enter")
    page.wait_for_function("""plantId => {
        const chart = app.shell.getSisoWorkspace().getNyquistChartModel();
        return chart !== window.previousNyquist && chart?.title.includes('(' + plantId + ')');
    }""", arg=plant_id, timeout=20000)
    return page.evaluate("() => app.shell.getSisoWorkspace().getNyquistChartModel().contour")


def read_svg_segments(svg):
    return svg.locator("[data-nyquist-segment]").evaluate_all("""paths => paths.map(path => ({
        kind: path.dataset.nyquistSegment,
        d: path.getAttribute('d'),
        dash: path.getAttribute('stroke-dasharray'),
        title: path.querySelector('title')?.textContent,
    }))""")


def assert_rendered_projection(svg, engine_segments, *, original=False):
    rendered = read_svg_segments(svg)
    assert [path["kind"] for path in rendered] == [segment["kind"] for segment in engine_segments]
    xy, ri = [], []
    for path, segment in zip(rendered, engine_segments):
        assert path["title"]
        xs_ys = re.findall(r"[ML](-?[\d.]+),(-?[\d.]+)", path["d"])
        assert len(xs_ys) == len(segment["real"])
        assert path["d"].count("M") == 1
        assert (path["dash"] not in ("", "none", None)) == (segment["kind"] != "frequency")
        xy.extend(tuple(map(float, point)) for point in xs_ys)
        ri.extend(zip(segment["real"], segment["imag"]))

    # Recover the common SVG affine transform from pairs of farthest samples.
    # All segment vertices, including those clipped by the SVG viewport, must
    # agree with the exact result that the criterion consumed to < 0.05 SVG px.
    transforms = []
    for axis in range(2):
        low = min(range(len(ri)), key=lambda i: ri[i][axis])
        high = max(range(len(ri)), key=lambda i: ri[i][axis])
        a, b = ri[low][axis], ri[high][axis]
        if a == b:  # Purely real response, e.g. a resonator away from its detours.
            assert all(point[axis] == xy[low][axis] for point in xy)
            transforms.append((0.0, xy[low][axis]))
            continue
        slope = (xy[high][axis] - xy[low][axis]) / (b - a)
        assert slope > 0 if axis == 0 else slope < 0
        intercept = xy[low][axis] - slope * a
        for xyz, response in zip(xy, ri):
            assert xyz[axis] == pytest.approx(slope * response[axis] + intercept, abs=0.05)
        transforms.append((slope, intercept))
    if original:
        assert svg.locator("[data-critical-point], [data-nyquist-annotation]").count() == 0
        return
    critical = svg.locator('[data-critical-point="minus-one"] circle')
    expected_x = transforms[0][1] - transforms[0][0]
    expected_y = transforms[1][1]
    assert float(critical.get_attribute("cx")) == pytest.approx(expected_x, abs=0.15)
    assert float(critical.get_attribute("cy")) == pytest.approx(expected_y, abs=0.15)


def test_auto_band_and_curve_view(siso_page):
    page = siso_page
    try:
        for field in ("min", "max"):
            page.locator("#siso-w-" + field).fill("")
        case = Case("ct-fast-auto", (2000,), (1, 1000), (-1000,), (-3000,))
        select_plant(page, case.plant())
        evaluate_nyquist(page, case.name)
        omega = page.evaluate("() => app.shell.getSisoWorkspace().getBodeChartModel().omega")
        assert min(omega) < math.sqrt(3) * 1000 < max(omega)
        page.locator("#siso-nyquist-curve").click()
        assert page.locator("#siso-nyquist-curve").get_attribute("aria-pressed") == "true"
    finally:
        page.locator("#siso-nyquist-reset").click()
        for field, value in zip(("min", "max"), VISIBLE_BAND):
            page.locator("#siso-w-" + field).fill(str(value))


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.name)
def test_nyquist_full_contour_and_criterion_dom(case, siso_page, browser_harness):
    page = siso_page
    select_plant(page, case.plant())
    start = perf_counter()
    contour = evaluate_nyquist(page, case.name)
    evaluation_ms = round((perf_counter() - start) * 1000)
    check_contour(case, contour, VISIBLE_BAND)

    criterion = page.locator("#siso-nyquist-criterion")
    criterion.wait_for(state="visible")
    assert page.locator("#siso-nyquist-criterion-slot").get_attribute("aria-live") == "polite"
    p, n, z, status = case.counting_result
    assert criterion.get_attribute("data-nyquist-conclusion") == status
    for attr, value in (("data-p", p), ("data-n", n), ("data-z", z)):
        assert criterion.get_attribute(attr) == ("" if value is None else str(value))
    summary = page.locator("#siso-diagnostics-panel")
    if n is None:
        assert "fronteira" in criterion.inner_text().casefold()
        assert criterion.locator('[data-nyquist-reason="closed_loop_boundary"]').is_visible()
        assert summary.locator("[data-cl-status]").count() == 0
    else:
        assert summary.locator(f'[data-cl-status="{status}"]').is_visible()
        text = criterion.inner_text().casefold()
        assert "horário positivo" in text
        assert f"n = {n:+d}" in text if n != 0 else "n = 0" in text

    svg = page.locator("#siso-nyquist-chart-slot svg")
    assert svg.locator('[data-nyquist-annotation="unit-circle"]').count() == 0
    assert svg.locator("ellipse").count() == 0
    assert ("L(jω)" if case.dt is None else "L(exp(jωTₛ))") in svg.locator("desc").text_content()
    domain = page.locator(".siso-domain")
    assert domain.locator("svg").count() == 1 + len(case.boundary_poles)
    assert domain.locator("svg").first.locator("polyline").count() == len(contour["segments"])
    focused_clip = svg.get_attribute("data-nyquist-clipped") == "true"
    if focused_clip:
        assert svg.locator("[data-nyquist-clipping-note]").is_visible()
    button = page.locator("#siso-nyquist-domain")
    assert button.inner_text() == ("Caminho em s" if case.dt is None else "Caminho em z")
    button.click()
    assert button.get_attribute("aria-pressed") == "true"
    assert page.locator("#siso-nyquist-margins").is_disabled()
    original = [dict(p, real=p["domain_real"], imag=p["domain_imag"]) for p in contour["segments"]]
    assert_rendered_projection(svg, original, original=True)
    page.locator("#siso-nyquist-full").click()
    assert_rendered_projection(svg, contour["segments"])
    page.locator("#siso-nyquist-focus").click()
    distinguishes_detours = set(
        svg.locator('[data-nyquist-segment="indentation"]').evaluate_all(
            "paths => paths.map(path => path.getAttribute('stroke-dasharray'))"
        )
    )
    closing_arc = svg.locator('[data-nyquist-segment="outer_arc"]')
    if case.dt is None and case.boundary_poles:
        assert closing_arc.get_attribute("stroke-dasharray") not in distinguishes_detours
    if case.name in {"ct-integrator", "dt-integrator-stable", "ct-nonminimum-two-turns"}:
        assert svg.get_attribute("data-nyquist-clipped") == "true"
        assert svg.locator("[data-nyquist-clipping-note]").is_visible()

    prefix = f"nyquist-{os.getenv('CONTROLLAB_BROWSER', 'chromium')}-{case.name}"
    browser_harness.record(prefix, {
        "p": p, "n": n, "z": z, "conclusion": status,
        "segments": [segment["kind"] for segment in contour["segments"]],
        "closed_poles": [[pole.real, pole.imag] for pole in case.closed_poles],
        "clipped": svg.get_attribute("data-nyquist-clipped") == "true",
        "evaluation_ms": evaluation_ms,
    })


def test_nyquist_margins_datatip_and_distinct_root_locus_planes(siso_page):
    page = siso_page
    for name in ("ct-stable", "dt-integrator-stable"):
        case = next(case for case in CASES if case.name == name)
        select_plant(page, case.plant())
        contour = evaluate_nyquist(page, name)
        svg = page.locator("#siso-nyquist-chart-slot svg")
        assert svg.locator('[data-nyquist-annotation="phase-margin"] path').is_visible()

        # Real mouse input at a regular frequency point, using the browser's
        # own SVG screen transform (also works when CSS scales the viewport).
        svg.scroll_into_view_if_needed()
        point = svg.evaluate("""svg => {
            const line = [...svg.querySelectorAll('[data-nyquist-segment="frequency"]')].at(-1);
            const p = line.getPointAtLength(line.getTotalLength() * 0.8);
            const screen = p.matrixTransform(svg.getScreenCTM());
            return {x: screen.x, y: screen.y};
        }""")
        page.mouse.click(point["x"], point["y"])
        tip = page.locator("#siso-nyquist-datatip")
        assert tip.is_visible()
        assert "rad/s" in tip.inner_text()
        distance = svg.locator('[data-nyquist-annotation="distance-vector"]')
        vector = distance.locator("line")
        critical = svg.locator('[data-critical-point="minus-one"] circle')
        picked = svg.locator('[data-layer="datatip"] circle')
        for axis in ("x", "y"):
            assert float(vector.get_attribute(f"{axis}1")) == pytest.approx(float(critical.get_attribute(f"c{axis}")))
            assert float(vector.get_attribute(f"{axis}2")) == pytest.approx(float(picked.get_attribute(f"c{axis}")))
        sample = int(svg.locator('[data-layer="datatip"]').get_attribute("data-sample-index"))
        values = [
            (r, i)
            for segment in contour["segments"] if segment["kind"] == "frequency"
            for r, i in zip(segment["real"], segment["imag"])
        ]
        expected_distance = math.hypot(values[sample][0] + 1, values[sample][1])
        assert float(distance.get_attribute("data-distance")) == pytest.approx(expected_distance, abs=1e-6)
        assert float(distance.get_attribute("data-sensitivity")) == pytest.approx(1 / expected_distance, abs=1e-6)
        page.locator("#btn-siso-nyquist-clear-tip").press("Enter")
        assert not tip.is_visible()

        page.locator("#btn-siso-eval-rl").press("Enter")
        rl = page.locator("#siso-rl-chart-slot svg")
        page.wait_for_function("""id => document.querySelector('#siso-rl-chart-slot svg')
            ?.getAttribute('aria-label')?.includes('(' + id + ')')""", arg=name)
        circles = rl.locator('[data-unit-circle="true"]')
        if case.dt is None:
            assert circles.count() == 0
            assert "Re(s)" in rl.text_content()
        else:
            circle = circles.first
            assert circles.count() == 1
            assert circle.get_attribute("rx") == circle.get_attribute("ry")
            viewbox = list(map(float, rl.get_attribute("viewBox").split()))
            bbox = rl.locator("rect").nth(1)
            x, y, width, height = (float(bbox.get_attribute(attr)) for attr in ("x", "y", "width", "height"))
            assert 0 < x < x + width < viewbox[2] and 0 < y < y + height < viewbox[3]
            assert float(circle.get_attribute("cx")) == pytest.approx(x + width / 2)
            assert float(circle.get_attribute("cy")) == pytest.approx(y + height / 2)


def test_nyquist_gain_margin_annotation(siso_page):
    case = Case("ct-gain-margin", (4,), (1, 3, 3, 1), (-1, -1, -1), ())
    select_plant(siso_page, case.plant())
    evaluate_nyquist(siso_page, case.name)
    svg = siso_page.locator("#siso-nyquist-chart-slot svg")
    margin = svg.locator('[data-nyquist-annotation="gain-margin"]')
    assert margin.is_visible()
    assert "MG" in margin.locator("text").text_content()
    assert "×2" in margin.locator("text").text_content()
    line = margin.locator("line")
    critical = svg.locator('[data-critical-point="minus-one"] circle')
    assert line.get_attribute("x2") == critical.get_attribute("cx")
    assert line.get_attribute("y1") == line.get_attribute("y2") == critical.get_attribute("cy")


def test_nyquist_positive_feedback_and_exact_delay_report_their_scope(siso_page):
    page = siso_page
    case = CASES[0]  # 2/(s+1), so positive feedback has pole s=+1.
    select_plant(page, case.plant())
    page.locator("#siso-feedback-sign").select_option("positive")
    contour = evaluate_nyquist(page, case.name)
    assert (contour["p"], contour["n"], contour["z"], contour["conclusion"]) == (0, 1, 1, "unstable")
    svg = page.locator("#siso-nyquist-chart-slot svg")
    assert svg.locator('[data-critical-point="plus-one"]').count() == 1
    assert svg.locator('[data-critical-point="minus-one"]').count() == 0

    page.locator("#siso-feedback-sign").select_option("negative")
    page.locator("#siso-delay").fill("0.25")
    contour = evaluate_nyquist(page, case.name)
    assert contour["conclusion"] == "inconclusive"
    assert contour["n"] is None and contour["z"] is None
    criterion = page.locator("#siso-nyquist-criterion")
    assert "atraso exato" in criterion.inner_text().casefold()
    assert page.locator("#siso-diagnostics-panel [data-cl-status]").count() == 0
    assert svg.locator('[data-nyquist-segment="frequency"]').count() >= 1
