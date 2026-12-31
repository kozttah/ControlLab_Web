"""Refuse missing/incomplete E-point real Worker corpus; replay F9 scientific assertions."""

import hashlib
import json
import os
from pathlib import Path

from tests.wasm.test_rust_max_point_e import artifact_identity, PROFILES, validate

CASES = {
    f"{'matrix-refused' if (cost, terminal) == ('unit', 'quadratic') else 'positive'}-{cost}-{terminal}-{terms}"
    for cost, terminal, terms in PROFILES
} | {
    "negative-missing_domain",
    "negative-missing_terminal",
    "negative-missing_retained_vjp",
    "negative-404",
    "cancel-retry",
    "optional-unfused",
    "unsupported",
}


def test_rust_max_point_e_corpus():
    directory = Path(os.environ["CONTROLLAB_MAX11L_EVIDENCE"])
    verify_corpus(directory, artifact_identity())


def verify_corpus(directory, identity):
    assert directory.is_dir()
    assert {p.name for p in directory.iterdir()} == {
        case + suffix for case in CASES for suffix in (".json", ".sha256")
    }
    assert all(p.is_file() and not p.is_symlink() for p in directory.iterdir())
    assert {p.stem for p in directory.glob("*.json")} == CASES, (
        "Missing or unexpected real Worker evidence"
    )
    assert {p.stem for p in directory.glob("*.sha256")} == CASES
    browsers = set()
    for case in sorted(CASES):
        raw = (directory / (case + ".json")).read_bytes()
        assert (
            hashlib.sha256(raw).hexdigest() == (directory / (case + ".sha256")).read_text().strip()
        )
        row = json.loads(raw)
        assert row["case"] == case and row["identity"] == identity
        browsers.add((row["browser_kind"], row["browser"]))
        validate(row)
    assert len(browsers) == 1 and next(iter(browsers))[0] == "chromium"
    assert isinstance(next(iter(browsers))[1], str) and next(iter(browsers))[1]


def _actual(terms="RBCDE", *, fused=True, seed=0):
    # Actual native CPU RPC is a falsifier source, never real Worker evidence.
    from tests.unit.f1.test_rust_cov_point_vi_e_refit import private, run
    from tests.wasm.test_rust_max_point_e import problem_for

    p = problem_for("quadratic", "quadratic", terms)
    p["training"]["seed"] = seed
    frozen = run(p, "python", "critic")["result"]["critic_snapshot"]
    kernels = private()
    if not fused:
        kernels["rust_kernels"].pop("trajectory_adjoint")
    py = run(p, "python", "actor", weights=frozen)
    rs = run(p, "rust_wasm", "actor", kernels, frozen)
    assert py["error"] is None and rs["error"] is None
    from tests.wasm.test_rust_max_point_c import clean

    return p, frozen, clean(py["result"]), clean(rs["result"])


def test_point_e_actual_counter_mutants_refused():
    from copy import deepcopy
    import pytest
    from tests.wasm.test_rust_max_point_e import assert_e, outputs_equal

    p, frozen, py, out = _actual()
    assert_e(out, "RBCDE")
    outputs_equal(p, frozen, py, out)
    actor = out["engine_provenance"]["stages"]["actor_refine"]["operation_counts"]
    mutants = {
        "rust_e_score_rk4_rows": actor["rust_score_admitted_rk4_rows"] + 1,
        "rust_score_admitted_rk4_rows": actor["rust_score_rk4_rows"] + 1,
        "rust_e_actor_raw_vjp_rows": actor["rust_actor_mlp_raw_param_vjp_rows"] + 1,
        "python_e_rng_rows": actor["rust_e_actor_raw_vjp_rows"] - 1,
        "rust_actor_mlp_raw_param_vjp_rows": actor["rust_actor_mlp_vjp_rows"],
        "rust_domain_rk4_rows": max(
            actor["rust_score_rk4_rows"],
            actor["rust_d_rollout_rows"],
            actor["rust_c_visited_domain_rk4_rows"],
        ),
        "rust_terminal_rows": max(
            actor["rust_e_terminal_rows"],
            actor["rust_c_terminal_rows"],
            actor["rust_d_terminal_rows"],
        ),
        "rust_d_rollout_rows": actor["rust_d_retained_vjp_rows"] - 1,
    }
    for key, value in mutants.items():
        bad = deepcopy(out)
        provenance = bad["engine_provenance"]
        provenance["stages"]["actor_refine"]["operation_counts"][key] = value
        provenance["operation_counts"][key] = sum(
            s["operation_counts"].get(key, 0) for s in provenance["stages"].values()
        )
        with pytest.raises(AssertionError):
            assert_e(bad, "RBCDE")
    for value in (0, True, 1.0):
        bad = deepcopy(out)
        q = bad["engine_provenance"]
        q["operation_counts"]["rust_e_score_rk4_rows"] = q["stages"]["actor_refine"][
            "operation_counts"
        ]["rust_e_score_rk4_rows"] = value
        with pytest.raises(AssertionError):
            assert_e(bad, "RBCDE")
    bad = deepcopy(out)
    q = bad["engine_provenance"]
    q["stages"]["critic_teacher"]["operation_counts"]["rust_e_score_rk4_rows"] = q["stages"][
        "actor_refine"
    ]["operation_counts"].pop("rust_e_score_rk4_rows")
    with pytest.raises(AssertionError):
        assert_e(bad, "RBCDE")


