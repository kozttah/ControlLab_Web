"""Bounded diagnostic only for an A2 pre-native failure; never launch a Worker."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile
import time

CANDIDATE = "012c65fc9305c7529648966936c7e0ef7b3e04c1"
TREE = "e0336561a2cfdb5cf6ac516310f85fc34805d1c3"
MANIFEST = "1896277f98454a00e692edb0ded0c4eda205addf49e3033cd5b9a786f156ae16"
GATE = "tests/performance/webgpu_rva_actor_compose"
WP = "WP-P13-WG-RVA06-F9-REAL-COMPOSE"
PREFIX = (
    (
        "dependencies",
        "python -m pip install -r scripts/requirements-ci.lock -r scripts/requirements-browser.lock",
    ),
    ("browser-install", "python -m playwright install --with-deps chromium"),
    (
        "rustup",
        "rustup toolchain install 1.100.1 --profile minimal --target wasm32-unknown-unknown",
    ),
    ("npm-ci", "npm --prefix web ci"),
    ("governance", "python scripts/project_governance.py"),
    ("format", "python scripts/check_python_format.py"),
    ("lint", f"python -m ruff check {GATE}"),
    ("test-fixtures", f"python -m pytest -q {GATE}/test_gate.py"),
)
LITERAL = (
    ("literal-governance", "python scripts/project_governance.py"),
    ("literal-format", "python scripts/check_python_format.py"),
    (
        "literal-f1",
        "python -m pytest -q tests/unit/f1/test_optimal_webgpu_rva_compose_session.py tests/unit/f1/test_optimal_webgpu_rva_session.py",
    ),
    (
        "literal-old-node",
        "node --test tests/unit/f7/webgpu_rvi_selective_train.test.ts tests/unit/f7/webgpu_rvi_selective.test.ts tests/unit/f7/webgpu_rvi_critic.test.ts tests/unit/f7/webgpu_rvi_kernel_async.test.ts tests/unit/f7/webgpu_rvi_physical_session.test.ts",
    ),
    ("literal-typecheck", "npm --prefix web run typecheck"),
    (
        "literal-new-node",
        "node --test tests/unit/f7/webgpu_actor_r_session.test.ts tests/unit/f7/webgpu_actor_r.test.ts tests/unit/f7/webgpu_rvi_selective_train.test.ts",
    ),
    ("literal-build", "npm --prefix web run build"),
)
SUFFIX = (
    f"RVA_LEGACY_RECEIPT=/tmp/wg-rva-legacy-receipt.json timeout 6600s python {GATE}/legacy_regression.py",
    f"RVA_COMPOSE_RECEIPT=/tmp/wg-rva-compose-receipt.json timeout 6600s python {GATE}/browser_gate.py",
)
NAMES = ("source-precheck", *(n for n, _ in PREFIX), *(n for n, _ in LITERAL), "source-verify-only")
SAFE_ERRORS = frozenset(
    {
        "AssertionError",
        "ImportError",
        "ModuleNotFoundError",
        "FileNotFoundError",
        "PermissionError",
        "ValueError",
        "RuntimeError",
        "TypeError",
        "KeyError",
        "TimeoutError",
        "HTTPError",
        "URLError",
        "CalledProcessError",
        "OSError",
        "ConnectionError",
        "ValidationError",
        "ResourceLimitError",
        "CancelledError",
        "MemoryError",
        "SyntaxError",
        "AttributeError",
        "IndexError",
    }
)
SAFE_SOURCE = frozenset(
    {
        "source_manifest_pin",
        "source_tree_pin",
        "manifest_row",
        "current_manifest_path",
        "delta_manifest_pin",
        "delta_paths",
        "seam_in_current_manifest",
        "delta_schema",
        "base_pin",
        "candidate_pin",
        "delta_roster",
        "block_schema",
        "block_exact",
        "exact_historical_reconstruction",
        "historical_git_bytes",
        "original_manifest_intact",
        "all_historical_paths_in_new_manifest",
        "historical_path_exact_or_reverse",
    }
)


def need(ok, label):
    if not ok:
        raise ValueError(label)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def command_output(root, *args):
    return subprocess.check_output(args, cwd=root, stderr=subprocess.DEVNULL)


def git_state(root):
    head = command_output(root, "git", "rev-parse", "HEAD").decode().strip()
    tree = command_output(root, "git", "rev-parse", "HEAD^{tree}").decode().strip()
    status = command_output(
        root, "git", "status", "--porcelain", "--untracked-files=no"
    ).splitlines()
    return dict(
        head_matches=head == CANDIDATE,
        tree_matches=tree == TREE,
        tracked_clean=not status,
        tracked_changed=len(status),
    )


def parse_failure(text):
    """Allowlisted aggregate failure evidence; never publish input text/logs."""
    classes = sorted(set(re.findall(r"\b([A-Za-z]+Error)\b", text)) & SAFE_ERRORS)
    http = sorted(set(int(v) for v in re.findall(r"HTTP Error ([45][0-9]{2})\b", text)))
    rust = sorted(set(re.findall(r"\berror\[(E[0-9]{4})\]", text)))
    # Extract only a repo test node-id of limited alphabet, no assertion values.
    testids = []
    for line in text.splitlines():
        m = re.match(r"^FAILED (tests/[A-Za-z0-9_./-]+::[A-Za-z0-9_:-]+)", line)
        if m and len(m[1]) <= 180 and m[1] not in testids:
            testids.append(m[1])
    kinds = []
    for token, code in (
        ("Upstream integrity mismatch", "asset_integrity"),
        ("Cache integrity mismatch", "cache_integrity"),
        ("No module named", "module_missing"),
        ("could not compile", "rust_compile"),
        ("failed to download", "download_failed"),
        ("failed to get", "dependency_fetch_failed"),
        ("No space left on device", "disk_full"),
        ("Read-only file system", "filesystem_readonly"),
        ("Permission denied", "permission_denied"),
        ("npm ERR!", "npm_error"),
        ("ERR_TEST_FAILURE", "node_test_failure"),
        ("error TS", "typescript_error"),
        ("unbaselined formatting block", "format_failure"),
        ("Inventory mismatch", "release_inventory"),
    ):
        if token in text:
            kinds.append(code)
    return dict(
        exception_classes=classes,
        http_status=http,
        rust_error_codes=rust,
        failed_test_ids=testids[:20],
        kinds=kinds,
    )


def save(path, state):
    b = (json.dumps(state, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()
    need(len(b) <= 128 * 1024, "diagnostic_receipt_bound")
    temp = path.with_suffix(".tmp")
    temp.write_bytes(b)
    temp.chmod(0o600)
    temp.replace(path)


def source_checks(root):
    state = git_state(root)
    need(state["head_matches"] and state["tree_matches"] and state["tracked_clean"], "a2_git_pin")
    m = root / GATE / "SOURCE_SHA256.txt"
    data = m.read_bytes()
    need(sha(data) == MANIFEST, "a2_manifest_sha")
    lines = data.decode().splitlines()
    need(len(lines) == 162, "a2_source_roster")
    for line in lines:
        expected, name = line.split("  ", 1)
        need(sha((root / name).read_bytes()) == expected, "a2_file_sha")
    wps = {
        w["wp_id"]: w
        for w in json.loads((root / "PROJECT_STATE.json").read_text())["work_packages"]
    }
    need(wps[WP]["status"] == "PENDING", "a2_wp_pending")
    actual = wps[WP]["acceptance_cmd"].split(" && ")
    need(actual == [s for _, s in LITERAL] + list(SUFFIX), "literal_exact")
    return dict(manifest_paths=len(lines), git=state)


def source_verify_only(root):
    path = root / GATE / "source_gate.py"
    spec = importlib.util.spec_from_file_location("_a2_source_gate", path)
    need(spec is not None and spec.loader is not None, "source_gate_spec")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    actual = module.verify(environment=True)
    need(
        actual["manifest"] == MANIFEST and actual["paths"] == 162 and len(actual["reverse"]) == 4,
        "source_gate_return",
    )
    return dict(paths=actual["paths"], reverse_paths=len(actual["reverse"]))


def run(root, out):
    start = time.monotonic()
    result = dict(
        schema="rva06d-preflight-diagnostic/1",
        source={"commit": CANDIDATE, "tree": TREE, "manifest": MANIFEST},
        script_sha256=sha(Path(__file__).read_bytes()),
        diagnostic_only=True,
        native_calls=0,
        legacy_calls=0,
        composed_calls=0,
        success=False,
        stage="source-precheck",
        steps=[],
    )
    save(out, result)
    try:
        evidence = source_checks(root)
    except Exception as exc:
        label = str(exc)
        result["steps"].append(
            dict(
                name="source-precheck",
                returncode=1,
                exception=type(exc).__name__,
                reason=label
                if re.fullmatch(r"a2_[a-z_]+|literal_exact", label)
                else "source_exception",
            )
        )
        save(out, result)
        return 1
    result["steps"].append(dict(name="source-precheck", returncode=0, evidence=evidence))
    save(out, result)
    with tempfile.TemporaryDirectory(prefix="rva06d-private-") as folder:
        for name, command in (*PREFIX, *LITERAL):
            result["stage"] = name
            save(out, result)
            before = git_state(root)
            t = time.monotonic()
            p = Path(folder) / "stage.log"
            try:
                with p.open("wb") as f:
                    process = subprocess.run(
                        shlex.split(command), cwd=root, stdout=f, stderr=subprocess.STDOUT
                    )
            except Exception as exc:
                result["steps"].append(
                    dict(
                        name=name,
                        returncode=1,
                        before=before,
                        after=git_state(root),
                        exception=type(exc).__name__,
                        reason="subprocess_exception",
                    )
                )
                save(out, result)
                return 1
            row = dict(
                name=name,
                returncode=process.returncode,
                before=before,
                after=git_state(root),
                elapsed_s=round(time.monotonic() - t, 3),
            )
            if process.returncode:
                # Only the trailing <=2 MiB are inspected; never emit raw log bytes.
                with p.open("rb") as f:
                    f.seek(max(0, p.stat().st_size - 2_000_000))
                    row["failure"] = parse_failure(f.read().decode(errors="replace"))
            result["steps"].append(row)
            save(out, result)
            p.unlink()
            if process.returncode:
                return 1
    result["stage"] = "source-verify-only"
    save(out, result)
    before = git_state(root)
    try:
        evidence = source_verify_only(root)
        result["steps"].append(
            dict(
                name="source-verify-only",
                returncode=0,
                before=before,
                after=git_state(root),
                evidence=evidence,
            )
        )
    except Exception as exc:
        label = str(exc)
        result["steps"].append(
            dict(
                name="source-verify-only",
                returncode=1,
                before=before,
                after=git_state(root),
                exception=type(exc).__name__,
                reason=label if label in SAFE_SOURCE else "source_verify_exception",
            )
        )
        save(out, result)
        return 1
    result.update(
        stage="complete",
        success=True,
        diagnosis="not_reproduced",
        elapsed_s=round(time.monotonic() - start, 3),
    )
    save(out, result)
    return 0


def validate(value):
    need(
        value["schema"] == "rva06d-preflight-diagnostic/1"
        and value["source"] == {"commit": CANDIDATE, "tree": TREE, "manifest": MANIFEST}
        and value["diagnostic_only"] is True
        and value["native_calls"] == value["legacy_calls"] == value["composed_calls"] == 0,
        "diagnostic_identity",
    )
    steps = value["steps"]
    need(
        0 < len(steps) <= len(NAMES) and [s["name"] for s in steps] == list(NAMES[: len(steps)]),
        "diagnostic_roster",
    )
    if value["success"]:
        need(
            value["stage"] == "complete"
            and value["diagnosis"] == "not_reproduced"
            and len(steps) == len(NAMES)
            and all(s["returncode"] == 0 for s in steps),
            "diagnostic_complete",
        )
    else:
        need(
            value["stage"] == steps[-1]["name"]
            and steps[-1]["returncode"] != 0
            and all(s["returncode"] == 0 for s in steps[:-1]),
            "diagnostic_failure_stage",
        )
    return {
        "scope": "pre_native_diagnostic_only",
        "stage": value["stage"],
        "reproduced": not value["success"],
    }


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path)
    p.add_argument("--output", type=Path)
    p.add_argument("--validate-receipt", type=Path)
    a = p.parse_args()
    if a.validate_receipt:
        data = a.validate_receipt.read_bytes()
        need(len(data) <= 128 * 1024, "diagnostic_receipt_bound")
        print(json.dumps(validate(json.loads(data)), sort_keys=True))
        return 0
    need(a.root and a.output, "required_arguments")
    return run(a.root.resolve(), a.output.resolve())


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as error:
        print("RVA06D diagnostic exception:", type(error).__name__, flush=True)
        sys.exit(1)
