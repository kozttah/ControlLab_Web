"""Browser regressions for the post-acceptance Tab 5 corrections."""
from __future__ import annotations

import pytest
from playwright.sync_api import expect

from scripts.browser_harness import browser_harness
from scripts.gatecd_browser import mount_ui


def open_fuzzy(harness, project):
    page = mount_ui(harness, project, {"width": 1280, "height": 800})
    page.locator('button[data-tab-id="fuzzy_ts"]').click()
    page.locator("#fuzzy-workspace-panel").wait_for(state="visible")
    expect(page.locator("#controllab-tab-heading")).to_have_text("5. Controle Fuzzy e ANFIS")
    page.evaluate("""() => {
        globalThis.fuzzyAuditCalls = [];
        const execute = app.client.execute.bind(app.client);
        app.client.execute = async (request, options) => {
            const call = {request: structuredClone(request)};
            fuzzyAuditCalls.push(call);
            const response = await execute(request, options);
            call.response = structuredClone(response);
            return response;
        };
    }""")
    return page


def last_call(page, operation):
    return page.evaluate(
        "(operation) => fuzzyAuditCalls.findLast(call => call.request.operation === operation)",
        operation,
    )


def test_rules_matrix_edits_both_outputs_then_switches_to_table(browser_harness):
    page = open_fuzzy(browser_harness, "fuzzy-matrix-correction")
    matrix = page.get_by_role("table", name="Matriz de regras 2D")
    table = page.get_by_role("table", name="Construtor de regras")
    assert matrix.count() == 1 and table.count() == 0

    page.select_option("#fuzzy-inference-type", "ts")
    page.locator("#fuzzy-add-output").click()
    second = page.locator("#fuzzy-var-select").input_value()
    assert second != "controle"
    page.locator("#btn-fuzzy-add-term").click()
    new_coefficient = page.locator('[data-fuzzy-term-idx="1"][data-fuzzy-param-idx="0"]')
    new_coefficient.fill("0.75")
    new_coefficient.press("Tab")

    central = 'select[data-rule-t0="Z"][data-rule-t1="Z"]'
    assert matrix.locator(central).count() == 2
    matrix.locator(central + '[data-matrix-output="controle"]').select_option("NB")
    matrix.locator(central + f'[data-matrix-output="{second}"]').select_option("T2")
    assert table.count() == 0
    page.locator("#fuzzy-point-x0").fill("0")
    page.locator("#fuzzy-point-x1").fill("0")
    page.locator("#btn-fuzzy-eval-point").click()
    page.wait_for_function("""() => fuzzyAuditCalls.some(call =>
        call.request.operation === "fuzzy.evaluate" && call.response !== undefined)""")
    evaluation = last_call(page, "fuzzy.evaluate")
    assert evaluation["response"]["status"] == "success", evaluation["response"]
    system = evaluation["request"]["payload"]["system"]
    rule = next(rule for rule in system["rules"] if set(rule["antecedents"].values()) == {"Z"})
    assert rule["consequents"] == {"controle": "NB", second: "T2"}
    assert evaluation["response"]["result"]["outputs"] == pytest.approx({"controle": -10, second: 0.75})

    page.locator("#fuzzy-add-input").click()
    assert matrix.count() == 0 and table.count() == 1
    page.locator("#fuzzy-remove-var").click()
    assert matrix.count() == 1 and table.count() == 0
    page.select_option("#fuzzy-var-select", "derivada")
    page.locator("#fuzzy-remove-var").click()
    assert matrix.count() == 0 and table.count() == 1
    browser_harness.record("fuzzy-matrix-correction", {"outputs": evaluation["response"]["result"]["outputs"]})


