"""Exercise the real MIMO page, its SVG selectors and the Pyodide Worker."""

import pytest
from playwright.sync_api import expect


@pytest.mark.parametrize("width", [390, 1180])
def test_mimo_uncertainty_analysis_synthesis_and_registration(browser_harness, width):
    page = browser_harness.page.context.new_page()
    page.set_viewport_size({"width": width, "height": 850})
    errors = []

    def handle_error(error):
        errors.append(str(error))

    page.on("pageerror", handle_error)
    try:
        page.goto(browser_harness.origin + "/", wait_until="domcontentloaded")
        page.locator("[data-tab-id='mimo_frequency']").click()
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
        page.locator("#mimo-robust-card summary").click()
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
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
        assert not errors
    finally:
        page.close()
