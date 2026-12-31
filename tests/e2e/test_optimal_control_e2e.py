"""Real preview-prefix browser flows; observe but do not replace Worker messages."""

import hashlib
import json
import math
import os
import re
import zipfile
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

import pytest
from playwright.sync_api import expect, sync_playwright

DIST = Path(__file__).resolve().parents[2] / "web" / "dist"


class PreviewHandler(SimpleHTTPRequestHandler):
    def do_GET(self):
        if not self.path.startswith("/preview/"):
            self.send_error(404)
            return
        self.path = self.path.removeprefix("/preview")
        super().do_GET()

    def log_message(self, *_):
        pass


@pytest.fixture(scope="module")
def preview_browser():
    manifest = json.loads((DIST / "release-manifest.json").read_bytes())
    for asset in manifest["assets"]:
        content = (DIST / asset["path"]).read_bytes()
        assert len(content) == asset["size"]
        assert hashlib.sha256(content).hexdigest() == asset["sha256"]
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(PreviewHandler, directory=DIST))
    worker = Thread(target=server.serve_forever, daemon=True)
    worker.start()
    origin = f"http://127.0.0.1:{server.server_port}"
    kind = os.environ.get("CONTROLLAB_BROWSER", "chromium")
    assert kind in {"chromium", "firefox"}
    try:
        with sync_playwright() as playwright:
            browser = getattr(playwright, kind).launch(
                executable_path=os.environ.get(f"CONTROLLAB_{kind.upper()}")
            )
            yield browser, origin
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
        worker.join()


ids = [
    "identification",
    "siso_frequency",
    "statespace",
    "mimo_frequency",
    "fuzzy_ts",
    "ts_modeling",
    "optimization_lmi",
]


def probe_nav(page):
    buttons = page.locator("[data-tab-id]")
    stable = buttons.evaluate_all("(els) => els.map(x=>x.getAttribute('data-tab-id'))")
    assert stable[:7] == ids
    assert len(stable) == 8
    for tab_id in stable:
        button = page.locator(f"[data-tab-id='{tab_id}']")
        button.click()
        expect(button).to_have_attribute("aria-selected", "true")
        expect(page.locator("#controllab-tab-heading")).not_to_be_empty()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
    return stable


# Read-only instrumentation of the real local Worker transport; no outputs mocked.
TAP = """() => {
  window.f9Rpc = {sent:[], received:[], progress:[], initialized:[]};
  const old = Worker.prototype.postMessage, tracked = new WeakSet();
  Worker.prototype.postMessage = function(m, ...rest) {
    if (!tracked.has(this)) {
      tracked.add(this);
      this.addEventListener('message', ev => {
        if (ev.data?.kind==='rpc_response') f9Rpc.received.push(ev.data.response);
        if (ev.data?.type==='optimal_control_progress') f9Rpc.progress.push(ev.data);
        if (ev.data?.kind==='init_ok') f9Rpc.initialized.push(ev.data.capabilities);
      });
    }
    if (m?.kind==='rpc_request') f9Rpc.sent.push(m.request);
    return Reflect.apply(old, this, [m, ...rest]);
  };
}"""


def rpc_results(page, op):
    return page.evaluate(
        """(op) => {
      const ids = new Set(f9Rpc.sent.filter(r=>r.operation===op).map(r=>r.request_id));
      return f9Rpc.received.filter(r=>ids.has(r.request_id));
    }""",
        op,
    )


def wait_rpc(page, op, count):
    page.wait_for_function(
        """([op,n]) => {
      const ids = new Set(f9Rpc.sent.filter(r=>r.operation===op).map(r=>r.request_id));
      return f9Rpc.received.filter(r=>ids.has(r.request_id)).length>=n;
    }""",
        arg=[op, count],
        timeout=45_000,
    )
    return rpc_results(page, op)[-1]


def select_example(page, name):
    gallery = page.locator("#optimal-example")
    options = gallery.locator("option").evaluate_all("(els)=>els.map(e=>[e.value,e.textContent])")
    option = next(v for v, text in options if name in text)
    gallery.select_option(option)
    loader = page.locator("#optimal-load-example")
    if loader.count() == 1:
        loader.click()
    expected = "2" if "2D" in name else "1"
    expect(page.locator("#optimal-states-count")).to_have_value(expected)


