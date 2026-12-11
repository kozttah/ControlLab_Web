"""Exercise the public conversion, packaging, inspection and simulation boundary."""

import hashlib
import json

import numpy as np
import pytest

from control_lab import io
from control_lab.core import StateFeedbackController, StateSpace
from control_lab.io import pvm


@pytest.mark.parametrize("dt", [None, 0.125])
def test_public_pvm_conversion_packaging_and_inspection(tmp_path, dt):
    assert io.make_pvm is pvm.make_pvm
    assert io.export_pvm is pvm.export_pvm
    assert io.import_pvm is pvm.import_pvm
    assert io.extract_lti_from_pvm is pvm.extract_lti_from_pvm
    assert io.simulate_pvm_graph is pvm.simulate_pvm_graph

    plant = StateSpace([[-0.5]], [[1.0]], [[1.0]], [[0.0]], dt=dt, id="plant-facade")
    controller = StateFeedbackController([[0.2]], feedback_sign="negative", dt=dt, id="k-facade")
    scenario = {"initial_state": [0.8], "duration": 0.5, "dt": 0.125}
    options = {"name": "Frozen interface", "created_at": "2026-11-19T00:00:00Z"}
    converted = pvm.make_pvm(plant, controller, scenario, **options)
    output = tmp_path / "closed_loop.pvm"
    packed = pvm.export_pvm(plant, controller, scenario, output_path=output, **options)
    assert packed.status in {"success", "warning"}
    assert packed.data["pvm"] == converted
    reference_bytes = (
        json.dumps(converted, ensure_ascii=True, indent=2, sort_keys=True) + "\n"
    ).encode()
    assert output.read_bytes() == reference_bytes == packed.data["pvm_json"].encode()
    assert packed.data["sha256"] == hashlib.sha256(reference_bytes).hexdigest()

    loaded = pvm.load_pvm(output)
    assert loaded == converted
    inspected = pvm.import_pvm(output)
    assert inspected.status in {"success", "warning"}
    assert inspected.assumptions["code_executed"] is False

    closed_loop = pvm.extract_lti_from_pvm(loaded)
    assert closed_loop.dt == dt
    np.testing.assert_allclose(closed_loop.A, [[-0.7]], atol=1e-14, rtol=0)
