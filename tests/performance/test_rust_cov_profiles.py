"""Serialized, opt-in COV15 benchmark on the same real Worker as the short CI test."""

import hashlib
import json
import os
import platform
import sys
from pathlib import Path
from statistics import median, quantiles
from time import perf_counter

import numpy as np
import pytest

from tests.performance.meshless_worker_perf import fixture as published_meshless
from tests.unit.f7 import rust_cov_route_browser as live
from tests.wasm.test_rust_cov_worker import grid_cases, grid_compare


ENGINES = ("python", "rust_wasm")
ORDER = (ENGINES, ENGINES[::-1], ENGINES, ENGINES[::-1], ENGINES)
NUMERIC = {"rtol": 1e-7, "atol": 1e-8}
TIMING_FIELDS = {
    "training_seconds",
    "mean_decision_latency_seconds",
    "mean_actor_latency_seconds",
    "max_decision_latency_seconds",
    "engine_provenance",
}


def profile_fixture(dim, method, *, gn=False, novel=False):
    p = published_meshless(dim, gn, False, 9)
    p.update(training_method=method, actor_hidden_layers=[4], critic_hidden_layers=[4])
    if method == "gpi" and dim == 20:
        # Conventional GPI is bounded at four actions, unlike direct GPI and VI.
        p["dynamics"] = [
            expr.replace("u7", "u3").replace("u6", "u2").replace("u5", "u1").replace("u4", "u0")
            for expr in p["dynamics"]
        ]
        p["actions"] = p["actions"][:4]
        p["nominal_action"] = [0] * 4
    p["training"].update(
        points=137,
        validation_points=14,
        updates=3,
        warmup=1 if method == "gpi" else 0,
        block_size=2 if method == "gpi" else 1,
        batch_size=32,
    )
    p["test_battery"].update(arrival_timeout=1, post_contact_window=0.25)
    if method == "harmonic_vi":
        p["actor_loss"] = {
            "pretrain": {"epochs": 1, "weights": {"b": 1}},
            "refinement": {"epochs": 1, "weights": {"b": 1, "d": 0.5, "e": 0.2}},
            "horizon": 2,
        }
    else:
        p.pop("actor_loss", None)
    if novel:
        # One new nonlinear stable coupled chain with cross-actuation, not a VANT clone.
        p["dynamics"] = [
            f"-x{i}+0.22*tanh(x{(i + 1) % dim})+0.07*x{(i + 2) % dim}^2+u{i % 4}"
            for i in range(dim)
        ]
        p["cost"] = "1+0.2*x0^2+0.1*u0^2"
    return p


def compare(a, b, path=""):
    if isinstance(a, dict):
        assert isinstance(b, dict), path
        assert (a.keys() - TIMING_FIELDS) == (b.keys() - TIMING_FIELDS), path
        for key in a.keys() - TIMING_FIELDS:
            compare(a[key], b[key], f"{path}.{key}")
    elif isinstance(a, list):
        assert isinstance(b, list) and len(a) == len(b), path
        for i, (x, y) in enumerate(zip(a, b, strict=True)):
            compare(x, y, f"{path}[{i}]")
    elif isinstance(a, float):
        np.testing.assert_allclose(a, b, err_msg=path, **NUMERIC)
    else:
        assert a == b, path


def trial(h, mode, payload, method, phases):
    stages = {}

    def run(stage, **args):
        started = perf_counter()
        try:
            response = live.send(
                h,
                method if stage != "diagnose" else "meshless_diagnose",
                payload,
                mode,
                **args,
            )
        except Exception as exc:
            stages[stage] = {
                "seconds": perf_counter() - started,
                "transport_failure": repr(exc),
            }
            return None
        stages[stage] = {"seconds": perf_counter() - started, "rpc": response}
        return response.get("result")

    if not phases:
        out = run("solve" if method == "solve" else "train")
    else:
        critic = run("critic", phase="critic")
        out = (
            run("actor", phase="actor", weights=critic["critic_snapshot"])
            if critic and critic.get("critic_snapshot")
            else None
        )
    if method != "solve" and out and out.get("weights"):
        run("diagnose", weights=out["weights"])
    return stages


