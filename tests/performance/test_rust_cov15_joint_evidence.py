"""Private JOINT04 corpus inventory and independent matrix replay.

No synthetic fixture is accepted as successful Worker evidence.
"""

import argparse
from copy import deepcopy
import json
import os
from pathlib import Path
import re

import pytest

from tests.wasm.test_rust_cov15_joint import CASES, canonical, identity, sha, validate_row
from tests.oracles.test_rust_cov15_joint_oracle import (
    C_PAIRS,
    D_EXTRA,
    D_PAIRS,
    E_KEYS,
    MLP,
    PHYSICAL,
)


def directory():
    return Path(os.environ["CONTROLLAB_COV15_JOINT_EVIDENCE"])


def inventory(root, expected):
    assert root.is_dir() and not root.is_symlink()
    assert {f.name for f in root.iterdir()} == {
        c + s for c in CASES for s in (".json", ".sha256")
    }, "roster mismatch"
    assert all(f.is_file() and not f.is_symlink() for f in root.iterdir())
    browser_versions = set()
    ids = set()
    digests = set()
    request_ids = set()
    rows = []
    for case in sorted(CASES):
        raw = (root / (case + ".json")).read_bytes()
        side = (root / (case + ".sha256")).read_bytes()
        digest = sha(raw)
        assert side == digest.encode() + b"\n", "sidecar mismatch"
        row = json.loads(raw)
        assert raw == canonical(row) + b"\n", "noncanonical raw"
        assert set(row) == {
            "case",
            "identity",
            "browser",
            "browser_kind",
            "rpc",
            "faults",
            "cancel",
        }
        assert row["case"] == case and row["case"] not in ids, "duplicate or wrong case"
        assert row["identity"] == expected, "pin mismatch"
        assert digest not in digests, "duplicate raw hash"
        assert row["browser_kind"] == "chromium" and re.fullmatch(
            r"[0-9]+(?:\.[0-9]+){1,3}", row["browser"]
        )
        ids.add(case)
        digests.add(digest)
        browser_versions.add(row["browser"])
        assert isinstance(row["rpc"], list) and row["rpc"] and isinstance(row["faults"], list)
        rows.append((row, digest, sha(side)))
    assert len(rows) == 179 and len(browser_versions) == 1
    # A raw RPC request ID can appear only once across the entire actual corpus,
    # not merely once per case. This rejects relabelled replayed actual records.
    for row, _, _ in rows:
        for rpc in row["rpc"]:
            request_id = rpc["request"].get("request_id")
            assert type(request_id) is str and request_id, "missing request identity"
            assert request_id not in request_ids, "duplicate request identity"
            request_ids.add(request_id)
    return rows, next(iter(browser_versions))


COUNTERS = (
    PHYSICAL
    | MLP
    | set(C_PAIRS)
    | set(D_PAIRS)
    | D_EXTRA
    | E_KEYS
    | {
        "rust_sim_batches",
        "rust_sim_rows",
        "rust_sim_ok_rows",
        "python_vi_iterations",
        "python_diagnose_runs",
        "bridge_copy_bytes",
        "bridge_measured_us",
        "bridge_retained_rk4_rows",
        "bridge_retained_vjp_rows",
        "bridge_rk4_rows",
        "bridge_vjp_rows",
        "bridge_forward_rows",
        "bridge_networkVjp_rows",
    }
)
STAGES = {"critic_vi", "critic_teacher", "actor_refine", "diagnose", "terminal_evaluation"}


def public_stage(stage):
    counts = stage["operation_counts"]
    out = {
        "engine_requested": stage["engine_requested"],
        "engine_effective": stage["engine_effective"],
        "executed_in_rust": stage["executed_in_rust"],
        "wasm_available": stage["wasm_available"],
        "mixed_path": stage["mixed_path"],
        "counts": {k: counts[k] for k in sorted(COUNTERS & set(counts))},
    }
    assert out["engine_requested"] in {"python", "rust_wasm", "auto"}
    assert out["engine_effective"] in {"python", "rust_wasm", "hybrid"}
    assert all(type(out[k]) is bool for k in ("executed_in_rust", "wasm_available", "mixed_path"))
    assert all(type(v) is int and v >= 0 for v in out["counts"].values())
    return out


