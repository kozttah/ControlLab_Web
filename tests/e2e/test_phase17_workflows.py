"""Phase 17 browser gate: tuning → inspection → A/B → archive, and TS regulation."""

from __future__ import annotations

import json
import os
from importlib.metadata import version
from math import exp
from pathlib import Path

import numpy as np
import pathview
import pytest
from pathview.converter import generate_python, load_registry, sanitize_name
from playwright.sync_api import expect

from control_lab.core import NonlinearDynamicController, StateSpace
from scripts.gatecd_browser import mount_ui
from tests.oracles.test_phase17_contracts import _scalar_pdc_reference
from tests.unit.f1.test_nonlinear_dynamic_controller import _fixture


def _register(page, dto, role=None):
    return page.evaluate(
        """async ({dto, role}) => (await app.shell.getTypedWorkspace().registerTypedObject(
            dto, {...(role ? {selectRole:role} : {}),persistToIndexedDB:true}
        )).key""",
        {"dto": dto, "role": role},
    )


def _registered(page, kind):
    return page.evaluate(
        """kind => app.shell.getTypedWorkspace().listRegisteredObjects([kind])
                    .map(entry => ({key:entry.key, dto:entry.value}))""", kind,
    )


def _wait_count(page, kind, n):
    page.wait_for_function(
        """({kind,n}) => app.shell.getTypedWorkspace().listRegisteredObjects([kind]).length === n""",
        arg={"kind": kind, "n": n}, timeout=60_000,
    )


def _set_lti(page, *, revision=1, a=-1.0, dt=None, ident="phase17-mobile-plant"):
    plant = StateSpace([[a]], [[1.0]], [[1.0]], [[0.0]], id=ident, revision=revision, dt=dt)
    return _register(page, plant.to_dict(), "frequencyPlant")


def _manual_design(page, kp, ki, *, total):
    method = page.locator("#phase17-tune-method")
    method.select_option("manual")
    page.locator("#phase17-tune-structure").select_option("PI")
    page.locator("#phase17-tune-field-Kp").fill(str(kp).replace(".", ","))
    page.locator("#phase17-tune-field-Ki").fill(str(ki).replace(".", ","))
    page.locator("#btn-phase17-siso-tune").click()
    register = page.locator("#btn-phase17-register-controller")
    expect(register).to_be_visible(timeout=45_000)
    register.click()
    _wait_count(page, "DynamicController", total)



def _loop_samples(page, kind, i=0):
    select = page.locator("#phase17-loop-signal")
    select.select_option(f'["{kind}",{i}]')
    return [float(v.strip().replace("−", "-").replace(",", "."))
            for v in page.locator("#phase17-loop-plot tbody td").all_text_contents()]