def effective_stages(profile):
    if profile.startswith("uniform"):
        return {
            "solve": (
                "rust_wasm",
                {"transport": ("rust_transport_tables",), "howard": ("rust_howard_solves",)},
            )
        }
    if profile.startswith("adaptive"):
        return {
            "solve": (
                "hybrid",
                {
                    "adaptive_refinement": (
                        "rust_advance_calls",
                        "rust_howard_solves",
                        "python_stencil_transport_tables",
                    )
                },
            )
        }
    sim = ("rust_sim_ok_rows",)
    if "harmonic_vi" in profile or "-vi-" in profile:
        gn = ("rust_gn_proposal_calls",) if profile.endswith("-gn") else ()
        return {
            "critic": ("hybrid", {"critic_vi": ("rust_vi_rows", "rust_greedy_calls") + gn}),
            "actor": (
                "hybrid",
                {
                    "critic_teacher": ("rust_vi_rows", "rust_greedy_calls") + gn,
                    "actor_refine": (
                        "rust_actor_mlp_vjp_rows",
                        "rust_score_rk4_rows",
                        "rust_actor_trajectory_rows",
                    ),
                    "diagnose": sim,
                },
            ),
            "diagnose": ("hybrid", {"diagnose": sim}),
        }
    main = "direct_gpi" if "direct_gpi" in profile else "gpi"
    counters = ("rust_rk4_rows", "rust_actor_mlp_vjp_rows")
    if main == "direct_gpi":
        counters += ("rust_saved_rk4_rows", "rust_actor_vjp_rows")
    return {
        "train": ("hybrid", {main: counters, "diagnose": sim}),
        "diagnose": ("hybrid", {"diagnose": sim}),
    }


def provenance_check(profile, path, arm):
    expected = effective_stages(profile)
    assert arm.keys() == expected.keys(), (arm.keys(), expected.keys())
    for key, entry in arm.items():
        assert "transport_failure" not in entry, (key, entry)
        result = live.result(entry["rpc"])
        p = result["engine_provenance"]
        assert p["engine_requested"] == path, p
        want_effective, groups = expected[key]
        if path == "python" or (
            path == "auto" and (key == "diagnose" or (key == "train" and "gpi" in profile))
        ):
            assert p["engine_effective"] == "python" and not p["executed_in_rust"], p
            assert not any(
                k.startswith("rust_") and n > 0 for k, n in p["operation_counts"].items()
            ), p
            continue
        assert p["engine_effective"] == want_effective, p
        assert p["execution_verified"] and p["executed_in_rust"], p
        if path == "auto" and key == "actor":
            # Auto keeps the VI competitor on its established route; the new
            # score and simulation stages are forced-Rust only.
            groups = {
                "critic_teacher": groups["critic_teacher"],
                "actor_refine": ("rust_actor_mlp_vjp_rows", "rust_actor_trajectory_rows"),
            }
            assert not p["operation_counts"].get("rust_score_rk4_rows"), p
            assert not p["operation_counts"].get("rust_sim_ok_rows"), p
        for stage, names in groups.items():
            actual = p["stages"][stage]["operation_counts"]
            assert all(actual.get(name, 0) > 0 for name in names), (stage, names, actual)


def check_automatic(profile, arm, reference=None):
    try:
        provenance_check(profile, "auto", arm)
        if reference is not None:
            assert arm.keys() == reference.keys()
            for stage, entry in arm.items():
                py = reference[stage]["rpc"]
                au = entry["rpc"]
                assert py["status"] == au["status"], stage
                a, b = live.result(py), live.result(au)
                if stage == "solve":
                    grid_compare(a, b, profile.startswith("adaptive"))
                elif stage == "critic":
                    compare(a["critic_snapshot"]["critic"], b["critic_snapshot"]["critic"])
                    compare(a["validation"], b["validation"], "auto validation")
                else:
                    for key in ("weights", "diagnostic"):
                        assert (key in a) == (key in b), (stage, key)
                    if "weights" in a:
                        for network in ("actor", "critic"):
                            compare(a["weights"][network], b["weights"][network], network)
                    assert a.get("diagnostic", {}).get("runs") and b.get("diagnostic", {}).get(
                        "runs"
                    )
                    compare(a["diagnostic"]["runs"], b["diagnostic"]["runs"], "auto rollout")
    except (AssertionError, KeyError, TypeError, ValueError) as exc:
        return f"{type(exc).__name__}: {exc}"
    return None


