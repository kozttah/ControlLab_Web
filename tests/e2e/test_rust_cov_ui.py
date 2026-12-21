"""COV14 engine labels observed through the actual preview and Worker."""

import pytest
from playwright.sync_api import expect

from tests.e2e.test_optimal_control_e2e import (
    TAP,
    preview_browser,  # noqa: F401
    select_example,
    wait_rpc,
)
from tests.e2e.test_terminal_lqr_close import (
    test_legacy_meshless_archive_keeps_manual_box_and_weights as replay_legacy_archive,
)


@pytest.mark.parametrize("width", [390, 1180])
def test_requested_effective_are_per_operation(preview_browser, width, tmp_path):  # noqa: F811
    browser, origin = preview_browser
    page = browser.new_page(viewport={"width": width, "height": 850}, service_workers="block")
    try:
        page.add_init_script(f"({TAP})();")
        page.goto(origin + "/preview/")
        page.locator("#tab-optimal_control").click()
        select_example(page, "Integrador 1D")
        selector = page.locator("#optimal-engine-select")
        status = page.locator("#optimal-engine-diagnostic")
        expect(selector).to_have_attribute("aria-describedby", "optimal-engine-diagnostic")
        expect(status).to_have_attribute("role", "status")
        selector.select_option("rust_wasm")
        expect(status).to_contain_text("Motor solicitado: Rust/WASM")
        page.locator("#optimal-solve").click()
        prepared = wait_rpc(page, "optimal_control.prepare", 1)
        solve = wait_rpc(page, "optimal_control.solve", 1)
        assert prepared["error"] is None and solve["error"] is None
        provenance = solve["result"]["engine_provenance"]
        assert provenance["operation_counts"]["rust_transport_tables"] > 0
        assert provenance["execution_verified"]
        expect(status).to_contain_text("Síntese em malha")
        page.locator("#optimal-rollout").click()
        rollout = wait_rpc(page, "optimal_control.rollout", 1)
        assert rollout["error"] is None, rollout
        provenance = rollout["result"]["engine_provenance"]
        assert provenance["engine_requested"] == "rust_wasm"
        assert provenance["engine_effective"] == "hybrid"
        assert provenance["operation_counts"]["rust_sim_ok_rows"] > 0
        expect(status).to_contain_text("Síntese em malha")
        simulation = page.locator(".optimal-engine-execution").filter(
            has_text="Simulação em malha fechada"
        )
        expect(simulation).to_contain_text("Motor efetivo:")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
        selector.select_option("python")
        expect(status).to_contain_text("Motor selecionado para a próxima operação: Python")
        expect(status).to_contain_text("Motor solicitado: Rust/WASM")
        expect(page.locator("#optimal-rollout")).to_be_enabled()
        page.locator("#optimal-rollout").click()
        alternate = wait_rpc(page, "optimal_control.rollout", 2)
        assert alternate["error"] is None, alternate
        assert alternate["result"]["stop_reason"] == "target_reached"
        alternate_payload = page.evaluate(
            "() => f9Rpc.sent.filter(x => x.operation === 'optimal_control.rollout').at(-1).payload"
        )
        assert "engine" not in alternate_payload  # omission is legacy Python on this RPC
        assert "engine_provenance" not in alternate["result"]
        page.locator("#optimal-workspace-save").click()
        page.locator("#btn-header-export-ctrlab").click()
        with page.expect_download() as download:
            page.locator("#export-modal-download").click()
        archived = tmp_path / f"grid-{width}.ctrlab"
        download.value.save_as(archived)
        page.locator("#ctrlab-file-input").set_input_files(archived)
        restored = wait_rpc(page, "io.import_ctrlab", 1)
        assert restored["error"] is None, restored
        if page.locator("#tab-optimal_control").get_attribute("aria-selected") != "true":
            page.locator("#tab-optimal_control").click()
        expect(selector).to_have_value("python")
        expect(status).to_contain_text("Síntese salva")
        expect(status).to_contain_text("Motor solicitado: Rust/WASM")
    finally:
        page.context.close()


def test_historical_archive_reopens_and_replays_without_retraining(preview_browser):  # noqa: F811
    replay_legacy_archive(preview_browser)
