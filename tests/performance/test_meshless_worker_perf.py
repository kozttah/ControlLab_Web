"""Regression guards for the Phase 13 browser benchmark, not a wall-clock CI gate."""

import numpy as np

from control_lab.core.meshless import MeshlessProblem
from control_lab.optimization.optimal_control.meshless_model import MeshlessModel
from tests.performance.meshless_worker_perf import fixture


def test_reopened_benchmark_profiles_are_valid_and_input_coupled():
    for n, expected_m in ((6, 2), (12, 4), (20, 8)):
        for gn in (False, True):
            dto = fixture(n, gn, False, 2)
            problem = MeshlessProblem.from_dict(dto)
            assert problem.use_gauss_newton == gn
            assert problem.training.seed == 2 and problem.training.points == 1536
            assert problem.training.updates == 2 and problem.training.warmup == 0
            assert len(problem.states) == n and len(problem.actions) == expected_m
            assert [s for s in problem.test_battery.initial_states if any(abs(x) > 0.16 for x in s)]
            if n > 6:
                model = MeshlessModel.from_problem(problem)
                assert all(
                    sum(f"x{(i + delta) % n}" in expr.source for delta in (-1, 1, 3)) == 3
                    for i, expr in enumerate(problem.dynamics)
                )
                x = np.asarray(problem.test_battery.initial_states[0])
                off = model.transition(x, np.zeros(expected_m), stop_at_target=False)
                for direction in np.eye(expected_m) / 2:
                    on = model.transition(x, direction, stop_at_target=False)
                    assert np.count_nonzero(np.abs(on.x_next - off.x_next) > 1e-6) > 3
    full = fixture(6, True, True, 0)
    assert full["training"]["updates"] == 40


def test_incomplete_profile_is_never_a_paired_speedup():
    from tests.performance.meshless_worker_perf import summarize

    one_arm = {
        "states": 20,
        "gn": True,
        "full": False,
        "pair": 0,
        "engine": "python",
        "stages": {"critic": {"status": "success", "seconds": 20.0}},
    }
    matched_failure = {
        **one_arm,
        "engine": "rust_wasm",
        "stages": {"critic": {"status": "failure", "seconds": 0.01}},
    }
    incomplete = summarize([one_arm])["(20, True, False)"]
    assert incomplete["failed_or_unmatched"] == [
        {"pair": 0, "errors": ["missing completed engine result"]}
    ]
    failed = summarize([one_arm, matched_failure])["(20, True, False)"]
    assert failed["failed_or_unmatched"]
    assert not any("paired_speedup" in key for key in failed["measurements"])