def first_difference(ref, rust, *, grid, adaptive, profile=None):
    try:
        if profile is not None:
            provenance_check(profile, "python", ref)
            provenance_check(profile, "rust_wasm", rust)
        expected = (
            {"solve"}
            if grid
            else {"critic", "actor", "diagnose"}
            if "critic" in ref
            else {"train", "diagnose"}
        )
        assert ref.keys() == rust.keys() == expected, (ref.keys(), rust.keys(), expected)
        for stage in ref:
            a = live.result(ref[stage]["rpc"])
            b = live.result(rust[stage]["rpc"])
            prov = b.get("engine_provenance", {})
            assert prov.get("execution_verified") and prov.get("executed_in_rust"), stage
            assert not a.get("engine_provenance", {}).get("executed_in_rust"), stage
            assert any(k.startswith("rust_") and v > 0 for k, v in prov["operation_counts"].items())
            if grid:
                grid_compare(a, b, adaptive)
            elif stage == "critic":
                compare(
                    a["critic_snapshot"]["critic"],
                    b["critic_snapshot"]["critic"],
                    "critic",
                )
            else:
                if stage in {"actor", "train"}:
                    assert a.get("weights") and b.get("weights"), "missing fitted weights"
                    for network in ("actor", "critic"):
                        compare(a["weights"][network], b["weights"][network], network)
                assert a.get("diagnostic", {}).get("runs"), "empty Python battery"
                assert b.get("diagnostic", {}).get("runs"), "empty Rust battery"
                compare(a["diagnostic"]["runs"], b["diagnostic"]["runs"], "runs")
    except (AssertionError, KeyError, TypeError, ValueError) as exc:
        return f"{type(exc).__name__}: {exc}"
    return None


def seconds(stages):
    if any("transport_failure" in data for data in stages.values()):
        return None
    return sum(data["seconds"] for data in stages.values())


def summary(pairs):
    if any(pair["parity_error"] is not None for pair in pairs):
        return {"promotion_evidence": False, "reason": "unpaired_or_nonparity"}
    ratios = [pair["python_s"] / pair["rust_wasm_s"] for pair in pairs]
    q1, _, q3 = quantiles(ratios, n=4, method="inclusive")
    gain = median(ratios)
    return {
        "median_paired_ratio": gain,
        "iqr": q3 - q1,
        "ratios": ratios,
        "promotion_evidence": gain >= 3,
        "objective_10x": gain >= 10,
    }


def test_paired_summary_preserves_slow_or_failed_rows():
    rows = [dict(python_s=val, rust_wasm_s=1, parity_error=None) for val in [2, 1, 3, 4, 5]]
    assert summary(rows)["median_paired_ratio"] == 3
    for row in rows:
        row["rust_wasm_s"] = 2
    assert not summary(rows)["promotion_evidence"]
    rows[0]["parity_error"] = "legitimately refused"
    assert "median_paired_ratio" not in summary(rows)


def test_structural_failure_and_timeout_never_get_speedup():
    incomplete = {"solve": {"rpc": {"error": None, "result": None}}}
    actual = first_difference(
        incomplete, incomplete, grid=True, adaptive=False, profile="uniform-1d"
    )
    assert actual.startswith("TypeError:")
    timeout = {"solve": {"seconds": 120.0, "transport_failure": "TimeoutError: example"}}
    assert seconds(timeout) is None
    assert check_automatic("uniform-1d", timeout).startswith("AssertionError:")
    row = {"python_s": 3, "rust_wasm_s": None, "parity_error": actual}
    assert not summary([row])["promotion_evidence"]


