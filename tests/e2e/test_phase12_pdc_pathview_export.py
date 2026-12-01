"""T-PDC-PVM-04 exercises the production download and the official editor's Run.

The external runtime only receives artifacts freshly generated from the fixed cases
below. Passive import is covered separately on CPython and Pyodide.
"""

import hashlib
import json
from importlib.metadata import version
from threading import Thread

import numpy as np
import pytest
from pathview.app import create_app, remove_session
from playwright.sync_api import expect
from werkzeug.serving import make_server

from scripts.browser_harness import ROOT
from scripts.browser_harness import browser_harness as browser_harness
from scripts.check_pathview_ui import Quiet
from tests.oracles.phase12_pdc_reference import (
    affine_mimo_equations,
    pendulum_equations,
    reference_trajectory,
)
from tests.unit.f1.test_phase12_pdc_pvm_export import sector_plant_and_controller

# Fixed before the assay. Applies to each state, actuator and output sample.
MAX_ABSOLUTE_ERROR = 1e-6
MANUAL_ASSETS = ROOT / "docs" / "manual" / "assets"


@pytest.fixture(scope="module")
def pathview_server():
    assert version("pathview") == "0.21.0"
    assert version("pathsim") == "0.31.0"
    server = make_server(
        "127.0.0.1", 0, create_app(serve_static=True), threaded=True, request_handler=Quiet
    )
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def _select_case(page, case):
    if case == "pendulum":
        # Reopen the actual teaching project in the ControlLab import interface.
        page.locator("#ctrlab-file-input").set_input_files(
            MANUAL_ASSETS / "pendulo_pdc_setor.ctrlab"
        )
        page.locator('[data-tab-id="optimization_lmi"]').click()
        page.locator("#lmi-workspace-system-select").select_option("ts-pendulum-2d#1")
        return

    plant, _ = sector_plant_and_controller()
    key = page.evaluate(
        """async (dto) => {
            const registered = await app.shell.getTypedWorkspace().registerTypedObject(dto);
            app.shell.switchTab("optimization_lmi");
            return registered.key;
        }""",
        plant.to_dict(),
    )
    page.locator("#lmi-workspace-system-select").select_option(key)


def _download_confirmed_pdc(page, case, sign, x0, duration, dt, destination):
    _select_case(page, case)
    page.locator("#lmi-template-select").select_option("ts_pdc_relaxed")
    if sign == "negative":
        editor = page.locator("#lmi-code-editor")
        text = editor.input_value()
        assert "recover K[i] = Y[i] * inv(Q)" in text
        # Negate the recovered gains and the feedback convention together.
        editor.fill(text.replace("recover K[i] = Y[i]", "recover K[i] = -Y[i]"))

    page.get_by_role("button", name="Resolver LMI", exact=True).click()
    register = page.get_by_role("button", name="Registrar Controlador no Workspace")
    expect(register).to_be_enabled(timeout=90_000)
    register.click()

    panel = page.locator("#lmi-pathview-pdc-export")
    if panel.get_attribute("open") is None:
        panel.locator("summary").press("Enter")
    preview = panel.get_by_role("button", name="Gerar prévia do .pvm")
    expect(preview).to_be_enabled(timeout=30_000)
    panel.get_by_label("Condição inicial").fill(" ".join(map(str, x0)))
    panel.get_by_label("Duração (s)").fill(str(duration))
    panel.get_by_label("Passo fixo (s)").fill(str(dt))
    preview.press("Enter")

    dialog = page.get_by_role("dialog", name="Prévia Python da regulação TS/PDC")
    expect(dialog).to_be_visible()
    with page.expect_download() as event:
        dialog.get_by_role("button", name="Baixar arquivo").press("Enter")
    event.value.save_as(destination)
    pvm = json.loads(destination.read_bytes())
    assert pvm["codeContext"]["code"] == dialog.locator("pre").inner_text()
    metadata = pvm["metadata"]
    assert metadata["requires_explicit_user_execution"] is True
    assert metadata["feedback_sign"] == sign
    assert [node["type"] for node in pvm["graph"]["nodes"]] == ["ODE", "Function", "Scope"]
    dialog.get_by_role("button", name="Fechar").click()

    # The reference takes its gains from the confirmed Workspace object.
    # Reading gains from codeContext or exported matrices could mask an exporter error.
    controller = page.evaluate(
        """ref => app.client.getObject(
            app.shell.getLqrWorkspace().getProjectId(), ref.id, ref.revision
        )""",
        metadata["controller_ref"],
    )
    assert controller["feedback_sign"] == sign
    assert controller["membership_ref"]["model_id"] == metadata["plant_ref"]["id"]
    assert controller["membership_ref"]["model_revision"] == metadata["plant_ref"]["revision"]
    return np.asarray([np.asarray(k["data"]).reshape(k["shape"]) for k in controller["K_i"]])


