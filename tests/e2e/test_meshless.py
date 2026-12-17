"""Real Worker and browser journey for the optional 6D actor/critic mode."""

import json
import zipfile
from pathlib import Path

import pytest
from playwright.sync_api import expect

from tests.e2e.test_optimal_control_e2e import (
    TAP,
    preview_browser as browser_fixture,  # noqa: F401
    rpc_results,
    wait_rpc,
)


@pytest.mark.parametrize("gn", [False, True])
def test_meshless_train_and_repeat_with_same_weights(browser_fixture, gn, tmp_path):  # noqa: F811
    browser, origin = browser_fixture
    page = browser.new_page(
        viewport={"width": 1180 if gn else 390, "height": 840}, service_workers="block"
    )
    page.set_default_timeout(30_000)
    tap = TAP.replace(
        "if (ev.data?.type==='optimal_control_progress')",
        "if (['optimal_control_progress','meshless_progress'].includes(ev.data?.type))",
    )
    page.add_init_script(f"({tap})();")
    try:
        page.goto(origin + "/preview/")
        page.locator("#tab-optimal_control").click()
        page.locator("#optimal-example").select_option("meshless-demo")
        page.locator("#optimal-load-example").click()
        toggle = page.locator("#optimal-use-gauss-newton")
        expect(toggle).not_to_be_checked()
        if gn:
            toggle.check()
        page.locator("#optimal-meshless-updates").fill("2")
        page.locator("#optimal-meshless-points").fill("1600")
        page.locator("#optimal-prepare").click()
        checked = wait_rpc(page, "optimal_control.meshless_prepare", 1)["result"]
        assert checked["budget"]["use_gauss_newton"] is gn
        expect(page.locator("#optimal-solve")).to_be_enabled()
        page.locator("#optimal-solve").click()
        reply = wait_rpc(page, "optimal_control.meshless_train", 1)
        assert reply["status"] == "warning", reply
        result = reply["result"]
        assert result["diagnostic"]["status"].startswith("completed_"), result
        assert len(result["diagnostic"]["runs"]) == 2
        assert result["weights_hash"] == result["weights"]["weights_hash"]
        assert all("times" in r for r in result["diagnostic"]["runs"])
        progress = page.evaluate("f9Rpc.progress.map(e=>e.progress?.kind)")
        assert "meshless_train" in progress and "meshless_diagnose" in progress
        if not gn:
            assert all(row.get("gn_accepted", 0) == 0 for row in result["history"])
        expect(page.get_by_text("Diagnóstico obrigatório em malha fechada")).to_be_visible()
        expect(page.get_by_text("Partida 1:", exact=False)).to_be_visible()
        page.locator("#optimal-meshless-rerun").click()
        repeated = wait_rpc(page, "optimal_control.meshless_diagnose", 1)["result"]
        assert repeated["weights_hash"] == result["weights_hash"]
        assert repeated["diagnostic_hash"] == result["diagnostic_hash"]
        assert len(rpc_results(page, "optimal_control.meshless_train")) == 1
        if not gn:
            page.locator("#optimal-workspace-save").click()
            page.locator("#btn-header-export-ctrlab").click()
            with page.expect_download() as download:
                page.locator("#export-modal-download").click()
            archive = tmp_path / "meshless.ctrlab"
            download.value.save_as(archive)
            with zipfile.ZipFile(archive) as handle:
                persisted = json.loads(handle.read("exports/meshless_control.json"))
            assert persisted["snapshot"]["weights_hash"] == result["weights_hash"]
            assert persisted["diagnostic"]["battery_hash"] == result["diagnostic_hash"]
            page.locator("#ctrlab-file-input").set_input_files(archive)
            wait_rpc(page, "io.import_ctrlab", 1)
            if page.locator("#tab-optimal_control").get_attribute("aria-selected") != "true":
                page.locator("#tab-optimal_control").click()
            page.locator("#optimal-meshless-rerun").click()
            reopened = wait_rpc(page, "optimal_control.meshless_diagnose", 2)["result"]
            assert reopened["weights_hash"] == result["weights_hash"]
        toggle.set_checked(not gn)
        expect(page.locator("#optimal-meshless-rerun")).to_be_disabled()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
    finally:
        page.close()


