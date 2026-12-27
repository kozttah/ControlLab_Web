"""Build a portable, integrity-checked, private Q01 benchmark archive."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
STOCK = "tests/performance/webgpu_rvi_selective_train/scan_split_a2"
OLD = "tests/performance/webgpu_rvi_worker/worker.mjs"
STOCK_MANIFEST_SHA = "bc51509095284b575df1f3307d8862cae713185f6e1b26b3590deec2a7af91e6"
OLD_WORKER_SHA = "28cf9272006d1aa134cc38a07053488eac8e35f6f0e55a416008209be15b7992"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def replace_exact(source, old, new):
    if source.count(old) != 1:
        raise ValueError("Historical observer anchor changed")
    return source.replace(old, new)


def derive_observer(stock, old):
    """Only change the expected readback roster and export real native hooks."""
    first = old.index("class GateError extends Error")
    last = old.index("function verifyCall")
    hooks = (
        old[first:last]
        + """
export function setRegistry(r){ registry=r; }
export function readStats(){return {errors,liveProxyAtNative};}
export {events,install,isSoftware};
"""
    )
    verifier = replace_exact(
        stock,
        "export function createVerifier(k,updates) {",
        "export function createVerifier(k,updates,audit=true) {",
    )
    verifier = replace_exact(
        verifier,
        '  for(let off=0;off<end;off+=C){\n   const n=Math.min(C,end-off);\n   add("boundary"',
        '  if(audit)for(let off=0;off<end;off+=C){\n   const n=Math.min(C,end-off);\n   add("boundary"',
    )
    return hooks, verifier


def load_module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def fixture(root):
    sys.path.insert(0, str(root))
    gate = load_module(root / STOCK / "quality_check.py", "_rvtphys_gate")
    from control_lab.optimization.optimal_control.webgpu_rvi_selective_train_reference import (
        reference_inputs,
    )

    out = {}
    for profile, stage, origins, candidates, reserve in (
        ("q01", "u40", 66816, 469422, 71437752),
        ("ring", "u2", 4800, 33600, 67003184),
    ):
        problem, updates = gate.problem_for(stage, profile, 0)
        raw = gate.bridge_json_identity(problem.to_dict())
        input_id = reference_inputs(problem, raw=raw)["identity"]
        keys = {
            "raw_hash": "raw_hash",
            "typed_hash": "typed_hash",
            "split_hash": "split32_hash",
            "snapshot_hash": "initial32_hash",
            "physical_hash": "physical_hash",
            "represented_hash": "represented_hash",
            "hi_lo_hash": "hi_lo_hash",
            "residual_hash": "residual_hash",
        }
        identity = {k: input_id[v] for k, v in keys.items()}
        identity.update(profile=profile, seed=0, updates=updates)
        out[profile] = dict(
            raw=raw,
            identity=identity,
            graph=input_id["graph_nodes"],
            updates=updates,
            reserve=reserve,
            origins=origins,
            candidates=candidates,
        )
    assert (
        out["q01"]["identity"]["typed_hash"]
        == "a9069316b53fccc3d49bd6918446398078a82dfd51627aa5e2131f677b0a682e"
    )
    assert (
        out["q01"]["identity"]["raw_hash"]
        == "e16f4fa97618341e1da4e98820ca220e9aa555c820f8266c07db62323d92759e"
    )
    return out


def dump(path, obj):
    path.write_text(
        json.dumps(obj, allow_nan=False, sort_keys=True, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )


def build(root, site):
    if (
        sha(root / STOCK / "SOURCE_SHA256.txt") != STOCK_MANIFEST_SHA
        or sha(root / OLD) != OLD_WORKER_SHA
    ):
        raise ValueError("Historical source manifest/observer altered")
    for line in (root / STOCK / "SOURCE_SHA256.txt").read_text().splitlines():
        expected, path = line.split("  ", 1)
        if sha(root / path) != expected:
            raise ValueError("Historical source different: " + path)
    dist = root / "web/dist"
    release_hash = sha(dist / "release-manifest.json")
    release = json.loads((dist / "release-manifest.json").read_text())
    for row in release["assets"]:
        p = dist / row["path"]
        if p.stat().st_size != row["size"] or sha(p) != row["sha256"]:
            raise ValueError("Release asset integrity mismatch")
    # Retain the whole verified existing release, including dependency inventory.
    shutil.copytree(dist, site / "dist")
    for name in ("serve.py", "index.html", "app.mjs", "native_observer.mjs", "LEIA-ME.txt"):
        shutil.copyfile(HERE / name, site / name)
    hooks, verifier = derive_observer(
        (root / STOCK / "native_check.mjs").read_text(),
        (root / OLD).read_text(),
    )
    (site / "native_hooks.mjs").write_text(hooks, encoding="utf-8")
    (site / "native_verifier.mjs").write_text(verifier, encoding="utf-8")
    rust_entry = site / "_rust_entry.mjs"
    # esbuild resolves static absolute filesystem imports at build time; no
    # executable code or expressions constructed from a user payload.
    rust_entry.write_text(
        f"export {{OptimalRustDispatcher}} from {json.dumps(str(root / 'web/worker/optimal_rust_dispatch.ts'))};\n"
        f"export {{MESHLESS_WASM_PYTHON_ADAPTER}} from {json.dumps(str(root / 'web/worker/meshless_wasm.ts'))};\n"
    )
    entries = [
        (root / "web/worker/optimal_webgpu_rvi_physical_session.ts", "physical_session.js"),
        (root / "web/worker/optimal_webgpu_rvi_selective_train_session.ts", "session.js"),
        (root / "web/worker/pyproxy_guard.ts", "registry.js"),
        (rust_entry, "rust.js"),
    ]
    for src, dest in entries:
        subprocess.run(
            [
                str(root / "web/node_modules/.bin/esbuild"),
                str(src),
                "--bundle",
                "--format=esm",
                "--platform=browser",
                "--target=es2022",
                "--legal-comments=none",
                f"--outfile={site / dest}",
            ],
            cwd=root,
            check=True,
            capture_output=True,
        )
    rust_entry.unlink()
    shutil.copyfile(HERE / "worker.mjs", site / "worker.js")
    dump(site / "fixture.json", fixture(root))
    source = {
        "commit": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=root, text=True
        ).strip(),
        "tree": subprocess.check_output(
            ["git", "rev-parse", "HEAD^{tree}"], cwd=root, text=True
        ).strip(),
        "rvt05_manifest_sha256": STOCK_MANIFEST_SHA,
        "ph03_source_manifest_sha256": sha(HERE / "SOURCE_SHA256.txt"),
        "release_manifest_sha256": release_hash,
    }
    assets = [
        {"path": str(p.relative_to(site)), "size": p.stat().st_size, "sha256": sha(p)}
        for p in sorted(site.rglob("*"))
        if p.is_file()
    ]
    dump(
        site / "bundle-manifest.json", dict(schema="rvtphys-bundle/1", source=source, assets=assets)
    )
    return source


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    root = args.root.resolve()
    subprocess.run(
        [sys.executable, str(root / "scripts/build_release.py"), "--verify"], cwd=root, check=True
    )
    # Build in exact checked-out source, not a dirty overlay with a stale stamp.
    subprocess.run(["git", "diff", "--quiet", "HEAD"], cwd=root, check=True)
    with tempfile.TemporaryDirectory(prefix="rvtphys-") as tmp:
        site = Path(tmp)
        build(root, site)
        out = args.output.resolve()
        out.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(
            out, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=5
        ) as archive:
            for file in sorted(site.rglob("*")):
                if file.is_file():
                    archive.write(file, file.relative_to(site))
        with zipfile.ZipFile(out) as archive:
            assert archive.testzip() is None
        print(
            json.dumps(
                {
                    "bundle_sha256": sha(site / "bundle-manifest.json"),
                    "zip_sha256": sha(out),
                    "size": out.stat().st_size,
                }
            )
        )


if __name__ == "__main__":
    main()