def public_rpc(record):
    req, res = record["request"], record["response"]
    assert req["operation"] in {
        "optimal_control.meshless_prepare",
        "optimal_control.meshless_train",
    }
    assert res["status"] in {"success", "warning", "failure"}
    out = {
        "operation": req["operation"],
        "status": res["status"],
        "payload_sha256": sha(canonical(req["payload"])),
        "result_present": res["result"] is not None,
    }
    if res["error"] is not None:
        code = res["error"]["code"]
        assert code in {"VALIDATION_ERROR", "UNSUPPORTED_MODEL", "CANCELLED"}
        out["error_code"] = code
    if isinstance(res["result"], dict) and "engine_provenance" in res["result"]:
        p = res["result"]["engine_provenance"]
        assert set(p["stages"]) <= STAGES
        proof = public_stage(p)
        assert type(p["execution_verified"]) is bool
        proof["execution_verified"] = p["execution_verified"]
        proof["stages"] = {key: public_stage(stage) for key, stage in p["stages"].items()}
        out["provenance"] = proof
    return out


def verify_corpus(root, expected):
    rows, browser = inventory(root, expected)
    receipts = []
    for row, digest, side in rows:
        validate_row(row)
        # Only fixed case IDs and hashes from validated records; no raw DTO,
        # solution, policy, request ID, or arbitrary error/log strings.
        receipts.append(
            {
                "case": row["case"],
                "raw_sha256": digest,
                "sidecar_sha256": side,
                "scientific_replay": "passed",
                "rpc_count": len(row["rpc"]),
                "payload_sha256": [sha(canonical(x["request"]["payload"])) for x in row["rpc"]],
                "observations": [public_rpc(x) for x in row["rpc"]],
                "fault_groups": len(row["faults"]),
                "fault_hits": sum(len(group["hits"]) for group in row["faults"]),
                "cancellation": row["cancel"],
            }
        )
    return {
        "schema": "cov15-joint04-public-receipt-v1",
        "identity": expected,
        "browser": browser,
        "records": 179,
        "scientific_replay": "passed",
        "performance_evidence": False,
        "auto_changed": False,
        "cases": receipts,
    }


def test_rust_cov15_joint_corpus():
    verify_corpus(directory(), identity())


# Synthetic headers below are used ONLY for negative inventory/parser tests;
# their intentionally invalid RPCs cannot pass independent science validation.
def invalid_inventory(tmp_path):
    fixture = tmp_path / "invalid"
    fixture.mkdir(parents=True)
    expected = {"source_sha": "1" * 40, "source_tree": "2" * 40, "manifest_sha256": "3" * 64}
    for case in CASES:
        write(
            fixture,
            case,
            {
                "case": case,
                "identity": expected,
                "browser": "1.2.3",
                "browser_kind": "chromium",
                "rpc": [{"request": {"request_id": "negative-" + case}, "response": {}}],
                "faults": [],
                "cancel": None,
            },
        )
    return fixture, expected


def write(root, case, row):
    raw = canonical(row) + b"\n"
    (root / (case + ".json")).write_bytes(raw)
    (root / (case + ".sha256")).write_text(sha(raw) + "\n")


def test_rust_cov15_joint_corpus_missing(tmp_path):
    root, expected = invalid_inventory(tmp_path)
    (root / "critic_only.sha256").unlink()
    with pytest.raises(AssertionError, match="roster mismatch"):
        inventory(root, expected)


def test_rust_cov15_joint_corpus_duplicate(tmp_path):
    root, expected = invalid_inventory(tmp_path)
    row = json.loads((root / "enum_diagnostic.json").read_bytes())
    write(root, "critic_only", row)
    with pytest.raises(AssertionError, match="duplicate or wrong case"):
        inventory(root, expected)
    root2, expected2 = invalid_inventory(tmp_path / "request-ids")
    bad = json.loads((root2 / "critic_only.json").read_bytes())
    bad["rpc"][0]["request"]["request_id"] = "negative-enum_diagnostic"
    write(root2, "critic_only", bad)
    with pytest.raises(AssertionError, match="duplicate request identity"):
        inventory(root2, expected2)


