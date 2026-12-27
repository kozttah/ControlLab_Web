"""Old-path regression in the actual candidate. Historical code is unmodified.

Only literal anchors for the source check and changed compiled session bundle
are substituted after independent exact reverse-delta verification.
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import types
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

from source_gate import ROOT, PH, RVT, sha, need, verify, historical_sha, replace_exact
from runtime_reference import derive_quality, CANONICAL

OUTPUT = Path(os.environ.get("RVA_LEGACY_RECEIPT", "/tmp/wg-rva-legacy-receipt.json"))
BROWSER = "151.0.7922.34"

COUNTS = dict(
    teacherChunks=286,
    dispatch=4126,
    submits=2221,
    maps=894,
    copies=2691,
    copyBytes=80506412,
    allocatedBytes=1570148,
    uploadBytes=319172,
    downloadBytes=37328704,
    minibatches=960,
)


def emit(value):
    b = (json.dumps(value, allow_nan=False, sort_keys=True, separators=(",", ":")) + "\n").encode()
    need(len(b) <= 256 * 1024, "legacy_receipt_cap")
    tmp = OUTPUT.with_suffix(".tmp")
    tmp.write_bytes(b)
    tmp.chmod(0o600)
    tmp.replace(OUTPUT)


def load_derived(path, name, text, values):
    module = types.ModuleType(name)
    module.__file__ = str(path)
    module.__dict__.update(values)
    sys.modules[name] = module
    exec(compile(text, str(path), "exec"), module.__dict__)
    return module


def derive_browser(v):
    path = ROOT / RVT / "browser_gate.py"
    raw = path.read_text()
    text = replace_exact(
        raw, "sha(ROOT / path) == digest", "_historical_sha(ROOT / path) == digest"
    )
    text = replace_exact(
        text, "sha(ROOT / name) == expected", "_historical_sha(ROOT / name) == expected"
    )
    text = replace_exact(
        text,
        '"19c2f744a74acca339210cbd8c0844e3ac6bc53af782e3728a902ecc17ea6e42",',
        "_candidate_session_bundle,",
    )
    sys.path.insert(0, str(path.parent))
    return (
        load_derived(
            path,
            "_rva_compose_legacy_rvt",
            text,
            {
                "_historical_sha": lambda p: historical_sha(ROOT, v, p),
                "_candidate_session_bundle": v["bundle"],
            },
        ),
        sha(text.encode()),
    )


def derive_ph(v):
    path = ROOT / PH / "pack.py"
    raw = path.read_text()
    text = replace_exact(
        raw,
        "if sha(root / path) != expected:",
        "if _historical_sha(root / path) != expected:",
    )
    return (
        load_derived(
            path,
            "_rva_compose_legacy_ph",
            text,
            {"_historical_sha": lambda p: historical_sha(ROOT, v, p)},
        ),
        sha(text.encode()),
    )


def physical_and_ring(v, site):
    pack, derived_hash = derive_ph(v)
    source = pack.build(ROOT, site)
    # Exact PH03 packaging source (other than authorized source-check delta),
    # candidate actual compiled bundles; same physical UI and lean Worker.
    assets = json.loads((site / "bundle-manifest.json").read_text())["assets"]
    need(
        all(sha((site / a["path"]).read_bytes()) == a["sha256"] for a in assets),
        "legacy_ph_assets",
    )
    need(
        sha((site / "session.js").read_bytes()) == v["bundle"],
        "legacy_ph_session_bundle",
    )
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}/"
    server = subprocess.Popen(
        [sys.executable, "serve.py", "--port", str(port)],
        cwd=site,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        deadline = time.monotonic() + 30
        while True:
            try:
                with urllib.request.urlopen(url, timeout=1) as response:
                    need(response.status == 200, "legacy_ph_start")
                    break
            except OSError:
                need(
                    server.poll() is None and time.monotonic() < deadline,
                    "legacy_ph_server",
                )
                time.sleep(0.2)
        with urllib.request.urlopen(url, timeout=10) as response:
            need(
                response.status == 200
                and response.headers["Cross-Origin-Embedder-Policy"] == "require-corp",
                "legacy_ph_isolated",
            )
        with sync_playwright() as pw:
            browser = pw.chromium.launch(
                args=[
                    "--enable-unsafe-webgpu",
                    "--use-angle=swiftshader",
                    "--enable-unsafe-swiftshader",
                    "--enable-dawn-features=allow_unsafe_apis",
                ]
            )
            try:
                need(browser.version == BROWSER, "legacy_browser_version")
                page = browser.new_page(accept_downloads=True)
                page.goto(url)
                page.get_by_text("Pacote pronto.", exact=False).wait_for(timeout=30000)
                page.locator("#confirm").check()
                page.locator("#opening").click()
                page.get_by_text("Abertura não admitida;", exact=False).wait_for(timeout=120000)
                need(page.locator("#triplet").is_disabled(), "legacy_ph_triplet_disabled")
                with page.expect_download() as dl:
                    page.locator("#save").click()
                result = json.loads(Path(dl.value.path()).read_text())
                need(
                    result["opening"]["reason"] == "software_refused"
                    and result["status"] == "opening_failed"
                    and result["arms"] == []
                    and result["quality"] is None,
                    "legacy_ph_actual_refusal",
                )
                smoke = page.evaluate("""async () => {
                  const fx=await fetch('/fixture.json').then(r=>r.json());
                  const w=new Worker('/worker.js',{type:'module'});
                  try{return await new Promise((resolve,reject)=>{
                    const timer=setTimeout(()=>reject(Error('software smoke timeout')),300000);
                    w.onmessage=e=>{if(e.data.type==='complete'||e.data.type==='failed'){clearTimeout(timer);resolve(e.data);}};
                    w.onerror=()=>{clearTimeout(timer);reject(Error('worker smoke failure'));};
                    w.postMessage({type:'start',engine:'software_smoke',fixture:fx.ring});
                  });}finally{w.terminate();}
                }""")
                need(
                    smoke["type"] == "complete"
                    and smoke["result"]["software"] is True
                    and smoke["result"]["stage"] == "software_smoke",
                    "legacy_ring_actual",
                )
                n = smoke["result"]["train"]["native"]
                need(
                    (
                        n["teacherChunks"],
                        n["minibatches"],
                        n["diagnosticReads"],
                        n["maps"],
                    )
                    == (20, 48, 0, 18)
                    and smoke["result"]["cleanup"] is True,
                    "legacy_ring_roster",
                )
                return dict(
                    physical_soft_refusal=True,
                    ring_u2_native=n,
                    cleanup=True,
                    derived_pack_hash=derived_hash,
                    source=source,
                    bundle_sha=sha((site / "bundle-manifest.json").read_bytes()),
                )
            finally:
                browser.close()
    finally:
        server.terminate()
        server.wait(timeout=15)


def q01(v, folder):
    raw_receipt = folder / "legacy-q01.json"
    private = folder / "legacy-q01-private"
    os.environ.update(
        RVT_STAGE="u40",
        RVT_PROFILE="q01",
        RVT_SEED="0",
        RVT_RECEIPT=str(raw_receipt),
        RVT_PRIVATE=str(private),
        RVT_SOURCE_MANIFEST="bc51509095284b575df1f3307d8862cae713185f6e1b26b3590deec2a7af91e6",
    )
    # Setup timestamp originates at workflow beginning; no timeout extension.
    os.environ["RVT_SETUP_STARTED"] = os.environ["RVA_COMPOSE_SETUP_STARTED"]
    gate, derived_hash = derive_browser(v)
    try:
        gate.main()
        # Unmodified historical full scientific validator, own independent
        # production CPU plus native same-snapshot raw/represented/FP32 checks.
        quality_check, runtime_quality_hash = derive_quality(composed=False)
        quality_check.main()
    except Exception:
        if raw_receipt.is_file() and raw_receipt.stat().st_size <= 128 * 1024:
            state = json.loads(OUTPUT.read_text())
            state["q01_failure"] = json.loads(raw_receipt.read_text())
            emit(state)
        raise
    finally:
        if private.is_dir():
            shutil.rmtree(private)
    r = json.loads(raw_receipt.read_text())
    need(
        r["stage"] == "complete"
        and r["success"] is True
        and r["science"] is True
        and r["quality"]["status"] == "accepted"
        and r["software"] is True,
        "legacy_q01_science",
    )
    need(
        all(r["native"][k] == want for k, want in COUNTS.items()),
        "legacy_q01_native_exact",
    )
    runtime = r["runtime_stock_reference"]
    need(
        runtime["canonical_checkpoint_sha"] == CANONICAL
        and runtime["actual_checkpoint_sha"] == r["production_reference"]["checkpoint_sha"]
        and runtime["exact_teacher_records"] == 81
        and runtime["actual_work"] == [40, 960, 81, 469422]
        and runtime["max_tol_fraction"] <= 1
        and runtime["all_quality_accepted"] is True
        and r["production_reference"]["actual_updates"] == 40
        and r["production_reference"]["clock"] == 960,
        "legacy_q01_stock_runtime_and_canonical",
    )
    need(
        len(r["boundaries"]) == 41
        and sum(b["progress"]["processed"] for b in r["boundaries"]) == 66816
        and sum(b["progress"]["initial"] + b["progress"]["descent"] for b in r["boundaries"])
        == 469422,
        "legacy_q01_actual_origins_candidates",
    )
    # Keep the complete bounded scientific receipt, not raw detached packets.
    r["derived_browser_sha256"] = derived_hash
    r["runtime_quality_derivative_sha256"] = runtime_quality_hash
    return r


def main():
    v = verify()
    state = dict(
        stage="legacy_start",
        success=False,
        source=v["source"],
        reverse=v["reverse"],
        manifest_paths=v["paths"],
        hardware=False,
        qualified=False,
    )
    emit(state)
    subprocess.run(
        [sys.executable, "scripts/build_release.py", "--verify"],
        cwd=ROOT,
        check=True,
        stdout=subprocess.DEVNULL,
    )
    with tempfile.TemporaryDirectory(prefix="rva06-legacy-") as tmp:
        p = Path(tmp)
        site = p / "site"
        site.mkdir()
        state["stage"] = "physical_and_ring"
        emit(state)
        state["physical_ring"] = physical_and_ring(v, site)
        state["stage"] = "legacy_q01"
        emit(state)
        state["q01"] = q01(v, p)
        state.update(stage="complete_legacy", success=True, elapsed_not_benchmark=True)
        emit(state)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        # Bounded error class only; detailed stage is retained in receipt.
        print("RVA06 legacy regression failure:", type(error).__name__, flush=True)
        sys.exit(1)
