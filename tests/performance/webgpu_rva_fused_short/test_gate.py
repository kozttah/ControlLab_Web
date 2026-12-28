"""Offline exact derivatives, manifest, and receipt adversaries; no native work."""

from pathlib import Path
import os
import subprocess
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from source_gate import verify  # noqa:E402
import derive_short  # noqa:E402
from check_receipt import validate, compare  # noqa:E402


def test_source_reverse_and_nested():
    v = verify(environment=False)
    assert len(v["fused_reverse"]) == 4 and len(v["a3_reverse"]) == 8 and len(v["reverse"]) >= 13
    base = derive_short.load_ancestor()
    for f in (derive_short.native_epoch, derive_short.compose_native, derive_short.worker_body):
        text = f(base)
        subprocess.run(
            ["node", "--input-type=module", "--check"], input=text, text=True, check=True
        )
    assert "actor_fused_step" in derive_short.native_epoch(base)
    assert "epoch===2" in derive_short.compose_native(base)
    assert "if(p.epoch===2)" in derive_short.worker_body(base)


def test_short_derivative_imports_without_native(tmp_path, monkeypatch):
    monkeypatch.setenv("RVA_FUSED_SHORT_RECEIPT", str(tmp_path / "receipt.json"))
    # A2 normal imports are scoped only in this subprocess to avoid pytest
    # module-cache interference with other historical gate tests.
    code = """from pathlib import Path
import tempfile
import browser_gate as b
with tempfile.TemporaryDirectory() as t:
 a=b.load_a2_browser(Path(t))
 assert a.run_lane.__name__=="run_lane"
 assert "R80" in a.derive.worker_body()
"""
    subprocess.run(
        [sys.executable, "-c", code],
        cwd=Path(__file__).resolve().parent,
        check=True,
        env=os.environ.copy(),
    )


def test_receipt_fail_stop_and_exact_pairs():
    v = dict(source={}, fused_reverse={}, reverse={})
    r = {
        **v,
        "hardware": False,
        "qualified": False,
        "full_r80": False,
        "stage": "opening",
        "success": False,
    }
    assert validate(r, v) == "ND"
    r["full_r80"] = True
    with pytest.raises(ValueError, match="scope"):
        validate(r, v)
    first = dict(
        teacher_sha256="a",
        witness_sha256="b",
        network_sha256="c",
        clock=48,
        source_digest="d",
        epochs=[{"pack_sha256": "e"}],
        audit_sha256=["f"],
    )
    lanes = [dict(first) for _ in range(4)]
    compare(lanes)
    lanes[3]["network_sha256"] = "wrong"
    with pytest.raises(ValueError, match="exact_variant"):
        compare(lanes)
