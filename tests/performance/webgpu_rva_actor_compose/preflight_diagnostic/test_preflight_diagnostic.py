from __future__ import annotations

from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import preflight_diagnostic as d  # noqa:E402


def test_roster_excludes_training_commands():
    assert all(
        "legacy_regression.py" not in s and "browser_gate.py" not in s
        for _, s in (*d.PREFIX, *d.LITERAL)
    )
    assert d.NAMES[-1] == "source-verify-only"
    assert len(d.NAMES) == 17


def test_parser_does_not_publish_raw_text():
    sample = "secret token: abc123\nHTTP Error 503 at https://secret.invalid/key\nFAILED tests/unit/f1/test_a.py::test_b - AssertionError: [raw 1 2 3]\nerror[E0123]: private\nNo module named 'private.module'"
    r = d.parse_failure(sample)
    assert r == dict(
        exception_classes=["AssertionError"],
        http_status=[503],
        rust_error_codes=["E0123"],
        failed_test_ids=["tests/unit/f1/test_a.py::test_b"],
        kinds=["module_missing"],
    )
    assert "abc123" not in str(r) and "private" not in str(r) and "raw" not in str(r)


def receipt(ok=True):
    names = d.NAMES if ok else d.NAMES[:4]
    steps = [dict(name=n, returncode=0) for n in names]
    if not ok:
        steps[-1]["returncode"] = 1
    return dict(
        schema="rva06d-preflight-diagnostic/1",
        source={"commit": d.CANDIDATE, "tree": d.TREE, "manifest": d.MANIFEST},
        diagnostic_only=True,
        native_calls=0,
        legacy_calls=0,
        composed_calls=0,
        success=ok,
        stage="complete" if ok else names[-1],
        diagnosis="not_reproduced",
        steps=steps,
    )


@pytest.mark.parametrize("ok", [True, False])
def test_validate_receipt(ok):
    v = receipt(ok)
    assert d.validate(v)["reproduced"] is not ok
    v["native_calls"] = 1
    with pytest.raises(ValueError):
        d.validate(v)


def test_reject_unexpected_roster():
    v = receipt()
    v["steps"][2]["name"] = "native_launch"
    with pytest.raises(ValueError):
        d.validate(v)