def test_point_e_actual_integrity_mutants_refused():
    from copy import deepcopy
    import pytest
    from tests.wasm.test_rust_max_point_e import assert_e, outputs_equal

    p, frozen, py, out = _actual("E", seed=17)
    assert_e(out, "E")
    outputs_equal(p, frozen, py, out)
    for key in ("weights_hash", "diagnostic_hash", "seed"):
        bad = deepcopy(out)
        bad[key] = "0" * 64 if key != "seed" else 18
        with pytest.raises(AssertionError):
            outputs_equal(p, frozen, py, bad)
    bad = deepcopy(out)
    bad["history"][0]["critic_hash"] = "0" * 64
    with pytest.raises(AssertionError):
        outputs_equal(p, frozen, py, bad)
    bad = deepcopy(out)
    q = bad["engine_provenance"]
    q["operation_counts"]["rust_d_rollout_rows"] = q["stages"]["actor_refine"]["operation_counts"][
        "rust_d_rollout_rows"
    ] = 1
    with pytest.raises(AssertionError):
        assert_e(bad, "E")


def test_point_e_actual_unfused_and_fallback_mismatch():
    from copy import deepcopy
    import pytest
    from tests.wasm.test_rust_max_point_e import assert_e, outputs_equal

    p, frozen, py, out = _actual(fused=False, seed=17)
    assert_e(out, "RBCDE", fused=False)
    outputs_equal(p, frozen, py, out)
    with pytest.raises(AssertionError):
        assert_e(out, "RBCDE", fused=True)
    for stage in ("actor_refine", "critic_teacher"):
        bad = deepcopy(out)
        bad["engine_provenance"]["stages"][stage]["fallback_reason"] = "not_dispatched_to_wasm"
        with pytest.raises(AssertionError):
            assert_e(bad, "RBCDE", fused=False)


def test_point_e_incomplete_or_forged_evidence_refused(tmp_path):
    # Falsifiers only; zero synthetic corpus is ever accepted or emitted as real evidence.
    import pytest
    from tests.wasm.test_rust_max_point_e import canonical

    identity = {"source_sha": "1" * 40, "source_tree": "2" * 40, "manifest_sha256": "3" * 64}
    with pytest.raises(AssertionError):
        verify_corpus(tmp_path, identity)
    # Complete filename inventory but invalid sidecars must fail before replay.
    for case in CASES:
        raw = canonical({"case": case, "identity": identity}) + b"\n"
        (tmp_path / (case + ".json")).write_bytes(raw)
        (tmp_path / (case + ".sha256")).write_text("0" * 64)
    with pytest.raises(AssertionError):
        verify_corpus(tmp_path, identity)
    # Even matching sidecar bytes cannot compensate for a wrong external source.
    for case in CASES:
        raw = canonical({"case": case, "identity": {**identity, "source_sha": "4" * 40}}) + b"\n"
        (tmp_path / (case + ".json")).write_bytes(raw)
        (tmp_path / (case + ".sha256")).write_text(hashlib.sha256(raw).hexdigest())
    with pytest.raises(AssertionError):
        verify_corpus(tmp_path, identity)


