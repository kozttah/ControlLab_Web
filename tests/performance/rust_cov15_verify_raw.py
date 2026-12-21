"""Recheck recorded full RPC envelopes without replaying or altering timings."""

import json
import sys
from pathlib import Path

from tests.performance.test_rust_cov_profiles import ORDER, check_automatic, first_difference

BASE = "13d0be0eb74058415e0168f93636225f0e88bebc"
MANIFEST = "a28d11dcd3ad3ff5af24a9c789b4aae02e22420f277d491b46c96ae7ae1410d6"


def review(paths):
    records = {}
    for path in paths:
        row = json.loads(path.read_bytes())
        key = row["profile"]
        assert key not in records, key
        assert row["source_sha"] == BASE and row["manifest_sha256"] == MANIFEST
        errors = []
        pairs = row["warm_pairs"]
        assert len(pairs) == 5, key
        for i, (pair, order) in enumerate(zip(pairs, ORDER, strict=True), 1):
            assert pair["order"] == list(order) and pair["ordinal"] == i
            a, b = [pair["arms"][engine] for engine in ("python", "rust_wasm")]
            error = first_difference(
                a,
                b,
                grid=key.startswith(("uniform", "adaptive")),
                adaptive=key.startswith("adaptive"),
                profile=key,
            )
            if error:
                errors.append({"pair": i, "error": error})
        records[key] = {
            "pairs_verified": 5 - len(errors),
            "pair_errors": errors,
            "auto_error": check_automatic(key, row["automatic"], pairs[0]["arms"]["python"]),
        }
    return records


if __name__ == "__main__":
    evidence = review(sorted(Path(sys.argv[1]).glob("*.json")))
    print(json.dumps(evidence, indent=2))
    if not evidence or any(row["pair_errors"] or row["auto_error"] for row in evidence.values()):
        raise SystemExit(1)
