"""Preview-prefix journeys through the actual actor-loss UI and Wasm Worker."""

from pathlib import Path

from playwright.sync_api import expect

from tests.e2e.test_optimal_control_e2e import (
    TAP,
    preview_browser as browser_fixture,  # noqa: F401
    wait_rpc,
)

LEGACY = Path(__file__).resolve().parents[2] / "docs/manual/assets/rede_termica_6d.ctrlab"


def _open(browser, origin):
    page = browser.new_page(viewport={"width": 390, "height": 850}, service_workers="block")
    page.set_default_timeout(30_000)
    page.add_init_script(f"({TAP})();")
    page.goto(origin + "/preview/")
    page.locator("#tab-optimal_control").click()
    return page


def _direct_vi(page):
    page.locator("#optimal-meshless-training-method").select_option("harmonic_vi")
    page.locator("#optimal-actor-loss > summary").click()


def test_actor_loss_legacy_and_budget(browser_fixture):  # noqa: F811
    browser, origin = browser_fixture
    page = _open(browser, origin)
    try:
        expect(page.locator("#optimal-actor-loss")).to_be_hidden()
        page.locator("#optimal-prepare").click()
        legacy_grid = wait_rpc(page, "optimal_control.prepare", 1)
        assert legacy_grid["status"] == "success", legacy_grid
        assert len(legacy_grid["result"]["problem"]["states"]) == 1

        page.locator("#ctrlab-file-input").set_input_files(LEGACY)
        assert wait_rpc(page, "io.import_ctrlab", 1)["status"] == "success"
        if page.locator("#tab-optimal_control").get_attribute("aria-selected") != "true":
            page.locator("#tab-optimal_control").click()
        expect(page.locator("#optimal-mode")).to_have_value("meshless")
        expect(page.locator("#optimal-meshless-training-method")).to_have_value("gpi")
        expect(page.locator("#optimal-actor-loss")).to_be_hidden()

        _direct_vi(page)
        for selector, expected in (
            ("#optimal-meshless-updates", "160"),
            ("#optimal-loss-horizon", "16"),
            ("#optimal-loss-refinement-weight-d", "0,5"),
            ("#optimal-loss-pretrain-epochs", "80"),
            ("#optimal-loss-refinement-epochs", "100"),
        ):
            expect(page.locator(selector)).to_have_value(expected)
        expect(page.get_by_text("Perda efetiva: 1 × R + 0,5 × B + 0,5 × D.")).to_be_visible()
        page.locator("#optimal-loss-preset").select_option("D4")
        expect(page.locator("#optimal-loss-horizon")).to_have_value("4")
        page.get_by_role("button", name="Restaurar configuração sugerida").click()
        expect(page.locator("#optimal-loss-horizon")).to_have_value("16")

        page.locator("#optimal-prepare").click()
        rejected = wait_rpc(page, "optimal_control.meshless_prepare", 1)
        assert rejected["status"] == "failure", rejected
        assert rejected["error"]["code"] == "RESOURCE_LIMIT", rejected
        expect(page.locator("#optimal-meshless-updates")).to_have_value("160")
        expect(page.locator("#optimal-loss-pretrain-epochs")).to_have_value("80")
        page.locator("#optimal-apply-reduced-epochs").click()
        for selector, expected in (
            ("#optimal-meshless-updates", "80"),
            ("#optimal-loss-pretrain-epochs", "40"),
            ("#optimal-loss-refinement-epochs", "50"),
            ("#optimal-loss-horizon", "16"),
            ("#optimal-loss-refinement-weight-d", "0,5"),
        ):
            expect(page.locator(selector)).to_have_value(expected)
        assert page.evaluate(
            "() => !f9Rpc.sent.some(r => r.operation === 'optimal_control.meshless_train')"
        )
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
    finally:
        page.close()


def test_actor_loss_refit_preserves_critic(browser_fixture):  # noqa: F811
    browser, origin = browser_fixture
    page = _open(browser, origin)
    try:
        page.locator("#optimal-example").select_option("meshless-demo")
        page.locator("#optimal-load-example").click()
        _direct_vi(page)
        page.locator("#optimal-loss-preset").select_option("A")
        expect(page.locator("#optimal-loss-refinement-use-d")).not_to_be_checked()
        for stage in ("pretrain", "refinement"):
            page.locator(f"#optimal-loss-{stage}-epochs").fill("1")
        page.locator("#optimal-network-architecture > summary").click()
        for net in ("actor", "critic"):
            page.locator(f"#optimal-{net}-hidden-count").select_option("1")
            page.locator(f"#optimal-{net}-hidden-1").fill("3")
        page.locator("#optimal-meshless-points").fill("128")
        page.locator("#optimal-meshless-updates").fill("1")
        page.locator("#optimal-solve").click()
        assert wait_rpc(page, "optimal_control.meshless_prepare", 1)["status"] == "success"
        training = wait_rpc(page, "optimal_control.meshless_train", 1)
        assert training["status"] in {"success", "warning"}, training
        first = training["result"]
        assert first["problem"]["training_method"] == "harmonic_vi"
        assert first["problem"]["actor_loss"]["refinement"]["weights"]["d"] == 0
        assert first["diagnostic"]["status"].startswith("completed_")

        page.locator("#optimal-loss-refinement-weight-r").fill("0,8")
        expect(page.get_by_text("Perda efetiva: 0,8 × R.")).to_be_visible()
        expect(page.locator("#optimal-meshless-rerun")).to_be_disabled()
        page.locator("#optimal-meshless-refit-actor").click()
        refitting = wait_rpc(page, "optimal_control.meshless_train", 2)
        assert refitting["status"] in {"success", "warning"}, refitting
        second = refitting["result"]
        assert second["budget"]["refit"] is True
        assert second["budget"]["critic_epochs"] == 0
        assert second["problem"]["actor_loss"]["refinement"]["weights"]["r"] == 0.8
        assert second["diagnostic"]["status"].startswith("completed_")
        for key in ("critic_config_hash", "critic_weights_hash", "critic"):
            assert second["weights"][key] == first["weights"][key]
        assert second["weights"]["synthesis_hash"] != first["weights"]["synthesis_hash"]
    finally:
        page.close()


def test_actor_loss_cancel_does_not_publish_diagnosis(browser_fixture):  # noqa: F811
    browser, origin = browser_fixture
    page = _open(browser, origin)
    try:
        page.locator("#optimal-example").select_option("meshless-demo")
        page.locator("#optimal-load-example").click()
        _direct_vi(page)
        for stage in ("pretrain", "refinement"):
            page.locator(f"#optimal-loss-{stage}-epochs").fill("4")
        page.locator("#optimal-meshless-points").fill("1600")
        page.locator("#optimal-meshless-updates").fill("4")
        page.locator("#optimal-prepare").click()
        reply = wait_rpc(page, "optimal_control.meshless_prepare", 1)
        assert reply["status"] == "success", reply
        page.locator("#optimal-solve").click()
        page.wait_for_function(
            "() => f9Rpc.sent.some(r => r.operation === 'optimal_control.meshless_train')"
        )
        page.locator("#optimal-cancel").click()
        expect(page.locator("#optimal-status")).to_contain_text("cancelado", timeout=45_000)
        expect(page.locator("#optimal-solve-result")).to_contain_text("Incompleto")
        expect(page.locator("#optimal-meshless-rerun")).to_be_disabled()
        expect(page.locator("#optimal-meshless-refit-actor")).to_be_disabled()
    finally:
        page.close()
