"""Local test server, restricted to staged static assets."""

import functools
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import zipfile
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def stage(root):
    base = Path(os.environ.get("ROOT", "../..")).resolve()
    py = Path(os.environ.get("PYODIDE", "node_modules/pyodide"))
    for pattern in [
        "*.whl",
        "openblas*.zip",
        "python_stdlib.zip",
        "pyodide.js",
        "pyodide.asm.*",
        "pyodide-lock.json",
    ]:
        for f in py.glob(pattern):
            shutil.copy(f, root)
    with zipfile.ZipFile(
        root / "source.zip", "w", compression=zipfile.ZIP_DEFLATED
    ) as archive:
        for path in (base / "control_lab").rglob("*.py"):
            if path.name != "__init__.py" or path.parent.name == "diagnostics":
                archive.write(path, path.relative_to(base))
        for f in ["cases.py", "bench.py"]:
            if Path(f).exists():
                archive.write(f)
    for f in Path("out").glob("*.wasm"):
        shutil.copy(f, root)
    shutil.copy("worker.js", root)
    (root / "index.html").write_text("<title>ControlLab Rust probe</title>")


def run(root, args):
    server = ThreadingHTTPServer(
        ("127.0.0.1", 0), functools.partial(Quiet, directory=root)
    )
    threading.Thread(target=server.serve_forever, daemon=True).start()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path=os.getenv("CHROMIUM"), headless=True
        )
        print(browser.version, flush=True)
        page = browser.new_page()
        page.on("console", lambda msg: print(msg.text[:180], flush=True))
        page.goto(f"http://127.0.0.1:{server.server_port}/")
        for case in args:
            if not re.fullmatch(
                r"(integrator|gallery|osc|cubic|five|large)",
                case,
            ):
                raise ValueError(case)
            data = page.evaluate(
                """arg=>new Promise((resolve,reject)=>{
                const w=new Worker("worker.js");
                w.onmessage=({data})=>{w.terminate();data.error?reject(Error(data.error)):resolve(data)};
                w.onerror=e=>reject(Error(e.message));w.postMessage(arg);
            })""",
                case.split(":"),
            )
            data["chromium"] = browser.version
            dest = Path("out") / (case.replace(":", "-") + ".json")
            dest.write_text(json.dumps(data))
            print(case, str(data)[:180], flush=True)
        browser.close()
    server.shutdown()


if __name__ == "__main__":
    Path("out").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        stage(Path(tmp))
        run(
            Path(tmp),
            sys.argv[1:] or ["integrator", "gallery", "osc", "cubic", "five", "large"],
        )
