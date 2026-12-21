"""Real 404 at an independent local origin, without asset-cache interference."""

import importlib

import pytest

from tests.unit.f6.test_optimal_control_transport import problem

from tests.unit.f7.rust_cov_route_browser import result, send


@pytest.fixture(scope="module")
def missing_wasm():
    module = importlib.import_module("scripts.browser_harness")
    original = module.ReleaseHandler
    hits = []

    class NoWasm(original):
        def do_GET(self):
            if self.path.split("?")[0].endswith("/wasm/optimal_control_rust.wasm"):
                hits.append(self.path)
                return self.send_error(404)
            return super().do_GET()

    module.ReleaseHandler = NoWasm
    try:
        for harness in module.browser_harness.__wrapped__():
            yield harness, hits
    finally:
        module.ReleaseHandler = original


def test_explicit_sim_404_and_auto_python(missing_wasm):
    h, hits = missing_wasm
    p = problem().to_dict()
    s = result(send(h, "solve", p, "python"))
    args = dict(solution_token=s["solution_token"], initial_state=[0.25], horizon=1, step=0.0625)
    forced = send(h, "rollout", p, **args)
    assert hits and forced["error"]["code"] == "UNSUPPORTED_MODEL", forced
    assert forced["error"]["parameters"]["reason"] == "wasm_unavailable"
    auto = result(send(h, "rollout", p, "auto", **args))
    assert auto["engine_provenance"]["engine_effective"] == "python"
    assert auto["engine_provenance"]["executed_in_rust"] is False
