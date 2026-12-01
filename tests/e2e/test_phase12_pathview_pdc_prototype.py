"""F9 qualification of an official ODE block with a fixed, test-owned TS/PDC case."""

import json
from importlib.metadata import version
from pathlib import Path

import numpy as np
import pathview
import pytest
from pathview.converter import generate_python, load_registry
from scipy.integrate import solve_ivp

INITIAL_STATE = (0.7, -0.25)
DURATION = 0.5
STEP = 0.001
ABS_ERROR_LIMIT = 1e-6

# Controlled source owned by the test. The assay accepts no external PVM or code.
CODE_CONTEXT = """def ts_pdc_rhs(x, u, t):
    a = np.array([[[-1.0, 0.3], [0.1, -0.9]], [[-0.7, 0.2], [-0.25, -1.1]]])
    b = np.array([[1.0, 0.4], [0.4, 0.9]])
    k = np.array([[0.9, 0.2], [0.25, 0.65]])
    weights = np.array([(1 + x[0]) / 2, (1 - x[0]) / 2])
    actuation = feedback_sign * ((weights @ k) @ x)
    return np.einsum("i,ijk,k->j", weights, a, x) + (weights @ b) * actuation
"""


def port(node_id, direction, index):
    return {
        "id": f"{node_id}_{direction}_{index}",
        "nodeId": node_id,
        "direction": direction,
        "index": index,
    }


def prototype_pvm(sign):
    ode = {
        "id": "pdc",
        "type": "ODE",
        "name": "pdc",
        "position": {"x": 80, "y": 80},
        "inputs": [],
        "outputs": [port("pdc", "output", i) for i in range(2)],
        "params": {"func": "ts_pdc_rhs", "initial_value": f"np.array({INITIAL_STATE!r})"},
    }
    scope = {
        "id": "scope",
        "type": "Scope",
        "name": "scope",
        "position": {"x": 300, "y": 80},
        "inputs": [port("scope", "input", i) for i in range(2)],
        "outputs": [],
        "params": {},
    }
    return {
        "version": "1.0.0",
        "metadata": {"name": "F9 TS PDC prototype"},
        "codeContext": {"code": f"feedback_sign = {sign:d}\n{CODE_CONTEXT}"},
        "graph": {
            "nodes": [ode, scope],
            "connections": [
                {
                    "id": f"state_{i}",
                    "sourceNodeId": "pdc",
                    "sourcePortIndex": i,
                    "targetNodeId": "scope",
                    "targetPortIndex": i,
                }
                for i in range(2)
            ],
        },
        "events": [],
        "simulationSettings": {
            "duration": str(DURATION),
            "dt": str(STEP),
            "solver": "RKCK54",
            "adaptive": False,
        },
    }


def reference_rhs(_time, state, sign):
    """Independent scalar equation with both plant/controller cross terms."""
    x, y = state
    h = (1 + x) / 2
    g = 1 - h
    u0, u1 = 0.9 * x + 0.2 * y, 0.25 * x + 0.65 * y
    dx = h * (-x + 0.3 * y) + g * (-0.7 * x + 0.2 * y)
    dy = h * (0.1 * x - 0.9 * y) + g * (-0.25 * x - 1.1 * y)
    dx += sign * (h * h * u0 + h * g * u1 + 0.4 * g * h * u0 + 0.4 * g * g * u1)
    dy += sign * (0.4 * h * h * u0 + 0.4 * h * g * u1 + 0.9 * g * h * u0 + 0.9 * g * g * u1)
    return dx, dy


@pytest.mark.parametrize("sign", [-1, 1], ids=["negative", "positive"])
def test_pdc_ode_via_official_pathview_and_pathsim_matches_independent_reference(sign):
    assert version("pathview") == "0.21.0"
    assert version("pathsim") == "0.31.0"
    registry = load_registry(Path(pathview.__file__).parent / "data/registry.json")

    pvm = json.loads(json.dumps(prototype_pvm(sign), allow_nan=False))
    for node in pvm["graph"]["nodes"]:
        assert set(node["params"]) <= set(registry["blocks"][node["type"]]["params"])
    source = generate_python(pvm, registry, source_name="f9_ts_pdc_prototype.pvm")
    namespace = {"__name__": "f9_ts_pdc_prototype"}
    exec(compile(source, "<F9 fixed TS/PDC prototype>", "exec"), namespace)
    namespace["sim"].run(duration=DURATION, adaptive=False)
    times, observed = namespace["scope"].read()

    assert len(times) >= 490
    assert times[0] == pytest.approx(0.0) and times[-1] == pytest.approx(DURATION)
    assert observed.shape == (2, len(times))
    sol = solve_ivp(
        reference_rhs,
        (float(times[0]), float(times[-1])),
        INITIAL_STATE,
        args=(sign,),
        t_eval=times,
        method="DOP853",
        rtol=1e-11,
        atol=1e-13,
    )
    assert sol.success
    # Confirm the trajectory really traverses the scheduling domain and both rules contribute.
    assert np.max(np.abs(sol.y[0])) < 1
    assert np.ptp((1 + sol.y[0]) / 2) > 0.02
    error = float(np.max(np.abs(observed - sol.y)))
    print(f"sign={sign:+d}, samples={len(times)}, max_abs_state_error={error:.3e}")
    assert error <= ABS_ERROR_LIMIT
