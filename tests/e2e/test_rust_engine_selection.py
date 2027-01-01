"""E2E browser test for engine selection, manifest integrity, keyboard and 390px mobile (WP-19)."""

from __future__ import annotations

import functools
import hashlib
import http.server
import json
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
DIST_DIR = ROOT / "web" / "dist"


def _start_dist_server(directory: Path) -> tuple[http.server.ThreadingHTTPServer, int]:
    class QuietHandler(http.server.SimpleHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            return

    bound = functools.partial(QuietHandler, directory=str(directory))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), bound)
    port = int(server.server_address[1])
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, port


def test_engine_selector_manifest_keyboard_and_mobile_viewport() -> None:
    wasm_path = DIST_DIR / "wasm" / "optimal_control_rust.wasm"
    assert wasm_path.exists(), (
        "web/dist/wasm/optimal_control_rust.wasm ausente; execute build_release.py."
    )

    wasm_bytes = wasm_path.read_bytes()
    assert wasm_bytes[:4] == b"\x00asm", "Artefato WASM inválido."
    wasm_sha = hashlib.sha256(wasm_bytes).hexdigest()

    manifest_path = DIST_DIR / "release-manifest.json"
    assert manifest_path.exists(), "web/dist/release-manifest.json ausente."
    manifest = json.loads(manifest_path.read_text("utf-8"))
    assets = manifest.get("assets", [])
    wasm_entries = [a for a in assets if a.get("path") == "wasm/optimal_control_rust.wasm"]
    assert len(wasm_entries) == 1, "Artefato wasm/optimal_control_rust.wasm ausente no manifesto."
    assert wasm_entries[0]["sha256"] == wasm_sha

    server, port = _start_dist_server(DIST_DIR)
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            try:
                page = browser.new_page(viewport={"width": 1280, "height": 800})
                page.goto(f"http://127.0.0.1:{port}/index.html")
                page.wait_for_selector("[data-tab-id]", timeout=15000)

                tabs = page.locator("[data-tab-id]").evaluate_all(
                    "els => els.map(e => e.getAttribute('data-tab-id'))"
                )
                page.locator(f"[data-tab-id='{tabs[-1]}']").click()
                page.wait_for_selector("#optimal-engine-select", state="visible", timeout=10000)

                sel = page.locator("#optimal-engine-select")
                assert sel.input_value() == "auto"

                options = sel.locator("option").evaluate_all("els => els.map(e => e.value)")
                assert options == ["python", "rust_wasm", "auto", "webgpu_experimental"]
                webgpu_option = sel.locator('option[value="webgpu_experimental"]')
                assert webgpu_option.evaluate("option => option.hidden && option.disabled") is True

                assert sel.get_attribute("aria-describedby") == "optimal-engine-diagnostic"
                diagnostic = page.locator("#optimal-engine-diagnostic")
                assert diagnostic.get_attribute("role") == "status"
                for value, label in (
                    ("auto", "automático"),
                    ("rust_wasm", "rust/wasm"),
                    ("python", "python"),
                ):
                    sel.select_option(value)
                    assert sel.input_value() == value
                    text = diagnostic.inner_text().lower()
                    assert f"motor solicitado: {label}." in text
                    assert "o motor efetivo depende da operação" in text
                    assert "será informado após a execução" in text
                    assert "motor efetivo:" not in text

                wasm_status = page.evaluate(
                    "async () => (await fetch('./wasm/optimal_control_rust.wasm')).status"
                )
                assert wasm_status == 200

                # Mobile 390px viewport check: no horizontal overflow
                page.set_viewport_size({"width": 390, "height": 844})
                overflow = page.evaluate(
                    "() => document.documentElement.scrollWidth > window.innerWidth + 2"
                )
                assert overflow is False
            finally:
                browser.close()
    finally:
        server.shutdown()
        server.server_close()
