"""Phase 15 acceptance: compose a TS design through the real browser Workspace."""
from scripts.gatecd_browser import mount_ui
from tests.unit.f1.test_phase15_compose_pdc_observer import sources


def test_phase15_observer_pdc_committed_only_with_compatible_inputs(browser_harness):
    page = mount_ui(browser_harness, "f9-phase15-composition", {"width": 390, "height": 844})
    inline = sources()
    page.evaluate(
        """async ({pdc,observer}) => {
            const typed = app.shell.getTypedWorkspace();
            await typed.registerTypedObject(pdc, {persistToIndexedDB: false});
            await typed.registerTypedObject(observer, {persistToIndexedDB: false});
            await typed.registerTypedObject({...observer,id:'different-period',dt:0.1}, {persistToIndexedDB:false});
        }""", inline,
    )
    page.locator("#btn-workspace-interconnect").click()
    page.locator("#interconnect-scheme").select_option("pdc_observer")
    assert "não garante estabilidade" in page.locator("#interconnect-ts-warning").inner_text()
    assert page.locator("#interconnect-model-a").input_value() == "pdc-ts#3"
    page.locator("#interconnect-model-b").select_option("different-period#9")
    page.locator("#btn-interconnect-run").click()
    page.locator("#interconnect-result").get_by_text("mesmo período", exact=False).wait_for()
    assert page.evaluate("() => app.shell.getTypedWorkspace().listRegisteredObjects(['DynamicController']).length") == 2

    page.locator("#interconnect-model-b").select_option("observer-ts#9")
    page.locator("#interconnect-output-id").fill("f9-phase15-observer")
    page.locator("#btn-interconnect-run").click()
    page.locator("#interconnect-result").get_by_text("Controlador nominal registrado no Workspace.").wait_for()
    dto = page.evaluate(
        """() => app.shell.getTypedWorkspace().listRegisteredObjects(['DynamicController'])
            .find(it => it.id === 'f9-phase15-observer').value"""
    )
    assert dto["Ac"]["data"] == [-10, -7, -18, -24]
    assert dto["Bc"]["data"] == [2, 3]
    law = dto["provenance"]["ts_observer_pdc_composite"]
    assert law["nominal_only"] is True and law["closed_loop_verified"] is False
    assert page.locator("#workspace-interconnect-modal").evaluate("e => e.scrollWidth <= e.clientWidth + 2")
    page.locator("#workspace-interconnect-modal-close").click()
    assert page.locator('[data-dock-item-key="f9-phase15-observer#1"]').get_by_text("PDC + Observador TS", exact=True).is_visible()
    browser_harness.record("e2e-phase15-pdc-observer-workspace", {"Ac": dto["Ac"]["data"], "nominal_only": True})
