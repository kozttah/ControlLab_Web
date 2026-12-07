"""Distinguish the executable nonlinear law from the Phase 15 nominal preview."""

from scripts.gatecd_browser import mount_ui
from tests.unit.f1.test_nonlinear_dynamic_controller import _fixture


def test_nonlinear_pdc_observer_is_stored_and_evaluated_in_product_worker(browser_harness):
    page = mount_ui(browser_harness, "f9-nonlinear-controller", {"width": 390, "height": 844})
    inline = [source.to_dict() for source in _fixture()]
    page.evaluate(
        """async sources => {
            const typed = app.shell.getTypedWorkspace();
            for (const dto of sources) await typed.registerTypedObject(dto, {persistToIndexedDB:true});
        }""", inline,
    )
    page.locator("#btn-workspace-interconnect").click()
    page.locator("#interconnect-scheme").select_option("pdc_observer_nonlinear")
    page.locator("#interconnect-output-id").fill("f9-lei-nao-linear")
    page.locator("#btn-interconnect-run").click()
    page.locator("#interconnect-result").get_by_text("Lei dinâmica não linear registrada no Workspace.").wait_for()
    page.locator("#workspace-interconnect-modal-close").click()
    card = page.locator('[data-dock-item-key="f9-lei-nao-linear#1"]')
    card.get_by_text("PDC + Observador TS · não linear", exact=True).wait_for()
    result = page.evaluate(
        """async () => {
            const ctrl = app.shell.getTypedWorkspace().listRegisteredObjects(['NonlinearDynamicController'])
              .find(obj => obj.id === 'f9-lei-nao-linear').value;
            const call = (x_hat,y) => app.client.execute({
                api_version:'1.0', request_id:crypto.randomUUID(), project_id:'f9-nonlinear-controller',
                project_revision:0, operation:'core.evaluate_nonlinear_controller',
                payload:{controller:ctrl,x_hat,y}, options:{}, timeout_policy:{hard_timeout_ms:30000},
            }, {commitOnSuccess:false});
            return { ctrl, first:await call([0.5],[1]), second:await call([1.5],[1]), outside:await call([3],[1]) };
        }""",
    )
    assert result["ctrl"]["kind"] == "NonlinearDynamicController" and "Ac" not in result["ctrl"]
    assert result["first"]["result"]["u"] == [-1.75]
    assert result["first"]["result"]["state_update"] == [-7.3125]
    assert result["second"]["result"]["u"] == [-3.75]
    assert result["second"]["result"]["state_update"] == [-12.0625]
    assert result["outside"]["error"]["code"] == "HYPOTHESIS_VIOLATED"
    browser_harness.record("e2e-nonlinear-dynamic-controller", {
        "profile": result["ctrl"]["profile"],
        "actuation": [result["first"]["result"]["u"], result["second"]["result"]["u"]],
        "update": [result["first"]["result"]["state_update"], result["second"]["result"]["state_update"]],
        "outside": result["outside"]["error"]["code"],
    })