# Public receipt deliberately uses a fixed allowlist. The full synthetic records
# remain on the ephemeral runner and are never copied to a published artifact.
_PUBLIC_COUNTS = {
    "rust_domain_rk4_rows",
    "rust_saved_rk4_rows",
    "rust_actor_mlp_forward_rows",
    "rust_actor_mlp_vjp_rows",
    "rust_actor_mlp_input_vjp_rows",
    "rust_actor_mlp_param_vjp_rows",
    "rust_actor_mlp_raw_param_vjp_rows",
    "rust_actor_trajectory_rows",
    "rust_terminal_rows",
    "rust_terminal_batches",
    "rust_sim_rows",
    "rust_sim_batches",
    "rust_sim_ok_rows",
    "rust_score_admitted_rk4_rows",
    "rust_score_rk4_rows",
    "rust_c_visited_domain_rk4_rows",
    "rust_c_objective_saved_rk4_rows",
    "rust_c_actor_mlp_vjp_rows",
    "rust_c_terminal_rows",
    "rust_c_objective_terminal_rows",
    "rust_d_rollout_rows",
    "rust_d_retained_vjp_rows",
    "rust_d_actor_input_vjp_rows",
    "rust_d_actor_param_vjp_rows",
    "rust_d_terminal_rows",
    "rust_d_trajectory_adjoint_rows",
    "rust_e_score_rk4_rows",
    "rust_e_actor_raw_vjp_rows",
    "rust_e_terminal_rows",
    "python_e_rng_rows",
    "python_e_return_rows",
}
_PUBLIC_STAGES = {"critic_teacher", "critic_vi", "actor_refine", "diagnose", "terminal_evaluation"}
_PUBLIC_ARMS = (
    "critic",
    "python",
    "rust_wasm",
    "auto",
    "legacy",
    "forced",
    "forged",
    "auto_retry",
    "python_reference",
    "retry",
)
_PUBLIC_ERRORS = {
    "VALIDATION_ERROR",
    "UNSUPPORTED_MODEL",
    "CANCELLED",
    "HYPOTHESIS_VIOLATED",
    "RESOURCE_LIMIT",
}
_PUBLIC_REASONS = {
    "wasm_unavailable",
    "main_method_uses_python_for_point_target",
    "not_dispatched_to_wasm",
}
_PUBLIC_STATUSES = {"success", "warning", "inconclusive", "failure"}
_PUBLIC_ENGINES = {"python", "rust_wasm", "auto", "hybrid"}


def public_arm(response):
    status = response["status"]
    assert status in _PUBLIC_STATUSES
    result = response["result"]
    view = {"status": status, "has_result": result is not None}
    if result is None:
        error = response.get("error") or {}
        code = error.get("code")
        view["error_code"] = code if code in _PUBLIC_ERRORS else "other_error"
        parameters = error.get("parameters") or {}
        reason = parameters.get("reason") if isinstance(parameters, dict) else None
        if reason in _PUBLIC_REASONS:
            view["reason"] = reason
        return view
    prov = result.get("engine_provenance")
    if prov is not None:
        for key in ("engine_requested", "engine_effective"):
            assert prov[key] in _PUBLIC_ENGINES
            view[key] = prov[key]
        stages = {}
        for name, stage in prov["stages"].items():
            assert name in _PUBLIC_STAGES
            effective = stage["engine_effective"]
            assert effective in _PUBLIC_ENGINES
            assert type(stage["executed_in_rust"]) is bool
            counts = {}
            for key in sorted(_PUBLIC_COUNTS & stage["operation_counts"].keys()):
                val = stage["operation_counts"][key]
                assert type(val) is int and val >= 0
                counts[key] = val
            stages[name] = {
                "engine_effective": effective,
                "executed_in_rust": stage["executed_in_rust"],
                "counts": counts,
            }
        view["stages"] = stages
    diag = result.get("diagnostic")
    if diag is not None:
        totals = {}
        for k in ("requested", "executed", "arrived", "windows_completed", "uninterrupted"):
            val = diag[k]
            assert type(val) is int and val >= 0
            totals[k] = val
        view["diagnostic_counts"] = totals
    return view


def public_case(row, case, raw_sha, sidecar_sha, family):
    # Case names and arm labels originate from the explicit expected roster, not
    # arbitrary RPC fields. No DTO, request IDs, hashes of weights, or arrays.
    arms = {key: public_arm(row[key]) for key in _PUBLIC_ARMS if key in row}
    if "cancel" in row:
        arms["cancelled_rust"] = public_arm(row["cancel"]["response"])
    if "unsupported" in row:
        allowed = {"C": {"CD", "CE"}, "D": {"DE", "CDE"}, "E": {"RE", "BE"}}[family]
        assert set(row["unsupported"]) == allowed
        for terms in sorted(allowed):
            for key in ("python", "forced"):
                arms[f"{terms}-{key}"] = public_arm(row["unsupported"][terms][key])
    return {
        "case": case,
        "raw_sha256": raw_sha,
        "sidecar_sha256": sidecar_sha,
        "scientific_validator": "passed",
        "arms": arms,
        "frozen_critic_checked": not case.startswith("matrix-refused-"),
    }