def test_evidence_persists_bad_envelope_and_transport_failure(monkeypatch, tmp_path):
    from types import SimpleNamespace

    monkeypatch.chdir(tmp_path)
    manifest = Path("web/dist/release-manifest.json")
    manifest.parent.mkdir(parents=True)
    manifest.write_text("{}")
    monkeypatch.setenv("CONTROLLAB_COV15_EVIDENCE", str(tmp_path / "raw"))
    monkeypatch.setenv("CONTROLLAB_COV15_SOURCE", "test-only")
    page = SimpleNamespace(viewport_size={"width": 390}, evaluate=lambda query: 0)
    harness = SimpleNamespace(page=page, version="test-only")

    def failed(_h, engine, _p, _op, _phases):
        if engine == "rust_wasm":
            return {"solve": {"seconds": 120, "transport_failure": "scripted timeout"}}
        return {"solve": {"seconds": 0.1, "rpc": {"error": None, "result": None}}}

    monkeypatch.setattr(sys.modules[__name__], "trial", failed)
    test_collect_paired_profile(harness, "uniform-test-only", {}, "solve", False)
    raw = json.loads((tmp_path / "raw/uniform-test-only.json").read_bytes())
    assert len(raw["warm_pairs"]) == 5
    for row in raw["warm_pairs"]:
        assert row["arms"]["python"]["solve"]["rpc"] == {"error": None, "result": None}
        assert row["arms"]["rust_wasm"]["solve"]["transport_failure"] == "scripted timeout"
        assert row["rust_wasm_s"] is None and row["parity_error"] != "analysis_pending"
    assert raw["automatic_error"] and not raw["summary"]["promotion_evidence"]


def matrix():
    for key, payload in grid_cases():
        yield key, payload, "solve", False
    for dim in (6, 12, 20):
        for method in ("gpi", "direct_gpi", "harmonic_vi"):
            yield (
                f"{dim}d-{method}",
                profile_fixture(dim, method),
                "meshless_train",
                method == "harmonic_vi",
            )
    for dim in (6, 12, 20):
        for method in ("gpi", "harmonic_vi"):
            yield (
                f"{dim}d-{method}-gn",
                profile_fixture(dim, method, gn=True),
                "meshless_train",
                method == "harmonic_vi",
            )
    yield (
        "12d-new-quadratic-vi-gn",
        profile_fixture(12, "harmonic_vi", gn=True, novel=True),
        "meshless_train",
        True,
    )


def selected_matrix():
    rows = list(matrix())
    if not os.getenv("CONTROLLAB_COV15_EVIDENCE"):
        rows = [row for row in rows if row[0] in {"uniform-1d", "6d-harmonic_vi"}]
    return [pytest.param(*row, id=row[0]) for row in rows]


@pytest.mark.parametrize("key,payload,operation,phases", selected_matrix())
def test_collect_paired_profile(browser_harness, key, payload, operation, phases):
    output = os.getenv("CONTROLLAB_COV15_EVIDENCE")
    if not output:
        # Keep the normal gate functional without timing assertions on shared CI.
        pair = {e: trial(browser_harness, e, payload, operation, phases) for e in ENGINES}
        assert (
            first_difference(
                pair["python"],
                pair["rust_wasm"],
                grid=operation == "solve",
                adaptive=False,
                profile=key,
            )
            is None
        )
        assert (
            check_automatic(
                key, trial(browser_harness, "auto", payload, operation, phases), pair["python"]
            )
            is None
        )
        return

    # Race-free and reproducible: run this opt-in command without xdist.
    dest = Path(output)
    dest.mkdir(parents=True, exist_ok=True)
    h = browser_harness
    data = {
        "profile": key,
        "input": payload,
        "source_sha": os.environ["CONTROLLAB_COV15_SOURCE"],
        "manifest_sha256": hashlib.sha256(
            Path("web/dist/release-manifest.json").read_bytes()
        ).hexdigest(),
        "host": platform.platform(),
        "logical_cpus": os.cpu_count(),
        "worker_init_ms": h.page.evaluate("() => f9InitMs"),
        "tolerances": NUMERIC,
        "processor": platform.processor(),
        "browser": h.version,
        "browser_kind": os.getenv("CONTROLLAB_BROWSER", "chromium"),
        "viewport": h.page.viewport_size,
        "cold": {},
        "warm_pairs": [],
    }
    path = dest / f"{key}.json"

    def save():
        path.write_text(json.dumps(data, indent=2, allow_nan=False, ensure_ascii=False) + "\n")

    def collect(engine):
        try:
            return trial(h, engine, payload, operation, phases)
        except Exception as exc:
            return {"unexpected": {"seconds": None, "transport_failure": repr(exc)}}

    # Initial full workload is recorded separately for each engine; browser/Pyodide init
    # precedes it, so this is profile-cold, not process cold.
    for engine in ENGINES:
        data["cold"][engine] = collect(engine)
        save()
    for ordinal, order in enumerate(ORDER, 1):
        out = {e: collect(e) for e in order}
        row = {
            "ordinal": ordinal,
            "order": order,
            "arms": out,
            "parity_error": "analysis_pending",
            **{f"{e}_s": seconds(arm) for e, arm in out.items()},
        }
        data["warm_pairs"].append(row)
        save()
        row["parity_error"] = first_difference(
            out["python"],
            out["rust_wasm"],
            grid=operation == "solve",
            adaptive=key.startswith("adaptive"),
            profile=key,
        )
        save()
    data["automatic"] = collect("auto")
    save()
    data["automatic_error"] = check_automatic(
        key, data["automatic"], data["warm_pairs"][0]["arms"]["python"]
    )
    data["summary"] = summary(data["warm_pairs"])
    save()