def test_anfis_csv_capacity_and_multi_output_training(browser_harness):
    page = open_fuzzy(browser_harness, "anfis-capacity-correction")
    page.set_viewport_size({"width": 390, "height": 844})
    card = page.locator("#fuzzy-anfis-card")
    assert card.locator("#fuzzy-anfis-nmfs, #fuzzy-anfis-mftype").count() == 0
    axes = [i / 4 for i in range(-4, 5)]
    lines = ["ya,x2,junk,yb,x1"]
    for x1 in axes:
        for x2 in axes:
            lines.append(f"{2*x1-x2},{x2},9,{x1+3*x2},{x1}")
    page.locator("#fuzzy-anfis-file").set_input_files({
        "name": "ensaio_anfis.csv",
        "mimeType": "text/csv",
        "buffer": "\n".join(lines).encode(),
    })
    page.locator("#fuzzy-anfis-preview").get_by_role("columnheader", name="ya", exact=True).wait_for()
    for index, role in enumerate(("y", "x", "omit", "y", "x")):
        page.locator(f"#anfis-role-{index}").select_option(role)

    count = page.locator("#anfis-count-1")
    assert count.get_attribute("type") == "number"
    assert page.locator("#anfis-count-4").get_attribute("type") == "number"
    page.locator("#fuzzy-anfis-validation").fill("0.2")
    page.locator("#fuzzy-anfis-epochs").fill("3")
    page.locator("#anfis-family-1").select_option("bell")
    count.fill("10")
    page.locator("#anfis-count-4").fill("10")
    train = page.locator("#btn-fuzzy-train-anfis")
    capacity = page.locator("#fuzzy-anfis-capacity")
    assert "300 colunas para 65 amostras de treino" in capacity.inner_text()
    assert train.is_disabled()
    assert count.get_attribute("aria-invalid") == "true"
    assert last_call(page, "fuzzy.fit_anfis") is None

    count.fill("3")
    page.locator("#anfis-count-4").fill("2")
    assert "65 amostras de treino" in capacity.inner_text()
    assert count.get_attribute("max") == "10"
    assert page.locator("#anfis-count-4").get_attribute("max") == "7"
    assert train.is_enabled()
    columns = card.locator("#fuzzy-anfis-columns")
    assert columns.evaluate("(el) => el.scrollWidth <= el.clientWidth"), columns.evaluate(
        "(el) => ({scroll: el.scrollWidth, client: el.clientWidth})"
    )
    train.click()
    page.locator("#fuzzy-anfis-results svg.fuzzy-anfis-rmse-svg").wait_for(timeout=45000)
    call = last_call(page, "fuzzy.fit_anfis")
    payload = call["request"]["payload"]
    assert payload["input_names"] == ["x2", "x1"] and payload["output_names"] == ["ya", "yb"]
    assert payload["n_mfs"] == [3, 2] and payload["mf_type"] == ["bell", "gaussian"]
    assert payload["validation_split"] == pytest.approx(0.2)
    assert call["response"]["diagnostics"]["n_train"] == 65

    page.locator("#fuzzy-point-x0").fill("0.37")
    page.locator("#fuzzy-point-x1").fill("-0.12")
    page.locator("#btn-fuzzy-eval-point").click()
    page.wait_for_function("""() => fuzzyAuditCalls.some(call =>
        call.request.operation === "fuzzy.evaluate" && call.response !== undefined)""")
    outputs = last_call(page, "fuzzy.evaluate")["response"]["result"]["outputs"]
    assert outputs == pytest.approx({"ya": -0.61, "yb": 0.99}, abs=1e-10)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    browser_harness.record("anfis-capacity-correction", {"outputs": outputs, "n_train": 65})


