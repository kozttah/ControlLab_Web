"""D2 isolated compile receipt; pinned Q01 seed0 graph, no training or dispatch."""

import functools
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

ROOT = Path.cwd().resolve()
HERE = Path(__file__).resolve().parent
BROWSER = "151.0.7922.34"


def digest(b):
    return hashlib.sha256(b).hexdigest()


def pack(site):
    # Independent accepted historical Q01 fixture: no call to a trainer.
    sys.path.insert(0, str(ROOT))
    sys.path.insert(0, str(ROOT / "tests/performance/webgpu_rvb_score_native"))
    from rvb_score_fixtures import historical, physical, plain

    problem, cp, _ = historical()
    model, _, physics = physical(problem, cp)
    assert len(model["ir"]["nodes"]) == 90
    wire = json.dumps(plain({"model": model, "physics": physics}), allow_nan=False)
    (site / "fixture.json").write_text(wire)
    (site / "index.html").write_text("<!doctype html><title>D2 isolated init</title>")
    for name in ("diagnose.mjs", "worker.mjs", "smoke.mjs"):
        shutil.copyfile(HERE / name, site / name)
    entry = site / "entry.ts"
    entry.write_text((HERE / "candidate.txt").read_text().replace("ROOT/", ROOT.as_posix() + "/"))
    subprocess.run(
        [
            str(ROOT / "web/node_modules/.bin/esbuild"),
            str(entry),
            "--bundle",
            "--format=esm",
            "--platform=browser",
            "--target=es2022",
            "--legal-comments=none",
            f"--outfile={site / 'candidate.mjs'}",
        ],
        check=True,
        capture_output=True,
        cwd=ROOT,
    )
    return {
        "fixture_sha256": digest(wire.encode()),
        "bundle_sha256": digest((site / "candidate.mjs").read_bytes()),
    }


class Handler(SimpleHTTPRequestHandler):
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map, ".mjs": "text/javascript"}

    def end_headers(self):
        for k, v in {
            "Cross-Origin-Opener-Policy": "same-origin",
            "Cross-Origin-Embedder-Policy": "require-corp",
            "Cache-Control": "no-store",
        }.items():
            self.send_header(k, v)
        super().end_headers()

    def log_message(self, *_):
        pass


def main():
    with tempfile.TemporaryDirectory(prefix="rvc07-d2-") as tmp:
        site = Path(tmp)
        hashes = pack(site)
        # The mock checks exact native call sequence against pinned init,
        # including all 20 shader sources prior to real compilation.
        smoke = json.loads(subprocess.check_output(["node", str(site / "smoke.mjs")], cwd=site))
        expected = json.loads((HERE / "pins.json").read_text())
        if expected.pop("fixture_sha256") != hashes["fixture_sha256"] or expected != smoke:
            raise ValueError("prospective_pin")
        if "--offline" in sys.argv:
            print(json.dumps({"identity": hashes, "smoke": smoke}, sort_keys=True))
            return 0
        from playwright.sync_api import sync_playwright

        path = Path(os.environ["D2_RECEIPT"])
        receipt = {
            "schema": "rvc07-d2/1",
            "diagnostic_only": True,
            "accepted": False,
            "hardware": False,
            "training": False,
            "source": os.environ["CANDIDATE_SHA"],
            "diagnostic_commit": os.environ["GITHUB_SHA"],
            "identity": hashes,
            "expected_shader_sha256": smoke,
            "status": "launch",
        }

        def emit():
            raw = json.dumps(receipt, allow_nan=False, sort_keys=True).encode()
            if len(raw) > 65536:
                raise ValueError("receipt_bound")
            p = path.with_suffix(".tmp")
            p.write_bytes(raw)
            p.replace(path)

        emit()
        server = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Handler, directory=site))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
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
                    if browser.version != BROWSER:
                        raise ValueError("browser_pin")
                    page = browser.new_page()
                    page.goto(f"http://127.0.0.1:{server.server_port}/index.html")

                    def boundary(_, message):
                        if type(message) is not dict or message.get("hashes") != smoke:
                            raise ValueError("boundary_pin")
                        receipt["progress"] = message
                        receipt["status"] = "compile"
                        emit()

                    page.expose_binding("boundary", boundary)
                    r = page.evaluate("""() => new Promise(resolve => {
                      const w=new Worker('/worker.mjs',{type:'module'}); let pending=Promise.resolve();
                      const timer=setTimeout(()=>{w.terminate();resolve({error:'watchdog'});},85000);
                      w.onmessage=e=>{const m=e.data;
                        if(m.progress) {pending=pending.then(()=>window.boundary(m.progress));return;}
                        clearTimeout(timer);w.terminate();pending.then(()=>resolve(m),()=>resolve({error:'boundary'}));
                      };w.onerror=()=>{clearTimeout(timer);w.terminate();resolve({error:'worker'});};w.postMessage(null);
                    })""")
                    result = r.get("result")
                    if result and result["hashes"] == smoke and result["stats"]["forbidden"] == 0:
                        receipt["result"] = result
                        receipt["status"] = "terminal"
                    else:
                        receipt["status"] = "nd"
                    emit()
                    return 0 if receipt["status"] == "terminal" else 1
                finally:
                    browser.close()
        except Exception:
            receipt["status"] = "nd"
            emit()
            return 1
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)


if __name__ == "__main__":
    raise SystemExit(main())
