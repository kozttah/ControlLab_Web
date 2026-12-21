"""Coverage closure at the real Worker boundary, without stubs or default-mode credit."""

import subprocess
import sys

import numpy as np
import pytest

from tests.performance.rust_cov_python_baseline import adaptive_case, uniform_case
from tests.unit.f7 import rust_cov_route_browser as live


def grid_cases():
    for n in range(1, 6):
        yield f"uniform-{n}d", uniform_case(n)
    yield "adaptive-local-2d", adaptive_case()
    for n in (1, 3):
        problem = uniform_case(n)
        problem["grid"]["kind"] = "adaptive"
        problem["options"] = dict(max_refinements=2, adaptive_tolerance=1e-6)
        yield f"adaptive-tensor-{n}d", problem


def grid_compare(reference, candidate, adaptive):
    for key in ("nodes", "actions", "policy_status", "adaptive_status"):
        assert candidate[key] == reference[key], key
    assert candidate["residual"] == pytest.approx(reference["residual"], abs=1e-8, rel=0)
    for expected, observed in zip(
        reference["adaptive_history"], candidate["adaptive_history"], strict=True
    ):
        for key in ("level", "nodes", "cells"):
            assert observed[key] == expected[key], key
        assert observed["sampled_defect"] == pytest.approx(
            expected["sampled_defect"], abs=1e-8, rel=0
        )
    assert len(candidate["adaptive_history"]) == (3 if adaptive else 0)
    plot = reference["plot"]
    other = candidate["plot"]
    if plot is not None:
        assert plot.keys() == other.keys()
        for key in ("x", "y", "interpolation"):
            assert plot[key] == other[key]
        np.testing.assert_allclose(plot["values"], other["values"], atol=1e-8, rtol=0)
        if plot["mesh"] is not None:
            for key in ("nodes", "triangles"):
                assert plot["mesh"][key] == other["mesh"][key]
            np.testing.assert_allclose(
                plot["mesh"]["values"], other["mesh"]["values"], atol=1e-8, rtol=0
            )
    else:
        assert other is None


@pytest.mark.parametrize(
    "profile,problem",
    [pytest.param(profile, case, id=profile) for profile, case in grid_cases()],
)
def test_actual_grid_profile(browser_harness, profile, problem):
    h = browser_harness
    modes = ("python", "rust_wasm", "auto")
    off_nodes = [
        [sign * (0.34 + 0.02 * i) for i in range(len(problem["states"]))] for sign in (-1, 1)
    ]
    solves, rollout = {}, {}
    for engine in modes:
        s = live.result(live.send(h, "solve", problem, engine))
        assert s["solution_token"] and s["policy_status"] == "converged", s["stop_reason"]
        p = s["engine_provenance"]
        expected = (
            "python"
            if engine == "python"
            else "hybrid"
            if profile.startswith("adaptive")
            else "rust_wasm"
        )
        assert p["engine_requested"] == engine and p["engine_effective"] == expected, p
        assert p["executed_in_rust"] == (engine != "python"), p
        if engine != "python":
            counter = (
                "rust_howard_solves" if profile.startswith("adaptive") else "rust_transport_tables"
            )
            assert p["operation_counts"][counter] > 0
        solves[engine] = s
        rollout[engine] = []
        for x in off_nodes:
            out = live.result(
                live.send(
                    h,
                    "rollout",
                    problem,
                    engine,
                    solution_token=s["solution_token"],
                    initial_state=x,
                    horizon=0.75,
                    step=0.0625,
                )
            )
            r = out["engine_provenance"]
            assert out["actions"], (profile, x, out)
            assert r["engine_requested"] == engine
            assert r["engine_effective"] == ("hybrid" if engine == "rust_wasm" else "python"), r
            assert r["executed_in_rust"] == (engine == "rust_wasm"), r
            if engine == "rust_wasm":
                assert r["operation_counts"]["rust_sim_ok_rows"] > 0, r
            rollout[engine].append(out)
    reference = solves["python"]
    for engine in modes[1:]:
        grid_compare(reference, solves[engine], profile.startswith("adaptive"))
        for py, candidate in zip(rollout["python"], rollout[engine], strict=True):
            for key in ("actions", "stop_reason"):
                assert candidate[key] == py[key], (profile, key, py, candidate)
            for key in ("times", "states", "initial_value", "accumulated_cost"):
                np.testing.assert_allclose(candidate[key], py[key], atol=1e-8, rtol=1e-7)
    h.record(
        f"cov15-off-node-{profile}",
        {
            "input": problem,
            "initial_states": off_nodes,
            "solve": {
                name: {
                    key: result[key]
                    for key in (
                        "policy_status",
                        "adaptive_status",
                        "stop_reason",
                        "residual",
                        "plot",
                        "engine_provenance",
                    )
                }
                for name, result in solves.items()
            },
            "rollout": rollout,
        },
    )


