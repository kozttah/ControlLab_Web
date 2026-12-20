"""Pinned static release assembly. No browser/offline approval is inferred from a build."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "web/dist"
LOCK = ROOT / "scripts/pyodide-assets.lock.json"
EPOCH = 1735689600
RELEASES_URL = "https://github.com/kozttah/ControlLab_Web/releases"
STATUS_PLACEHOLDER = 'data-release-status-source="embedded"'


def digest(data):
    return hashlib.sha256(data).hexdigest()


def json_write(path, value):
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")


def fetch_locked(asset, cache):
    target = cache / asset["sha256"]
    if not target.exists():
        with urllib.request.urlopen(asset["url"], timeout=120) as response:
            data = response.read()
        if digest(data) != asset["sha256"]:
            raise ValueError(f"Upstream integrity mismatch: {asset['path']}")
        target.write_bytes(data)
    if digest(target.read_bytes()) != asset["sha256"]:
        raise ValueError(f"Cache integrity mismatch: {target}")
    return target


def release_status_source():
    source = json.loads((ROOT / "PROJECT_STATE.json").read_text()).get(
        "web_release_status_source", "embedded"
    )
    if source not in {"embedded", "github"}:
        raise ValueError("Unknown Web release status source")
    return source


def assemble():
    lock = json.loads(LOCK.read_text())
    cache = Path(os.environ.get("CONTROLLAB_ASSET_CACHE", Path.home() / ".cache/controllab-build"))
    cache.mkdir(parents=True, exist_ok=True)
    if DIST.exists():
        shutil.rmtree(DIST)
    DIST.mkdir(parents=True)
    for asset in lock["assets"]:
        destination = DIST / asset["path"]
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(fetch_locked(asset, cache), destination)
    with tempfile.TemporaryDirectory() as directory:
        source = Path(directory) / "source"
        source.mkdir()
        shutil.copytree(
            ROOT / "control_lab",
            source / "control_lab",
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "target"),
        )
        for name in ("pyproject.toml", "README.md", "LICENSE"):
            shutil.copyfile(ROOT / name, source / name)
        env = {**os.environ, "SOURCE_DATE_EPOCH": str(EPOCH), "PYTHONHASHSEED": "0"}
        subprocess.run(
            [
                sys.executable,
                "-m",
                "build",
                "--wheel",
                "--no-isolation",
                "--outdir",
                directory,
                str(source),
            ],
            check=True,
            env=env,
        )
        wheel = next(Path(directory).glob("*.whl"))
        target = DIST / "wheels" / wheel.name
        target.parent.mkdir()
        with (
            zipfile.ZipFile(wheel) as original,
            zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as normalized,
        ):
            for name in sorted(original.namelist()):
                info = zipfile.ZipInfo(name, (2025, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o644 << 16
                normalized.writestr(info, original.read(name))
    rust_manifest = ROOT / "control_lab/optimization/optimal_control/rust/Cargo.toml"
    if rust_manifest.is_file():
        rust_dir = rust_manifest.parent
        wasm_out = rust_dir / "target/wasm32-unknown-unknown/release/optimal_control_rust.wasm"
        rust_env = {
            **os.environ,
            "RUSTFLAGS": f"--remap-path-prefix={ROOT}=/controllab",
        }
        subprocess.run(
            [
                "cargo",
                "build",
                "--locked",
                "--release",
                "--target",
                "wasm32-unknown-unknown",
                "--manifest-path",
                str(rust_manifest),
            ],
            check=True,
            env=rust_env,
        )
        wasm_dst = DIST / "wasm/optimal_control_rust.wasm"
        wasm_dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(wasm_out, wasm_dst)
    page = (ROOT / "web/app/index.html").read_text(encoding="utf-8")
    if page.count(STATUS_PLACEHOLDER) != 1:
        raise ValueError("Expected one Web release status marker")
    source = release_status_source()
    page = page.replace(STATUS_PLACEHOLDER, f'data-release-status-source="{source}"')
    (DIST / "index.html").write_text(page, encoding="utf-8")
    (DIST / "app").mkdir()
    for name in ("styles.css", "styles_workspace_benches.css"):
        shutil.copyfile(ROOT / "web/app" / name, DIST / "app" / name)
    examples_src = ROOT / "web/public/examples"
    if examples_src.is_dir():
        examples_dst = DIST / "examples"
        examples_dst.mkdir(parents=True, exist_ok=True)
        for example in sorted(examples_src.glob("*.ctrlab")):
            if example.is_file():
                shutil.copyfile(example, examples_dst / example.name)
    shutil.copytree(ROOT / "docs/legal", DIST / "legal")
    shutil.copyfile(ROOT / "LICENSE", DIST / "legal/ControlLab-Web-MIT.txt")
    for archive in sorted((DIST / "pyodide").iterdir()):
        if not zipfile.is_zipfile(archive):
            continue
        with zipfile.ZipFile(archive) as source:
            for name in source.namelist():
                if Path(name).name.lower().startswith(("license", "copying", "notice")):
                    destination = DIST / "legal/third-party" / archive.name / name
                    if ".." in Path(name).parts or Path(name).is_absolute():
                        raise ValueError("Unsafe license archive path")
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    destination.write_bytes(source.read(name))


def manifest():
    lock = json.loads(LOCK.read_text())
    components = [
        {
            "type": "library",
            "name": "control-lab",
            "version": "1.0.0",
            "licenses": [{"license": {"id": "MIT"}}],
            "hashes": [
                {
                    "alg": "SHA-256",
                    "content": digest(
                        (DIST / "wheels/control_lab-1.0.0-py3-none-any.whl").read_bytes()
                    ),
                }
            ],
        }
    ]
    for component in lock["components"]:
        entry = {
            "type": "library",
            "name": component["name"],
            "version": component["version"],
            "licenses": [{"license": {"name": component["license"]}}],
            "externalReferences": [{"type": "distribution", "url": component["source"]}],
        }
        if component["name"] in lock["packages"]:
            entry["hashes"] = [
                {"alg": "SHA-256", "content": lock["packages"][component["name"]]["sha256"]}
            ]
        components.append(entry)
    npm = json.loads((ROOT / "web/package-lock.json").read_text())["packages"]
    tools = [
        {
            "type": "library",
            "name": name.removeprefix("node_modules/"),
            "version": value["version"],
            "licenses": [{"license": {"name": value.get("license", "NOASSERTION")}}],
        }
        for name, value in sorted(npm.items())
        if name
    ]
    json_write(
        DIST / "sbom.json",
        {
            "bomFormat": "CycloneDX",
            "specVersion": "1.6",
            "version": 1,
            "metadata": {
                "tools": {"components": tools},
                "properties": [
                    {
                        "name": "controllab:ci-lock-sha256",
                        "value": digest((ROOT / "scripts/requirements-ci.lock").read_bytes()),
                    },
                    {
                        "name": "controllab:clearance",
                        "value": "ControlLab original code MIT (ADR-011); third-party licenses retained; vulnerability clearance is separate",
                    },
                ],
            },
            "components": components,
        },
    )
    assets = [
        {
            "path": p.relative_to(DIST).as_posix(),
            "size": p.stat().st_size,
            "sha256": digest(p.read_bytes()),
        }
        for p in sorted(DIST.rglob("*"))
        if p.is_file() and p.name != "release-manifest.json"
    ]
    json_write(
        DIST / "release-manifest.json",
        make_integrity_manifest(lock, assets, release_status_source()),
    )
    verify()


def make_integrity_manifest(lock, assets, status_source="embedded"):
    """Preserve the v1 inventory; additive metadata points to external F9 decisions."""
    metadata = {
        "schema_version": 1,
        "product_version": "1.0.0",
        "source_date_epoch": EPOCH,
        "pyodide_version": lock["version"],
        "release_approved": False,
        "build_profile": "integrity_only",
        "web_maturity": "beta",
        "gate_attestation": {
            "source": "PROJECT_STATE.json",
            "handoffs": "docs/audits/handoffs/",
            "required_gates": ["G-0A", "G-0B", "G-0C", "G-0D"],
            "embedded": False,
        },
        "assets": assets,
    }
    if status_source == "github":
        metadata.pop("release_approved")
        metadata.update(web_maturity="external", release_status_url=RELEASES_URL)
    return metadata


def verify():
    data = json.loads((DIST / "release-manifest.json").read_text())
    if "web_maturity" in data:
        source = "github" if data["web_maturity"] == "external" else "embedded"
        marker = f'data-release-status-source="{source}"'
        if (DIST / "index.html").read_text(encoding="utf-8").count(marker) != 1:
            raise ValueError("Release status source differs between the manifest and the page")
        if source == "github" and (
            data.get("release_status_url") != RELEASES_URL or "release_approved" in data
        ):
            raise ValueError("Invalid external release status metadata")
    expected = {x["path"] for x in data["assets"]}
    actual = {p.relative_to(DIST).as_posix() for p in DIST.rglob("*") if p.is_file()} - {
        "release-manifest.json"
    }
    if expected != actual:
        raise ValueError("Inventory mismatch")
    for asset in data["assets"]:
        path = DIST / asset["path"]
        if digest(path.read_bytes()) != asset["sha256"] or path.stat().st_size != asset["size"]:
            raise ValueError(f"Release integrity mismatch: {path}")
    for asset in json.loads(LOCK.read_text())["assets"]:
        if digest((DIST / asset["path"]).read_bytes()) != asset["sha256"]:
            raise ValueError(f"Runtime lock mismatch: {asset['path']}")
    examples_src = ROOT / "web/public/examples"
    if DIST.resolve() == (ROOT / "web/dist").resolve() and examples_src.is_dir():
        for example in sorted(examples_src.glob("*.ctrlab")):
            if not example.is_file():
                continue
            bundled = DIST / "examples" / example.name
            if not bundled.is_file():
                raise ValueError(f"Missing bundled gallery example: examples/{example.name}")
            if digest(bundled.read_bytes()) != digest(example.read_bytes()):
                raise ValueError(f"Bundled gallery example mismatch: examples/{example.name}")
    print(f"Verified integrity and inventory of {len(expected)} local assets.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--manifest", action="store_true")
    group.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    if args.manifest:
        manifest()
    elif args.verify:
        verify()
    else:
        assemble()