def test_meshless_cancel_does_not_claim_diagnostic(browser_fixture):  # noqa: F811
    browser, origin = browser_fixture
    page = browser.new_page(viewport={"width": 1180, "height": 850}, service_workers="block")
    page.set_default_timeout(25_000)
    page.add_init_script(f"({TAP})();")
    try:
        page.goto(origin + "/preview/")
        page.locator("#tab-optimal_control").click()
        page.locator("#optimal-example").select_option("meshless-demo")
        page.locator("#optimal-load-example").click()
        page.locator("#optimal-prepare").click()
        assert wait_rpc(page, "optimal_control.meshless_prepare", 1)["status"] == "success"
        page.locator("#optimal-solve").click()
        page.wait_for_function(
            "() => f9Rpc.sent.some(r => r.operation === 'optimal_control.meshless_train')",
            timeout=30_000,
        )
        page.locator("#optimal-cancel").click()
        expect(page.locator("#optimal-status")).to_contain_text("cancelado", timeout=45_000)
        expect(page.locator("#optimal-solve-result")).to_contain_text("Incompleto")
        expect(page.locator("#optimal-meshless-rerun")).to_be_disabled()
    finally:
        page.close()


def test_coupled_thermal_gallery_loads_two_actuators_and_six_starts(browser_fixture):  # noqa: F811
    browser, origin = browser_fixture
    page = browser.new_page(viewport={"width": 390, "height": 850}, service_workers="block")
    page.add_init_script(f"({TAP})();")
    try:
        page.goto(origin + "/preview/")
        page.locator("#tab-optimal_control").click()
        page.locator("#optimal-example").select_option("meshless-thermal")
        page.locator("#optimal-load-example").click()
        expect(page.get_by_text("Só as zonas 1 e 4", exact=False)).to_be_visible()
        expect(page.locator("#optimal-use-gauss-newton")).not_to_be_checked()
        page.locator("#optimal-prepare").click()
        reply = wait_rpc(page, "optimal_control.meshless_prepare", 1)
        assert reply["status"] == "success", reply
        result = reply["result"]
        assert len(result["problem"]["states"]) == 6
        assert len(result["problem"]["actions"]) == 2
        assert result["budget"]["test_starts"] == 6
        assert result["budget"]["profile"] == "mobile"
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
    finally:
        page.close()