def test_mobile_design_inspect_continuous_compare_and_restore(browser_harness, tmp_path):
    page = mount_ui(browser_harness, "f9-phase17-journey", {"width": 390, "height": 844})
    page.locator('button[data-tab-id="siso_frequency"]').click()
    plant_key = _set_lti(page)
    expect(page.locator("#phase17-tune-domain")).to_contain_text("Projeto em s")
    registered = []
    for total, gain in enumerate((1.25, 2.5), 1):
        old = {row["key"] for row in _registered(page, "DynamicController")}
        _manual_design(page, gain, gain, total=total)
        new = [row for row in _registered(page, "DynamicController") if row["key"] not in old]
        assert len(new) == 1 and new[0]["dto"]["dt"] is None
        registered.append(new[0]["key"])

    button = page.locator("#btn-workspace-loop")
    button.focus()
    page.keyboard.press("Enter")
    modal = page.locator("#phase17-loop-modal")
    expect(modal).to_be_visible()
    page.locator("#phase17-loop-controller").select_option(registered[0])
    if page.locator("#phase17-loop-plant").input_value() != plant_key:
        page.locator("#phase17-loop-plant").select_option(plant_key)
    page.locator("#phase17-loop-inspect").click()
    desc = page.locator("#phase17-loop-description")
    expect(desc).to_contain_text("Tempo contínuo", timeout=45_000)
    expect(desc).to_contain_text("e = r − y")
    expect(desc.locator(".phase17-edge-list li")).to_have_count(4)
    page.locator("#phase17-loop-horizon").fill("1")
    page.locator("#phase17-loop-steps").fill("5")
    page.locator("#phase17-loop-simulate").click()
    expect(page.locator("#phase17-loop-result")).to_be_visible(timeout=45_000)
    assert modal.evaluate("e => e.scrollWidth <= e.clientWidth + 3")
    times = [0.2*k for k in range(6)]
    expected = [1-exp(-1.25*t) for t in times]
    assert _loop_samples(page, "y") == pytest.approx(expected, abs=5e-6, rel=0)
    if capture := os.getenv("CONTROLLAB_PHASE17_LOOP_CAPTURE"):
        page.set_viewport_size({"width": 1080, "height": 850})
        desc.scroll_into_view_if_needed()
        desc.screenshot(path=capture, animations="disabled")
        page.set_viewport_size({"width": 390, "height": 844})
    page.locator("#phase17-loop-compare").click()

    expect(page.locator("#experiment-domain")).to_have_value("continuous")
    expect(page.locator("#experiment-plant")).to_have_value(plant_key)
    expect(page.locator("#experiment-controller-a")).to_have_value(registered[0])
    page.locator("#experiment-grid-step").fill("0,2")
    page.locator("#experiment-plant").select_option(plant_key)
    page.locator("#experiment-controller-a").select_option(registered[0])
    page.locator("#experiment-controller-b").select_option(registered[1])
    page.locator("#experiment-n-steps").fill("5")
    page.locator("#experiment-run").click()
    expect(page.locator("#experiment-results table").first).to_be_visible(timeout=50_000)
    page.locator("#experiment-save").click()
    _wait_count(page, "ExperimentResult", 1)
    first = _registered(page, "ExperimentResult")[0]["dto"]
    for gain, cell in zip((1.25, 2.5), first["cells"], strict=True):
        assert cell["status"] == "success", cell["diagnostics"]
        assert cell["series"]["t"] == pytest.approx(times, abs=1e-13, rel=0)
        assert cell["series"]["y"] == pytest.approx([1-exp(-gain*t) for t in times], abs=2e-10, rel=0)
        assert cell["series"]["u"] == pytest.approx(
            [1+(gain-1)*exp(-gain*t) for t in times], abs=2e-10, rel=0,
        )

    # Add a different revision and reopen in a clean project; the old plant is
    # required by the pinned configuration, never silently substituted.
    _set_lti(page, revision=2, a=-0.5)
    page.locator("#experiment-close").click()
    page.locator("#btn-header-export-ctrlab").click()
    with page.expect_download() as archive:
        page.locator("#export-modal-download").click()
    path = tmp_path / "phase17-continuous.ctrlab"
    archive.value.save_as(path)
    page = mount_ui(browser_harness, "f9-phase17-clean-restore", {"width": 390, "height": 844})
    page.locator("#ctrlab-file-input").set_input_files(path)
    _wait_count(page, "ExperimentResult", 1)
    assert _registered(page, "ExperimentResult")[0]["dto"] == first
    definition = _registered(page, "ExperimentDefinition")[0]["dto"]
    assert definition["time_domain"] == "continuous" and definition["plant_ref"]["revision"] == 1
    page.locator("#btn-workspace-compare").click()
    page.locator("#experiment-archive").select_option(_registered(page, "ExperimentResult")[0]["key"])
    expect(page.locator("#experiment-replay")).to_be_enabled()
    page.locator("#experiment-replay").click()
    expect(page.locator("#experiment-result-metadata")).not_to_contain_text(first["id"], timeout=45_000)
    page.locator("#experiment-save").click()
    _wait_count(page, "ExperimentResult", 2)
    replay = next(x["dto"] for x in _registered(page, "ExperimentResult") if x["dto"]["id"] != first["id"])
    assert replay["cells"] == first["cells"] and replay["definition_ref"] == first["definition_ref"]
    browser_harness.record("phase17-mobile-journey", {
        "continuous": True, "reopened": True, "pinned_replay": True, "samples": len(times),
    })


