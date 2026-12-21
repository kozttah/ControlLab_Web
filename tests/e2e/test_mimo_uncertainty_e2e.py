"""Exercise the real MIMO page, its SVG selectors and the Pyodide Worker."""

import pytest
from playwright.sync_api import expect

from scripts.gatecd_browser import mount_ui


@pytest.mark.parametrize("width", [390, 1180])
def test_mimo_uncertainty_analysis_synthesis_and_registration(browser_harness, width, tmp_path):
    page = browser_harness.page.context.new_page()
    page.add_init_script("""(() => {
      globalThis.f9MimoProgress = [];
      const seen = new WeakSet();
      const send = Worker.prototype.postMessage;
      Worker.prototype.postMessage = function(message, ...rest) {
        if (!seen.has(this)) {
          seen.add(this);
          this.addEventListener('message', ev => {
            if (ev.data?.type === 'mimo_robust_progress') {
              f9MimoProgress.push(ev.data);
              if (window.f9MimoCancel && ev.data.progress.stage === 'computing') {
                window.f9MimoCancel = false;
                document.getElementById('mimo-robust-cancel').click();
              }
            }
          });
        }
        return Reflect.apply(send, this, [message, ...rest]);
      };
    })();""")
    page.set_viewport_size({"width": width, "height": 850})
    errors = []

    def handle_error(error):
        errors.append(str(error))

    page.on("pageerror", handle_error)
    try:
        page.goto(browser_harness.origin + "/", wait_until="domcontentloaded")
        tab = page.locator("[data-tab-id='mimo_frequency']")
        tab.focus()
        page.keyboard.press("Enter")
        expect(tab).to_have_attribute("aria-selected", "true")
        expect(page.get_by_role("heading", name="Projeto H∞ · Sensibilidade mista")).to_be_visible()
        page.locator("#btn-mimo-load-example").click()
        expect(page.locator("#mimo-active-plant-info")).to_contain_text(
            "ss-mimo-distillation-2x2", timeout=90_000
        )
        topology = page.locator("#mimo-robust-topology")
        out = page.locator("#mimo-robust-result")
        for name in ("additive", "input_multiplicative", "output_multiplicative"):
            topology.select_option(name)
            expect(page.locator(f"[data-robust-diagram='{name}']")).to_be_visible()
            assert page.locator("[data-robust-diagram]:visible").count() == 1
            page.locator("#mimo-robust-identity").click()
            expect(out).to_contain_text("Estabilidade robusta certificada", timeout=60_000)
        page.locator("#mimo-robust-structure").select_option("diagonal")
        page.locator("#mimo-robust-weight-mode").select_option("dynamic")
        expect(page.locator("#mimo-robust-hf")).to_be_visible()
        page.locator("#mimo-robust-identity").click()
        expect(out).to_contain_text("Cota superior de μ em toda a faixa", timeout=60_000)
        scale_mode = page.locator("#mimo-robust-scale")
        scale_order = page.locator("#mimo-robust-max-scale-order")
        expect(scale_order).to_be_hidden()
        scale_mode.select_option("dynamic")
        expect(scale_order).to_be_visible()
        expect(scale_order).to_have_value("3")
        scale_order.select_option("1")
        page.locator("#mimo-robust-identity").click()
        expect(out).to_contain_text("Ordem D · estabilidade", timeout=60_000)
        expect(out).to_contain_text("(testou até 1)")
        scale_mode.select_option("constant")
        page.locator("#mimo-robust-card > details > summary").click()
        page.locator("#mimo-robust-synthesize").click()
        expect(out).to_contain_text("Meta de desempenho robusto certificada", timeout=60_000)
        expect(out).to_contain_text("D–K com D constante")
        expect(out).to_contain_text("γ nominal")
        register = page.locator("#mimo-robust-register")
        expect(register).to_be_enabled()
        topology.select_option("additive")
        expect(register).to_be_disabled()
        page.locator("#mimo-robust-synthesize").click()
        expect(register).to_be_enabled(timeout=60_000)
        register.click()
        expect(out).to_contain_text("Controlador registrado")
        controller = page.locator("#mimo-controller-select")
        controller.select_option(
            value=controller.locator("option")
            .filter(has_text="(DynamicController)")
            .last.get_attribute("value")
        )
        topology.select_option("input_multiplicative")
        page.locator("#mimo-robust-restore").click()
        expect(out).to_contain_text("Configuração restaurada")
        expect(topology).to_have_value("additive")
        page.locator("#mimo-robust-analyze").click()
        expect(out).to_contain_text("Estabilidade robusta certificada", timeout=60_000)
        events = page.evaluate("f9MimoProgress.map(ev => ev.progress.stage)")
        assert {"validating", "computing", "completed"} <= set(events)
        # Cancel at actual Worker dispatch. A late result must not replace
        # the message, enable registration, or poison the next analysis.
        page.evaluate("window.f9MimoCancel = true")
        page.locator("#mimo-robust-analyze").click()
        expect(out).to_contain_text("Cálculo cancelado", timeout=45_000)
        expect(register).to_be_disabled()
        page.locator("#mimo-robust-analyze").click()
        expect(out).to_contain_text("Estabilidade robusta certificada", timeout=90_000)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")

        # Reopen the export with a separate browser storage context. K must
        # survive but the active certificate must be recomputed.
        page.locator("#btn-header-export-ctrlab").click()
        with page.expect_download(timeout=30_000) as exported:
            page.locator("#export-modal-download").click()
        filename = tmp_path / "mimo.ctrlab"
        exported.value.save_as(filename)
        assert not errors
        browser = page.context.browser
        page.close()
        clean = browser.new_context(viewport={"width": width, "height": 850})
        try:
            reopened = clean.new_page()
            reopened.goto(browser_harness.origin + "/", wait_until="domcontentloaded")
            expect(reopened.locator("#engine-status-badge")).to_contain_text(
                "Motor: ready", timeout=140_000
            )
            reopened.locator("#ctrlab-file-input").set_input_files(filename)
            reopened.locator("[data-tab-id='mimo_frequency']").click()
            menu = reopened.locator("#mimo-controller-select")
            option = menu.locator("option").filter(has_text="(DynamicController)").last
            expect(option).to_be_attached(timeout=90_000)
            menu.select_option(value=option.get_attribute("value"))
            status = reopened.locator("#mimo-robust-result")
            expect(status).not_to_contain_text("Estabilidade robusta certificada")
            reopened.locator("#mimo-robust-restore").click()
            expect(status).to_contain_text("Configuração restaurada")
            expect(reopened.locator("#mimo-robust-topology")).to_have_value("additive")
            reopened.locator("#mimo-robust-analyze").click()
            expect(status).to_contain_text("Estabilidade robusta certificada", timeout=90_000)
        finally:
            clean.close()
        assert not errors
    finally:
        page.close()


