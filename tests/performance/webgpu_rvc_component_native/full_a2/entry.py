"""Reuse unedited A1 runner/checker with only A2 identity and pins."""

import json
import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import browser_gate as browser  # noqa: E402
import check_receipt as checker  # noqa: E402
from fixtures import sha  # noqa: E402
from source_gate_a2 import verify  # noqa: E402

original_pins = checker.pins
original_pack = browser.pack


def pins():
    got = json.loads((HERE / "PINS.json").read_text())
    expected = original_pins()
    correction = json.loads((HERE.parent / "correction/PINS.json").read_text())
    for k in ("rollout.js", "term.js"):
        expected["bundles"][k] = correction["bundles"][k]
    expected["shaders"] = correction["shaders"]
    if expected != got:
        raise ValueError("bundle_pin")
    return got


def pack(site, cells):
    bundles, shaders = original_pack(site, cells)
    if sha((site / "fixture.json").read_bytes()) != original_pins()["fixture"]:
        raise ValueError("fixture_pin")
    proof = site / "derive_shaders.mjs"
    proof.write_bytes((HERE.parent / "correction/derive_shaders.mjs").read_bytes())
    try:
        derived = json.loads(subprocess.check_output(["node", str(proof)], cwd=browser.ROOT))
    finally:
        proof.unlink()
    if derived["current"] != shaders or derived["reversed"] != original_pins()["shaders"]:
        raise ValueError("shader_pin")
    if bundles != pins()["bundles"] or shaders != pins()["shaders"]:
        raise ValueError("bundle_pin")
    return bundles, shaders


def install():
    checker.pins = pins
    browser.pins = pins
    browser.verify = verify
    browser.pack = pack


def main():
    install()
    if sys.argv[1:] == ["browser"]:
        browser.main()
    elif sys.argv[1:] == ["check"]:
        p = Path(os.environ["RVC_COMPONENT_RECEIPT"])
        checker.need(p.is_file() and p.stat().st_size <= 1048576, "receipt_bound")
        checker.check(json.loads(p.read_text()), verify())
    else:
        raise SystemExit("specify browser or check")


if __name__ == "__main__":
    main()
