"""Offline falsifiers for diagnostic metadata producer; not Worker evidence."""

from copy import deepcopy
import json

import pytest

from tests.performance import rust_max_gpi_lqr_metadata as pilot


def arm(side, *, mode="rust_wasm", seconds=2):
    native = mode == "rust_wasm"
    c = (
        dict.fromkeys(
            (
                "rust_rk4_rows",
                "rust_rk4_batches",
                "rust_domain_rk4_rows",
                "rust_terminal_rows",
                "rust_terminal_batches",
                "rust_actor_mlp_forward_rows",
                "rust_actor_mlp_forward_batches",
                "rust_actor_mlp_vjp_rows",
                "rust_actor_mlp_vjp_batches",
                "gn_batched_rk4_rows",
                "gn_batched_rk4_batches",
                "gn_stencil_requests",
                "gn_trial_requests",
                "gn_accepted_rows",
                "python_critic_completed_fits",
                "python_validation_completed_passes",
            ),
            10,
        )
        if native
        else {}
    )
    if native:
        c.update(gn_scalar_recheck_rows=1, python_rk4_classification_rows=2, python_cost_rows=3)
    if native and side == "B":
        c.update(
            rust_terminal_rows=5,
            rust_terminal_batches=5,
            gn_terminal_metadata_rows=5,
            gn_terminal_metadata_hit=5,
        )
    diagnostic = {"runs": [{"states": [[0.0, -0.0]], "actions": [[1.0]]}]}
    data = dict(
        weights={"actor": [1.0], "critic": [2.0]},
        weights_hash="w",
        diagnostic_hash="d",
        history=[{"gn_accepted": 1}],
        diagnostic=diagnostic,
        target_lqr={"rho": 0.1},
        validation={"mean": 0.1},
        transition_failures={},
        seed=9,
    )

    def response(stage):
        prov = dict(
            engine_requested=mode,
            engine_effective="hybrid" if native else "python",
            executed_in_rust=native,
            execution_verified=native,
            operation_counts=c,
            stages={
                "gpi": {"operation_counts": c, "executed_in_rust": native, "fallback_reason": None},
                "diagnose": {
                    "executed_in_rust": native if stage == "diagnose" else False,
                    "operation_counts": {"rust_sim_ok_rows": 1} if native else {},
                },
            },
        )
        return {
            "seconds": seconds,
            "rpc": {
                "status": "ok",
                "error": None,
                "result": {**deepcopy(data), "engine_provenance": prov},
            },
        }

    return {k: response(k) for k in ("train", "diagnose")}


def test_exact_science_and_provenance_falsifiers():
    a, b, py = arm("A"), arm("B", seconds=1), arm("A", mode="python")
    report = pilot.compare_pair(a, b, py)
    assert report["ratio"] == 2 and report["terminal_rows_saved"] == 5
    wrong_zero = deepcopy(b)
    wrong_zero["train"]["rpc"]["result"]["diagnostic"]["runs"][0]["states"][0][1] = 0.0
    with pytest.raises(AssertionError, match="Nonidentical"):
        pilot.compare_pair(a, wrong_zero, py)
    absent = deepcopy(b)
    absent["train"]["rpc"]["result"]["engine_provenance"]["stages"]["gpi"]["operation_counts"][
        "gn_batched_rk4_rows"
    ] = 0
    with pytest.raises(AssertionError):
        pilot.compare_pair(a, absent, py)
    wrong = deepcopy(b)
    wrong["train"]["rpc"]["result"]["engine_provenance"]["stages"]["gpi"]["operation_counts"][
        "rust_terminal_rows"
    ] = 10
    with pytest.raises(AssertionError):
        pilot.compare_pair(a, wrong, py)


def test_warm_threshold_never_accepts_or_promotes():
    rows = [dict(order=order, comparison={"ratio": 2}, parity_error=None) for order in pilot.ORDER]
    s = pilot.analyze(rows)
    assert s["warm_threshold_only"] and not s["acceptance_evidence"] and not s["authorizes_auto"]
    rows[0]["comparison"]["ratio"] = 0.99
    assert not pilot.analyze(rows)["warm_threshold_only"]
    rows[-1]["parity_error"] = "timeout"
    with pytest.raises(AssertionError):
        pilot.analyze(rows)


def test_launch_failure_persists_and_no_ratio(tmp_path):
    class Chromium:
        def launch(self, **kwargs):
            raise RuntimeError("launch_failure")

    class Playwright:
        chromium = Chromium()

    out = tmp_path / "failed.json"
    name, dto = pilot.point_profiles()[0]
    assert not pilot.run_profile(Playwright(), "unused", {"A": "x", "B": "y"}, name, dto, {}, out)
    record = json.loads(out.read_text())
    assert record["failure"]["diagnostic"] == "launch_failure"
    assert record["warm_pairs"] == [] and "summary" not in record
    assert not record["acceptance_evidence"]


def test_point_profiles_both_gn_and_same_selector():
    profiles = pilot.point_profiles()
    assert len(profiles) == 2
    for name, dto in profiles:
        assert name.endswith("gn-1") and dto["use_gauss_newton"]
        assert dto["test_battery"]["action_selection"] == "actor"
        assert dto["training_method"] == "gpi"


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("gn_scalar_recheck_rows", 999999),
        ("rust_actor_mlp_forward_rows", 1),
        ("gn_batched_rk4_batches", 999999),
        ("gn_batched_rk4_rows", 999999),
        ("gn_scalar_recheck_rows", 2),  # within classification but different actual work
        ("rust_actor_mlp_forward_batches", 1),
        ("rust_actor_mlp_vjp_rows", 100),
        ("rust_actor_mlp_vjp_batches", 1),
        ("rust_rk4_batches", 11),
        ("python_cost_rows", 4),
        ("python_rk4_classification_rows", 3),
        ("new_nonterminal_counter", 1),
        ("rust_gn_solver_rows", 1),
    ],
)
def test_nonterminal_work_mismatch_never_receives_ratio(key, value):
    a, b, py = arm("A"), arm("B"), arm("A", mode="python")
    b["train"]["rpc"]["result"]["engine_provenance"]["stages"]["gpi"]["operation_counts"][key] = (
        value
    )
    with pytest.raises(AssertionError):
        pilot.compare_pair(a, b, py)
