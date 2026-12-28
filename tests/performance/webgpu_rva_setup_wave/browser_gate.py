"""Opening-only real software worker. No training, no first-work benchmark."""

from __future__ import annotations
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import numpy as np
from playwright.sync_api import sync_playwright
from source_gate import ROOT, HERE, verify, need, sha
from check_receipt import MODES, NEG, opening, summarize, validate

OUTPUT = Path(os.environ["RVA_SETUP_RECEIPT"])


def emit(x):
    b = (json.dumps(x, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()
    need(len(b) <= 256 * 1024, "receipt_cap")
    p = OUTPUT.with_suffix(".tmp")
    p.write_bytes(b)
    p.chmod(0o600)
    p.replace(OUTPUT)


def fixture():
    sys.path.insert(0, str(ROOT))
    p = ROOT / "tests/performance/webgpu_rvi_selective_train/scan_split_a2/quality_check.py"
    spec = importlib.util.spec_from_file_location("_setup_fixture", p)
    need(spec and spec.loader, "fixture_loader")
    q = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(q)
    from control_lab.optimization.optimal_control.webgpu_rvi_selective_train_reference import (
        reference_inputs,
    )

    problem, u = q.problem_for("u40", "q01", 0)
    raw = problem.to_dict()
    d = reference_inputs(problem)
    identity = d["identity"]
    need(u == 40 and identity["graph_nodes"] == 90, "fixture")

    def b(x):
        return np.asarray(x, dtype="<f4", order="C").tobytes()

    physical = d["hi_lo"].astype("<f4")
    pbytes = b"".join(b(a) for a in d["initial32"])
    splits = b(np.concatenate((d["split32"]["train"], d["split32"]["validation"])))
    data = [
        (2, b(physical[0, :133]) + pbytes),
        (6, b(physical)),
        (8, splits),
        (13, pbytes + bytes((2 * 323 + 64) * 4)),
        (16, bytes(128)),
    ]
    ids = {
        "typed_hash": identity["typed_hash"],
        "raw_hash": reference_inputs(problem, raw=q.bridge_json_identity(raw))["identity"][
            "raw_hash"
        ],
        "upload_hashes": [[i, len(v), sha(v)] for i, v in data],
    }
    need(
        ids["typed_hash"] == "a9069316b53fccc3d49bd6918446398078a82dfd51627aa5e2131f677b0a682e"
        and ids["raw_hash"] == "e16f4fa97618341e1da4e98820ca220e9aa555c820f8266c07db62323d92759e",
        "stock_identity",
    )
    return raw, ids


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


PAGE = """mode=>new Promise(resolve=>{const w=new Worker('/worker.mjs',{type:'module'});const end=x=>{clearTimeout(timer);w.terminate();resolve(x);};const timer=setTimeout(()=>end({success:false,mode,reason:'outer_timeout'}),150000);w.onerror=()=>end({success:false,mode,reason:'worker_event'});w.onmessage=e=>end(e.data);w.postMessage(mode);})"""


def main():
    v = verify()
    state = {
        "source": v["source"],
        "reverse": {k: v[k] for k in ("setup_reverse", "fusion_reverse", "nested")},
        "stage": "preflight",
        "success": False,
        "hardware": False,
        "qualified": False,
        "scope": "software_opening_only_no_training_no_first_compute",
        "rows": [],
    }
    emit(state)
    subprocess.run(
        [sys.executable, "scripts/build_release.py", "--verify"],
        cwd=ROOT,
        check=True,
        stdout=subprocess.DEVNULL,
    )
    raw, ids = fixture()
    state["fixture"] = ids
    emit(state)
    with tempfile.TemporaryDirectory(prefix="rva11-") as tmp:
        p = Path(tmp)
        (p / "dist").symlink_to(ROOT / "web/dist", target_is_directory=True)
        (p / "index.html").write_text("<!doctype html><title>F9 setup gate</title>")
        (p / "fixture.json").write_text(
            json.dumps({"raw": raw}, allow_nan=False, separators=(",", ":"))
        )
        shutil.copyfile(HERE / "worker.mjs", p / "worker.mjs")
        builds = {}
        for name, entry in [
            ("session", "optimal_webgpu_rvi_selective_train_session.ts"),
            ("registry", "pyproxy_guard.ts"),
        ]:
            dest = p / (name + ".js")
            subprocess.run(
                [
                    str(ROOT / "web/node_modules/.bin/esbuild"),
                    str(ROOT / "web/worker" / entry),
                    "--bundle",
                    "--format=esm",
                    "--platform=browser",
                    "--target=es2022",
                    "--legal-comments=none",
                    f"--outfile={dest}",
                ],
                cwd=ROOT,
                check=True,
                capture_output=True,
            )
            builds[name] = sha(dest.read_bytes())
        need(
            builds == json.loads((HERE / "BUNDLE_SHA256.json").read_text()),
            "canonical_bundle_pin",
        )
        state["builds"] = builds
        emit(state)
        server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Quiet, directory=p))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with sync_playwright() as pw:
                for mode in MODES + NEG:
                    state["stage"] = "opening_" + mode
                    emit(state)
                    browser = pw.chromium.launch(
                        args=[
                            "--enable-unsafe-webgpu",
                            "--use-angle=swiftshader",
                            "--enable-unsafe-swiftshader",
                            "--enable-dawn-features=allow_unsafe_apis",
                        ]
                    )
                    try:
                        need(browser.version == "151.0.7922.34", "browser_version")
                        page = browser.new_page()
                        errors = []
                        page.on("pageerror", lambda _: errors.append(1))
                        page.goto(f"http://127.0.0.1:{server.server_port}/index.html")
                        r = page.evaluate(PAGE, mode)
                        if not isinstance(r, dict) or r.get("success") is not True or errors:
                            state["failure"] = {
                                k: r[k]
                                for k in ("reason", "mode", "events", "cleanup")
                                if isinstance(r, dict) and k in r
                            }
                            emit(state)
                            raise ValueError("actual_worker_failed")
                    finally:
                        browser.close()
                    opening(r, ids)
                    state["rows"].append(r)
                    emit(state)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)
    state.update(stage="complete", success=True, summary=summarize(state["rows"][:10]))
    validate(state)
    emit(state)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(
            "RVA11 opening failure:",
            str(e)
            if isinstance(e, ValueError) and str(e).replace("_", "").isalnum()
            else type(e).__name__,
            flush=True,
        )
        sys.exit(1)