def test_f9_dyadic_witness_does_not_certify_in_wasm(browser_harness):
    data = browser_harness.python(
        """import json,numpy as np
from control_lab.frequency.mimo.robustness import analyze_uncertainty
from control_lab.core.models import StateSpace
out=[]
for t in (0,64,128,1024):
    r,z=5,2.0**-20
    k=StateSpace([[-t*r*r,1+t*t*r*r-2*t*z],[-r*r,t*r*r-2*z]],[[t],[1]],[[4*z*r,-4*z*r*t]],[[0]])
    out.append(analyze_uncertainty(np.zeros((1,1)),k,'additive',1.0))
    ka=StateSpace(k.A,np.c_[k.B,np.zeros(2)],np.vstack([k.C,np.zeros((1,2))]),np.zeros((2,2)))
    out.append(analyze_uncertainty(np.zeros((2,2)),ka,'additive',1.0,'diagonal'))
json.dumps(out)
"""
    )
    for result in data:
        assert result["status"] in ("not_certified", "inconclusive")
        if result["upper_bound"] is not None:
            assert result["upper_bound"] >= 2.0


def test_f9_interconnection_witnesses_do_not_certify_in_wasm(browser_harness):
    static, dynamic = browser_harness.python(
        """import json
from control_lab.frequency.mimo.robustness import analyze_uncertainty
from control_lab.core.models import StateSpace
static=analyze_uncertainty([[1.7]],[[-0.588235294]],'additive',3.400001825207266e-10)
f=2.**53
g=StateSpace([[-.1]],[[1.7*f,-f]],[[1]],[[0,0]])
dynamic=analyze_uncertainty(g,[[1e16/f],[1.7e16/f]],'additive',.1)
json.dumps([static,dynamic])
"""
    )
    assert static["status"] in ("not_certified", "inconclusive")
    if static["upper_bound"] is not None:
        assert static["upper_bound"] > 1.0
    assert dynamic["status"] in ("nominal_not_certified", "inconclusive")