@pytest.mark.parametrize(
    "journey",
    [
        live.test_grid_rollout_explicit_only,
        live.test_both_gpi_and_explicit_diagnose,
        live.test_point_terminal_and_refusal,
        live.test_harmonic_vi_frozen_actor_e,
        live.test_explicit_cancel_and_new_rollout_lease,
        live.test_point_meshless_terminal_train_and_diagnose,
    ],
    ids=lambda f: f.__name__.removeprefix("test_"),
)
def test_production_worker_routes(browser_harness, journey):
    journey(browser_harness)


def test_missing_binary_fails_closed_and_auto_is_honest():
    # The negative fixture serves a genuinely separate origin; Playwright's
    # synchronous launcher cannot nest it inside the positive module fixture.
    test = "tests/unit/f7/rust_cov_route_absent_browser.py"
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", test], capture_output=True, text=True
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr


@pytest.mark.parametrize("engine", ["python", "auto", "rust_wasm"])
def test_grid_budget_rejects_before_policy_or_fallback(browser_harness, engine):
    case = uniform_case(5)
    case["grid"].update(points=[101] * 5, profile="mobile")
    response = live.send(browser_harness, "prepare", case, engine)
    assert response["error"]["code"] == "RESOURCE_LIMIT", response
    assert response["error"]["parameters"]["nodes"] == 101**5
    assert response["result"] is None


def _max05_execution(arm, side, engine, problem):
    from tests.performance.rust_max_gpi_incremental import execution, result_of

    execution(arm, side, engine, problem)
    if engine != "rust_wasm":
        return
    report = result_of(arm, "train")["engine_provenance"]
    stages = report["stages"]
    gn_keys = {
        "gn_batched_rk4_rows",
        "gn_batched_rk4_batches",
        "gn_stencil_requests",
        "gn_trial_requests",
        "gn_scalar_recheck_rows",
        "gn_accepted_rows",
        "python_gn_rk4_rows",
    }
    for data in (report, result_of(arm, "diagnose")["engine_provenance"]):
        for stage, detail in data["stages"].items():
            if data is not report or stage != "gpi":
                assert not any(detail["operation_counts"].get(k, 0) for k in gn_keys)
    if side == "B" and problem["use_gauss_newton"]:
        counters = stages["gpi"]["operation_counts"]
        assert counters["gn_accepted_rows"] > 0
        assert not counters.get("python_gn_rk4_rows")
    if problem["target"].get("kind") == "point_lqr":
        inline = stages["diagnose"]
        assert inline["engine_effective"] == "python"
        assert not inline["executed_in_rust"]
        assert inline["fallback_reason"] == "not_dispatched_to_wasm"


