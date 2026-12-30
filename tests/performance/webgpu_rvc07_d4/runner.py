"""D4 isolated compilation A/B in fresh browser/device instances; no training."""

import functools
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
from http.server import ThreadingHTTPServer

HERE = Path(__file__).resolve().parent
ORDER = ["baseline", "omission", "omission", "baseline"]
BUNDLE = "536eacf0879fcfad676e63df8341ec162bd3496560b1fa4c9d9e1561749bdf5b"
FLAGS = [
    "--enable-unsafe-webgpu",
    "--use-angle=swiftshader",
    "--enable-unsafe-swiftshader",
    "--enable-dawn-features=allow_unsafe_apis",
    "--disable-gpu-shader-disk-cache",
    "--disable-gpu-program-cache",
]


def load_d2():
    spec = importlib.util.spec_from_file_location("pinned_d2", HERE.parent / "d2" / "runner.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def pack(site):
    d2 = load_d2()
    identity = d2.pack(site)
    for name in ("compile.mjs", "smoke.mjs", "worker.mjs", "diagnose.mjs"):
        shutil.copyfile(HERE / name, site / ("d4_" + name))
    baseline = json.loads((d2.HERE / "pins.json").read_text())
    if (
        baseline.pop("fixture_sha256") != identity["fixture_sha256"]
        or identity["bundle_sha256"] != BUNDLE
    ):
        raise ValueError("fixture_pin")
    # Compile the authorized source overlay adjacent to the pinned source so
    # relative imports resolve identically. The original checkout stays intact.
    source = Path(os.environ["D4_SOURCE"])
    candidate = d2.ROOT / "web/worker/rvc07_d4_actor_overlay.ts"
    if (
        candidate.exists()
        or d2.digest(source.read_bytes())
        != "8e842dfd6d5cafe3c3b094f2879b7a3b32e14cc0cdae84553d8242dcc15c7e2a"
    ):
        raise ValueError("candidate_pin")
    try:
        shutil.copyfile(source, candidate)
        entry = site / "entry_omission.ts"
        entry.write_text(
            (site / "entry.ts")
            .read_text()
            .replace("optimal_webgpu_actor_vi_rbc.ts", candidate.name)
        )
        subprocess.run(
            [
                str(d2.ROOT / "web/node_modules/.bin/esbuild"),
                str(entry),
                "--bundle",
                "--format=esm",
                "--platform=browser",
                "--target=es2022",
                "--legal-comments=none",
                f"--outfile={site / 'candidate_omission.mjs'}",
            ],
            check=True,
            capture_output=True,
            cwd=d2.ROOT,
        )
    finally:
        candidate.unlink(missing_ok=True)
    identity["omission_bundle_sha256"] = d2.digest((site / "candidate_omission.mjs").read_bytes())
    if (
        identity["omission_bundle_sha256"]
        != "2f458b56c78d868bde1b7cb223a7990d8a13d057611e7d042d2a1b594a6cf24c"
    ):
        raise ValueError("omission_bundle_pin")
    identity["omission_source_sha256"] = d2.digest(source.read_bytes())
    smoke = json.loads(subprocess.check_output(["node", str(site / "d4_smoke.mjs")]))
    if (
        smoke["baseline"]["hashes"] != baseline
        or smoke["omission"]["descriptor_sha256"]
        != "e552d3a709f0cb05f0aaf22cc175862ce30d0c556f1c2ba4ca09071be121476e"
    ):
        raise ValueError("prospective_pin")
    return d2, identity, smoke


def main():
    with tempfile.TemporaryDirectory(prefix="rvc07-d4-") as tmp:
        site = Path(tmp)
        d2, identity, smoke = pack(site)
        if "--offline" in sys.argv:
            print(json.dumps({"identity": identity, "smoke": smoke}, sort_keys=True))
            return 0
        from playwright.sync_api import sync_playwright

        path = Path(os.environ["D4_RECEIPT"])
        receipt = {
            "schema": "rvc07-d4/1",
            "diagnostic_only": True,
            "compiler_replay_only": True,
            "accepted": False,
            "hardware": False,
            "training": False,
            "source": os.environ["CANDIDATE_SHA"],
            "diagnostic_commit": os.environ["GITHUB_SHA"],
            "identity": identity,
            "smoke": smoke,
            "order": ORDER,
            "flags": FLAGS,
            "browser": d2.BROWSER,
            "fresh_browser_process_and_profile_per_arm": True,
            "system_cache_not_measured": True,
            "arms": [],
            "status": "launch",
        }

        def emit():
            raw = json.dumps(receipt, allow_nan=False, sort_keys=True).encode()
            if len(raw) > 131072:
                raise ValueError("receipt_bound")
            p = path.with_suffix(".tmp")
            p.write_bytes(raw)
            p.replace(path)

        def valid(message, mode):
            return (
                type(message) is dict
                and message.get("hashes") == smoke[mode]["hashes"]
                and message.get("descriptor_sha256") == smoke[mode]["descriptor_sha256"]
                and message.get("mode") == mode
                and message.get("timeout") == 75000
                and message.get("training") is False
                and message.get("dispatches") == 0
                and message.get("stats", {}).get("forbidden") == 0
            )

        emit()
        server = ThreadingHTTPServer(
            ("127.0.0.1", 0), functools.partial(d2.Handler, directory=site)
        )
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with sync_playwright() as pw:
                for mode in ORDER:
                    arm = {"mode": mode, "status": "launch"}
                    receipt["arms"].append(arm)
                    emit()
                    # Playwright launch creates a separate Chromium process
                    # with a fresh temporary profile; no device sharing.
                    browser = None
                    try:
                        browser = pw.chromium.launch(args=FLAGS)
                        try:
                            if browser.version != d2.BROWSER:
                                raise ValueError("browser_pin")
                            page = browser.new_page()
                            page.goto(f"http://127.0.0.1:{server.server_port}/index.html")

                            def boundary(_, message):
                                if not valid(message, mode):
                                    raise ValueError("boundary_pin")
                                arm["progress"] = message
                                arm["status"] = "compile"
                                emit()

                            page.expose_binding("boundary", boundary)
                            result = page.evaluate(
                                """mode => new Promise(resolve => {
                                  const w=new Worker('/d4_worker.mjs',{type:'module'}); let pending=Promise.resolve();
                                  const timer=setTimeout(()=>{w.terminate();pending.then(()=>resolve({error:'watchdog'}),()=>resolve({error:'boundary'}));},85000);
                                  w.onmessage=e=>{const m=e.data;
                                    if(m.progress){pending=pending.then(()=>window.boundary(m.progress));return;}
                                    clearTimeout(timer);w.terminate();pending.then(()=>resolve(m),()=>resolve({error:'boundary'}));
                                  };w.onerror=()=>{clearTimeout(timer);w.terminate();pending.then(()=>resolve({error:'worker'}),()=>resolve({error:'boundary'}));};w.postMessage(mode);
                                })""",
                                mode,
                            )
                            value = result.get("result")
                            if (
                                valid(value, mode)
                                and value["stats"]["allocation"] == value["stats"]["destroy"]
                            ):
                                arm["result"] = value
                                arm["status"] = "terminal"
                            else:
                                arm["status"] = "nd"
                                error = result.get("error")
                                arm["reason"] = (
                                    error
                                    if error
                                    in ("watchdog", "boundary", "worker", "adapter", "context")
                                    else "other"
                                )
                        finally:
                            browser.close()
                            browser = None
                    except Exception:
                        arm["status"] = "nd"
                        arm["reason"] = "other"
                    finally:
                        if browser is not None:
                            browser.close()
                    emit()
            receipt["status"] = "terminal"
            emit()
            # Diagnostic failures/timeouts remain in each arm; do not convert
            # a complete receipt into a scientific or performance acceptance.
            return 0
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)


if __name__ == "__main__":
    raise SystemExit(main())