def public_corpus_receipt():
    """Reopen actual corpus bytes, run all science validators again, emit only safe receipt."""
    from tests.performance.test_rust_max_point_c_evidence import CASES as C_CASES
    from tests.performance.test_rust_max_point_d_evidence import CASES as D_CASES
    from tests.wasm.test_rust_max_point_c import validate as validate_c
    from tests.wasm.test_rust_max_point_d import validate as validate_d

    identity = artifact_identity()
    # artifact_identity validates each pin and all current build files; expose only
    # source/tree/manifest identity, not arbitrary fields from raw JSON.
    public_identity = {k: identity[k] for k in ("source_sha", "source_tree", "manifest_sha256")}
    assert identity["asset_count"] == 49
    families = {}
    browser_versions = set()
    for family, wp, cases, replay in (
        ("C", "D", C_CASES, validate_c),
        ("D", "H", D_CASES, validate_d),
        ("E", "L", CASES, validate),
    ):
        directory = Path(os.environ[f"CONTROLLAB_MAX11{wp}_EVIDENCE"])
        assert directory.is_dir()
        assert {p.name for p in directory.iterdir()} == {
            c + s for c in cases for s in (".json", ".sha256")
        }
        assert all(p.is_file() and not p.is_symlink() for p in directory.iterdir())
        receipts = []
        for case in sorted(cases):
            raw = (directory / (case + ".json")).read_bytes()
            side = (directory / (case + ".sha256")).read_bytes()
            sha = hashlib.sha256(raw).hexdigest()
            assert side.decode("ascii").strip() == sha
            row = json.loads(raw)
            assert row["case"] == case and row["identity"] == identity
            assert row["browser_kind"] == "chromium"
            browser_versions.add(row["browser"])
            replay(row)
            receipts.append(public_case(row, case, sha, hashlib.sha256(side).hexdigest(), family))
        families[family] = receipts
    assert len(browser_versions) == 1
    assert [len(families[x]) for x in ("C", "D", "E")] == [9, 15, 15]
    return {
        "schema": "max11kl-public-receipt-v1",
        "identity": public_identity,
        "records": 39,
        "corpus_counts": {"C": 9, "D": 15, "E": 15},
        "scientific_replay": "passed",
        "families": families,
    }


def sanitize_junit(source, target):
    """Publish only pseudonymous case IDs and classifications, not arbitrary XML text."""
    import xml.etree.ElementTree as xml

    original = xml.parse(source)
    suite = xml.Element("testsuite")
    counts = {"tests": 0, "failures": 0, "errors": 0, "skipped": 0}
    for case in original.findall(".//testcase"):
        # Do not publish original class/name (parameterized names may contain inputs).
        key = json.dumps([case.get("classname"), case.get("name")], separators=(",", ":")).encode()
        out = xml.SubElement(
            suite, "testcase", {"name": hashlib.sha256(key).hexdigest(), "classname": "case"}
        )
        counts["tests"] += 1
        for status, plural in (
            ("failure", "failures"),
            ("error", "errors"),
            ("skipped", "skipped"),
        ):
            if case.find(status) is not None:
                xml.SubElement(out, status)
                counts[plural] += 1
    suite.attrib.update({k: str(v) for k, v in counts.items()})
    xml.ElementTree(suite).write(target, encoding="utf-8", xml_declaration=True)


def test_public_receipt_drops_payload_and_junit_text(tmp_path):
    import xml.etree.ElementTree as xml

    secret = "RAW_PRIVATE_PAYLOAD_LEASE"
    data = {
        "status": "success",
        "result": {
            "weights": [secret],
            "diagnostic": {
                "requested": 1,
                "executed": 1,
                "arrived": 1,
                "windows_completed": 1,
                "uninterrupted": 1,
                "runs": [secret],
            },
            "engine_provenance": {
                "engine_requested": "rust_wasm",
                "engine_effective": "hybrid",
                "task_id": secret,
                "stages": {
                    "actor_refine": {
                        "engine_effective": "hybrid",
                        "executed_in_rust": True,
                        "operation_counts": {"rust_e_score_rk4_rows": 1, secret: 123},
                    }
                },
            },
        },
    }
    view = public_arm(data)
    assert secret not in json.dumps(view)
    assert view["stages"]["actor_refine"]["counts"] == {"rust_e_score_rk4_rows": 1}
    source = tmp_path / "raw.xml"
    target = tmp_path / "clean.xml"
    source.write_text(
        f'<testsuite><testcase classname="{secret}" name="{secret}"><failure message="{secret}">{secret}</failure><system-out>{secret}</system-out></testcase></testsuite>'
    )
    sanitize_junit(source, target)
    assert secret not in target.read_text()
    r = xml.parse(target).getroot()
    assert r.get("tests") == "1" and r.get("failures") == "1"


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--receipt", type=Path)
    parser.add_argument("--junit", type=Path, nargs=2, metavar=("RAW", "PUBLIC"))
    args = parser.parse_args()
    if args.receipt:
        # Exclusive write, only after all 39 real records validated successfully.
        receipt = public_corpus_receipt()
        with args.receipt.open("x") as handle:
            json.dump(receipt, handle, sort_keys=True)
            handle.write("\n")
    if args.junit:
        sanitize_junit(*args.junit)