@pytest.mark.parametrize(
    "profile",
    ("box-6d-gn-1", "box-12d-gn-0", "point-zero-gn-1", "point-quadratic-gn-1"),
)
def test_rust_max_gpi_gn_real_worker_parity_and_provenance(browser_harness, profile):
    # Keep imports local; the benchmark reuses the independent grid fixtures
    # in this module, but is not needed at collection by legacy tests.
    from tests.performance.rust_max_gpi_baseline import matrix
    from tests.performance.rust_max_gpi_incremental import (
        equal_output,
        gpi_counts,
        result_of,
    )
    from tests.performance.test_rust_cov_profiles import trial

    problem = dict(matrix())[profile]
    arms = {}
    for engine in ("python", "rust_wasm", "auto"):
        arm = trial(browser_harness, engine, problem, "meshless_train", False)
        _max05_execution(arm, "B", engine, problem)
        arms[engine] = arm
    py = arms["python"]
    for mode in ("rust_wasm", "auto"):
        equal_output(py, arms[mode])
    rust = result_of(arms["rust_wasm"], "train")
    provenance = rust["engine_provenance"]
    counts = gpi_counts(rust)
    if problem["use_gauss_newton"]:
        assert counts["gn_accepted_rows"] > 0
        assert not counts.get("python_gn_rk4_rows")
    for name, stage in provenance["stages"].items():
        if name != "gpi":
            assert not stage["operation_counts"].get("gn_batched_rk4_rows")
    if profile.startswith("point-"):
        assert rust["target_lqr"]["rho"] > 0
        inline = provenance["stages"]["diagnose"]
        assert inline["engine_effective"] == "python"
        assert not inline["executed_in_rust"]
    browser_harness.record(profile, {"input": problem, "observed": arms})


