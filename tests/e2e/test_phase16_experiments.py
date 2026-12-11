"""Phase 16 browser evidence: Workspace experiment, replay, and ARX journey."""

from __future__ import annotations

import csv
import io
import os

import pytest
from playwright.sync_api import expect

from control_lab.core.models import StateSpace
from scripts.gatecd_browser import mount_ui


def _register_plant(page, revision, static_pole):
    plant = StateSpace(
        [[static_pole]], [[1.0]], [[1.0]], [[0.0]], dt=0.5, id="f9-ph16-plant", revision=revision
    )
    page.evaluate(
        """async dto => await app.shell.getTypedWorkspace().registerTypedObject(
            dto, {persistToIndexedDB:true})""",
        plant.to_dict(),
    )


def _build_pair(page, ki_values=(0, 0)):
    panel = page.locator("#experiment-pi-builder")
    if panel.get_attribute("open") is None:
        panel.locator("summary").click()
    page.locator("#experiment-unit-output").fill("1")
    page.locator("#experiment-unit-input").fill("1")
    for slot, kp, ki in zip(("a", "b"), (0.25, 0.5), ki_values, strict=True):
        slot_input = page.locator("#experiment-pi-slot")
        slot_input.select_option(slot)
        page.locator("#experiment-pi-kp").fill(str(kp))
        page.locator("#experiment-pi-ki").fill(str(ki))
        select = page.locator("#experiment-controller-" + slot)
        before = select.input_value()
        page.locator("#experiment-build-pi").click()
        expect(select).not_to_have_value(before, timeout=30_000)
        assert select.input_value()


def _archived_results(page):
    return page.evaluate(
        """() => app.shell.getTypedWorkspace().listRegisteredObjects(['ExperimentResult'])
        .map(it => it.value)"""
    )


def test_mobile_comparison_matches_hand_calculation_and_replays_old_revision(
    browser_harness, tmp_path
):
    page = mount_ui(browser_harness, "f9-phase16-mobile", {"width": 390, "height": 844})
    styles = page.evaluate("""async () => {
        const response = await fetch('/index.html');
        const release = new DOMParser().parseFromString(await response.text(), 'text/html');
        const expected = Array.from(release.querySelectorAll('link[rel~="stylesheet"][href]'),
            link => new URL(link.getAttribute('href'), response.url).href);
        const mounted = Array.from(document.querySelectorAll('link[data-f9-release-style]'),
            link => ({href: link.href, loaded: link.sheet !== null}));
        return {expected, mounted};
    }""")
    assert styles["expected"]
    assert styles["mounted"] == [{"href": href, "loaded": True} for href in styles["expected"]]
    _register_plant(page, 1, 0.5)
    page.locator("#btn-workspace-compare").focus()
    page.keyboard.press("Enter")
    modal = page.locator("#experiment-comparison-modal")
    expect(modal).to_be_visible()
    expect(page.locator("#experiment-plant")).to_have_value("f9-ph16-plant#1")
    _build_pair(page)
    page.locator("#experiment-n-steps").fill("3")
    page.locator("#experiment-run").click()
    results = page.locator("#experiment-results")
    expect(results.locator("table").first).to_be_visible(timeout=45_000)
    assert modal.evaluate("e => e.scrollWidth <= e.clientWidth + 2")
    if os.getenv("CONTROLLAB_PHASE16_CAPTURE"):
        page.set_viewport_size({"width": 1120, "height": 940})
        page.locator("#experiment-matrix").scroll_into_view_if_needed()
        modal.screenshot(path=os.environ["CONTROLLAB_PHASE16_CAPTURE"], animations="disabled")
        page.set_viewport_size({"width": 390, "height": 844})
    with page.expect_download() as downloaded:
        page.locator("#experiment-csv").click()
    csv_text = downloaded.value.path().read_text(encoding="utf-8-sig")
    parsed = list(csv.reader(io.StringIO(csv_text)))
    assert len(parsed) == 9
    assert {"tempo_s", "r", "y", "u"} <= {
        cell.lower().split(" ", 1)[0].split("[", 1)[0].rstrip("_") for cell in parsed[0]
    }

    page.locator("#experiment-save").click()
    page.wait_for_function(
        """() => app.shell.getTypedWorkspace().listRegisteredObjects(['ExperimentResult']).length === 1"""
    )
    first = _archived_results(page)[0]
    expected = [[0, 0.25, 0.3125, 0.328125], [0, 0.5, 0.5, 0.5]]
    for cell, y in zip(first["cells"], expected, strict=True):
        assert cell["status"] == "success"
        assert cell["series"]["t"] == pytest.approx([0, 0.5, 1, 1.5], abs=1e-10, rel=0)
        assert cell["series"]["y"] == pytest.approx(y, abs=1e-10, rel=0)
        assert cell["plant_ref"]["revision"] == 1
    _register_plant(page, 2, 0.25)
    metadata = page.locator("#experiment-result-metadata")
    expect(metadata).to_contain_text(first["id"])
    page.locator("#experiment-replay").click()
    expect(metadata).not_to_contain_text(first["id"], timeout=45_000)
    page.locator("#experiment-save").click()
    page.wait_for_function(
        """() => app.shell.getTypedWorkspace().listRegisteredObjects(['ExperimentResult']).length === 2"""
    )
    replay = next(row for row in _archived_results(page) if row["id"] != first["id"])
    assert replay["definition_ref"] == first["definition_ref"]
    assert replay["cells"] == first["cells"]

    # Export/reopen from a clean project, not from the original session's IndexedDB state.
    if modal.is_visible():
        page.locator("#experiment-close").click()
    page.locator("#btn-header-export-ctrlab").click()
    with page.expect_download() as archive_download:
        page.locator("#export-modal-download").click()
    archive = tmp_path / "phase16.ctrlab"
    archive_download.value.save_as(archive)
    page = mount_ui(browser_harness, "f9-phase16-reopened", {"width": 390, "height": 844})
    page.locator("#ctrlab-file-input").set_input_files(archive)
    page.wait_for_function(
        """() => app.shell.getTypedWorkspace().listRegisteredObjects(['ExperimentResult']).length === 2"""
    )
    old = next(item for item in _archived_results(page) if item["id"] == first["id"])
    assert old == first
    assert next(item for item in _archived_results(page) if item["id"] == replay["id"]) == replay
    browser_harness.record(
        "phase16-experiment-hand-reference",
        {
            "y": [cell["series"]["y"] for cell in old["cells"]],
            "reopened": True,
            "source_revision": 1,
        },
    )