def probe_bench(page):
    bench = page.locator("#optimal-control-bench")
    expect(bench).to_be_visible()
    name = "Integrador 1D"
    select_example(page, name)
    expect(bench.locator("#optimal-actor-loss")).to_be_hidden()
    horizon = bench.get_by_label("Tempo máximo de observação (s)", exact=True)
    expect(horizon).to_be_visible()
    horizon.fill("0,25")
    page.locator("#optimal-prepare").click()
    prep = wait_rpc(page, "optimal_control.prepare", 1)
    assert prep["status"] == "success", prep
    assert prep["result"]["budget"]["nodes"] == 17
    assert prep["result"]["problem"]["dt"] == 0.125
    page.locator("#optimal-solve").click()
    solved = wait_rpc(page, "optimal_control.solve", 1)
    assert solved["status"] == "success", solved
    assert solved["result"]["policy_status"] == "converged"
    assert solved["result"]["history"][-1]["bellman_residual"] < 1e-8
    expect(bench.get_by_role("img", name=re.compile("Média nodal"))).to_be_visible()
    expect(page.locator("#optimal-rollout")).to_be_enabled()
    page.locator("#optimal-rollout").click()
    first = wait_rpc(page, "optimal_control.rollout", 1)["result"]
    assert first["stop_reason"] == "simulation_horizon" and first["times"][-1] == 0.25
    assert first["states"][-1] == [0.25]
    horizon.fill("0,75")
    expect(page.locator("#optimal-rollout")).to_be_enabled()
    page.locator("#optimal-rollout").click()
    second = wait_rpc(page, "optimal_control.rollout", 2)["result"]
    assert second["stop_reason"] == "target_reached" and second["times"][-1] == 0.5
    assert second["states"][-1] == [0]
    assert second["states"][: len(first["states"])] == first["states"]
    assert math.isclose(second["accumulated_cost"], 0.5, abs_tol=1e-12)
    assert all(row == [-1] for row in second["actions"]) and len(second["actions"]) + 1 == len(
        second["times"]
    )
    assert len(rpc_results(page, "optimal_control.solve")) == 1
    assert page.evaluate("f9Rpc.initialized.length > 0")
    assert page.evaluate("f9Rpc.progress.some(e=>e.progress?.kind==='policy')")
    state_chart = bench.get_by_role("img", name="Estado x (m)")
    action_chart = bench.get_by_role("img", name="Ação u (m/s)")
    for chart in (state_chart, action_chart):
        expect(chart).to_be_visible()
        expect(chart.locator(".optimal-time-grid")).to_have_count(1)
        expect(chart.locator(".optimal-time-mid-ticks")).to_have_count(1)
        expect(chart.get_by_text("0,25", exact=True)).to_have_count(1)
        expect(chart.get_by_text("0", exact=True)).to_have_count(
            2
        )  # time zero and mid-state/action
    expect(state_chart.locator(".optimal-time-target")).to_have_count(1)
    expect(action_chart.locator(".optimal-time-target")).to_have_count(0)
    expect(
        bench.locator(".optimal-time-target-legend").filter(has_text="Alvo neste estado: 0.")
    ).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")

    # The default RK4 field was intentionally left blank; archive must use the
    # actual positive engine step, and must not preserve a trusted session.
    page.locator("#optimal-workspace-save").click()
    expect(page.locator("#optimal-status")).to_contain_text("Workspace")
    page.locator("#btn-header-export-ctrlab").click()
    with page.expect_download(timeout=30_000) as event:
        page.locator("#export-modal-download").click()
    archive = event.value.path()
    with zipfile.ZipFile(archive) as file:
        record = json.loads(file.read("exports/optimal_control.json"))
    assert record["requires_recalculation"] and "solution_token" not in json.dumps(record)
    assert record["observation"]["step"] == second["step"]
    assert record["observation"]["horizon"] == 0.75
    with TemporaryDirectory() as tmp:
        import_path = Path(tmp) / "f9-optimal-archive.ctrlab"
        event.value.save_as(import_path)
        page.locator("#ctrlab-file-input").set_input_files(import_path)
        expect(page.locator("#optimal-status")).to_contain_text("Recalcule", timeout=45_000)
    if page.locator("#tab-optimal_control").get_attribute("aria-selected") != "true":
        page.locator("#tab-optimal_control").click()
    expect(page.locator("#optimal-rollout")).to_be_disabled()
    expect(page.locator("#optimal-horizon")).to_have_value("0,75")

    # Unknown ordinary symbol must fail at its input before synthesis; retry
    # a physically saturated but valid problem and require no action.
    page.locator("#optimal-dynamics-0").fill("variavel_ausente")
    nc = len(rpc_results(page, "optimal_control.prepare"))
    page.locator("#optimal-prepare").click()
    rejected = wait_rpc(page, "optimal_control.prepare", nc + 1)
    assert rejected["error"]["code"] == "VALIDATION_ERROR", rejected
    expect(page.locator("#optimal-dynamics-0")).to_have_attribute("aria-invalid", "true")
    page.locator("#optimal-dynamics-0").fill("0")
    kn = len(rpc_results(page, "optimal_control.solve"))
    page.locator("#optimal-solve").click()
    saturated = wait_rpc(page, "optimal_control.solve", kn + 1)
    assert saturated["result"]["history"][-1]["saturated_fraction"] > 0.9
    expect(page.locator("#optimal-solve-result")).to_contain_text("nós saturados")
    rn = len(rpc_results(page, "optimal_control.rollout"))
    page.locator("#optimal-rollout").click()
    denied = wait_rpc(page, "optimal_control.rollout", rn + 1)["result"]
    assert denied["stop_reason"] == "saturated" and denied["actions"] == []
    expect(page.locator("#optimal-status")).to_contain_text("saturado")

    # Run the 2D gallery's coupled model in deliberately unclosed adaptive mode.
    select_example(page, "Sistema acoplado 2D")
    page.locator("#optimal-grid-kind").select_option("adaptive")
    page.get_by_text("Tolerâncias e limites de iteração", exact=True).click()
    page.locator("#optimal-max_refinements").fill("0")
    page.locator("#optimal-adaptive_tolerance").fill("0,0000001")
    page.locator("#optimal-solve").click()
    adaptive = wait_rpc(page, "optimal_control.solve", kn + 2)["result"]
    assert adaptive["status"] == "partial" and adaptive["policy_status"] == "converged"
    assert adaptive["adaptive_status"] == "refinement_limit"
    assert adaptive["adaptive_history"][-1]["sampled_defect"] > 0.1
    expect(page.locator("#optimal-solve-result")).to_contain_text("Resultado parcial")
    expect(page.locator("#optimal-solve-result")).to_contain_text("última malha")
    expect(
        bench.get_by_role("img", name=re.compile("Função valor harmônica em 2D"))
    ).to_be_visible()
    expect(bench.get_by_label("Mostrar elementos da malha adaptativa")).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
    field = bench.get_by_role("img", name=re.compile("Função valor harmônica em 2D"))
    assert field.locator("path[data-isoline]").count() > 0
    assert field.locator("path[data-contour-band]").count() > 1
    assert field.locator("g > rect").count() <= 12  # legend/target only, never one rect per sample
    assert all(
        "L" in d
        for d in field.locator("path[data-isoline]").evaluate_all(
            "(paths)=>paths.map(p=>p.getAttribute('d'))"
        )
    )
    expect(field.locator("path.optimal-mesh")).to_be_hidden()
    bench.get_by_label("Mostrar elementos da malha adaptativa").check()
    expect(field.locator("path.optimal-mesh")).to_be_visible()

    # The second archive option must really omit the observational state and
    # any nominal result while retaining the adaptive configuration.
    bench.get_by_label("Incluir só a configuração").check()
    page.locator("#optimal-workspace-save").click()
    page.locator("#btn-header-export-ctrlab").click()
    with page.expect_download(timeout=30_000) as light:
        page.locator("#export-modal-download").click()
    with zipfile.ZipFile(light.value.path()) as file:
        config_only = json.loads(file.read("exports/optimal_control.json"))
    assert config_only["problem"]["grid"]["kind"] == "adaptive"
    assert (
        config_only["requires_recalculation"]
        and "result" not in config_only
        and "observation" not in config_only
    )

    # Refuse 1,002,001 nodes without a solve or allocating a mesh.
    page.locator("#optimal-state-points-0").fill("1001")
    page.locator("#optimal-state-points-1").fill("1001")
    expect(page.locator("#optimal-rollout")).to_be_disabled()
    nc = len(rpc_results(page, "optimal_control.prepare"))
    page.locator("#optimal-prepare").click()
    memory = wait_rpc(page, "optimal_control.prepare", nc + 1)
    assert memory["error"]["code"] == "RESOURCE_LIMIT", memory
    assert len(rpc_results(page, "optimal_control.solve")) == kn + 2

    select_example(page, "Integrador 1D")
    cap = page.locator("#optimal-max_value_iterations")
    if not cap.is_visible():
        page.get_by_text("Tolerâncias e limites de iteração", exact=True).click()
    cap.fill("1")
    page.locator("#optimal-solve").click()
    incomplete = wait_rpc(page, "optimal_control.solve", kn + 3)["result"]
    assert (
        incomplete["policy_status"] == "value_iteration_limit"
        and incomplete["solution_token"] is None
    )
    expect(page.locator("#optimal-solve-result")).to_contain_text("Limite da avaliação de valores")
    expect(page.locator("#optimal-rollout")).to_be_disabled()
    return {
        "analytic_horizons": [first["times"][-1], second["times"][-1]],
        "node_count": 17,
        "residual": solved["result"]["residual"],
        "adaptive_nodes": adaptive["nodes"],
        "adaptation": adaptive["adaptive_status"],
        "archive_passive": True,
        "oversized_refused": True,
        "saturated_rejected": True,
        "config_only": True,
        "partial_policy_token": False,
    }


