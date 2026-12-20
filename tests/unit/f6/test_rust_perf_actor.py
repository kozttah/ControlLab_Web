"""Rust actor layer and trajectory adjoints against scalar and Python references."""

import numpy as np
import pytest

from control_lab.core.meshless import MeshlessProblem
from control_lab.core.optimal_rust_contract import build_stage_execution_provenance
from control_lab.diagnostics import CancelledError, ValidationError
from control_lab.optimization.optimal_control.actor_loss_bptt import pathwise_term
from control_lab.optimization.optimal_control.actor_loss_terms import one_step_terms
from control_lab.optimization.optimal_control.actor_loss_train import (
    _build_training_rust_contexts,
    train_harmonic_vi,
)
from control_lab.optimization.optimal_control.actor_network import (
    AcceleratedActor,
    actor_forward_native,
    actor_vjp_native,
    trajectory_adjoint_native,
)
from control_lab.optimization.optimal_control.meshless_gpi import Network
from control_lab.optimization.optimal_control.meshless_model import MeshlessModel
from control_lab.optimization.optimal_control.reverse_objective import adjoint_problem_score


def _actors(n, m, hidden, check=lambda: False):
    counter = {}
    kernels = dict(
        network_forward=actor_forward_native,
        network_vjp=actor_vjp_native,
        trajectory_adjoint=trajectory_adjoint_native,
        counters=counter,
    )
    rust = AcceleratedActor(n, m, np.random.default_rng(12), hidden, kernels, check)
    py = Network(n, m, np.random.default_rng(12), True, hidden_layers=hidden)
    return py, rust, counter


def _close(a, b):
    np.testing.assert_allclose(a, b, rtol=1e-10, atol=1e-11)


@pytest.mark.parametrize("hidden", [(7,), (4, 9, 3)])
@pytest.mark.parametrize("raw", [False, True])
def test_actor_forward_and_adjoint_multichunk_with_adam(hidden, raw):
    py, rs, counters = _actors(6, 3, hidden)
    rng = np.random.default_rng(2)
    origins = rng.normal(size=(530, 6))
    cot = rng.normal(size=(530, 3))
    for a in (py, rs):
        for p in a.params[1::2]:
            p.fill(0.1)
    for _ in range(2):
        yp, ap, rp = py.forward(origins)
        yr, ar, rr = rs.forward(origins)
        _close(yp, yr)
        _close(rp, rr)
        for p, r in zip(ap, ar, strict=True):
            _close(p, r)
        gp = py.parameter_gradients(yp, ap, cot, raw=raw)
        gr = rs.parameter_gradients(yr, ar, cot, raw=raw)
        for p, r in zip(gp, gr, strict=True):
            _close(p, r)
        py.apply_gradients(gp)
        rs.apply_gradients(gr)
        for p, r in zip(py.params, rs.params, strict=True):
            _close(p, r)
    assert counters["rust_actor_mlp_forward_batches"] == 4
    assert counters["rust_actor_mlp_vjp_batches"] == 4


def _problem():
    return MeshlessProblem.from_dict(
        {
            "mode": "meshless",
            "training_method": "harmonic_vi",
            "states": [{"name": f"x{i}", "lower": -1, "upper": 1} for i in range(6)],
            "actions": [{"name": "u", "lower": -1, "upper": 2}],
            "dynamics": ["u+0.12*x1^2", *[f"-x{i}" for i in range(1, 6)]],
            "target": {"lower": [-0.2] * 6, "upper": [0.2] * 6},
            "dt": 0.2,
            "substeps": 2,
            "critic_hidden_layers": [4],
            "actor_hidden_layers": [3, 4],
            "training": {"updates": 2, "points": 96, "validation_points": 8, "batch_size": 24},
            "actor_loss": {
                "horizon": 3,
                "sigma": 0.15,
                "pretrain": {"epochs": 1, "weights": {"r": 1.0, "b": 0.4}},
                "refinement": {
                    "epochs": 2,
                    "weights": {"r": 0.4, "b": 0.2, "c": 0.2, "d": 0.3, "e": 0.1},
                },
            },
            "test_battery": {
                "initial_states": [[0.3] * 6, [-0.3] * 6],
                "arrival_timeout": 1,
                "post_contact_window": 1,
            },
        }
    )