def test_mimo_wiki_nyquist_and_structured_performance_same_k(browser_harness):
    page = mount_ui(browser_harness, "e2e-mimo-nyquist-wiki", {"width": 390, "height": 850})
    page.locator("[data-tab-id='mimo_frequency']").click()
    expect(page.locator("#engine-status-badge")).to_contain_text("Motor: ready", timeout=140_000)
    awaitable = """async () => {
        const t = (data) => ({shape:[2,2],dtype:"float64",order:"C",data});
        await app.shell.getTypedWorkspace().registerTypedObject({
          schema_version:"1.0.0",id:"ss-mimo-wiki-nyquist",revision:1,kind:"StateSpace",dt:null,
          state_names:["x1","x2"], input_names:["u1","u2"], output_names:["y1","y2"],
          matrices:{A:t([-1,0,0,-1]),B:t([1,0,0,1]),C:t([-1,0,0,-1]),D:t([2,0,0,3])},
          units:{time:"s",states:["1","1"],inputs:["1","1"],outputs:["1","1"]},
          provenance:{source:"oraculo-didatico-nyquist"},
        }, {selectRole:"frequencyPlant",source:"manual"});
    }"""
    page.evaluate(awaitable)
    page.locator("[data-tab-id='statespace']").click()
    page.locator("[data-tab-id='mimo_frequency']").click()
    expect(page.locator("#mimo-active-plant-info")).to_contain_text("ss-mimo-wiki-nyquist")
    page.locator("#mimo-nyquist-panel summary").click()
    page.locator("#mimo-nyquist-run").click()
    expect(page.locator("#mimo-nyquist-status")).to_contain_text(
        "P = 0, N = 0, Z = 0", timeout=60_000
    )
    svg = page.locator("#mimo-nyquist-output svg")
    expect(svg).to_be_visible()
    expect(page.locator("#mimo-nyquist-auto")).to_be_checked()
    expect(svg).to_have_attribute("data-view", "full")
    expect(svg.locator('[data-nyquist-segment="outer_arc"]')).to_have_count(1)
    expect(svg.locator('[data-critical-point="origin"]')).to_have_count(1)
    for mode in ("domain", "curve", "full"):
        page.locator(f'[data-mimo-nyquist="{mode}"]').click()
        expect(svg).to_have_attribute("data-view", mode)
    svg.click()
    expect(page.locator("#mimo-nyquist-output output")).to_contain_text("distância à origem")
    page.locator("#mimo-robust-topology").select_option("input_multiplicative")
    page.locator("#mimo-robust-dc").fill("0,25")
    page.locator("#mimo-robust-card > details > summary").click()
    page.locator("#mimo-robust-test-performance").check()
    out = page.locator("#mimo-robust-result")
    page.locator("#mimo-robust-gamma").fill("0,55")
    page.locator("#mimo-robust-identity").click()
    expect(out).to_contain_text("Estabilidade robusta certificada", timeout=60_000)
    expect(out).to_contain_text("Meta não certificada")
    page.locator("#mimo-robust-gamma").fill("0,59")
    page.locator("#mimo-robust-identity").click()
    expect(out).to_contain_text("Meta de desempenho robusto certificada", timeout=60_000)
    expect(out).to_contain_text("Cota do teste conjunto sem escala")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")


def test_adaptive_d_order_certifies_in_wasm(browser_harness):
    low, high = browser_harness.python(
        """import json,numpy as np
from scipy.signal import tf2ss
from control_lab.core.models import StateSpace
from control_lab.frequency.mimo.robustness import analyze_uncertainty
p=np.sqrt(7.0)
a,b,c,d=tf2ss(.85/.3*np.array([1,2*p,7]),[1,8,7])
e,f,g,h=tf2ss(.85*.3*np.array([1,8,7]),[1,2*p,7])
z=np.zeros
k=StateSpace(np.block([[a,z((2,2))],[z((2,2)),e]]),
    np.block([[z((2,1)),b],[f,z((2,1))]]),
    np.block([[c,z((1,2))],[z((1,2)),g]]),[[0,d.item()],[h.item(),0]])
args=(z((2,2)),k,'additive',1.0,'diagonal','dynamic')
json.dumps([analyze_uncertainty(*args,scaling_max_order=n) for n in (1,3)])
"""
    )
    assert low["status"] == "not_certified"
    assert low["upper_bound"] > 1
    assert high["status"] == "certified"
    assert high["scaling_order"] == high["scaling_order_tried"] == 2
    assert 0.85 <= high["upper_bound"] < 0.90


def test_mimo_nyquist_integrator_domain_and_manual_band(browser_harness):
    import numpy as np

    from control_lab.core.models import StateSpace

    page = mount_ui(browser_harness, "e2e-mimo-nyquist-integrator")
    page.locator("[data-tab-id='mimo_frequency']").click()
    expect(page.locator("#engine-status-badge")).to_contain_text("Motor: ready", timeout=140_000)
    plant = StateSpace(
        A=np.diag([0, -2]),
        B=np.eye(2),
        C=np.eye(2),
        D=np.zeros((2, 2)),
        id="ss-mimo-nyq-integrator",
        revision=1,
    )
    page.evaluate(
        """async dto => app.shell.getTypedWorkspace().registerTypedObject(
        dto, {selectRole:"frequencyPlant",source:"manual"})""",
        plant.to_dict(),
    )
    page.locator("#mimo-nyquist-panel > summary").click()
    svg = page.locator("#mimo-nyquist-output svg")
    for automatic in (True, False):
        page.locator("#mimo-nyquist-auto").set_checked(automatic)
        page.locator("#mimo-nyquist-run").click()
        expect(page.locator("#mimo-nyquist-status")).to_contain_text(
            "P = 0, N = 0, Z = 0", timeout=60_000
        )
        expect(svg).to_have_attribute("data-view", "focus")
        page.locator('[data-mimo-nyquist^="arc"]').click()
        expect(svg.locator('[data-nyquist-segment="indentation"]')).to_have_count(1)
        expect(svg.locator('[data-critical-point="origin"]')).to_have_count(0)
        page.locator('[data-mimo-nyquist="full"]').click()
        expect(svg.locator('[data-critical-point="origin"]')).to_have_count(1)