def probe_cancel(page):
    select_example(page, "Integrador 1D")
    page.locator("#optimal-states-count").select_option("3")
    for i in range(3):
        page.locator(f"#optimal-state-points-{i}").fill("27")
    page.locator("#optimal-action-points-0").fill("13")
    page.locator("#optimal-solve").click()
    page.wait_for_function(
        "() => f9Rpc.sent.some(r=>r.operation==='optimal_control.solve')", timeout=45_000
    )
    page.locator("#optimal-cancel").click(timeout=5_000)
    expect(page.locator("#optimal-status")).to_contain_text("Operação cancelada", timeout=45_000)
    expect(page.locator("#optimal-rollout")).to_be_disabled()
    select_example(page, "Integrador 1D")
    page.locator("#optimal-solve").click()
    page.wait_for_function(
        """() => {
      const integrators = new Set(f9Rpc.sent.filter(r=>r.operation==='optimal_control.solve' && r.payload.problem.states.length===1).map(r=>r.request_id));
      return f9Rpc.received.some(r=>integrators.has(r.request_id) && r.result?.policy_status==='converged');
    }""",
        timeout=45_000,
    )
    expect(page.locator("#optimal-rollout")).to_be_enabled()
    assert page.evaluate("f9Rpc.initialized.length >= 2")
    return {"cancelled": True, "worker_cold_recovered": True, "retry_converged": True}