def test_mobile_pdc_observer_nominal_regulation_has_no_reference(browser_harness):
    page = mount_ui(browser_harness, "f9-phase17-ts-observer", {"width": 390, "height": 844})
    controller = NonlinearDynamicController(*_fixture(), id="f9-ph17-nonlinear", revision=4)
    _register(page, controller.to_dict())
    page.locator("#btn-workspace-loop").click()
    page.locator("#phase17-loop-controller").select_option("f9-ph17-nonlinear#4")
    expect(page.locator("#phase17-loop-plant")).to_be_hidden()
    page.locator("#phase17-loop-inspect").click()
    expect(page.locator("#phase17-loop-description")).to_contain_text("Tempo contínuo", timeout=45_000)
    expect(page.locator("#phase17-loop-reference")).to_be_hidden()
    expect(page.locator("#phase17-loop-x0")).to_be_visible()
    expect(page.locator("#phase17-loop-c0")).to_be_visible()
    page.locator("#phase17-loop-x0").fill("0.8")
    page.locator("#phase17-loop-c0").fill("0.3")
    page.locator("#phase17-loop-horizon").fill("0.08")
    page.locator("#phase17-loop-steps").fill("8")
    page.locator("#phase17-loop-simulate").click()
    expect(page.locator("#phase17-loop-result")).to_be_visible(timeout=45_000)
    expected = _scalar_pdc_reference(0.8, 0.3, 8)
    for signal in ("u", "y", "estimation_error"):
        assert _loop_samples(page, signal) == pytest.approx(expected[signal], rel=0, abs=5e-6)
    page.locator("#phase17-loop-x0").fill("3")
    page.locator("#phase17-loop-simulate").click()
    expect(page.locator("#phase17-loop-error")).to_contain_text("t=0", timeout=45_000)
    expect(page.locator("#phase17-loop-result")).to_be_hidden()
    browser_harness.record("phase17-ts-observer-regulation", {"domain_rejected": True, "samples": 9})


def test_discrete_tuning_registers_native_pi_and_inspects_exact_sample_time(browser_harness):
    page = mount_ui(browser_harness, "f9-phase17-digital", {"width": 1100, "height": 820})
    page.locator('button[data-tab-id="siso_frequency"]').click()
    dt = 0.2
    plant_key = _set_lti(page, ident="phase17-digital-plant", a=0.7, dt=dt)
    expect(page.locator("#phase17-tune-domain")).to_contain_text("Projeto em z")
    assert page.locator("#phase17-tune-method option[value=simc]").count() == 0
    kp, ki = 0.6, 0.4
    _manual_design(page, kp, ki, total=1)
    controller = _registered(page, "DynamicController")[0]
    assert controller["dto"]["dt"] == dt
    page.locator("#btn-workspace-loop").click()
    page.locator("#phase17-loop-controller").select_option(controller["key"])
    assert page.locator("#phase17-loop-plant").input_value() in ("", plant_key)
    if not page.locator("#phase17-loop-plant").input_value():
        page.locator("#phase17-loop-plant").select_option(plant_key)
    page.locator("#phase17-loop-inspect").click()
    expect(page.locator("#phase17-loop-description")).to_contain_text("Tempo discreto", timeout=45_000)
    expect(page.locator("#phase17-loop-horizon")).to_be_hidden()
    page.locator("#phase17-loop-steps").fill("6")
    page.locator("#phase17-loop-simulate").click()
    expect(page.locator("#phase17-loop-result")).to_be_visible(timeout=45_000)
    expected_y, expected_u = [], []
    y = integral = 0.0
    for _ in range(7):
        error = 1 - y
        integral += dt*error
        u = kp*error + ki*integral
        expected_y.append(y)
        expected_u.append(u)
        y = 0.7*y + u
    assert _loop_samples(page, "y") == pytest.approx(expected_y, abs=5e-6, rel=0)
    assert _loop_samples(page, "u") == pytest.approx(expected_u, abs=5e-6, rel=0)
    page.locator("#phase17-loop-close").click()
    delay = page.locator("#siso-delay")
    delay.fill("0.1")
    expect(page.locator("#btn-phase17-siso-tune")).to_be_disabled()
    expect(page.locator("#phase17-tune-domain")).to_contain_text("não incorpora o atraso")
    expect(page.locator("#btn-phase17-register-controller")).to_have_count(0)
    delay.fill("0")
    expect(page.locator("#btn-phase17-siso-tune")).to_be_enabled()
    page.locator("#phase17-tune-method").select_option("direct")
    page.locator("#phase17-tune-field-target_mode").select_option("transfer_function")
    page.locator("#phase17-tune-field-target_num").fill("0.16")
    page.locator("#phase17-tune-field-target_den").fill("1 -0.8")
    expect(page.locator("#phase17-tune-structure")).to_be_hidden()
    page.locator("#btn-phase17-siso-tune").click()
    direct_result = page.locator("#phase17-tune-result")
    expect(direct_result).to_contain_text("Síntese direta", timeout=45_000)
    expect(direct_result).to_contain_text("C(z)")
    if capture := os.getenv("CONTROLLAB_PHASE17_TUNE_CAPTURE"):
        direct_result.screenshot(path=capture, animations="disabled")
    assert len(_registered(page, "DynamicController")) == 1
    page.locator("#btn-phase17-register-controller").click()
    _wait_count(page, "DynamicController", 2)
    synth = next(c for c in _registered(page, "DynamicController") if c["key"] != controller["key"])
    page.locator("#btn-workspace-loop").click()
    page.locator("#phase17-loop-controller").select_option(synth["key"])
    if page.locator("#phase17-loop-plant").input_value() != plant_key:
        page.locator("#phase17-loop-plant").select_option(plant_key)
    page.locator("#phase17-loop-inspect").click()
    expect(page.locator("#phase17-loop-description")).to_contain_text("Tempo discreto", timeout=45_000)
    page.locator("#phase17-loop-steps").fill("6")
    page.locator("#phase17-loop-simulate").click()
    expect(page.locator("#phase17-loop-result")).to_be_visible(timeout=45_000)
    assert _loop_samples(page, "y") == pytest.approx([0.8*(1-0.8**k) for k in range(7)], abs=5e-6, rel=0)
    browser_harness.record("phase17-discrete-native", {"period": dt, "samples": 7, "custom_target": [0.16, -0.8]})


