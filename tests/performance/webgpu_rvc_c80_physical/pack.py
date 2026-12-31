"""Package the separate C80 experiment; publisher never executes package code."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
FILES = ("index.html", "fixture.json", "worker.js")
META = "package-manifest.json"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def need(ok, message):
    if not ok:
        raise ValueError(message)


def build(package, source):
    dist = ROOT / "web/dist"
    # Production artifact already tested. Do not modify it, its manifest, or SW.
    subprocess.run(
        ["python", str(ROOT / "scripts/build_release.py"), "--verify"],
        cwd=ROOT,
        check=True,
    )
    need(
        subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
        ).strip()
        == source,
        "unexpected source",
    )
    package.mkdir(parents=True, exist_ok=False)
    for name in FILES[:2]:
        shutil.copyfile(HERE / name, package / name)
    subprocess.run(
        [
            str(ROOT / "web/node_modules/.bin/esbuild"),
            str(HERE / "worker.mjs"),
            "--bundle",
            "--platform=browser",
            "--target=es2022",
            "--format=esm",
            f"--outfile={package.resolve() / 'worker.js'}",
        ],
        cwd=ROOT,
        check=True,
    )
    meta = {
        "schema": "c80-physical-page/1",
        "source_sha": source,
        "preview_manifest_sha": sha(dist / "release-manifest.json"),
        "assets": {name: sha(package / name) for name in FILES},
    }
    (package / META).write_text(
        json.dumps(meta, sort_keys=True) + "\n", encoding="utf-8"
    )


def install(package, site, source):
    # The publisher uses trusted checkout code and verifies only inert data.
    files = list(package.iterdir())
    need(
        {p.name for p in files} == set(FILES) | {META}
        and all(
            p.is_file() and not p.is_symlink() and p.stat().st_size <= 2 * 1024**2
            for p in files
        ),
        "invalid diagnostic package",
    )
    meta = json.loads((package / META).read_text(encoding="utf-8"))
    need(
        meta["schema"] == "c80-physical-page/1"
        and meta["source_sha"] == source
        and meta["preview_manifest_sha"] == sha(site / "preview/release-manifest.json")
        and meta["assets"] == {name: sha(package / name) for name in FILES},
        "diagnostic identity mismatch",
    )
    dest = site / "testes/c80"
    dest.mkdir(parents=True, exist_ok=False)
    for name in (*FILES, META):
        shutil.copyfile(package / name, dest / name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("build", "install"))
    parser.add_argument("--package", type=Path, required=True)
    parser.add_argument("--sha", required=True)
    parser.add_argument("--site", type=Path)
    args = parser.parse_args()
    need(re.fullmatch(r"[0-9a-f]{40}", args.sha), "invalid source SHA")
    if args.action == "build":
        build(args.package, args.sha)
    else:
        need(args.site is not None, "installation destination required")
        install(args.package, args.site, args.sha)