def test_rust_cov15_joint_corpus_tampered(tmp_path):
    root, expected = invalid_inventory(tmp_path)
    p = root / "critic_only.json"
    p.write_bytes(p.read_bytes() + b" ")
    with pytest.raises(AssertionError, match="sidecar mismatch"):
        inventory(root, expected)
    # In the final real gate, mutate a genuine positive record after rehashing;
    # a structural digest cannot replace scientific replay.
    if os.environ.get("CONTROLLAB_COV15_JOINT_EVIDENCE"):
        _, actual_identity = directory(), identity()
        records, _ = inventory(directory(), actual_identity)
        real = next(
            row for row, _, _ in records if row["case"] == "matrix-joint-actor-quadratic-zero-RBCDE"
        )
        for corrupt in (
            lambda r: r["rpc"][-1]["response"].update(status="failure"),
            lambda r: r["rpc"][-1]["response"]["result"]["engine_provenance"]["stages"][
                "actor_refine"
            ].update(executed_in_rust=False),
            lambda r: r["rpc"][-1]["response"]["result"]["weights"]["critic"]["weights"][0][
                0
            ].__setitem__(0, 123.0),
            lambda r: r["rpc"][-1]["request"]["payload"]["problem"]["training"].pop("seed"),
            lambda r: r["rpc"][-1]["response"]["result"]["diagnostic"]["runs"][0]["actions"][
                0
            ].__setitem__(0, 123.0),
            lambda r: r["rpc"][-1]["response"]["result"]["engine_provenance"][
                "operation_counts"
            ].__setitem__("rust_actor_vjp_rows", 10**9),
            lambda r: r["rpc"][-1]["response"]["result"]["problem"]["target"].__setitem__(
                "unknown", True
            ),
        ):
            mutant = deepcopy(real)
            corrupt(mutant)
            # Test strict raw canonicalization/hash after intentional tamper.
            assert sha(canonical(mutant)) != sha(canonical(real))
            with pytest.raises(AssertionError):
                validate_row(mutant)
        both = deepcopy(real)
        for rpc in both["rpc"]:
            rpc["response"]["result"]["diagnostic"]["runs"][0]["states"][0][0] += 0.1
        with pytest.raises(AssertionError):
            validate_row(both)
        # Coherently corrupt both arms' canonical result trajectories.
        # The independent physical and aggregate checks must reject these
        # even though cross-engine comparison would otherwise agree.
        for corruption in ("outside_domain", "bogus_reason", "aggregate"):
            mutant = deepcopy(real)
            for rpc in mutant["rpc"]:
                diagnostic = rpc["response"]["result"]["diagnostic"]
                if corruption == "aggregate":
                    diagnostic["arrived"] = diagnostic["executed"] + 1
                else:
                    run = diagnostic["runs"][0]
                    if corruption == "outside_domain":
                        run["states"][1][0] = 123.0
                    else:
                        run["reason"] = run["stop_reason"] = "bogus"
            with pytest.raises(AssertionError):
                validate_row(mutant)
        # Python bool compares equal to integer zero or one. Prefer a real
        # counter with either value, if present, to isolate type-only tampering.
        # Otherwise mutate a real counter without assuming a particular batch size.
        for case in ("critic_only", "unsupported_de"):
            actual = next(row for row, _, _ in records if row["case"] == case)
            mutant = deepcopy(actual)
            changed = False
            for rpc in mutant["rpc"]:
                out = rpc["response"].get("result")
                if not out or "engine_provenance" not in out:
                    continue
                prov = out["engine_provenance"]
                if prov["engine_requested"] != "rust_wasm":
                    continue
                counters = [(k, v) for k, v in prov["operation_counts"].items() if type(v) is int]
                if counters:
                    key, value = min(counters, key=lambda pair: (pair[1] not in (0, 1), pair[0]))
                    prov["operation_counts"][key] = bool(value)
                    workspace = out.get("workspace_snapshot", {}).get("engine_provenance")
                    if workspace and key in workspace["operation_counts"]:
                        workspace["operation_counts"][key] = bool(value)
                    changed = True
                    break
            assert changed, case
            with pytest.raises(AssertionError):
                validate_row(mutant)
        cancellation = next(row for row, _, _ in records if row["case"] == "joint_cancel_vi_retry")
        for key, value in (
            ("reason", "bogus_reason"),
            ("worker_generation", -1),
            ("worker_generation", True),
        ):
            corrupted = deepcopy(cancellation)
            corrupted["rpc"][0]["response"]["error"]["parameters"][key] = value
            with pytest.raises(AssertionError):
                validate_row(corrupted)


def test_rust_cov15_joint_corpus_pin_mismatch(tmp_path):
    root, expected = invalid_inventory(tmp_path)
    with pytest.raises(AssertionError, match="pin mismatch"):
        inventory(root, {**expected, "manifest_sha256": "0" * 64})


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--receipt", required=True, type=Path)
    args = p.parse_args()
    receipt = verify_corpus(directory(), identity())
    with args.receipt.open("xb") as f:
        f.write(canonical(receipt) + b"\n")


if __name__ == "__main__":
    main()
