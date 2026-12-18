"""Preview-prefix journeys through the actual actor-loss UI and Wasm Worker."""

from pathlib import Path

from playwright.sync_api import expect

from control_lab.io.meshless import export_meshless_ctrlab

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
    expect(page.locator("#optimal-meshless-training-method option:checked")).to_have_text(
        "VI harmônica + refinamento do ator"
    )
    expect(page.locator("#optimal-solve")).to_have_text("Treinar crítico")
    expect(page.locator("#optimal-actor-loss")).to_be_hidden()


def _load_mini_project(page, import_count=1):
    # A cold Firefox run should exercise the RPC/weights boundary, not spend the
    # historical guard on the gallery's 512 validation samples.
    names = [f"x{i}" for i in range(1, 7)]
    problem = {
        "version": "1.0",
        "mode": "meshless",
        "states": [{"name": name, "lower": -1, "upper": 1} for name in names],
        "actions": [{"name": "u", "lower": -0.5, "upper": 0.5}],
        "dynamics": ["-x1 + u", *[f"-{name}" for name in names[1:]]],
        "target": {"lower": [-0.15] * 6, "upper": [0.15] * 6},
        "dt": 0.125,
        "profile": "mobile",
        "actor_hidden_layers": [3],
        "critic_hidden_layers": [3],
        "training": {"points": 128, "updates": 1, "warmup": 0, "validation_points": 8},
        "test_battery": {
            "initial_states": [[0.25, 0.2, 0, 0, 0, 0], [0.7, 0, -0.4, 0, 0.3, 0]],
            "arrival_timeout": 3,
            "post_contact_window": 1,
        },
    }
    archive = export_meshless_ctrlab({"version": "1.0", "problem": problem}, config_only=True)
    page.locator("#ctrlab-file-input").set_input_files(
        {"name": "mini.ctrlab", "mimeType": "application/zip", "buffer": archive}
    )
    assert wait_rpc(page, "io.import_ctrlab", import_count)["status"] == "success"
    if page.locator("#tab-optimal_control").get_attribute("aria-selected") != "true":
        page.locator("#tab-optimal_control").click()