def test_custom_networks_through_mobile_browser(browser_fixture, tmp_path):  # noqa: F811
    """Different depths really reach the trainer, not only a cosmetic diagram."""
    browser, origin = browser_fixture
    page = browser.new_page(viewport={"width": 390, "height": 840}, service_workers="block")
    page.set_default_timeout(30_000)
    page.add_init_script(f"({TAP})();")
    try:
        page.goto(origin + "/preview/")
        page.locator("#tab-optimal_control").click()
        arch = page.locator("#optimal-network-architecture")
        page.locator("#optimal-mode").select_option("grid")
        page.locator("#optimal-states-count").select_option("5")
        expect(arch).not_to_be_visible()
        page.locator("#optimal-example").select_option("meshless-demo")
        page.locator("#optimal-load-example").click()
        expect(arch).to_be_visible()
        arch.locator("summary").click()
        page.locator("#optimal-actor-hidden-count").select_option("1")
        page.locator("#optimal-actor-hidden-1").fill("9")
        page.locator("#optimal-critic-hidden-count").select_option("3")
        for i, width in enumerate(("11", "7", "5"), start=1):
            page.locator(f"#optimal-critic-hidden-{i}").fill(width)
        for label in ("ator", "crítico"):
            expect(page.get_by_role("list", name=f"Diagrama em sequência: {label}")).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
        page.locator("#optimal-meshless-updates").fill("2")
        page.locator("#optimal-meshless-points").fill("256")
        page.locator("#optimal-prepare").click()
        prepared = wait_rpc(page, "optimal_control.meshless_prepare", 1)
        assert prepared["status"] == "success", prepared
        budget = prepared["result"]["budget"]
        assert (budget["actor_parameters"], budget["critic_parameters"]) == (73, 207)
        page.locator("#optimal-solve").click()
        trained = wait_rpc(page, "optimal_control.meshless_train", 1)
        assert trained["status"] == "warning", trained
        result = trained["result"]
        snapshot = result["weights"]
        for role, widths, rows in (
            ("actor", [9, 1], [6, 9]),
            ("critic", [11, 7, 5, 1], [6, 11, 7, 5]),
        ):
            assert [len(b) for b in snapshot[role]["biases"]] == widths
            assert [len(w) for w in snapshot[role]["weights"]] == rows
            assert all(
                len(row) == width
                for matrix, width in zip(snapshot[role]["weights"], widths, strict=True)
                for row in matrix
            )
        page.locator("#optimal-workspace-save").click()
        page.locator("#btn-header-export-ctrlab").click()
        with page.expect_download(timeout=30_000) as download:
            page.locator("#export-modal-download").click()
        archive = tmp_path / "arch.ctrlab"
        download.value.save_as(archive)
        with zipfile.ZipFile(archive) as handle:
            persisted = json.loads(handle.read("exports/meshless_control.json"))
        assert persisted["problem"]["actor_hidden_layers"] == [9]
        assert persisted["problem"]["critic_hidden_layers"] == [11, 7, 5]
        assert persisted["snapshot"]["weights_hash"] == result["weights_hash"]
        page.locator("#ctrlab-file-input").set_input_files(archive)
        wait_rpc(page, "io.import_ctrlab", 1)
        if page.locator("#tab-optimal_control").get_attribute("aria-selected") != "true":
            page.locator("#tab-optimal_control").click()
        page.locator("#optimal-meshless-rerun").click()
        repeated = wait_rpc(page, "optimal_control.meshless_diagnose", 1)["result"]
        assert repeated["weights_hash"] == result["weights_hash"]
        assert repeated["diagnostic_hash"] == result["diagnostic_hash"]
        assert len(rpc_results(page, "optimal_control.meshless_train")) == 1
        if arch.get_attribute("open") is None:
            arch.locator("summary").click()
        expect(page.locator("#optimal-critic-hidden-3")).to_have_value("5")
        page.locator("#optimal-actor-hidden-1").fill("8")
        expect(page.locator("#optimal-meshless-rerun")).to_be_disabled()
    finally:
        page.close()


def test_longitudinal_vant_gallery_preserves_reference_coordinates(browser_fixture):  # noqa: F811
    browser, origin = browser_fixture
    page = browser.new_page(viewport={"width": 390, "height": 850}, service_workers="block")
    page.add_init_script(f"({TAP})();")
    try:
        page.goto(origin + "/preview/")
        page.locator("#tab-optimal_control").click()
        page.locator("#optimal-example").select_option(label="Controle longitudinal de um VANT")
        page.locator("#optimal-load-example").click()
        expect(
            page.get_by_text("Referências de altitude e velocidade", exact=False)
        ).to_be_visible()
        expect(page.locator("#optimal-network-architecture")).to_be_visible()
        page.locator("#optimal-prepare").click()
        reply = wait_rpc(page, "optimal_control.meshless_prepare", 1)
        assert reply["status"] == "success", reply
        problem = reply["result"]["problem"]
        assert [s["name"] for s in problem["states"]] == ["ev", "a", "q", "pitch", "eh", "rv"]
        assert [u["name"] for u in problem["actions"]] == ["de", "dp"]
        assert problem["dynamics"][-1] == "0"
        assert problem["target"]["lower"][-1] == -1
        assert problem["target"]["upper"][-1] == 1
        first, second, *_ = problem["test_battery"]["initial_states"]
        assert 18 + 0.5 * first[-1] + first[0] == pytest.approx(18)
        assert 18 + 0.5 * second[-1] + second[0] == pytest.approx(18)
        assert first[-1] != second[-1] and first[-2] != second[-2]
        assert reply["result"]["budget"]["profile"] == "mobile"
    finally:
        page.close()