def test_gallery_prbs_train_holdout_to_comparison_report(browser_harness):
    page = mount_ui(browser_harness, "f9-phase16-arx", {"width": 1100, "height": 800})
    # Give the gallery a real session object; replacement must be confirmed.
    _register_plant(page, 1, 0.5)
    page.locator("#btn-workspace-examples").click()
    page.locator("#btn-load-gallery-identificacao-arx-subespacos").click()
    expect(page.locator("#workspace-examples-confirm-bar")).to_be_visible()
    page.locator("#btn-workspace-examples-confirm-proceed").click()
    expect(page.locator("#workspace-examples-modal")).to_be_hidden(timeout=45_000)
    page.locator("#btn-id-split-dataset").click()
    expect(page.locator("#id-split-dataset-result")).to_contain_text("Particionado", timeout=45_000)
    dataset_refs = page.evaluate(
        """() => {
            const workspace = app.shell.getTypedWorkspace();
            return ['dataset','valDataset'].map(role => workspace.getSelectedRef(role));
        }"""
    )
    assert all(dataset_refs) and dataset_refs[0] != dataset_refs[1]
    for field in ("na", "nb", "nk"):
        page.locator("#id-arx-" + field).fill("1")
    page.locator("#id-arx-detrend").select_option("none")
    page.locator("#btn-id-fit-arx").click()
    route = page.locator("#btn-id-compare-arx")
    expect(route).to_be_enabled(timeout=60_000)
    route.click()
    expect(page.locator("#experiment-comparison-modal")).to_be_visible(timeout=45_000)
    _build_pair(page, (0.05, 0.1))
    page.locator("#experiment-n-steps").fill("25")
    page.locator("#experiment-run").click()
    expect(page.locator("#experiment-results").locator("table").first).to_be_visible(timeout=45_000)
    with page.expect_download() as report_dl:
        page.locator("#experiment-report").click()
    html = report_dl.value.path().read_text(encoding="utf-8")
    assert "<!DOCTYPE html>" in html
    assert "ensaio" in html.lower() and "iae" in html.lower()
    assert "<script" not in html.lower()
    browser_harness.record(
        "phase16-gallery-arx-comparison",
        {
            "train_and_holdout": dataset_refs,
            "pi_confirmed": 2,
            "reports": True,
        },
    )
