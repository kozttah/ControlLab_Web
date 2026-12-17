"""Real preview acceptance for the optional point-target/LQR workflow."""

from pathlib import Path

import pytest
from playwright.sync_api import expect

from tests.e2e.test_optimal_control_e2e import TAP, rpc_results, select_example, wait_rpc
from tests.e2e.test_optimal_control_e2e import preview_browser as browser_fixture  # noqa: F401


def test_point_target_prepare_and_refuse_untrimmable_point(browser_fixture):  # noqa: F811
    browser, origin = browser_fixture
    page = browser.new_page(viewport={"width": 390, "height": 850}, service_workers="block")
    page.add_init_script(f"({TAP})();")
    try:
        page.goto(origin + "/preview/")
        page.locator("#tab-optimal_control").click()
        select_example(page, "Integrador 1D")
        page.locator("#optimal-target-kind").select_option("point_lqr")
        page.locator("#optimal-target-point-0").fill("0")
        page.locator("#optimal-prepare").click()
        ok = wait_rpc(page, "optimal_control.prepare", 1)
        assert ok["status"] == "success", ok
        local = ok["result"]["target_lqr"]
        assert local["x"] == local["u"] == [0]
        assert local["rho"] > 0 and local["spectral_radius"] < 1
        assert local["verification"]["method"] == "sampled_numerical"
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
        page.locator("#optimal-solve").click()
        solution = wait_rpc(page, "optimal_control.solve", 1)
        assert solution["result"]["solution_token"]
        page.locator("#optimal-initial-0").fill("0,99")
        page.locator("#optimal-rollout").click()
        switched = wait_rpc(page, "optimal_control.rollout", 1)["result"]
        assert switched["arrival_time"] > 0 and switched["switches"]
        page.get_by_text("Referências constantes e comparação local", exact=True).click()
        page.locator("#optimal-use-local-lqr").uncheck()
        page.locator("#optimal-rollout").click()
        external = wait_rpc(page, "optimal_control.rollout", 2)["result"]
        assert switched["arrival_time"] == external["arrival_time"]
        assert switched["accumulated_cost"] == external["accumulated_cost"]
        contact = switched["times"].index(switched["arrival_time"])
        assert switched["states"][: contact + 1] == external["states"][: contact + 1]
        assert external["switches"] == []
        page.locator("#optimal-dynamics-0").fill("1")
        before = len(rpc_results(page, "optimal_control.prepare"))
        page.locator("#optimal-prepare").click()
        refused = wait_rpc(page, "optimal_control.prepare", before + 1)
        assert page.evaluate(
            "f9Rpc.sent.filter(r=>r.operation==='optimal_control.prepare').at(-1).payload.problem.dynamics"
        ) == ["1"]
        assert refused["error"]["code"] == "VALIDATION_ERROR", refused
        expect(page.locator("#optimal-rollout")).to_be_disabled()
    finally:
        page.close()


def test_legacy_meshless_archive_keeps_manual_box_and_weights(browser_fixture):  # noqa: F811
    browser, origin = browser_fixture
    path = Path(__file__).parents[1] / "oracles/fixtures/meshless_legacy_1p0.ctrlab"
    page = browser.new_page(viewport={"width": 390, "height": 850}, service_workers="block")
    page.add_init_script(f"({TAP})();")
    try:
        page.goto(origin + "/preview/")
        page.locator("#tab-optimal_control").click()
        page.locator("#ctrlab-file-input").set_input_files(path)
        imported = wait_rpc(page, "io.import_ctrlab", 1)
        assert imported["status"] == "success", imported
        record = imported["result"]["meshless_control"]
        assert "kind" not in record["problem"]["target"]
        assert record["snapshot"]["synthesis_hash"].startswith("6955b5d4")
        if page.locator("#tab-optimal_control").get_attribute("aria-selected") != "true":
            page.locator("#tab-optimal_control").click()
        expect(page.locator("#optimal-target-kind")).to_have_value("box")
        page.locator("#optimal-meshless-rerun").click()
        rerun = wait_rpc(page, "optimal_control.meshless_diagnose", 1)["result"]
        assert rerun["weights_hash"] == record["snapshot"]["weights_hash"]
        for run in rerun["diagnostic"]["runs"]:
            assert run["actions"][0] == pytest.approx([0.0], abs=1e-12)
    finally:
        page.close()


def test_meshless_point_toggle_reuses_policy(browser_fixture):  # noqa: F811
    browser, origin = browser_fixture
    page = browser.new_page(viewport={"width": 390, "height": 850}, service_workers="block")
    page.add_init_script(f"({TAP})();")
    try:
        page.goto(origin + "/preview/")
        page.locator("#tab-optimal_control").click()
        page.locator("#optimal-example").select_option("meshless-thermal")
        page.locator("#optimal-load-example").click()
        page.locator("#optimal-target-kind").select_option("point_lqr")
        expect(page.locator("#optimal-target-lower-0")).to_be_hidden()
        page.locator("#optimal-meshless-points").fill("1600")
        page.locator("#optimal-meshless-updates").fill("2")
        page.locator("#optimal-prepare").click()
        prepared = wait_rpc(page, "optimal_control.meshless_prepare", 1)
        assert prepared["status"] == "success", prepared
        assert prepared["result"]["target_lqr"]["rho"] > 0
        page.locator("#optimal-solve").click()
        trained = wait_rpc(page, "optimal_control.meshless_train", 1)
        assert trained["status"] in {"success", "warning"}, trained
        page.get_by_text("Referências constantes e comparação local", exact=True).click()
        page.locator("#optimal-use-local-lqr").uncheck()
        page.locator("#optimal-meshless-rerun").click()
        repeated = wait_rpc(page, "optimal_control.meshless_diagnose", 1)
        assert repeated["status"] in {"success", "warning"}, repeated
        assert repeated["result"]["weights_hash"] == trained["result"]["weights_hash"]
        assert repeated["result"]["diagnostic_hash"] != trained["result"]["diagnostic_hash"]
        assert not repeated["result"]["problem"]["target"]["use_local_lqr"]
        assert len(rpc_results(page, "optimal_control.meshless_train")) == 1
    finally:
        page.close()
