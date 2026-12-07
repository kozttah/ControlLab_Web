"""Official converter parity for a Phase 17 UI download with known synthetic input."""

import json
from importlib.metadata import version
from pathlib import Path

import numpy as np
import pathview
from pathsim import Connection
from pathsim.blocks import Scope
from pathview.converter import generate_python, load_registry, sanitize_name
from playwright.sync_api import expect
from scipy.linalg import expm

from control_lab.core import DynamicController, StateSpace
from scripts.gatecd_browser import mount_ui


def test_phase17_exact_workspace_export_to_official_pathview(browser_harness, tmp_path):
    page = mount_ui(browser_harness, "phase17-pathview-export", {"width": 390, "height": 844})
    plant = StateSpace([[-1]], [[1]], [[1]], [[0]], id="phase17-export-plant", revision=1)
    controller = DynamicController([[0]], [[1]], [[1]], [[2]], initial_state=[4],
                                   feedback_sign="negative", interconnection_scheme="error_feedback",
                                   id="phase17-export-ctrl", revision=2)
    for item in (plant, controller):
        page.evaluate(
            """dto => app.shell.getTypedWorkspace().registerTypedObject(dto, {persistToIndexedDB:true})""",
            item.to_dict(),
        )
    page.locator("#btn-workspace-loop").click()
    page.locator("#phase17-loop-controller").select_option("phase17-export-ctrl#2")
    page.locator("#phase17-loop-plant").select_option("phase17-export-plant#1")
    page.locator("#phase17-loop-inspect").click()
    button = page.locator("#phase17-loop-export")
    expect(button).to_be_visible(timeout=45_000)
    page.locator("#phase17-loop-x0").fill("0.2")
    page.locator("#phase17-loop-c0").fill("0.35")
    page.locator("#phase17-loop-reference").fill("1.8")
    page.locator("#phase17-loop-horizon").fill("1")
    page.locator("#phase17-loop-steps").fill("100")
    with page.expect_download(timeout=45_000) as download:
        button.click()
    downloaded = tmp_path / "phase17.pvm"
    download.value.save_as(downloaded)
    doc = json.loads(downloaded.read_bytes())
    assert doc["metadata"]["plant_ref"] == {"id": plant.id, "revision": plant.revision}
    assert doc["metadata"]["controller_ref"] == {"id": controller.id, "revision": controller.revision}
    assert version("pathview") == "0.21.0" and version("pathsim") == "0.31.0"
    registry = load_registry(Path(pathview.__file__).parent / "data/registry.json")
    assert all(set(node["params"]) <= set(registry["blocks"][node["type"]]["params"])
               for node in doc["graph"]["nodes"])
    # Only the official conversion of this test's known synthetic UI export runs.
    source = generate_python(doc, registry, source_name="phase17-known-browser-export.pvm")
    ns = {"__name__": "f9_phase17_known_browser_export"}
    exec(compile(source, "<F9 known Phase17 UI download>", "exec"), ns)
    nodes = {node["id"]: node for node in doc["graph"]["nodes"]}
    sim = ns["sim"]
    y_scope = ns[sanitize_name(nodes["scope_y"]["name"])]
    u_scope = Scope()
    sim.add_block(u_scope)
    edge = next(e for e in doc["graph"]["connections"] if e["targetNodeId"] == "plant_ss")
    src = ns[sanitize_name(nodes[edge["sourceNodeId"]]["name"])]
    sim.add_connection(Connection(src[edge["sourcePortIndex"]], u_scope[0]))
    assert sim.dt == 0.01
    assert doc["simulationSettings"]["solver"] == "RK4"
    sim.run(float(doc["simulationSettings"]["duration"]), adaptive=doc["simulationSettings"]["adaptive"])
    t, y = y_scope.read()
    tu, u = u_scope.read()
    np.testing.assert_array_equal(t, tu)
    np.testing.assert_allclose(t, np.linspace(0, 1, 101), atol=1e-14, rtol=0)
    # Derive independently from xdot=-x+u, zdot=1.8-x and u=z+2(1.8-x).
    a = np.array([[-3., 1.], [-1., 0.]])
    equilibrium = np.array([1.8, 1.8])
    x0 = np.array([.2, .35])
    states = np.array([equilibrium + expm(a * ti) @ (x0 - equilibrium) for ti in t])
    expected_u = states[:, 1] + 2 * (1.8 - states[:, 0])
    err_y = float(np.max(np.abs(y.ravel() - states[:, 0])))
    err_u = float(np.max(np.abs(u.ravel() - expected_u)))
    assert err_y < 1e-7 and err_u < 1e-7, (err_y, err_u)
    browser_harness.record("phase17-pathview-export", {"samples": len(t), "max_error_y": err_y, "max_error_u": err_u})