def test_vant_offline_weights_replay_in_public_entry_flow(browser_fixture):  # noqa: F811
    browser, origin = browser_fixture
    project = (
        Path(__file__).resolve().parents[2]
        / "docs/manual/assets/vant_longitudinal_6d_ensaio.ctrlab"
    )
    page = browser.new_page(viewport={"width": 390, "height": 850}, service_workers="block")
    page.add_init_script(f"({TAP})();")
    try:
        page.goto(origin + "/preview/")
        page.locator("#tab-optimal_control").click()
        page.locator("#ctrlab-file-input").set_input_files(project)
        imported = wait_rpc(page, "io.import_ctrlab", 1)
        assert imported["status"] == "success", imported
        artifact = imported["result"]["meshless_control"]
        assert artifact["snapshot"]["weights_hash"]
        if page.locator("#tab-optimal_control").get_attribute("aria-selected") != "true":
            page.locator("#tab-optimal_control").click()
        page.locator("#optimal-meshless-rerun").click()
        reply = wait_rpc(page, "optimal_control.meshless_diagnose", 1)
        result = reply["result"]
        assert result["weights_hash"] == artifact["snapshot"]["weights_hash"]
        assert result["diagnostic"]["arrived"] == result["diagnostic"]["uninterrupted"] == 4
        assert not rpc_results(page, "optimal_control.meshless_train")
    finally:
        page.close()


def test_switch_action_policy_without_retraining_and_reopen(browser_fixture, tmp_path):  # noqa: F811
    browser, origin = browser_fixture
    project = (
        Path(__file__).resolve().parents[2]
        / "docs/manual/assets/vant_longitudinal_6d_ensaio.ctrlab"
    )
    page = browser.new_page(viewport={"width": 390, "height": 850}, service_workers="block")
    page.add_init_script(f"({TAP})();")
    try:
        page.goto(origin + "/preview/")
        page.locator("#tab-optimal_control").click()
        select = page.locator("#optimal-meshless-action-selection")
        page.locator("#optimal-mode").select_option("grid")
        page.locator("#optimal-states-count").select_option("5")
        expect(select.locator("xpath=ancestor::details[1]")).not_to_be_visible()
        page.locator("#ctrlab-file-input").set_input_files(project)
        wait_rpc(page, "io.import_ctrlab", 1)
        if page.locator("#tab-optimal_control").get_attribute("aria-selected") != "true":
            page.locator("#tab-optimal_control").click()
        expect(select).to_have_value("actor")
        page.locator("#optimal-meshless-rerun").click()
        actor = wait_rpc(page, "optimal_control.meshless_diagnose", 1)["result"]
        page.get_by_text("Partidas e janela da bateria obrigatória", exact=True).click()
        select.select_option("enumeration")
        page.locator("#optimal-meshless-action-points").select_option("3")
        expect(page.locator("#optimal-meshless-rerun")).to_be_enabled()
        page.locator("#optimal-meshless-rerun").click()
        enumeration = wait_rpc(page, "optimal_control.meshless_diagnose", 2)["result"]
        assert enumeration["weights_hash"] == actor["weights_hash"]
        assert enumeration["diagnostic_hash"] != actor["diagnostic_hash"]
        assert enumeration["config_hash"] == actor["config_hash"]
        assert enumeration["problem"]["test_battery"]["action_selection"] == "enumeration"
        assert all(
            min(abs(command - grid) for grid in (-1, 0, 1)) < 1e-12
            for run in enumeration["diagnostic"]["runs"]
            for pair in run["actions"]
            for command in pair
        )
        assert any(run["actions"] for run in enumeration["diagnostic"]["runs"])
        page.locator("#optimal-workspace-save").click()
        page.locator("#btn-header-export-ctrlab").click()
        with page.expect_download(timeout=30_000) as download:
            page.locator("#export-modal-download").click()
        archive = tmp_path / "policy-enumeration.ctrlab"
        download.value.save_as(archive)
        page.locator("#ctrlab-file-input").set_input_files(archive)
        wait_rpc(page, "io.import_ctrlab", 2)
        if page.locator("#tab-optimal_control").get_attribute("aria-selected") != "true":
            page.locator("#tab-optimal_control").click()
        expect(select).to_have_value("enumeration")
        assert not rpc_results(page, "optimal_control.meshless_train")
    finally:
        page.close()
