"""Prospective product eligibility, not native GPU/runtime qualification."""

from copy import deepcopy

import pytest

from control_lab.core.optimal_webgpu_product_admission import admit_vi_product_problem
from control_lab.core.rpc_meshless import budget
from control_lab.diagnostics import ResourceLimitError, UnsupportedModelError


def problem(profile="desktop", *, updates=2, epochs=2, mode="C", seed=42):
    return {
        "mode": "meshless",
        "profile": profile,
        "states": [{"name": f"x{i}", "lower": -0.8, "upper": 0.9} for i in range(6)],
        "actions": [{"name": f"u{i}", "lower": -0.9, "upper": 0.8} for i in range(2)],
        "dynamics": ["u0-x0/2", "u1-x1", "-x2", "x2-x3", "sin(x3)-x4", "-x5"],
        "dt": 0.15,
        "target": {"lower": [-0.1] * 6, "upper": [0.1] * 6},
        "training_method": "harmonic_vi",
        "training": {
            "points": 1536,
            "validation_points": 96,
            "batch_size": 64,
            "block_size": 5,
            "warmup": 0,
            "updates": updates,
            "seed": seed,
        },
        "critic_hidden_layers": [14, 14],
        "actor_hidden_layers": [14, 14],
        "actor_loss": {
            "pretrain": {
                "epochs": epochs,
                "weights": {
                    "c": 1,
                    "r": int(mode == "RBC"),
                    "b": int(mode == "RBC"),
                },
            },
            "refinement": {"epochs": 0},
            "horizon": 16,
        },
        "test_battery": {
            "arrival_timeout": 2,
            "post_contact_window": 1,
            "initial_states": [[0.5] * 6, [-0.5] * 6],
        },
    }


@pytest.mark.parametrize("mode,seed", [("C", 42), ("RBC", 81)])
def test_configurable_public_problem_uses_joint_budget_without_runtime_claim(mode, seed):
    raw = problem(mode=mode, seed=seed, updates=3, epochs=2)
    copy = deepcopy(raw)
    result = admit_vi_product_problem(raw)
    assert raw == copy
    assert result.mode == mode
    assert result.public_budget == budget(result.problem)
    data = result.to_dict()
    assert data["eligibility"] == "eligible"
    assert not data["runtime_available"] and data["runtime_reason"] == "gate_closed"
    assert data["graph_nodes"] < 90 and data["critic_updates"] == 3
    assert data["resource_plan"]["total_bytes"] <= 256 * 1024**2
    assert not data["resource_plan"]["device_limits_checked"]
    assert result.problem.training.seed == seed


def test_public_joint_mobile_cap_is_not_bypassed():
    with pytest.raises(ResourceLimitError) as err:
        admit_vi_product_problem(problem("mobile", updates=40, epochs=80))
    assert err.value.parameters["stage"] == "public_joint_budget"
    assert err.value.parameters["max_dynamics_evaluations"] == 4_000_000
    assert err.value.parameters["reason"] == "resource_limit"


@pytest.mark.parametrize(
    "field,value",
    [
        ("use_gauss_newton", True),
        ("actor_hidden_layers", [16, 16]),
        ("substeps", 2),
        ("dynamics", ["cos(x0)", "u1", "-x2", "-x3", "-x4", "-x5"]),
        ("dt", 2.0),
        ("cost", "1+x0*x0"),
    ],
)
def test_unsupported_profile_has_explicit_reason(field, value):
    raw = problem()
    raw[field] = value
    with pytest.raises(UnsupportedModelError) as err:
        admit_vi_product_problem(raw)
    assert err.value.parameters["reason"] == "unsupported_profile"


def test_insufficient_resources_without_raising_existing_caps():
    with pytest.raises(ResourceLimitError):
        admit_vi_product_problem(problem(), requested_cap=257 * 1024**2)
    with pytest.raises(ResourceLimitError):
        admit_vi_product_problem(problem(), requested_cap=1024)
    limits = dict(
        max_buffer_size=64 * 1024**2,
        max_storage_binding=64 * 1024**2,
        max_workgroups=65535,
        max_invocations=256,
        max_workgroup_size_x=256,
        max_storage_buffers=8,
    )
    admitted = admit_vi_product_problem(problem(), device_limits=limits)
    assert admitted.resource_plan["device_limits_checked"]
    limits["max_storage_buffers"] = 4
    with pytest.raises(ResourceLimitError) as err:
        admit_vi_product_problem(problem(), device_limits=limits)
    assert err.value.parameters["reason"] == "resource_limit"


def test_sequential_model_admits_asymmetric_mobile_only_with_source_disposal():
    raw = problem("mobile", updates=1, epochs=1, seed=97531)
    raw["states"] = [dict(name=f"x{i}", lower=-0.8, upper=0.9) for i in range(6)]
    raw["actions"] = [dict(name=f"u{i}", lower=-0.8, upper=0.9) for i in range(2)]
    raw["dynamics"] = [
        f"-0.5*x{i}+0.13*x{(i + 1) % 6}+0.2*u{i % 2}+0.08*sin(x{(i - 1) % 6})/2" for i in range(6)
    ]
    raw["target"] = dict(lower=[-0.2] * 6, upper=[0.3] * 6)
    raw["nominal_action"] = [0.15, -0.1]
    raw["dt"] = 0.125
    raw["test_battery"]["substeps"] = 1
    admitted = admit_vi_product_problem(raw)
    p = admitted.resource_plan
    assert p["graph_nodes"] == 64 and p["sequential_source_release_required"]
    assert p["source_peak_bytes"] == p["source_bytes"] + p["boundary_readback_bytes"]
    assert p["actor_peak_bytes"] == (
        p["retained_source_host_bytes"]
        + p["actor_bytes"]
        + p["handoff_bytes"]
        + p["history_bytes"]
        + p["boundary_readback_bytes"]
    )
    assert p["actor_model_and_tape_bytes"] > 0
    assert p["total_bytes"] == max(p["source_peak_bytes"], p["actor_peak_bytes"])
    assert p["total_bytes"] <= 64 * 1024**2
    assert p["total_bytes"] < p["source_bytes"] + p["actor_bytes"]
    assert admitted.public_budget["estimated_work_units"] <= 4_000_000


def test_explicit_webgpu_rpc_prepare_and_python_train_refusal():
    from control_lab.core.rpc import dispatch_rpc

    req = {
        "request_id": "r",
        "project_id": "p",
        "project_revision": 3,
        "api_version": "1.0",
        "operation": "optimal_control.meshless_webgpu_prepare",
        "payload": {"problem": problem()},
        "options": {},
        "timeout_policy": {"hard_timeout_ms": 30000},
    }
    result = dispatch_rpc(req)
    assert result["status"] == "success", result
    assert result["result"]["engine_requested"] == "webgpu"
    assert result["result"]["engine_effective"] is None
    assert not result["result"]["product_admission"]["runtime_available"]
    refusal = dispatch_rpc({**req, "operation": "optimal_control.meshless_webgpu_train"})
    assert refusal["error"]["parameters"]["reason"] == "requires_webgpu_worker"
    refusal = dispatch_rpc({**req, "payload": {"problem": problem(mode="RBC")}})
    assert refusal["error"]["parameters"]["reason"] == "unsupported_profile"
    refusal = dispatch_rpc({**req, "payload": {"problem": problem(), "engine": "python"}})
    assert refusal["error"]["code"] == "VALIDATION_ERROR"