def test_mobile_exact_inspected_design_downloads_a_passive_pvm(browser_harness):
    page = mount_ui(browser_harness, "f9-phase17-pvm", {"width": 390, "height": 844})
    plant_key = _set_lti(page)
    # Use a controller generated and registered in the shipped panel.
    page.locator('button[data-tab-id="siso_frequency"]').click()
    _manual_design(page, 2, 2, total=1)
    controller = _registered(page, "DynamicController")[0]
    page.locator("#btn-workspace-loop").click()
    page.locator("#phase17-loop-controller").select_option(controller["key"])
    if page.locator("#phase17-loop-plant").input_value() != plant_key:
        page.locator("#phase17-loop-plant").select_option(plant_key)
    page.locator("#phase17-loop-inspect").click()
    export = page.locator("#phase17-loop-export")
    expect(export).to_be_visible(timeout=45_000)
    page.locator("#phase17-loop-x0").fill("0.2")
    page.locator("#phase17-loop-c0").fill("0.15")
    page.locator("#phase17-loop-reference").fill("1.3")
    page.locator("#phase17-loop-horizon").fill("1")
    page.locator("#phase17-loop-steps").fill("100")
    with page.expect_download() as downloaded:
        export.click()
    assert downloaded.value.suggested_filename.endswith(".pvm")
    raw = Path(downloaded.value.path()).read_bytes()
    model = json.loads(raw)
    assert model["simulationSettings"]["solver"] == "RK4"
    assert model["simulationSettings"]["adaptive"] is False
    assert float(model["simulationSettings"]["dt"]) == pytest.approx(0.01)
    assert model["metadata"]["plant_ref"] == {"id": "phase17-mobile-plant", "revision": 1}
    assert model["metadata"]["controller_ref"] == {
        k: controller["dto"][k] for k in ("id", "revision")
    }
    # Execute only the source generated by the locked official converter for
    # this test's synthetic export. The ControlLab tab never executes PVM code.
    assert version("pathview") == "0.21.0" and version("pathsim") == "0.31.0"
    registry = load_registry(Path(pathview.__file__).parent / "data/registry.json")
    source = generate_python(model, registry, source_name="f9-phase17-known-pi.pvm")
    namespace = {"__name__": "f9_phase17_known_pi"}
    exec(compile(source, "<official synthetic Phase 17 export>", "exec"), namespace)
    sim = namespace["sim"]
    sim.dt = 0.01
    sim.run(duration=1.0, adaptive=False)
    output = next(n for n in model["graph"]["nodes"] if n["id"] == "scope_y")
    times, y = namespace[sanitize_name(output["name"])].read()
    assert len(times) >= 100
    assert times[-1] == pytest.approx(1.0, abs=2e-13, rel=0)
    # Hand solution of ydot=-y+u, idot=r-y, u=2(r-y)+2i.
    expected = 1.3 + 0.1*np.exp(-times) - 1.2*np.exp(-2*times)
    actual = np.asarray(y).ravel()
    assert actual == pytest.approx(expected, abs=3e-8, rel=0)
    browser_harness.record("phase17-inspected-passive-pvm", {
        "rk4": True, "period": 0.01, "export_bytes": len(raw),
        "pathview": version("pathview"), "pathsim": version("pathsim"),
        "max_abs_error": float(np.max(np.abs(actual - expected))),
    })



