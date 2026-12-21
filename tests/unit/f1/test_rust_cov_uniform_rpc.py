"""Exercise the trusted uniform route, provenance and restricted fallback."""

from dataclasses import asdict

import pytest

from control_lab.core.optimal_control import OptimalControlProblem
from control_lab.core.rpc import dispatch
from control_lab.diagnostics import CancelledError, ResourceLimitError, ValidationError
from control_lab.optimization.optimal_control.policy import solve_policy
from control_lab.optimization.optimal_control.transport import build_transport
from tests.unit.f1.test_optimal_control_contract import problem
from tests.unit.f1.test_rust_cov_rpc import req


@pytest.fixture
def bridge():
    p = OptimalControlProblem.from_dict(problem())
    table = build_transport(p)
    solution = solve_policy(p, table)
    rows = ~table.mesh.target_mask
    calls = []

    def transport(*args, **kwargs):
        calls.append("transport")
        return {
            "picard_failures": 0,
            "indices": table.indices[rows],
            "weights": table.weights[rows],
            "costs": table.costs[rows],
            "admissible": table.admissible[rows],
            "terminal_successors": None,
        }

    def howard(*args, **kwargs):
        calls.append("howard")
        return {
            "values": solution.values,
            "policy": solution.policy,
            "status": solution.status,
            "history": [asdict(h) for h in solution.history],
            "cycle_period": solution.cycle_period,
        }

    return {"transport": transport, "howard": howard}, calls


@pytest.mark.parametrize("engine", ["auto", "rust_wasm", "python"])
def test_uniform_route_records_only_observed_successful_calls(bridge, engine):
    kernels, calls = bridge
    args = dict(problem=problem(), engine=engine)
    r = dispatch(req("prepare", **args), grid_rust_kernels=kernels)
    cap = r["result"]["engine_capabilities"]
    assert cap["supported_stages"] == ["transport", "howard"]
    assert not calls  # Preparing must not execute either kernel.
    r = dispatch(req("solve", **args), grid_rust_kernels=kernels)
    assert r["error"] is None, r["error"]
    prov = r["result"]["engine_provenance"]
    if engine == "python":
        assert calls == [] and not prov["executed_in_rust"]
    else:
        assert calls == ["transport", "howard"] and prov["executed_in_rust"]
        assert prov["operation_counts"] == {"rust_transport_tables": 1, "rust_howard_solves": 1}


def test_worker_missing_abi_strict_forced_and_auto_reports_fallback():
    kernels = {"uniform_attempted": True}
    strict = dispatch(
        req("solve", problem=problem(), engine="rust_wasm"), grid_rust_kernels=kernels
    )
    assert strict["error"]["code"] == "UNSUPPORTED_MODEL"
    auto = dispatch(req("solve", problem=problem(), engine="auto"), grid_rust_kernels=kernels)
    prov = auto["result"]["engine_provenance"]
    assert prov["fallback_reason"] == "wasm_unavailable" and not prov["executed_in_rust"]


@pytest.mark.parametrize(
    "error,code",
    [
        (ValidationError, "VALIDATION_ERROR"),
        (CancelledError, "CANCELLED"),
        (ResourceLimitError, "RESOURCE_LIMIT"),
    ],
)
def test_hard_errors_do_not_fallback_or_reach_howard(bridge, error, code):
    kernels, calls = bridge

    def bad(*args, **kwargs):
        calls.append("failure")
        raise error("adapter stopped")

    kernels["transport"] = bad
    r = dispatch(req("solve", problem=problem(), engine="auto"), grid_rust_kernels=kernels)
    assert r["error"]["code"] == code
    assert calls == ["failure"]


def test_auto_recovers_picard_only_and_forced_refuses(bridge):
    kernels, calls = bridge
    kernels["transport"] = lambda *args, **kwargs: {"picard_failures": 1}
    auto = dispatch(req("solve", problem=problem(), engine="auto"), grid_rust_kernels=kernels)
    assert auto["error"] is None, auto["error"]
    prov = auto["result"]["engine_provenance"]
    assert prov["engine_effective"] == "hybrid"
    assert prov["operation_counts"] == {"python_transport_tables": 1, "rust_howard_solves": 1}
    assert prov["fallback_reason"] == "picard_failures_1_recovered_python"
    calls.clear()
    forced = dispatch(
        req("solve", problem=problem(), engine="rust_wasm"), grid_rust_kernels=kernels
    )
    assert forced["error"]["code"] == "NUMERICAL_INCONCLUSIVE"
    assert not calls