def _mini_critic(page):
    page.locator("#optimal-network-architecture > summary").click()
    page.locator("#optimal-critic-hidden-count").select_option("1")
    page.locator("#optimal-critic-hidden-1").fill("3")
    page.locator("#optimal-meshless-points").fill("128")
    page.locator("#optimal-meshless-updates").fill("1")
    page.locator("#optimal-prepare").click()
    assert wait_rpc(page, "optimal_control.meshless_prepare", 1)["status"] == "success"
    page.locator("#optimal-solve").click()
    trained = wait_rpc(page, "optimal_control.meshless_train", 1)
    assert trained["status"] in {"success", "warning"}, trained
    body = trained["result"]
    assert body["budget"]["actor_epochs"] == 0
    assert "diagnostic" not in body and "weights" not in body
    assert body["vi_history"] and body["critic_snapshot"]["critic_weights_hash"]
    expect(page.locator("#optimal-critic-result")).to_be_visible()
    expect(page.locator("#optimal-actor-loss")).to_be_visible()
    return body["critic_snapshot"]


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
        expect(page.locator("#optimal-meshless-updates")).to_have_value("160")
        assert not page.evaluate(
            "() => f9Rpc.sent.some(r => r.operation === 'optimal_control.meshless_train')"
        )

        _load_mini_project(page, import_count=2)
        _direct_vi(page)
        _mini_critic(page)
        page.locator("#optimal-actor-hidden-count").select_option("1")
        page.locator("#optimal-actor-hidden-1").fill("3")
        for selector, expected in (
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

        page.locator("#optimal-loss-horizon").fill("64")
        page.locator("#optimal-loss-refinement-epochs").fill("256")
        page.locator("#optimal-prepare").click()
        rejected = wait_rpc(page, "optimal_control.meshless_prepare", 2)
        assert rejected["status"] == "failure", rejected
        assert rejected["error"]["code"] == "RESOURCE_LIMIT", rejected
        expect(page.locator("#optimal-loss-refinement-epochs")).to_have_value("256")
        page.locator("#optimal-apply-reduced-epochs").click()
        for selector, expected in (
            ("#optimal-meshless-updates", "1"),
            ("#optimal-loss-pretrain-epochs", "40"),
            ("#optimal-loss-refinement-epochs", "128"),
            ("#optimal-loss-horizon", "64"),
            ("#optimal-loss-refinement-weight-d", "0,5"),
        ):
            expect(page.locator(selector)).to_have_value(expected)
        assert (
            page.evaluate(
                "() => f9Rpc.sent.filter(r => r.operation === 'optimal_control.meshless_train').length"
            )
            == 1
        )
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
    finally:
        page.close()


def test_actor_loss_refit_preserves_critic(browser_fixture, tmp_path):  # noqa: F811
    browser, origin = browser_fixture
    page = _open(browser, origin)
    try:
        _load_mini_project(page)
        _direct_vi(page)
        frozen = _mini_critic(page)
        page.locator("#optimal-loss-preset").select_option("A")
        expect(page.locator("#optimal-loss-refinement-use-d")).not_to_be_checked()
        for stage in ("pretrain", "refinement"):
            page.locator(f"#optimal-loss-{stage}-epochs").fill("1")
        page.locator("#optimal-actor-hidden-count").select_option("1")
        page.locator("#optimal-actor-hidden-1").fill("3")
        page.locator("#optimal-meshless-refit-actor").click()
        training = wait_rpc(page, "optimal_control.meshless_train", 2)
        assert training["status"] in {"success", "warning"}, training
        first = training["result"]
        assert first["problem"]["training_method"] == "harmonic_vi"
        assert first["problem"]["actor_loss"]["refinement"]["weights"]["d"] == 0
        assert first["diagnostic"]["status"].startswith("completed_")
        for key in ("critic_config_hash", "critic_weights_hash", "critic"):
            assert first["weights"][key] == frozen[key]

        page.locator("#optimal-loss-refinement-weight-r").fill("0,8")
        expect(page.get_by_text("Perda efetiva: 0,8 × R.")).to_be_visible()
        expect(page.locator("#optimal-meshless-rerun")).to_be_disabled()
        page.locator("#optimal-meshless-refit-actor").click()
        refitting = wait_rpc(page, "optimal_control.meshless_train", 3)
        assert refitting["status"] in {"success", "warning"}, refitting
        second = refitting["result"]
        assert second["budget"]["refit"] is True
        assert second["budget"]["critic_epochs"] == 0
        assert second["problem"]["actor_loss"]["refinement"]["weights"]["r"] == 0.8
        assert second["diagnostic"]["status"].startswith("completed_")
        for key in ("critic_config_hash", "critic_weights_hash", "critic"):
            assert second["weights"][key] == first["weights"][key]
        assert second["weights"]["synthesis_hash"] != first["weights"]["synthesis_hash"]
        page.locator("#optimal-workspace-save").click()
        page.locator("#btn-header-export-ctrlab").click()
        with page.expect_download() as download:
            page.locator("#export-modal-download").click()
        archive = tmp_path / "split-refit.ctrlab"
        download.value.save_as(archive)
        page.locator("#ctrlab-file-input").set_input_files(archive)
        assert wait_rpc(page, "io.import_ctrlab", 2)["status"] == "success"
        if page.locator("#tab-optimal_control").get_attribute("aria-selected") != "true":
            page.locator("#tab-optimal_control").click()
        expect(page.locator("#optimal-meshless-rerun")).to_be_enabled()
        page.locator("#optimal-meshless-rerun").click()
        diagnosed = wait_rpc(page, "optimal_control.meshless_diagnose", 1)["result"]
        assert diagnosed["weights_hash"] == second["weights_hash"]
        assert diagnosed["diagnostic_hash"] == second["diagnostic_hash"]
    finally:
        page.close()


def test_actor_loss_cancel_does_not_publish_diagnosis(browser_fixture):  # noqa: F811
    browser, origin = browser_fixture
    page = _open(browser, origin)
    try:
        page.locator("#optimal-example").select_option("meshless-demo")
        page.locator("#optimal-load-example").click()
        _direct_vi(page)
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
        expect(page.locator("#optimal-status")).to_contain_text("Nenhum crítico novo disponível")
        expect(page.locator("#optimal-critic-result")).to_be_hidden()
        expect(page.locator("#optimal-solve-result")).not_to_contain_text(
            "Diagnóstico obrigatório em malha fechada"
        )
        expect(page.locator("#optimal-actor-loss")).to_be_hidden()
        expect(page.locator("#optimal-meshless-rerun")).to_be_disabled()
        expect(page.locator("#optimal-meshless-refit-actor")).to_be_hidden()
    finally:
        page.close()
