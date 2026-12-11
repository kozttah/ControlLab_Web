"""Generate an append-only WorkPackage history shard for explicitly closed phases."""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import subprocess
from pathlib import Path

from project_governance import (
    ROOT,
    archived_work_package_stub,
    require,
    validate_transition,
)


def encode(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode()


def archive_completed(state, phases, ref, base_commit):
    existing = state.get("work_package_archives", [])
    require(not any(item["path"] == ref for item in existing), "Archive name already in use")
    result = copy.deepcopy(state)
    records = {}
    seen = set()
    for at, wp in enumerate(result["work_packages"]):
        phase = wp.get("phase")
        if phase not in phases:
            continue
        seen.add(phase)
        require(wp["status"] == "ACCEPTED_BY_F9", f"Phase is still open: {phase}")
        if "archived" not in wp:
            records[wp["wp_id"]] = wp
            result["work_packages"][at] = archived_work_package_stub(wp)
    require(seen == phases, f"Unknown phases: {sorted(phases - seen)}")
    require(bool(records), "No unarchived WorkPackages in the selected phases")
    raw = encode({"format_version": 1, "base_commit": base_commit, "work_packages": records})
    result["work_package_archives"] = [
        *existing,
        {"path": ref, "sha256": hashlib.sha256(raw).hexdigest()},
    ]
    return result, raw


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--name", required=True, help="Name of the new JSON shard")
    parser.add_argument("--phase", action="append", required=True, help="Audited closed phase")
    args = parser.parse_args()
    require(Path(args.name).name == args.name and args.name.endswith(".json"), "Invalid shard name")
    target = args.root / "PROJECT_STATE.json"
    prior = json.loads(target.read_text(encoding="utf-8"))
    base = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=args.root, text=True).strip()
    reference = f"docs/audits/history/{args.name}"
    result, raw = archive_completed(prior, set(args.phase), reference, base)
    shard = args.root / reference
    with shard.open("xb") as handle:
        handle.write(raw)
    try:
        validate_transition(prior, result, args.root)
    except BaseException:
        shard.unlink()
        raise
    target.with_suffix(".json.tmp").write_bytes(encode(result))
    target.with_suffix(".json.tmp").replace(target)


if __name__ == "__main__":
    main()
