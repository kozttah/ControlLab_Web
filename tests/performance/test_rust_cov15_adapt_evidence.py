"""Strict ADAPT-02 ephemeral corpus replay and allowlisted public receipt."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import shutil

import pytest

from tests.wasm.test_rust_cov15_adapt import (
    CASES,
    COUNTS,
    assert_observed_problem,
    canonical,
    identity,
    sha,
    validate,
)


def directory():
    return Path(os.environ["CONTROLLAB_COV15_ADAPT_EVIDENCE"])


def corpus_verify(root, expected):
    assert root.is_dir() and not root.is_symlink()
    assert {p.name for p in root.iterdir()} == {c + s for c in CASES for s in (".json", ".sha256")}
    assert all(p.is_file() and not p.is_symlink() for p in root.iterdir())
    browser_versions = set()
    receipts = []
    for case in sorted(CASES):
        raw = (root / (case + ".json")).read_bytes()
        side = (root / (case + ".sha256")).read_bytes()
        assert side == sha(raw).encode() + b"\n"
        row = json.loads(raw)
        assert raw == canonical(row) + b"\n"
        assert set(row) == {
            "case",
            "payloads",
            "payload_sha256",
            "probes",
            "engine_order",
            "arms",
            "identity",
            "browser",
            "browser_kind",
        }
        assert row["identity"] == expected and row["case"] == case
        assert row["browser_kind"] == "chromium" and re.fullmatch(
            r"[0-9]+(?:\.[0-9]+){1,3}", row["browser"]
        )
        browser_versions.add(row["browser"])
        validate(row)
        arms = {}
        for mode, arm in row["arms"].items():
            arms[mode] = {}
            for label, data in arm.items():
                observed = data["solve"]["result"]

                def stage_counts(out):
                    return {
                        name: {
                            "executed_in_rust": value["executed_in_rust"],
                            "counts": {
                                k: v for k, v in value["operation_counts"].items() if k in COUNTS
                            },
                        }
                        for name, value in out["engine_provenance"]["stages"].items()
                    }

                item = {
                    "status": data["solve"]["status"],
                    "policy_status": observed["policy_status"],
                    "adaptive_status": observed["adaptive_status"],
                    "retained_nodes": observed["nodes"],
                    "actions": observed["actions"],
                    "levels": len(observed["adaptive_history"]),
                    "stages": stage_counts(observed),
                    "rollouts": [
                        {"status": r["status"], "stages": stage_counts(r["result"])}
                        for r in data["rollouts"]
                    ],
                }
                if label == "null":
                    item.update(
                        pair_guard="pair_limit",
                        proposed_pairs=observed["adaptive_resource_usage"]["pairs"],
                        retained_pairs=observed["nodes"] * observed["actions"],
                    )
                arms[mode][label] = item
        receipts.append(
            {
                "case": case,
                "raw_sha256": sha(raw),
                "sidecar_sha256": sha(side),
                "payload_sha256": row["payload_sha256"],
                "scientific_replay": "passed",
                "arms": arms,
            }
        )
    assert len(browser_versions) == 1 and len(receipts) == 8
    return {
        "schema": "cov15-adapt-public-receipt-v1",
        "identity": expected,
        "browser": next(iter(browser_versions)),
        "records": 8,
        "scientific_replay": "passed",
        "performance_evidence": False,
        "auto_changed": False,
        "cases": receipts,
    }


def test_rust_cov15_adapt_corpus():
    corpus_verify(directory(), identity())


def private_copy(tmp_path):
    expected = identity()
    target = tmp_path / "mutant"
    shutil.copytree(directory(), target)
    return target, expected


def test_rust_cov15_adapt_corpus_missing(tmp_path):
    target, expected = private_copy(tmp_path)
    (target / "mobile_null_budget.sha256").unlink()
    with pytest.raises(AssertionError):
        corpus_verify(target, expected)


def rewrite(path, row):
    raw = canonical(row) + b"\n"
    path.write_bytes(raw)
    path.with_suffix(".sha256").write_text(sha(raw) + "\n")


def test_rust_cov15_adapt_corpus_duplicate(tmp_path):
    target, expected = private_copy(tmp_path)
    # Internally valid duplicate record, replacing a different expected case.
    src = (target / "mobile_null_budget.json").read_bytes()
    path = target / "point_tensor3.json"
    path.write_bytes(src)
    path.with_suffix(".sha256").write_text(sha(src) + "\n")
    with pytest.raises(AssertionError):
        corpus_verify(target, expected)


def test_rust_cov15_adapt_corpus_tampered(tmp_path):
    target, expected = private_copy(tmp_path)
    path = target / "mobile_null_budget.json"
    original = path.read_bytes()
    path.write_bytes(original + b" ")
    with pytest.raises(AssertionError):
        corpus_verify(target, expected)
    # Rehash scientifically wrong content: neither inventory nor digest suffice.
    for mutator in (
        lambda row: row["arms"]["rust_wasm"]["null"]["solve"]["result"]["engine_provenance"][
            "stages"
        ]["adaptive_refinement"].update(executed_in_rust=False),
        lambda row: row["arms"]["rust_wasm"]["null"]["solve"]["result"]["engine_provenance"][
            "stages"
        ]["adaptive_refinement"].update(wasm_available=1),
        lambda row: row["arms"]["rust_wasm"]["null"]["rollouts"][0]["result"].update(
            initial_value=0
        ),
        lambda row: row["arms"]["rust_wasm"]["null"]["solve"]["result"][
            "adaptive_resource_usage"
        ].update(pairs=200000),
    ):
        row = json.loads(original)
        mutator(row)
        rewrite(path, row)
        with pytest.raises(AssertionError):
            corpus_verify(target, expected)
    # Restore original mobile record before testing an independently rehashed point row.
    path.write_bytes(original)
    path.with_suffix(".sha256").write_text(sha(original) + "\n")
    point = target / "point_tensor3.json"
    pristine = point.read_bytes()
    actual = json.loads(pristine)
    # Actual wire DTO already uses ECMAScript number spelling. Verify explicit
    # float/int variants of integral bounds and exact expected semantics.
    payload = actual["payloads"]["solve"]
    for arm in actual["arms"].values():
        observed = arm["solve"]["solve"]["result"]["problem"]
        assert_observed_problem(observed, payload)
        observed["states"][0]["lower"] = float(observed["states"][0]["lower"])
        assert_observed_problem(observed, payload)
    for mutant in (
        both_arm_corruption,
        both_solve_status_corruption,
        both_rollout_stop_corruption,
        lambda row: corrupt_observed_problem(row, lambda dto: dto["grid"].pop("profile")),
        lambda row: corrupt_observed_problem(row, lambda dto: dto.update(unexpected_field=0)),
        lambda row: corrupt_observed_problem(row, lambda dto: dto.update(dt=True)),
        lambda row: corrupt_observed_problem(
            row, lambda dto: dto["grid"]["points"].__setitem__(0, True)
        ),
        lambda row: corrupt_observed_problem(
            row, lambda dto: dto["options"].update(max_refinements="2")
        ),
        lambda row: corrupt_observed_problem(
            row, lambda dto: dto["options"].update(max_refinements=1)
        ),
        lambda row: corrupt_observed_problem(
            row, lambda dto: dto["options"].pop("adaptive_tolerance")
        ),
        lambda row: corrupt_observed_problem(
            row, lambda dto: dto["grid"].update(unexpected_nested=0)
        ),
        lambda row: corrupt_observed_problem(
            row, lambda dto: dto["target"].update(use_local_lqr=1)
        ),
        lambda row: [
            arm["solve"]["rollouts"][0]["result"]["times"].append(0.1)
            for arm in row["arms"].values()
        ],
        lambda row: row["arms"]["rust_wasm"]["solve"]["rollouts"][0]["result"].update(
            target_returns=1
        ),
        lambda row: row["arms"]["rust_wasm"]["solve"]["solve"]["result"]["history"][-1].update(
            bellman_residual=123.0
        ),
    ):
        row = json.loads(pristine)
        mutant(row)
        rewrite(point, row)
        with pytest.raises(AssertionError):
            corpus_verify(target, expected)


def corrupt_observed_problem(row, mutator):
    # Both motors have the same corrupted observed DTO, but the independent
    # fixture remains intact: cross-engine equality alone must not suffice.
    for arm in row["arms"].values():
        mutator(arm["solve"]["solve"]["result"]["problem"])


def both_solve_status_corruption(row):
    for arm in row["arms"].values():
        arm["solve"]["solve"]["result"]["status"] = "corruption"


def both_rollout_stop_corruption(row):
    for arm in row["arms"].values():
        for trace in arm["solve"]["rollouts"]:
            trace["status"] = "inconclusive"
            trace["result"]["stop_reason"] = "bogus_stop"


def both_arm_corruption(row):
    both_solve_status_corruption(row)
    both_rollout_stop_corruption(row)


def test_rust_cov15_adapt_corpus_pin_mismatch(tmp_path):
    target, expected = private_copy(tmp_path)
    bad = {**expected, "manifest_sha256": "0" * 64}
    with pytest.raises(AssertionError):
        corpus_verify(target, bad)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--receipt", type=Path, required=True)
    args = parser.parse_args()
    receipt = corpus_verify(directory(), identity())
    with args.receipt.open("xb") as f:
        f.write(canonical(receipt) + b"\n")


if __name__ == "__main__":
    main()