def _observe_pathview(browser, origin, artifact, duration, dt):
    # Use a separate origin and context for the real PathView Python runtime.
    context = browser.new_context(viewport={"width": 1340, "height": 880})
    page = context.new_page()
    sessions, starts, batches, errors = set(), [], [], []

    def record_request(request):
        if request.url.startswith(origin + "/api/"):
            session = request.headers.get("x-session-id")
            if session:
                sessions.add(session)
        if request.url == origin + "/api/stream/start":
            starts.append(request)

    def record_response(response):
        if response.url != origin + "/api/stream/poll":
            return
        assert response.ok
        for message in response.json()["messages"]:
            if message["type"] == "stream-data":
                result = json.loads(message["value"])["result"]
                scope = result.get("scopeData", {}).get("pdc_scope")
                if scope and scope.get("time"):
                    batches.append(scope)
            elif message["type"] == "error":
                errors.append(message)

    page.on("request", record_request)
    page.on("response", record_response)
    page.on("pageerror", lambda error: errors.append(str(error)))
    # Use the official input-file fallback for headless browsers.
    page.add_init_script("delete window.showOpenFilePicker;delete window.showSaveFilePicker;")

    try:
        page.goto(origin)
        page.get_by_text("New", exact=True).click()
        with page.expect_file_chooser() as chooser:
            page.get_by_role("button", name="Open/Import", exact=True).click()
        chooser.value.set_files(artifact)
        for name in ("pdc_ode", "pdc_observables", "pdc_scope"):
            expect(page.get_by_text(name, exact=True)).to_be_visible()

        simulation = page.get_by_role("button", name="Simulation", exact=True)
        simulation.click()
        expect(page.locator("#duration")).to_have_value(str(duration))
        expect(page.locator("#dt")).to_have_value(str(dt))
        # PathView 0.21.0 selects fixed stepping through the solver group.
        page.get_by_role("button", name="RK4", exact=True).click()
        simulation.click()
        page.get_by_role("button", name="Console", exact=True).click()
        run = page.get_by_role("button", name="Run", exact=True)
        expect(run).to_be_enabled(timeout=90_000)
        expect(page.get_by_text("pathsim 0.31.0 loaded successfully", exact=False)).to_be_visible()
        assert starts == [] and batches == [], "Loading and configuration must precede Run"
        run.click()
        expect(page.get_by_text("Simulation completed successfully", exact=False)).to_be_visible(
            timeout=45_000
        )
        assert len(starts) == 1
        assert not errors, errors
        assert batches, "PathView must return measured Scope data from its backend"
        return (
            np.concatenate([batch["time"] for batch in batches]),
            np.concatenate([np.asarray(batch["signals"]) for batch in batches], axis=1),
        )
    finally:
        context.close()
        for session in sessions:
            remove_session(session)


@pytest.mark.parametrize(
    ("case", "sign", "x0", "duration", "dt", "n_inputs", "equations"),
    [
        ("pendulum", "positive", (0.35, 0.0), 2.0, 0.002, 1, pendulum_equations),
        ("affine_mimo", "negative", (0.7, -0.25), 0.5, 0.001, 2, affine_mimo_equations),
    ],
    ids=["pendulum-positive", "affine-mimo-negative"],
)
def test_native_pdc_download_runs_in_official_editor(
    browser_harness,  # noqa: F811
    pathview_server,
    tmp_path,
    case,
    sign,
    x0,
    duration,
    dt,
    n_inputs,
    equations,
):
    page = browser_harness.page
    artifact = tmp_path / f"{case}.pvm"
    gains = _download_confirmed_pdc(page, case, sign, x0, duration, dt, artifact)
    times, actual = _observe_pathview(page.context.browser, pathview_server, artifact, duration, dt)
    samples = round(duration / dt) + 1
    np.testing.assert_allclose(times, np.arange(samples) * dt, rtol=0, atol=1e-12)
    expected = reference_trajectory(times, x0, gains, -1 if sign == "negative" else 1, equations)
    assert actual.shape == expected.shape == (2 + 2 * n_inputs, samples)
    delta = np.abs(actual - expected)
    errors = {
        "states": float(np.max(delta[:2])),
        "control": float(np.max(delta[2 : 2 + n_inputs])),
        "output": float(np.max(delta[2 + n_inputs :])),
    }
    assert np.all(np.isfinite(actual))
    evidence = {
        "recipe": "sector_nonlinearity",
        "case": case,
        "feedback_sign": sign,
        "initial_state": x0,
        "duration_s": duration,
        "fixed_step_s": dt,
        "samples": samples,
        "pathview": version("pathview"),
        "pathsim": version("pathsim"),
        "solver": "RK4",
        "oracle": "SciPy/DOP853",
        "absolute_tolerance": MAX_ABSOLUTE_ERROR,
        "max_absolute_error": errors,
        "download_sha256": hashlib.sha256(artifact.read_bytes()).hexdigest(),
    }
    print(json.dumps(evidence, allow_nan=False))
    browser_harness.record(f"phase12-pathview-{case}-{sign}", evidence)
    assert max(errors.values()) <= MAX_ABSOLUTE_ERROR