@pytest.mark.parametrize("width", [1180, 390])
def test_preview_prefix_analytic_roundtrip_and_adaptive(preview_browser, width):
    browser, origin = preview_browser
    page = browser.new_page(viewport={"width": width, "height": 850}, service_workers="block")
    page.set_default_timeout(25_000)
    errors, urls = [], []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("request", lambda request: urls.append(request.url))
    page.add_init_script(f"({TAP})();")
    try:
        page.goto(origin + "/preview/")
        probe_nav(page)
        # Separate engine cold start (existing 120 s initialization contract)
        # from the existing 45 s RPC response check.
        page.wait_for_function(
            "() => ['ready', 'error'].includes("
            "document.querySelector('#engine-status-badge')?.getAttribute('data-engine-state'))",
            timeout=120_000,
        )
        expect(page.locator("#engine-status-badge")).to_have_attribute("data-engine-state", "ready")
        assert page.evaluate("f9Rpc.initialized.length > 0")
        assert page.evaluate("!f9Rpc.sent.some(r=>r.operation==='optimal_control.prepare')")
        probe_bench(page)
        assert not errors, errors
        assert all(
            url.startswith(origin + "/preview/")
            for url in urls
            if url.startswith(("http:", "https:"))
        ), urls
        assert any("/preview/worker/pyodide_worker.js" in url for url in urls)
    finally:
        page.close()