def test_rust_max_gpi_gn_baseline_artifacts():
    from copy import deepcopy
    import zipfile

    from tests.performance.rust_max_gpi_baseline import SOURCE, difference, digest_json, matrix

    bundle = Path("docs/audits/evidence/FASE_13_MAX01.zip")
    expected_profiles = dict(matrix())
    assert len(expected_profiles) == 10
    names = {"SHA256SUMS", *(f"{name}.json" for name in expected_profiles)}
    with zipfile.ZipFile(bundle) as archive:
        assert len(archive.namelist()) == len(names) and set(archive.namelist()) == names
        files = {name: archive.read(name) for name in names}
    lines = files["SHA256SUMS"].decode().splitlines()
    listed = dict(line.split()[::-1] for line in lines)
    assert len(lines) == len(listed) == len(expected_profiles)
    assert set(listed) == {f"{name}.json" for name in expected_profiles}
    for name, dto in expected_profiles.items():
        filename = f"{name}.json"
        raw = files[filename]
        assert hashlib.sha256(raw).hexdigest() == listed[filename], name
        record = json.loads(raw)
        assert record["profile"] == name and record["source"] == SOURCE
        assert digest_json(record["input"]) == record["input_sha256"] == digest_json(dto)
        assert (
            record["manifest_sha256"]
            == "e9a65ee85ec66cde3ea25043e5c45e5f7e3ca5376f868a9fe32f2ed575b7f838"
        )
        assert record["tree"] == "89da7c3e39aa1da95819f0b5e0d3a9b1d5bcd5a4"
        assert record["browser"] == "158.0.8127.0"
        assert record["platform"] == "Linux-6.18.64-x86_64-with-glibc2.41"
        assert record["cpu"] == "AMD EPYC 9V74 80-Core Processor" and record["cpu_count"] == 9
        assert record["viewport"] == {"width": 1100, "height": 800}
        assert "harness_error" not in record
        assert set(record["cold"]) == set(ENGINES)
        for mode, row in record["cold"].items():
            assert row["browser"] == record["browser"]
            assert "harness_error" not in row and "error" not in row
            assert 0 < row["startup_s"] < row["total_s"]
            assert (
                row["arm"]["train"]["rpc"]["result"]["engine_provenance"]["engine_requested"]
                == mode
            )
        assert (
            difference(
                name,
                dto["use_gauss_newton"],
                {mode: row["arm"] for mode, row in record["cold"].items()},
            )
            is None
        )
        results = record["warm_pairs"]
        assert len(results) == len(ORDER) == 5
        for index, (order, row) in enumerate(zip(ORDER, results, strict=True), 1):
            assert row["ordinal"] == index and row["order"] == list(order)
            assert "harness_error" not in row and "error" not in row
            assert set(row["arms"]) == set(ENGINES) and row["parity_error"] is None
            assert difference(name, dto["use_gauss_newton"], row["arms"]) is None
            for mode in ENGINES:
                arm = row["arms"][mode]
                assert "harness_error" not in arm and "error" not in arm
                assert all(
                    stage.get("rpc", {}).get("error") is None
                    and "transport_failure" not in stage
                    and "harness_error" not in stage
                    for stage in arm.values()
                )
                assert row[f"{mode}_s"] == seconds(arm) > 0
        assert record["summary"] == summary(results)
        if name.startswith("point-"):
            for counter in ("rust_actor_mlp_forward_rows", "rust_actor_mlp_vjp_rows"):
                forge = deepcopy(results[0]["arms"])
                provenance = forge["rust_wasm"]["train"]["rpc"]["result"]["engine_provenance"]
                provenance["stages"]["gpi"]["operation_counts"].pop(counter)
                err = difference(name, dto["use_gauss_newton"], forge)
                assert err is not None and counter in err
