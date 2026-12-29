"""All original A1 offline checks adapted solely to A2 identity."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from entry import pack, pins, original_pins, checker, browser  # noqa: E402
from source_gate_a2 import verify  # noqa: E402

import test_gate as a1  # noqa: E402
import pytest  # noqa: E402

cells = a1.cells
test_exact_fixture_and_coverage = a1.test_exact_fixture_and_coverage
test_stock_and_both_fd_channels = a1.test_stock_and_both_fd_channels
test_sources_and_bundles = a1.test_sources_and_bundles
test_exact_observer_rejects_mutation = a1.test_exact_observer_rejects_mutation
test_readback_is_not_inferred_from_observer_counts = (
    a1.test_readback_is_not_inferred_from_observer_counts
)
test_diagnostic_vocabulary_closed = a1.test_diagnostic_vocabulary_closed
test_manual_empty_witness_and_negative = a1.test_manual_empty_witness_and_negative
test_manual_positive_witness_masks_and_adversaries = (
    a1.test_manual_positive_witness_masks_and_adversaries
)


@pytest.fixture(autouse=True)
def a2_binding(monkeypatch):
    monkeypatch.setattr(checker, "pins", pins)
    monkeypatch.setattr(browser, "pins", pins)
    monkeypatch.setattr(a1, "verify", verify)
    monkeypatch.setattr(a1, "pack", pack)
    monkeypatch.setattr(a1, "pins", pins)


def test_only_two_bundle_and_thirty_shader_deltas():
    new, old = pins(), original_pins()
    assert new["fixture"] == old["fixture"] and new["roster"] == old["roster"]
    assert len(new["roster"]) == 15 and sum(c["visits"] for c in new["roster"]) == 2297
    assert {k for k in new["bundles"] if new["bundles"][k] != old["bundles"][k]} == {
        "rollout.js",
        "term.js",
    }
    for name, shaders in new["shaders"].items():
        assert set(shaders) == set(old["shaders"][name])
        assert {k for k in shaders if shaders[k] != old["shaders"][name][k]} == {
            "actor_c_rollout",
            "actor_c_forward",
        }
