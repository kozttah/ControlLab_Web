"""Qualify the browser's TS/PDC export in the pinned external runtime."""

import base64
import hashlib
import json
from importlib.metadata import version
from pathlib import Path

import numpy as np
import pathview
import pytest
from pathview.converter import generate_python, load_registry
from scipy.integrate import solve_ivp

from scripts.browser_harness import browser_harness as browser_harness
from tests.unit.f1.test_io_ctrlab_and_pvm import _file_request
from tests.unit.f1.test_phase12_pdc_pvm_export import (
    OPT_IN,
    SCENARIO,
    independent_signals,
    sector_plant_and_controller,
)


def _request(operation, payload):
    return dict(
        _file_request(operation, payload),
        project_id="f9-browser-project",
        project_revision=0,
        request_id=f"f9-pdc-{operation}",
    )


@pytest.mark.parametrize("feedback_sign", ["negative", "positive"])
def test_browser_worker_exports_pdc_refs_for_official_pathview(browser_harness, feedback_sign):  # noqa: F811
    plant, controller = sector_plant_and_controller(feedback_sign)
    controller_id = f"{controller.id}-{feedback_sign}"
    browser_harness.page.evaluate(
        """async (dtos) => {
            for (const dto of dtos) {
                await app.client.registerObject("f9-browser-project", dto.id, dto.revision, dto, {
                    kind: dto.kind,
                    pinProject: true,
                    persistToIndexedDB: true,
                });
            }
        }""",
        [plant.to_dict(), dict(controller.to_dict(), id=controller_id)],
    )
    response = browser_harness.rpc(
        _request(
            "io.export_pvm",
            {
                **OPT_IN,
                "plant_ref": {"id": plant.id, "revision": plant.revision},
                "controller_ref": {"id": controller_id, "revision": controller.revision},
                "scenario": SCENARIO,
            },
        )
    )
    assert response["status"] == "warning", response["error"]
    assert response["assumptions"]["requires_explicit_user_execution"] is True
    assert response["assumptions"]["code_executed"] is False
    artifact = response["result"]
    raw = base64.b64decode(artifact["bytes_base64"], validate=True)
    assert len(raw) == artifact["size_bytes"]
    assert hashlib.sha256(raw).hexdigest() == artifact["sha256"]
    pvm = json.loads(raw)

    imported = browser_harness.rpc(
        _request("io.import_pvm", {"bytes_base64": artifact["bytes_base64"]})
    )
    assert imported["status"] == "warning", imported["error"]
    assert imported["result"]["pvm"] == pvm
    assert imported["result"]["code_executed"] is False
    assert imported["assumptions"]["external_pathview_verified"] is False

    tampered = {
        **pvm,
        "metadata": {**pvm["metadata"], "external_pathview_verified": True},
        "codeContext": {"code": "raise AssertionError('import must remain passive')"},
    }
    tampered_bytes = base64.b64encode(json.dumps(tampered).encode()).decode()
    imported = browser_harness.rpc(_request("io.import_pvm", {"bytes_base64": tampered_bytes}))
    assert imported["result"]["pvm"] == tampered
    assert imported["result"]["code_executed"] is False
    assert imported["assumptions"]["external_pathview_verified"] is False
    assert "UNTRUSTED_CODE_CONTEXT_IGNORED" in {w["code"] for w in imported["warnings"]}

    assert version("pathview") == "0.21.0"
    assert version("pathsim") == "0.31.0"
    registry = load_registry(Path(pathview.__file__).parent / "data/registry.json")
    for node in pvm["graph"]["nodes"]:
        assert set(node["params"]) <= set(registry["blocks"][node["type"]]["params"])
    # The only code executed here is the artifact just generated from the fixed test DTOs.
    source = generate_python(pvm, registry, source_name="f9_pdc_rpc.pvm")
    namespace = {"__name__": "f9_pdc_rpc"}
    exec(compile(source, "<F9 TS/PDC worker export>", "exec"), namespace)
    namespace["sim"].run(duration=SCENARIO["duration"], adaptive=False)
    times, measured = namespace["pdc_scope"].read()
    assert len(times) >= 490 and measured.shape == (6, len(times))
    assert times[0] == pytest.approx(0.0) and times[-1] == pytest.approx(SCENARIO["duration"])

    sign = -1 if feedback_sign == "negative" else 1
    reference = solve_ivp(
        lambda _t, x: independent_signals(x, sign)[0],
        (float(times[0]), float(times[-1])),
        SCENARIO["initial_state"],
        t_eval=times,
        method="DOP853",
        atol=1e-13,
        rtol=1e-11,
    )
    assert reference.success
    expected_signals = np.column_stack([independent_signals(x, sign)[1] for x in reference.y.T])
    errors = {
        "state": float(np.max(np.abs(measured[:2] - reference.y))),
        "control": float(np.max(np.abs(measured[2:4] - expected_signals[:2]))),
        "output": float(np.max(np.abs(measured[4:] - expected_signals[2:]))),
    }
    print(f"sign={feedback_sign}, samples={len(times)}, max_abs_errors={errors}")
    assert max(errors.values()) <= 1e-6