def test_mobile_builtin_transfer_function_is_visible_in_workspace_comparison(browser_harness, tmp_path):
    page = mount_ui(browser_harness, "f9-phase17-builtin-ct-tf", {"width": 390, "height": 844})
    page.locator("#dock-example-select").select_option(label="1ª Ordem Estável 2/(s+3) (TF)")
    page.locator("#btn-dock-load-example").click()
    _wait_count(page, "TransferFunction", 1)
    plants = _registered(page, "TransferFunction")
    plant = plants[0]
    assert plant["dto"]["dt"] is None
    assert not _registered(page, "StateSpace")

    # Inspect the troublesome direct Workspace entry point before using a design tool.
    page.locator("#btn-workspace-compare").click()
    expect(page.locator("#experiment-domain")).to_have_value("continuous")
    expect(page.locator("#experiment-plant")).to_have_value(plant["key"])
    # Construct both candidates directly in the comparison workflow; no
    # preliminary SISO or LQR visit is needed for the built-in plant example.
    builder = page.locator("#experiment-pi-builder")
    expect(builder).to_be_visible()
    if builder.get_attribute("open") is None:
        builder.locator("summary").click()
    for total, (slot, kp, ki) in enumerate((("a", 0.5, 0.0), ("b", 1.0, 3.0)), 1):
        page.locator("#experiment-pi-slot").select_option(slot)
        page.locator("#experiment-pi-kp").fill(str(kp).replace(".", ","))
        page.locator("#experiment-pi-ki").fill(str(ki).replace(".", ","))
        page.locator("#experiment-build-pi").click()
        _wait_count(page, "DynamicController", total)
    controls = _registered(page, "DynamicController")
    _validate_tf_ab(page, [key["key"] for key in controls], plant, "continuous")
    result = _registered(page, "ExperimentResult")[0]["dto"]
    times = [0.2*k for k in range(6)]
    # A: C(s)=0.5 gives y=1/4(1-exp(-4t)), u=0.5(1-y).
    # B: C(s)=(s+3)/s gives y=1-exp(-2t), u=(3-exp(-2t))/2.
    y_a = [0.25*(1-exp(-4*t)) for t in times]
    y_b = [1-exp(-2*t) for t in times]
    trials = [(y_a, [0.5*(1-v) for v in y_a]), (y_b, [(3-exp(-2*t))/2 for t in times])]
    for key, (y, u), cell in zip(controls, trials, result["cells"], strict=True):
        assert cell["series"]["t"] == pytest.approx(times, abs=1e-13)
        assert cell["series"]["y"] == pytest.approx(y, abs=2e-10, rel=0)
        assert cell["series"]["u"] == pytest.approx(u, abs=2e-10, rel=0)
        assert cell["controller_ref"]["id"] == key["dto"]["id"]
    page.locator("#experiment-close").click()
    page.locator("#btn-header-export-ctrlab").click()
    with page.expect_download() as downloaded:
        page.locator("#export-modal-download").click()
    archive = tmp_path / "built-in-transfer-function.ctrlab"
    downloaded.value.save_as(archive)
    page = mount_ui(browser_harness, "f9-phase17-builtin-tf-restore", {"width": 390, "height": 844})
    page.locator("#ctrlab-file-input").set_input_files(archive)
    _wait_count(page, "ExperimentResult", 1)
    assert not _registered(page, "StateSpace")
    restored = _registered(page, "TransferFunction")[0]["dto"]
    # The legacy quick preset omits three optional DTO fields. Archive
    # canonicalization may materialize these defaults, not alter its pin/data.
    assert restored == {"input_names": ["u1"], "output_names": ["y1"], "warnings": [], **plant["dto"]}
    assert page.evaluate("() => app.shell.getLqrWorkspace().getProjectId()") != "f9-phase17-builtin-ct-tf"
    frozen_original = page.evaluate(
        """async ({id, revision}) => app.client.getObject("f9-phase17-builtin-ct-tf", id, revision)""",
        plant["dto"],
    )
    assert frozen_original == plant["dto"]
    assert _registered(page, "ExperimentResult")[0]["dto"] == result

    # A replay RPC must not accept an alternate numerator for the same archived
    # TF identity, even when the alleged revision and time domain match.
    archive_definition = _registered(page, "ExperimentDefinition")[0]["dto"]
    invalid = page.evaluate(
        """async ({definition, original}) => {
            const plant = structuredClone(original);
            plant.num[0][0].data[0] *= 2;
            const lqr = app.shell.getLqrWorkspace();
            const project = lqr.getProjectId();
            try {
                return await app.client.execute({
                    api_version:"1.0", request_id:crypto.randomUUID(), project_id:project,
                    project_revision:Math.max(lqr.getProjectRevision(), app.client.getCommittedRevision(project)),
                    operation:"statespace.run_experiment", payload:{experiment:definition,plants:[plant]},
                    options:{}, timeout_policy:{hard_timeout_ms:30000},
                }, {commitOnSuccess:false});
            } catch (err) {
                return {status:"failure",error:{code:err.code,message:err.message}};
            }
        }""", {"definition": archive_definition, "original": restored},
    )
    assert invalid["status"] == "failure"
    assert invalid["error"]["code"] == "VALIDATION_ERROR"
    assert "inline" in invalid["error"]["message"]
    browser_harness.record("phase17-builtin-tf-ab", {
        "native_kind": "TransferFunction", "continuous": True, "fresh_archive_restore": True,
        "rejects_inline_override": True,
    })