def test_preview_cancel_replaces_engine_and_new_solve_works(preview_browser):
    browser, origin = preview_browser
    page = browser.new_page(viewport={"width": 1180, "height": 850}, service_workers="block")
    page.set_default_timeout(25_000)
    page.add_init_script(f"({TAP})();")
    try:
        page.goto(origin + "/preview/")
        page.locator("#tab-optimal_control").click()
        assert page.evaluate("!crossOriginIsolated && typeof SharedArrayBuffer === 'undefined'")
        probe_cancel(page)
    finally:
        page.close()


@pytest.mark.parametrize("width", [1180, 390])
def test_preview_optimal_control_hides_legacy_and_gates_refinement(preview_browser, width):
    browser, origin = preview_browser
    page = browser.new_page(viewport={"width": width, "height": 850})
    try:
        page.goto(origin + "/preview/")
        page.locator("#tab-statespace").click()
        legacy = (
            "#legacy-rpc-inspector-details",
            "#controllab-tools-slot",
            "#typed-workspace-panel",
        )
        for selector in legacy:
            expect(page.locator(f"{selector}[hidden]")).to_have_count(0)

        page.locator("#tab-optimal_control").click()
        for selector in legacy:
            expect(page.locator(f"{selector}[hidden]")).to_have_count(1)
            expect(page.locator(selector)).to_be_hidden()
        expect(page.locator("#optimal-workspace-save")).to_be_visible()

        page.get_by_text("Tolerâncias e limites de iteração", exact=True).click()
        refinements = page.locator("#optimal-max_refinements")
        tolerance = page.locator("#optimal-adaptive_tolerance")
        grid = page.locator("#optimal-grid-kind")
        dims = page.locator("#optimal-states-count")
        expect(grid).to_have_value("uniform")
        expect(refinements).to_be_disabled()
        expect(tolerance).to_be_disabled()
        expect(page.locator("#optimal-max_policy_iterations")).to_be_enabled()
        for size in ("1", "2", "3"):
            dims.select_option(size)
            grid.select_option("adaptive")
            expect(refinements).to_be_enabled()
            expect(tolerance).to_be_enabled()
        refinements.fill("7")
        tolerance.fill("0,031")
        grid.select_option("uniform")
        expect(refinements).to_be_disabled()
        expect(tolerance).to_be_disabled()
        grid.select_option("adaptive")
        expect(refinements).to_have_value("7")
        expect(tolerance).to_have_value("0,031")
        dims.select_option("4")
        expect(grid).to_have_value("uniform")
        expect(grid.locator("option[value=adaptive]")).to_be_disabled()
        expect(refinements).to_be_disabled()

        page.locator("#tab-statespace").click()
        for selector in legacy:
            expect(page.locator(f"{selector}[hidden]")).to_have_count(0)
    finally:
        page.close()


def test_preview_adaptive_3d_from_form_to_observation(preview_browser):
    browser, origin = preview_browser
    page = browser.new_page(viewport={"width": 390, "height": 850})
    page.add_init_script(f"({TAP})();")
    try:
        page.goto(origin + "/preview/")
        page.locator("#tab-optimal_control").click()
        select_example(page, "Integrador 1D")
        page.locator("#optimal-states-count").select_option("3")
        for i in range(3):
            page.locator(f"#optimal-state-lower-{i}").fill("0")
            page.locator(f"#optimal-state-points-{i}").fill("5" if i == 0 else "3")
            page.locator(f"#optimal-target-upper-{i}").fill("0,125" if i == 0 else "1")
            page.locator(f"#optimal-initial-{i}").fill("0,25" if i == 0 else "0,5")
        page.locator("#optimal-grid-kind").select_option("adaptive")
        page.locator("#optimal-profile").select_option("mobile")
        page.get_by_text("Tolerâncias e limites de iteração", exact=True).click()
        page.locator("#optimal-max_refinements").fill("2")
        page.locator("#optimal-adaptive_tolerance").fill("0,000001")
        page.locator("#optimal-solve").click()
        reply = wait_rpc(page, "optimal_control.solve", 1)
        assert reply["result"] is not None, reply
        result = reply["result"]
        assert result["policy_status"] == "converged" and result["plot"] is None
        stages = result["adaptive_history"]
        assert len(stages) == 3 and stages[-1]["nodes"] > stages[0]["nodes"] == 45
        for selector in ("#optimal-rollout", "#optimal-solve-result"):
            expect(page.locator(selector)).to_be_visible()
        page.locator("#optimal-rollout").click()
        r = wait_rpc(page, "optimal_control.rollout", 1)["result"]
        assert r["stop_reason"] == "target_reached"
        assert r["states"][-1] == [0.125, 0.5, 0.5]
        assert r["times"][-1] == 0.125
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
    finally:
        page.close()


