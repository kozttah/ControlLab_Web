"""Exercise Aba 7 on a real worker from PDC synthesis to a native .pvm download."""

import json

from playwright.sync_api import expect

from scripts.browser_harness import browser_harness as browser_harness
from tests.unit.f1.test_phase12_pdc_pvm_export import sector_plant_and_controller


def test_confirmed_pdc_python_preview_and_native_keyboard_download(browser_harness):  # noqa: F811
    page = browser_harness.page
    plant, _ = sector_plant_and_controller()
    page.evaluate(
        """async (dto) => {
            await app.shell.getTypedWorkspace().registerTypedObject(dto);
            app.shell.switchTab("optimization_lmi");
        }""",
        plant.to_dict(),
    )
    select = page.locator("#lmi-workspace-system-select")
    plant_key = page.evaluate(
        "dto => encodeURIComponent(dto.id) + '#' + dto.revision",
        plant.to_dict(),
    )
    select.select_option(plant_key)
    page.locator("#lmi-template-select").select_option("ts_pdc_relaxed")
    panel = page.locator("#lmi-pathview-pdc-export")
    panel.locator("summary").press("Enter")
    preview = panel.get_by_role("button", name="Gerar prévia do .pvm")
    expect(preview).to_be_disabled()

    page.get_by_role("button", name="Resolver LMI").click()
    register = page.get_by_role("button", name="Registrar Controlador no Workspace")
    expect(register).to_be_enabled(timeout=60_000)
    expect(preview).to_be_disabled()
    expect(page.locator("#btn-lmi-export-pathsim")).to_be_enabled()
    register.click()
    expect(preview).to_be_enabled(timeout=30_000)

    dialog = page.get_by_role("dialog", name="Prévia Python da regulação TS/PDC")
    preview.press("Enter")
    expect(page.get_by_role("alert").filter(has_text="Informe a condição inicial")).to_be_visible()
    expect(dialog).to_have_count(0)

    initial = panel.get_by_label("Condição inicial")
    initial.fill("1.5 0")
    preview.press("Enter")
    expect(page.get_by_role("alert").filter(has_text="fora do domínio")).to_be_visible()
    expect(dialog).to_have_count(0)

    initial.fill("0.7 -0.25")
    panel.get_by_label("Duração (s)").fill("0.5")
    panel.get_by_label("Passo fixo (s)").fill("0.001")
    preview.press("Enter")
    expect(dialog).to_be_visible()
    expect(dialog.get_by_text("PathView 0.21.0", exact=False)).to_be_visible()
    preview_code = dialog.locator("pre").inner_text()
    assert "def pdc_rhs(" in preview_code
    assert plant.id not in preview_code

    with page.expect_download() as event:
        dialog.get_by_role("button", name="Baixar arquivo").press("Enter")
    downloaded = event.value
    assert downloaded.suggested_filename.endswith(".pvm")
    pvm = json.loads(downloaded.path().read_bytes())
    assert pvm["codeContext"]["code"] == preview_code
    assert pvm["metadata"]["plant_ref"] == {"id": plant.id, "revision": plant.revision}
    assert pvm["metadata"]["controller_ref"] == {"id": f"pdc-{plant.id}", "revision": 1}
    assert pvm["metadata"]["requires_explicit_user_execution"] is True
    assert pvm["simulationSettings"]["duration"] == "0.5"
    assert pvm["simulationSettings"]["dt"] == "0.001"
    dialog.get_by_role("button", name="Fechar").press("Escape")
    expect(dialog).to_have_count(0)
    expect(preview).to_be_focused()

    # The existing export remains usable after the new modal.
    page.locator("#btn-lmi-export-pathsim").click()
    script = page.get_by_role("dialog", name="Script PathSim Offline", exact=False)
    expect(script.locator("pre")).to_contain_text("def ts_pdc_rhs(")
    expect(script.locator("#export-modal-description")).to_be_hidden()
    script.get_by_role("button", name="Fechar").click()

    # If another UI action changes the project while the dialog is open, reject stale bytes.
    preview.press("Enter")
    expect(dialog).to_be_visible()
    page.locator("#lmi-pathview-x0").evaluate("(field) => { field.value = '0.3 0'; }")
    dialog.get_by_role("button", name="Baixar arquivo").press("Enter")
    expect(page.get_by_role("alert").filter(has_text="Gere uma nova prévia")).to_be_visible()
    expect(dialog).to_have_count(0)

    # Editing the synthesis invalidates the confirmed controller for this action.
    page.locator("#lmi-code-editor").press("End")
    page.locator("#lmi-code-editor").press("Space")
    expect(preview).to_be_disabled()