def test_rust_max_gpi_gn_frozen_paired_corpus():
    import hashlib
    import json
    from pathlib import Path
    from zipfile import ZipFile

    from tests.performance.rust_max_gpi_baseline import digest_json, matrix
    from tests.performance.rust_max_gpi_incremental import (
        analyze,
        equal_output,
    )

    corpus = Path(__file__).resolve().parents[2] / "docs/audits/evidence/FASE_13_MAX05.zip"
    fixtures = dict(matrix())
    with ZipFile(corpus) as archive:
        checks = {
            name: digest
            for digest, name in (
                line.split("  ", 1) for line in archive.read("SHA256SUMS").decode().splitlines()
            )
        }
        expected = {f"{name}.json" for name in fixtures} | {"missing-binary.json"}
        assert checks.keys() == expected
        assert sorted(archive.namelist()) == sorted(expected | {"SHA256SUMS"})
        for name, digest in checks.items():
            assert hashlib.sha256(archive.read(name)).hexdigest() == digest
        absent = json.loads(archive.read("missing-binary.json"))
        assert 404 in absent["http"]
        assert absent["forced"]["train"]["rpc"]["error"]["code"] == "UNSUPPORTED_MODEL"
        assert absent["forced"]["train"]["rpc"]["result"] is None
        _max05_execution(absent["auto"], "B", "auto", fixtures["box-6d-gn-1"])
        for profile, payload in fixtures.items():
            row = json.loads(archive.read(f"{profile}.json"))
            assert row["profile"] == profile
            assert digest_json(row["input"]) == row["input_sha256"] == digest_json(payload)
            assert row["browser"] == "158.0.8127.0"
            assert row["cpu"] == "AMD EPYC 9V74 80-Core Processor"
            assert row["platform"] == "Linux-6.18.64-x86_64-with-glibc2.41"
            assert row["cpu_count"] == 9
            assert row["viewport"] == {"width": 1100, "height": 800}
            expected_builds = {
                "A": (
                    "cfc7bfd02b2c015460fe23d9feeb6c52e3ad08b2",
                    "bb9d64f68999d9a79d199ae52f4fefa4f85d3c67",
                    "04010fbf28ae8de6ca4cfaf132fe69e1c535d238d870008a4c132c289084c438",
                    "33df41e979d1c55b35a0cd37e9b4621d89202d59109d442a25edd2b1a5054103",
                ),
                "B": (
                    "772d565a89b91e2937e9ac4e0a292b5c5bd5b9b3",
                    "a2a29ff9735496f6ed8fd72f5071d2f35a5d19c8",
                    "5925cfaaa7cd2b3bb981785777613c7cdaa9841c1f3d4138155cc0b6938c404d",
                    "4f1245fbb6e5735df53232c8285829eee4d2d6965fb3599f9a2144343ba09ead",
                ),
            }
            assert row["builds"].keys() == expected_builds.keys()
            for side, (source, tree, manifest, asset_digest) in expected_builds.items():
                build = row["builds"][side]
                assert (build["source"], build["tree"], build["manifest_sha256"]) == (
                    source,
                    tree,
                    manifest,
                )
                assets = build["assets"]
                assert len(assets) == 48 and digest_json(assets) == asset_digest
                assert assets["wasm/optimal_control_rust.wasm"] == (
                    "e14ac9a5e92bd35c1765c6b2aada70d9052bcd2cebf26e06f3561568f2acb76d"
                )
            assert row["max04_acceptance_ref"] == "59450541dff7e66c4e63488f2fb7e02e38479e83"
            assert "failure" not in row
            assert row["summary"]["memory_observed_in_all_arms"]
            assert len(row["warm_pairs"]) == 5
            for i, pair in enumerate(row["warm_pairs"], 1):
                order = ["A:rust_wasm", "B:rust_wasm", "B:python", "A:python"]
                if i % 2 == 0:
                    order.reverse()
                assert pair["ordinal"] == i and pair["order"] == order
                assert set(pair["arms"]) == set(order)
            for arms in [row["warmup"], *(p["arms"] for p in row["warm_pairs"])]:
                assert set(arms) == set(order)
                for key, arm in arms.items():
                    side, mode = key.split(":")
                    _max05_execution(arm, side, mode, payload)
            reference = row["warm_pairs"][0]["arms"]["A:python"]
            assert row["cold"].keys() == row["resources"].keys() == set(order)
            for key in order:
                side, mode = key.split(":")
                cold, witness = row["cold"][key], row["resources"][key]
                assert cold["launcher_and_init_s"] > 0
                assert cold["total_s"] > cold["launcher_and_init_s"]
                assert cold["browser"] == witness["browser"] == row["browser"]
                for probe in (cold, witness):
                    _max05_execution(probe["arm"], side, mode, payload)
                    equal_output(reference, probe["arm"])
                assert witness["samples"] >= 2 and not witness["sampler_errors"]
                assert 0 < witness["measured"]["pss_bytes"] <= witness["measured"]["rss_bytes"]
            assert row["auto_control"].keys() == {"A", "B"}
            for side, arm in row["auto_control"].items():
                _max05_execution(arm, side, "auto", payload)
                equal_output(reference, arm)
            calculated = analyze(row)
            assert calculated == {k: row["summary"][k] for k in calculated}
            assert row["summary"]["authorizes_auto"] is False

        # Test the audit's ability to deny false success without changing raw files.
        from copy import deepcopy

        profile = "point-zero-gn-1"
        point = json.loads(archive.read(f"{profile}.json"))
        arm = point["warm_pairs"][0]["arms"]["B:rust_wasm"]
        for stage, block, key, value in (
            ("gpi", "operation_counts", "gn_accepted_rows", 0),
            ("gpi", "operation_counts", "python_gn_rk4_rows", 1),
            ("diagnose", "operation_counts", "gn_trial_requests", 1),
            ("diagnose", None, "executed_in_rust", True),
        ):
            mutant = deepcopy(arm)
            target = mutant["train"]["rpc"]["result"]["engine_provenance"]["stages"][stage]
            if block is not None:
                target = target[block]
            target[key] = value
            with pytest.raises(AssertionError):
                _max05_execution(mutant, "B", "rust_wasm", fixtures[profile])
