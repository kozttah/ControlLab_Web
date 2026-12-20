"""Rust two-stage candidate evaluation preserves Python's greedy VI decisions."""

import numpy as np
import pytest

from control_lab.core.meshless import MeshlessProblem
from control_lab.optimization.optimal_control.actor_loss_train import train_harmonic_vi
from control_lab.optimization.optimal_control.rust_bridge import compose_vi_adjoint_native


def test_rust_harmonic_adjoint_has_unclipped_reference_order():
    g = np.array([0.0, 0.3, 12.0, 1e20])
    w = np.array([0.75, 0.0, 0.9, 1.0])
    w_rem = 1.0 - w
    inv = 1.0 / (1.0 + g * w_rem)
    val, x, cost = compose_vi_adjoint_native(g, w)
    np.testing.assert_array_equal(val, (w + g * w_rem) * inv)
    np.testing.assert_array_equal(x, inv**2)
    np.testing.assert_array_equal(cost, (w_rem * inv) ** 2)


@pytest.mark.parametrize("gn", [False, True])
def test_retained_candidates_match_greedy_asymmetric_box(gn):
    raw = {
        "mode": "meshless",
        "training_method": "harmonic_vi",
        "states": [{"name": f"x{i}", "lower": -1, "upper": 1} for i in range(6)],
        "actions": [{"name": "u", "lower": 2, "upper": 6}],
        "dynamics": ["u-4+0.1*x1^2", *[f"-x{i}" for i in range(1, 6)]],
        "nominal_action": [4.0],
        "target": {"lower": [-0.2] * 6, "upper": [0.2] * 6},
        "dt": 0.18,
        "substeps": 3,
        "cost": "1 + 0.2*x1^2 + 0.02*(u-4)^2",
        "use_gauss_newton": gn,
        "critic_hidden_layers": [4],
        "actor_hidden_layers": [4],
        "training": {"updates": 2, "points": 72, "validation_points": 12, "batch_size": 24},
        "test_battery": {
            "initial_states": [[0.25] * 6, [-0.25] * 6],
            "arrival_timeout": 1,
            "post_contact_window": 1,
        },
    }
    problem = MeshlessProblem.from_dict(raw)
    slow = train_harmonic_vi(problem, critic_only=True, engine="python")
    fast = train_harmonic_vi(problem, critic_only=True, engine="rust_wasm")
    counters = fast["engine_report"]["stages"]["critic_vi"]
    assert counters["rust_saved_rk4_rows"] == counters["rust_actor_vjp_rows"] > 0
    assert counters["rust_greedy_calls"] > 0
    assert counters["vjp_rejected_rows"] > 0
    assert counters["rust_vi_compose_rows"] >= counters["rust_saved_rk4_rows"]
    assert counters.get("python_scalar_fallbacks", 0) == 0
    assert counters.get("python_scalar_gn_rows", 0) == 0
    assert bool(counters.get("rust_gn_proposal_calls", 0)) is gn

    for k in ("weights", "biases"):
        for ref, got in zip(slow["critic"][k], fast["critic"][k], strict=True):
            np.testing.assert_allclose(got, ref, atol=1e-10, rtol=1e-10)
    for ref, got in zip(slow["vi_history"], fast["vi_history"], strict=True):
        for k in (
            "train_evaluations",
            "validation_evaluations",
            "train_unsupported",
            "validation_unsupported",
            "stop_reason",
        ):
            assert got.get(k) == ref.get(k)


def test_python_boundary_and_failed_gn_do_not_prove_rust_execution():
    from types import SimpleNamespace

    from control_lab.core.optimal_rust_contract import build_stage_execution_provenance
    from control_lab.diagnostics import ValidationError
    from control_lab.optimization.optimal_control.actor_loss_train import _summarize_training_engine
    from control_lab.optimization.optimal_control.harmonic_batch import BatchObjective, _proposals

    counters = {}
    model = SimpleNamespace(
        state_lower=np.array([-1.0]),
        state_upper=np.array([1.0]),
        action_lower=np.array([2.0]),
        action_upper=np.array([6.0]),
        target_lower=np.array([-0.1]),
        target_upper=np.array([0.1]),
    )

    def failed_rust(*_):
        raise ValidationError("GN unavailable")

    context = {"counters": counters, "gn_fn": failed_rust}
    batch = BatchObjective(model, None, None, None, None, None, 4, rust_context=context)

    def scalar(x, u):
        return SimpleNamespace(value=0.0, dx=np.zeros_like(x), du=np.zeros_like(u), valid=True)

    starts = np.array([[0.0], [0.05]])
    np.testing.assert_array_equal(batch.evaluate(scalar, starts, np.full((2, 1), 4.0)).value, 0)
    np.testing.assert_array_equal(
        _proposals(lambda *_: np.array([0.0]), batch, np.full((2, 1), 0.5), np.full((2, 1), 4.0)),
        np.zeros((2, 1)),
    )
    assert counters == {"python_scalar_boundary_rows": 2, "python_scalar_gn_rows": 2}
    provenance = build_stage_execution_provenance(
        stage="critic_vi",
        capability="vi",
        task_id="negative",
        engine_requested="rust_wasm",
        wasm_available=True,
        operation_counts=counters,
    )
    assert provenance["engine_effective"] == "python"
    assert provenance["executed_in_rust"] is False
    summary = _summarize_training_engine("rust_wasm", counters, {}, None, critic_only=True)
    assert summary["executed_in_rust"] is False
    assert "gauss_newton_proposal" in summary["python_retained_operations"]
