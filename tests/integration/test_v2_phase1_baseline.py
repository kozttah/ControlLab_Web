"""Structural guards for the ControlLab Web 2.0 Phase 1 regression baseline.

Checks that the baseline artifacts record valid Git comparison SHAs, cover all
fronts F1-F9, and reference existing contract/test paths without freezing
fragile line counts that legitimately evolve during Phase 1 refactoring.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BASELINE_JSON = ROOT / "docs/audits/v2_phase1_baseline.json"
BASELINE_MD = ROOT / "docs/audits/V2_PHASE1_BASELINE.md"
SHA40 = re.compile(r"^[0-9a-f]{40}$")


def test_v2_phase1_baseline_artifacts_are_complete_and_valid():
    assert BASELINE_JSON.is_file(), "Missing v2_phase1_baseline.json"
    assert BASELINE_MD.is_file(), "Missing V2_PHASE1_BASELINE.md"

    data = json.loads(BASELINE_JSON.read_text(encoding="utf-8"))
    assert data["wp_id"] == "WP-V2-P01-01-F9-BASELINE"
    assert data["phase"] == "V2.0-Phase-1"

    refs = data["comparison_refs"]
    for key in ("main_head_sha", "origin_stable_sha", "origin_release_1_0_sha"):
        assert SHA40.match(refs[key]), f"Invalid 40-char SHA for {key}: {refs[key]!r}"

    # All nine fronts must be represented in the debt inventory.
    expected_fronts = {f"F{i}" for i in range(1, 10)}
    assert set(data["debt_inventory_by_front"]) == expected_fronts

    # Every referenced contract file, checksum file, and protecting test must exist.
    cmap = data["contract_protection_map"]
    assert (ROOT / cmap["schemas_dir"]).is_dir()
    assert (ROOT / cmap["fixtures_dir"]).is_dir()
    for rel in cmap["checksum_files"] + cmap["protecting_tests"]:
        assert (ROOT / rel).is_file(), f"Missing referenced baseline asset: {rel}"

    # Every journey in the matrix must reference existing protecting tests.
    journeys = data["journey_matrix"]
    assert len(journeys) >= 7
    for journey in journeys:
        assert journey["protecting_tests"], (
            f"Journey {journey['journey_id']} lacks protecting tests"
        )
        for rel in journey["protecting_tests"]:
            assert (ROOT / rel).is_file(), f"Missing journey protecting test: {rel}"

    # Real CPython workload metrics must be positive finite numbers.
    workloads = data["performance_and_memory_baseline"]["cpython_workloads"]
    assert {"B-CARE-12x3", "B-DARE-12x3", "B-ARX-PRBS"} <= set(workloads)
    for name, metrics in workloads.items():
        assert metrics["median_ms"] > 0, f"Invalid median_ms for {name}"
        assert metrics["peak_traced_kib"] > 0, f"Invalid peak_traced_kib for {name}"
        assert metrics["process_max_rss_mib"] > 0, f"Invalid process_max_rss_mib for {name}"