def test_pathwise_and_one_step_branches_match_scalar_reference():
    p = _problem()
    m = MeshlessModel.from_problem(p)
    critic = Network(6, 1, np.random.default_rng(36), hidden_layers=[4])
    py, rs, counters = _actors(6, 1, (3, 4))
    for a in (py, rs):
        a.params[-1].fill(0.8)
    scalar = adjoint_problem_score(p, m, critic)
    _, _, rust_context, *_ = _build_training_rust_contexts(p, "rust_wasm")
    rust = adjoint_problem_score(p, m, critic, batched=True, rust_context=rust_context)
    states = np.zeros((4, 6))
    states[:, 0] = [0.0, 0.95, -0.75, -0.28]
    teacher = np.zeros((4, 1))
    q = np.array([1.0, 0.0, 0.0, 1.0])
    ref = one_step_terms(py, m, scalar, states, teacher, q, {"R", "B", "C"})
    got = one_step_terms(rs, m, rust, states, teacher, q, {"R", "B", "C"})
    ref["D"] = pathwise_term(p, m, py, critic, scalar, states, 3)
    got["D"] = pathwise_term(p, m, rs, critic, rust, states, 3)
    assert ref["D"].invalid == 1
    assert counters["rust_actor_trajectory_rows"] > 0
    for term in ref:
        assert got[term].invalid == ref[term].invalid
        _close(got[term].value, ref[term].value)
        for a, b in zip(got[term].gradients, ref[term].gradients, strict=True):
            _close(a, b)


def test_actor_refit_history_parity_with_same_frozen_critic():
    p = _problem()
    frozen = train_harmonic_vi(p, critic_only=True, engine="python")["critic"]
    py = train_harmonic_vi(p, critic_weights=frozen, engine="python")
    rust = train_harmonic_vi(p, critic_weights=frozen, engine="rust_wasm")
    assert rust["critic"] == py["critic"] == frozen
    counters = rust["engine_report"]["stages"]["actor_refine"]
    assert counters["rust_actor_mlp_forward_batches"] > 0
    assert counters["rust_actor_mlp_vjp_batches"] > 0
    assert counters["rust_actor_trajectory_batches"] > 0
    for key in ("weights", "biases"):
        for u, v in zip(py["actor"][key], rust["actor"][key], strict=True):
            _close(u, v)
    for left, right in zip(py["history"], rust["history"], strict=True):
        assert (left["phase"], left["iteration"], left["critic_hash"]) == (
            right["phase"],
            right["iteration"],
            right["critic_hash"],
        )
        assert left["terms"].keys() == right["terms"].keys()
        for name in left["terms"]:
            assert left["terms"][name]["invalid"] == right["terms"][name]["invalid"]
            for key in ("value", "weighted", "gradient_norm"):
                _close(left["terms"][name][key], right["terms"][name][key])
        if left["e_return_mean"] is not None:
            _close(left["e_return_mean"], right["e_return_mean"])


def test_no_native_call_counts_for_cancel_and_pre_execution_fallback():
    _, cancelled, counters = _actors(6, 1, (3,), check=lambda: True)
    with pytest.raises(CancelledError):
        cancelled.forward(np.zeros((2, 6)))
    assert not counters
    py, rs, counters = _actors(6, 1, (3,))

    def refused(*args):
        raise ValidationError("backend did not execute")

    rs.kernels["network_forward"] = refused
    _close(rs.forward(np.zeros((2, 6)))[0], py.forward(np.zeros((2, 6)))[0])
    stage = build_stage_execution_provenance(
        stage="actor_refine",
        capability="actor",
        task_id="actor-fallback",
        engine_requested="rust_wasm",
        wasm_available=True,
        operation_counts=counters,
    )
    assert stage["executed_in_rust"] is False
    assert counters == {"python_actor_mlp_forward_fallback_rows": 2}
