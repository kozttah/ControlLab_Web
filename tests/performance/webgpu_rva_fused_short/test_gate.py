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
    assert (
        len(v["fused_reverse"]) == 4
        and len(v["setup_reverse"]) == 7
        and len(v["a3_reverse"]) == 8
        and len(v["reverse"]) >= 13
    )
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
import tempfile,os
import browser_gate as b
os.environ.pop("RVI03_RECEIPT",None)
os.environ["RVA_COMPOSE_SETUP_STARTED"]="123"
with tempfile.TemporaryDirectory() as t:
 a=b.load_a2_browser(Path(t))
 assert a.run_lane.__name__=="run_lane"
 assert "R80" in a.derive.worker_body()
 v=b.verify(environment=False)
 legacy,old=a.setup_ancestor(v,Path(t))
 gate,_=legacy.derive_browser(v)
 assert callable(gate.load_module(gate.OLD/"browser_gate.py","_r80_release_check").verify_dist)
 assert os.environ["RVI03_RECEIPT"]==str(Path(t)/"legacy-release-unused.json")
 assert os.environ["RVT_SETUP_STARTED"]=="123"
 base=dict(teacher_sha256="a",witness_sha256="b",network_sha256="c",clock=48,epochs=[{"pack_sha256":"e"}],audit_sha256=["f"])
 lanes=[dict(base,source_digest=format(i+1,"064x")) for i in range(4)]
 b.compare(lanes)
 lanes[3]["witness_sha256"]="changed"
 try:b.compare(lanes)
 except ValueError as e:assert str(e)=="cross_variant_exact"
 else:raise AssertionError("witness corruption not refused")

"""
    subprocess.run(
        [sys.executable, "-c", code],
        cwd=Path(__file__).resolve().parent,
        check=True,
        env=os.environ.copy(),
    )


def test_receipt_fail_stop_and_exact_pairs():
    v = dict(source={}, fused_reverse={}, setup_reverse={}, reverse={})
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
    lanes = [dict(first, source_digest=format(i + 1, "064x")) for i in range(4)]
    compare(lanes)
    lanes[3]["source_digest"] = lanes[0]["source_digest"]
    with pytest.raises(ValueError, match="own_source_session_digests"):
        compare(lanes)
    lanes[3]["source_digest"] = format(4, "064x")
    lanes[3]["network_sha256"] = "wrong"
    with pytest.raises(ValueError, match="exact_variant"):
        compare(lanes)


def test_regular_session_bundle_pin(tmp_path):
    import hashlib
    import json
    from source_gate import ROOT, HERE, load_a2

    out = tmp_path / "session.js"
    meta = tmp_path / "meta.json"
    binary = ROOT / "web/node_modules/.bin/esbuild"
    assert subprocess.check_output([str(binary), "--version"], cwd=ROOT).strip() == b"0.25.5"
    subprocess.run(
        [
            str(binary),
            str(ROOT / "web/worker/optimal_webgpu_rvi_selective_train_session.ts"),
            "--bundle",
            "--format=esm",
            "--platform=browser",
            "--target=es2022",
            "--legal-comments=none",
            f"--outfile={out}",
            f"--metafile={meta}",
        ],
        cwd=ROOT,
        check=True,
        capture_output=True,
    )
    rows = load_a2().manifest(HERE / "SOURCE_SHA256.txt")
    inputs = json.loads(meta.read_text())["inputs"]
    assert len(inputs) == 19
    for n in set(inputs) | {"web/package-lock.json"}:
        p = ROOT / n
        assert p.resolve().is_relative_to(ROOT) and not p.is_symlink()
        assert rows[n] == hashlib.sha256(p.read_bytes()).hexdigest()
    side = json.loads((HERE / "SEAM_DELTA.json").read_text())
    assert hashlib.sha256(out.read_bytes()).hexdigest() == side["session_bundle_sha256"]
