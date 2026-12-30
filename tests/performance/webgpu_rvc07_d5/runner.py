"""D5 isolated compilation A/B in fresh browser/device instances; no training."""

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
ORDER = ["baseline", "shared", "shared", "baseline"]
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
    for name in ("compile.mjs", "smoke.mjs", "worker.mjs", "baseline.mjs", "shared.mjs"):
        shutil.copyfile(HERE / name, site / ("d5_" + name))
    baseline = json.loads((d2.HERE / "pins.json").read_text())
    if (
        baseline.pop("fixture_sha256") != identity["fixture_sha256"]
        or identity["bundle_sha256"] != BUNDLE
    ):
        raise ValueError("fixture_pin")
    # Temporarily overlay the two exact pinned candidate sources only while
    # bundling, restoring originals even if compilation fails.
    source = Path(os.environ["D5_SOURCE"])
    names = {
        "optimal_webgpu_actor_vi_rbc.ts": "aff9b0b56602e222930bf6aed72d5349860f7aafd5ebaca46772202cf5ca3032",
        "optimal_webgpu_actor_c_term_shared.ts": "9e14a8e2cada3145df571ed74b39aabebe862294d893380cade6368d4ad16b7a",
    }
    paths = {name: d2.ROOT / "web/worker" / name for name in names}
    if paths["optimal_webgpu_actor_c_term_shared.ts"].exists():
        raise ValueError("unexpected_existing_candidate")
    originals = {name: path.read_bytes() for name, path in paths.items() if path.exists()}
    if any(d2.digest((source / name).read_bytes()) != digest for name, digest in names.items()):
        raise ValueError("candidate_pin")
    try:
        for name in names:
            shutil.copyfile(source / name, paths[name])
        entry = site / "entry_shared.ts"
        entry.write_text(
            (site / "entry.ts").read_text()
            + "\nexport {prepareActorSharedScoreShader} from '"
            + paths["optimal_webgpu_actor_c_term_shared.ts"].as_posix()
            + "';\n"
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
                f"--outfile={site / 'candidate_shared.mjs'}",
            ],
            check=True,
            capture_output=True,
            cwd=d2.ROOT,
        )
    finally:
        for name, path in paths.items():
            if name in originals:
                path.write_bytes(originals[name])
            else:
                path.unlink(missing_ok=True)
    identity["shared_bundle_sha256"] = d2.digest((site / "candidate_shared.mjs").read_bytes())
    if (
        identity["shared_bundle_sha256"]
        != "62272d0e79b33f9edbf38e84e1f7b5f8bf675182d89276e6d8af3fc3daf67f7c"
    ):
        raise ValueError("shared_bundle_pin")
    identity["shared_source_sha256"] = names
    smoke = json.loads(subprocess.check_output(["node", str(site / "d5_smoke.mjs")]))
    if (
        smoke["baseline"]["hashes"] != baseline
        or smoke["shared"]["descriptor_sha256"]
        != "8d2440a3024eda2d566e8b0c24e0232dd4bbd86ef295ebeb7c7b25a617001358"
    ):
        raise ValueError("prospective_pin")
    return d2, identity, smoke


def main():
    with tempfile.TemporaryDirectory(prefix="rvc07-d5-") as tmp:
        site = Path(tmp)
        d2, identity, smoke = pack(site)
        if "--offline" in sys.argv:
            print(json.dumps({"identity": identity, "smoke": smoke}, sort_keys=True))
            return 0
        from playwright.sync_api import sync_playwright

        path = Path(os.environ["D5_RECEIPT"])
        receipt = {
            "schema": "rvc07-d5/1",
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
                                  const w=new Worker('/d5_worker.mjs',{type:'module'}); let pending=Promise.resolve();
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
