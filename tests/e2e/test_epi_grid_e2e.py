"""Validação ponta a ponta (E2E) do EPI em Malha Uniforme e Adaptativa na bancada de Controle Ótimo (WP-EPI-28)."""

from __future__ import annotations

import functools
import json
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
DIST = ROOT / "web" / "dist"


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        return


def main() -> int:
    srv = ThreadingHTTPServer(
        ("127.0.0.1", 0), functools.partial(QuietHandler, directory=str(DIST))
    )
    port = srv.server_address[1]
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            errors: list[str] = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(f"http://127.0.0.1:{port}/", wait_until="networkidle")
            page.click("#tab-optimal_control")
            page.wait_for_selector("#optimal-grid-kind")

            # 1. Malha Uniforme 1D + EPI em malha
            page.select_option("#optimal-grid-kind", "uniform")
            page.select_option("#optimal-grid-solver-method", "epi_grid")
            page.fill("#optimal-epi-policies", "8")
            page.fill("#optimal-epi-generations", "3")
            page.click("#optimal-solve")
            page.wait_for_function(
                "() => { const t = document.querySelector('#optimal-status')?.textContent || ''; return t.includes('Treinamento EPI concluído') && t.includes('malha uniforme'); }",
                timeout=20000,
            )
            msg_1d_uniform = page.locator("#optimal-status").text_content() or ""

            # 2. Malha Adaptativa 1D + EPI em malha + Ressimulação sem retreinar
            page.select_option("#optimal-grid-kind", "adaptive")
            page.click("#optimal-solve")
            page.wait_for_function(
                "() => { const t = document.querySelector('#optimal-status')?.textContent || ''; return t.includes('Treinamento EPI concluído') && t.includes('malha adaptativa'); }",
                timeout=20000,
            )
            msg_1d_adaptive = page.locator("#optimal-status").text_content() or ""

            page.fill("#optimal-epi-custom-start", "0,6")
            page.click("#optimal-epi-resimulate")
            page.wait_for_function(
                "() => (document.querySelector('#optimal-status')?.textContent || '').includes('Simulação EPI concluída')",
                timeout=15000,
            )
            msg_1d_resim = page.locator("#optimal-status").text_content() or ""

            # 3. Malha Adaptativa 2D + EPI em malha
            page.select_option("#optimal-states-count", "2")
            page.select_option("#optimal-grid-kind", "adaptive")
            page.select_option("#optimal-grid-solver-method", "epi_grid")
            page.click("#optimal-solve")
            page.wait_for_function(
                "() => { const t = document.querySelector('#optimal-status')?.textContent || ''; return t.includes('Treinamento EPI concluído') && t.includes('malha adaptativa'); }",
                timeout=25000,
            )
            msg_2d_adaptive = page.locator("#optimal-status").text_content() or ""

            # 4. Malha Uniforme 4D + EPI em malha (adaptativa deve ficar desabilitada em 4D)
            page.select_option("#optimal-states-count", "4")
            adaptive_disabled_4d = page.evaluate(
                "() => Boolean(document.querySelector('#optimal-grid-kind option[value=\"adaptive\"]')?.disabled)"
            )
            assert adaptive_disabled_4d, "Malha adaptativa deve ficar desabilitada para 4 estados"
            epi_grid_disabled_4d = page.evaluate(
                "() => Boolean(document.querySelector('#optimal-grid-solver-method option[value=\"epi_grid\"]')?.disabled)"
            )
            assert not epi_grid_disabled_4d, (
                "EPI em malha uniforme deve ficar habilitado para 4 estados"
            )
            page.select_option("#optimal-grid-kind", "uniform")
            page.select_option("#optimal-grid-solver-method", "epi_grid")
            for idx in range(4):
                page.fill(f"#optimal-state-points-{idx}", "3")
            page.fill("#optimal-epi-policies", "6")
            page.fill("#optimal-epi-generations", "2")
            page.click("#optimal-solve")
            page.wait_for_function(
                "() => { const t = document.querySelector('#optimal-status')?.textContent || ''; return t.includes('Treinamento EPI concluído') && t.includes('malha uniforme'); }",
                timeout=25000,
            )
            msg_4d_uniform = page.locator("#optimal-status").text_content() or ""

            assert errors == [], f"Erros de página inesperados: {errors}"
            print(
                json.dumps(
                    {
                        "status": "PASS",
                        "uniform_1d": msg_1d_uniform,
                        "adaptive_1d": msg_1d_adaptive,
                        "resim_1d": msg_1d_resim,
                        "adaptive_2d": msg_2d_adaptive,
                        "uniform_4d": msg_4d_uniform,
                        "adaptive_disabled_4d": adaptive_disabled_4d,
                        "page_errors": errors,
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
            browser.close()
    finally:
        srv.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