def test_anfis_workspace_sample_count_respects_python_round(browser_harness):
    page = open_fuzzy(browser_harness, "anfis-workspace-correction")
    dataset_key = page.evaluate("""async () => {
        const times = Array.from({length: 13}, (_, i) => i);
        const tensor = (shape, data) => ({shape, data, dtype: "float64", order: "C"});
        const workspace = app.shell.getTypedWorkspace();
        await workspace.registerTypedObject({
            kind: "Dataset", schema_version: "1.0.0", id: "motor", revision: 1, provenance: {},
            units: {time: "s", inputs: ["N"], outputs: ["m"]}, dt: 1,
            input_names: ["forca"], output_names: ["posicao"],
            t: tensor([13], times), u: tensor([13, 1], times), y: tensor([13, 1], times.map(t => 2 * t + 1)),
        });
        return workspace.listRegisteredObjects(["Dataset"])[0].key;
    }""")
    page.locator("#fuzzy-anfis-workspace").select_option(dataset_key)
    assert [page.locator(f"#anfis-role-{index}").input_value() for index in range(3)] == ["omit", "x", "y"]
    page.locator("#anfis-count-1").fill("3")
    page.locator("#fuzzy-anfis-validation").fill("0.50")
    page.locator("#fuzzy-anfis-epochs").fill("2")
    train = page.locator("#btn-fuzzy-train-anfis")
    assert "7 amostras de treino" in page.locator("#fuzzy-anfis-capacity").inner_text()
    assert train.is_enabled()
    train.click()
    page.locator("#fuzzy-anfis-results svg.fuzzy-anfis-rmse-svg").wait_for(timeout=45000)
    call = last_call(page, "fuzzy.fit_anfis")
    assert call["request"]["payload"]["input_names"] == ["forca"]
    # Python rounds 6.5 to 6, leaving seven rows for a six-column regressor.
    assert call["response"]["diagnostics"]["n_train"] == 7
    assert call["response"]["diagnostics"]["n_val"] == 6

    # Enough rows to run the solver, but a constant input makes the regressor
    # rank deficient. The numerical warning must reach the student.
    clipboard_data = "\n".join(["x,y", *(f"0,{i}" for i in range(13))])
    page.locator("#fuzzy-anfis-dataset").fill(clipboard_data)
    stale = page.locator("#fuzzy-anfis-results-stale")
    assert stale.is_visible()
    assert train.is_enabled()
    train.click()
    page.wait_for_function("""() => fuzzyAuditCalls.filter(call =>
        call.request.operation === "fuzzy.fit_anfis" && call.response !== undefined).length === 2""")
    degenerate = last_call(page, "fuzzy.fit_anfis")["response"]
    assert degenerate["diagnostics"]["regressor_rank"] < degenerate["diagnostics"]["regressor_columns"]
    assert any(warning["code"] == "ANFIS_RANK_DEFICIENT_REGRESSOR" for warning in degenerate["warnings"])
    page.locator("#fuzzy-anfis-results").get_by_text(
        "Matriz regressora de consequentes tem posto deficiente", exact=False
    ).wait_for()
    assert not stale.is_visible()



def test_import_fml_opens_native_picker_and_restores_model(browser_harness):
    page = open_fuzzy(browser_harness, "fuzzy-fml-picker-correction")
    button = page.get_by_role("button", name="Importar FML", exact=True)
    coverage = page.locator("#fuzzy-coverage-status")
    expect(page.locator("#fuzzy-fml-xml")).to_have_value("")

    with page.expect_file_chooser() as cancelled:
        button.press("Enter")
    cancelled.value.set_files([])
    assert last_call(page, "fuzzy.import_fml") is None
    expect(page.locator('#controllab-error-slot [role="alert"]')).to_be_hidden()
    expect(coverage).to_contain_text("9 regras")

    page.locator("#btn-fuzzy-export-fml").click()
    modal = page.locator("#controllab-export-modal")
    expect(modal).to_be_visible()
    xml = page.locator("#fuzzy-fml-xml").input_value()
    assert "<fuzzySystem" in xml
    page.locator("#export-modal-close").click()
    expect(modal).to_be_hidden()
    file = {"name": "controlador.fml", "mimeType": "application/xml", "buffer": xml.encode("utf-8")}

    for completed_imports in (1, 2):
        page.locator("#btn-fuzzy-clear-rules").click()
        expect(coverage).to_contain_text("0 regras")
        with page.expect_file_chooser() as chooser:
            button.click()
        chooser.value.set_files(file)
        expect(coverage).to_contain_text("9 regras")
        page.wait_for_function(
            """count => fuzzyAuditCalls.filter(call =>
                call.request.operation === "fuzzy.import_fml" && call.response !== undefined
            ).length === count""",
            arg=completed_imports,
        )
        result = last_call(page, "fuzzy.import_fml")
        assert result["request"]["payload"]["xml_content"] == xml.strip()
        assert result["response"]["status"] == "success"
        assert len(result["response"]["result"]["fuzzy_system"]["rules"]) == 9

    browser_harness.record("fuzzy-fml-picker-correction", {"imports": 2, "restored_rules": 9})