def test_contour_2d_uniform_and_adaptive_keep_target_and_trajectory(preview_browser):
    browser, origin = preview_browser
    page = browser.new_page(viewport={"width": 390, "height": 850})
    page.add_init_script(f"({TAP})();")
    try:
        page.goto(origin + "/preview/")
        page.locator("#tab-optimal_control").click()
        select_example(page, "Sistema acoplado 2D")
        page.locator("#optimal-dynamics-0").fill("u")
        page.locator("#optimal-dynamics-1").fill("0")
        page.locator("#optimal-state-points-0").fill("17")
        page.locator("#optimal-target-lower-0").fill("0")
        page.locator("#optimal-target-upper-0").fill("0")
        page.locator("#optimal-cost-mode").select_option("expression")
        page.locator("#optimal-cost").fill("")
        field = page.get_by_role("img", name="Função valor harmônica em 2D")
        for index, kind in enumerate(("uniform", "adaptive"), 1):
            page.locator("#optimal-grid-kind").select_option(kind)
            page.locator("#optimal-solve").click()
            result = wait_rpc(page, "optimal_control.solve", index)["result"]
            assert result["plot"]["interpolation"] == "mesh_linear"
            expect(field).to_be_visible()
            assert field.locator("path[data-isoline]").count() >= 2
            expect(field.locator(".optimal-target")).to_be_visible()
            if kind == "adaptive":
                page.get_by_label("Mostrar elementos da malha adaptativa").check()
            page.locator("#optimal-rollout").click()
            rollout = wait_rpc(page, "optimal_control.rollout", index)["result"]
            assert rollout["stop_reason"] == "target_reached"
            assert rollout["times"][-1] == 0.5
            trace = field.locator("polyline.optimal-trajectory")
            # A horizontal SVG polyline has zero bbox height even with visible stroke.
            expect(trace).to_have_attribute("points", re.compile(r"^\S+,\S+ \S+,\S+"))
            assert trace.evaluate("(line)=>parseFloat(getComputedStyle(line).strokeWidth)>0")
            expect(field.locator("circle.optimal-initial")).to_be_visible()
            state_v = page.get_by_role("img", name="Estado v (m/s)")
            bounds = state_v.locator("line.optimal-time-target")
            expect(bounds).to_have_count(2)
            # v=0 stays midway between the -0.25 and +0.25 bounds.
            lo, hi = [float(bounds.nth(i).get_attribute("y1")) for i in range(2)]
            v0 = float(state_v.locator("polyline").get_attribute("points").split()[0].split(",")[1])
            assert lo > v0 > hi
            assert math.isclose(lo - v0, v0 - hi)
            assert bounds.first.evaluate(
                """(line) => {
                  const s = getComputedStyle(line);
                  const grid = line.closest('svg').querySelector('.optimal-time-grid');
                  return s.strokeDasharray !== 'none' &&
                    s.stroke !== getComputedStyle(line.parentNode.querySelector('polyline')).stroke &&
                    +getComputedStyle(grid).opacity <= .15;
                }"""
            )
            expect(
                page.locator(".optimal-time-target-legend").filter(
                    has_text="Faixa-alvo neste estado: -0,25 a 0,25."
                )
            ).to_be_visible()
            if kind == "adaptive":
                expect(field.locator("path.optimal-mesh")).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
        page.locator("#optimal-grid-kind").select_option("uniform")
        page.locator("#optimal-state-points-0").fill("129")
        page.locator("#optimal-solve").click()
        large = wait_rpc(page, "optimal_control.solve", 3)["result"]
        assert large["nodes"] == 129 * 9
        assert large["plot"]["interpolation"] == "sampled"
        assert len(large["plot"]["x"]) == len(large["plot"]["y"]) == 65
        expect(page.get_by_text("Visualização amostrada para limitar", exact=False)).to_be_visible()
        assert field.locator("path[data-isoline]").count() > 0
    finally:
        page.close()