def _validate_tf_ab(page, keys, plant, domain):
    if domain == "continuous":
        page.locator("#experiment-grid-step").fill("0,2")
    page.locator("#experiment-controller-a").select_option(keys[0])
    page.locator("#experiment-controller-b").select_option(keys[1])
    page.locator("#experiment-n-steps").fill("5")
    page.locator("#experiment-run").click()
    expect(page.locator("#experiment-results table").first).to_be_visible(timeout=50_000)
    page.locator("#experiment-save").click()
    _wait_count(page, "ExperimentResult", 1)
    pinned = _registered(page, "ExperimentDefinition")[0]["dto"]["plant_ref"]
    assert pinned == {key: plant["dto"][key] for key in ("kind", "id", "revision")}
    assert pinned["kind"] == "TransferFunction"
    assert not _registered(page, "StateSpace")


def test_workspace_form_creates_discrete_transfer_function_for_ab(browser_harness):
    page = mount_ui(browser_harness, "f9-phase17-form-dt-tf", {"width": 390, "height": 844})
    page.locator("#btn-open-new-object-modal").click()
    page.locator("#btn-new-mode-tf").click()
    page.locator("#new-tf-id").fill("f9-native-digital-tf")
    page.locator("#new-tf-num").fill("1")
    page.locator("#new-tf-den").fill("1, -0.7")
    page.locator("#new-tf-dt").fill("0.2")
    page.locator("#btn-new-tf-submit").click()
    expect(page.locator("#workspace-new-object-modal")).to_be_hidden(timeout=45_000)
    _wait_count(page, "TransferFunction", 1)
    plant = _registered(page, "TransferFunction")[0]
    assert plant["dto"]["dt"] == pytest.approx(0.2)
    page.locator('button[data-tab-id="siso_frequency"]').click()
    expect(page.locator("#phase17-tune-domain")).to_contain_text("Projeto em z")
    params = ((0.6, 0.4), (1.1, 0.8))
    for total, (kp, ki) in enumerate(params, 1):
        _manual_design(page, kp, ki, total=total)
    controls = _registered(page, "DynamicController")
    page.locator("#btn-workspace-compare").click()
    expect(page.locator("#experiment-domain")).to_have_value("discrete")
    expect(page.locator("#experiment-plant")).to_have_value(plant["key"])
    _validate_tf_ab(page, [c["key"] for c in controls], plant, "discrete")
    result = _registered(page, "ExperimentResult")[0]["dto"]
    for (kp, ki), cell in zip(params, result["cells"], strict=True):
        # Hand z-recurrence for G(z)=1/(z−0.7) and a backward-Euler PI.
        expected_y, expected_u = [], []
        y = integral = 0.0
        for _ in range(6):
            e = 1-y
            integral += 0.2*e
            u = kp*e + ki*integral
            expected_y.append(y)
            expected_u.append(u)
            y = 0.7*y + u
        assert cell["series"]["t"] == pytest.approx([0.2*k for k in range(6)], abs=1e-13)
        assert cell["series"]["y"] == pytest.approx(expected_y, abs=2e-10)
        assert cell["series"]["u"] == pytest.approx(expected_u, abs=2e-10)
    browser_harness.record("phase17-form-tf-ab", {"native_kind": "TransferFunction", "dt": 0.2})


