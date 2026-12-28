"""Offline prereg checks, not a GPU result."""

from __future__ import annotations
from pathlib import Path
import sys
import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from rvb_score_fixtures import build_cases, canonical, expected, sha, wire  # noqa: E402
from rvb_score_numeric import fd_cell  # noqa: E402

FIXTURE_SHA = "6584e40f0364da79c24cd209d91617b7469b52718cb594267205cb3e9f75fdb5"


@pytest.fixture(scope="module")
def cells():
    return build_cases()


def test_frozen_private_fixture(cells):
    assert [(c["name"], len(c["x"])) for c in cells] == [
        ("q01", 64),
        ("asymmetric", 4),
        ("guard_h_+1", 1),
        ("guard_h_-1", 1),
        ("guard_k_+1", 1),
        ("guard_k_-1", 1),
        ("guard_zero_+0", 1),
        ("guard_uncertain_+0", 1),
    ]
    assert sha(canonical(wire(cells))) == FIXTURE_SHA
    assert all(c["physics"].dtype == np.dtype("<f4") for c in cells)


def test_independent_branch_and_fd_preflight(cells):
    count = 0
    max_error = 0.0
    for c in cells:
        e = expected(c)
        for key in ("valid", "terminal", "terminal_origin"):
            np.testing.assert_array_equal(e["raw64"][key], e["represented64"][key])
            np.testing.assert_array_equal(e["raw64"][key], e["ordered32"][key])
        if e["raw_hk"] is not None:
            for key in ("hidden_h", "hidden_k"):
                np.testing.assert_array_equal(e["raw_hk"][key] > 0, e["rep_hk"][key] > 0)
        n, err = fd_cell(c, e)
        count += n
        max_error = max(max_error, err)
    assert count == 66 and max_error <= 1e-8


def test_terminal_sentinel_and_guard_signs(cells):
    q = expected(cells[0])["raw64"]
    assert q["valid"].sum() == 59 and q["terminal"].sum() == 11 and q["terminal_origin"].sum() == 2
    assert q["terminal"][57] and not q["terminal_origin"][57]
    np.testing.assert_allclose(q["value"][57], 0.18 / 1.18, atol=1e-10, rtol=1e-8)
    np.testing.assert_array_equal(q["terminal_origin"][58:60], [True, True])
    np.testing.assert_array_equal(q["valid"][60:], False)
    np.testing.assert_array_equal(q["value"][58:60], 0)
    np.testing.assert_array_equal(q["value"][60:], 1)
    np.testing.assert_array_equal(q["du"][57:], 0)
    assert np.min(q["kink"][q["valid"] & ~q["terminal"]]) > 1e-4
    for i, c in enumerate(cells[2:6]):
        e = expected(c)["raw_hk"]
        key = "hidden_h" if i < 2 else "hidden_k"
        assert e[key][0, 0] == (1 if i % 2 == 0 else -1) * 2**-25
    assert expected(cells[6])["raw_hk"]["hidden_h"][0, 0] == 0
    assert expected(cells[7])["raw_hk"]["hidden_h"][0, 0] == 2**-31


def test_native_trace_receipt_rejects_substitution(cells):
    from copy import deepcopy
    from check_receipt import check_native, expected_native

    c = cells[0]
    # Synthetic schema record only: deliberately NOT an observed GPU call.
    record = {
        **expected_native(c),
        "readback_sha256": "0" * 64,
        "limits": [65536, 65536, 1024, 256, 256, 8],
    }
    check_native(c, record)
    for key, value in (
        ("pipelines", 2),
        ("copies", 1),
        ("dispatches", True),
        ("source_input_sha256", "1" * 64),
        ("trace_sha256", "1" * 64),
        ("errors", 1),
        ("destroyed", 5),
        ("limits", [65536, 65536, 1024, 63, 256, 8]),
        ("bindings", [[0, 3, 4, -1]]),
    ):
        malformed = deepcopy(record)
        malformed[key] = value
        with pytest.raises(ValueError):
            check_native(c, malformed)


def test_explicit_uncertain_and_branch_receipt(cells):
    from check_receipt import check_summary, check_faults

    s = dict(
        n=1,
        sha256_score="0" * 64,
        sha256_meta="1" * 64,
        reason="numerically_uncertain",
        status_counts=[0, 0, 0, 0, 1, 0],
        valid=0,
    )
    check_summary(cells[-1], s)
    with pytest.raises(ValueError):
        check_summary(cells[-1], {**s, "reason": None})
    with pytest.raises(ValueError):
        check_summary(cells[-1], {**s, "valid": 1})
    with pytest.raises(ValueError):
        check_faults("asymmetric", {"device_lost": "closed"})


def test_fp64_error_bound_and_exact_guard_counts(cells):
    from check_receipt import check_summary

    c = cells[0]
    s = dict(
        n=64,
        sha256_score="0" * 64,
        sha256_meta="1" * 64,
        reason=None,
        status_counts=[5, 9, 48, 0, 0, 2],
        valid=59,
        terminal=11,
        origin=2,
        invalid=5,
        **{
            k: {"raw64": 0.0, "represented64": 0.0, "ordered32": 0.0}
            for k in ("score_error", "endpoint_error", "gradient_error")
        },
        conditional_fp32_error=0.0,
        ds_error=0.0,
        corrected=0,
        ordinary_mask_disagreement=0,
        fd_count=60,
        fd_max_error=0.0,
    )
    check_summary(c, s)
    with pytest.raises(ValueError):
        check_summary(
            c,
            {
                **s,
                "gradient_error": {
                    "raw64": 1.0,
                    "represented64": 0.0,
                    "ordered32": 0.0,
                },
            },
        )
    with pytest.raises(ValueError):
        check_summary(c, {**s, "corrected": 1})


def test_native_negative_receipt_is_separately_required(cells):
    from check_receipt import check_native_faults

    with pytest.raises(ValueError):
        check_native_faults(cells[0], [])
    with pytest.raises(ValueError):
        check_native_faults(cells[0], [{}, {}])
    with pytest.raises(ValueError):
        check_native_faults(cells[1], [{}])
    check_native_faults(cells[1], [])


def test_prior_manifests_exact_and_dependencies_accepted():
    from source_gate import verify

    result = verify(environment=False)
    assert result["paths"] == 252
    assert len(result["reversed"]) == 7