def test_generated_nonlinear_controller_card_opens_inspect_and_simulate(browser_harness):
    page = mount_ui(browser_harness, "f9-phase17-composed-controller", {"width": 390, "height": 844})
    # Only the source design objects are fixtures. The app composes, registers,
    # inspects, and runs the nonlinear controller through its public controls.
    for source in _fixture():
        _register(page, source.to_dict())
    page.locator("#btn-workspace-interconnect").click()
    page.locator("#interconnect-scheme").select_option("pdc_observer_nonlinear")
    page.locator("#interconnect-output-id").fill("f9-generated-regulation")
    page.locator("#btn-interconnect-run").click()
    _wait_count(page, "NonlinearDynamicController", 1)
    generated = _registered(page, "NonlinearDynamicController")[0]
    start = page.locator("#btn-workspace-simulate-composition")
    expect(start).to_be_visible(timeout=45_000)
    start.click()
    expect(page.locator("#phase17-loop-controller")).to_have_value(generated["key"])
    page.locator("#phase17-loop-close").click()
    page.locator(f'[data-loop-controller-key="{generated["key"]}"]').click()
    expect(page.locator("#phase17-loop-controller")).to_have_value(generated["key"])
    expect(page.locator("#phase17-loop-plant")).to_be_hidden()
    page.locator("#phase17-loop-inspect").click()
    expect(page.locator("#phase17-loop-description")).to_contain_text("Tempo contínuo", timeout=45_000)
    expect(page.locator("#phase17-loop-reference")).to_be_hidden()
    page.locator("#phase17-loop-x0").fill("0,8")
    page.locator("#phase17-loop-c0").fill("0,3")
    page.locator("#phase17-loop-horizon").fill("0,04")
    page.locator("#phase17-loop-steps").fill("4")
    page.locator("#phase17-loop-simulate").click()
    expect(page.locator("#phase17-loop-result")).to_be_visible(timeout=45_000)
    oracle = _scalar_pdc_reference(0.8, 0.3, 4)
    for name in ("y", "u", "estimation_error"):
        assert _loop_samples(page, name) == pytest.approx(oracle[name], abs=5e-6, rel=0)
    browser_harness.record("phase17-composed-nonlinear-loop", {"public_card": True, "samples": 5})
