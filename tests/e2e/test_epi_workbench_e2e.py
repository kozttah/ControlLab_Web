"""Validação ponta a ponta (E2E) da integração experimental EPI WebGPU na bancada de Controle Ótimo (WP-EPI-26 §3.9).

Nota metodológica:
    Executa em Chromium com SwiftShader (emulação em software de WebGPU) apenas
    para validação funcional da aplicação construída em `web/dist/`. Não substitui
    nem equivale a medições em GPU física.
"""

from __future__ import annotations

import functools
import http.server
import json
import socketserver
import threading
import zipfile
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
DIST_DIR = ROOT / "web" / "dist"

WEBGPU_CHROMIUM_ARGS = [
    "--enable-unsafe-webgpu",
    "--enable-features=Vulkan",
    "--use-gl=angle",
    "--use-angle=swiftshader",
    "--enable-unsafe-swiftshader",
    "--disable-gpu-sandbox",
]


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        return


class _ReuseServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True


def _start_dist_server(dist_dir: Path) -> tuple[_ReuseServer, int]:
    handler = functools.partial(_QuietHandler, directory=str(dist_dir))
    server = _ReuseServer(("127.0.0.1", 0), handler)
    port = int(server.server_address[1])
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, port


def run_epi_workbench_e2e(tmp_dir: Path) -> dict[str, object]:
    """Executa o fluxo completo §3.9 contra `web/dist/` e retorna relatório estruturado."""
    if (
        not (DIST_DIR / "index.html").exists()
        or not (DIST_DIR / "worker" / "epi_worker.js").exists()
    ):
        msg = "web/dist/ incompleto: execute `npm --prefix web run build` antes do E2E."
        raise RuntimeError(msg)

    server, port = _start_dist_server(DIST_DIR)
    base_url = f"http://127.0.0.1:{port}/"
    report: dict[str, object] = {
        "emulated_swiftshader_functional_only": True,
        "physical_gpu_validation": False,
        "checks": {},
        "viewports": {},
        "page_errors": [],
    }
    checks = report["checks"]
    assert isinstance(checks, dict)
    page_errors = report["page_errors"]
    assert isinstance(page_errors, list)

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True, args=WEBGPU_CHROMIUM_ARGS)
            try:
                # ================================================================
                # Contexto 1: Desktop (1280x800) — fluxo completo com WebGPU ativo
                # ================================================================
                ctx = browser.new_context(
                    viewport={"width": 1280, "height": 800},
                    accept_downloads=True,
                )
                page = ctx.new_page()
                page.on("pageerror", lambda err: page_errors.append(str(err)))

                page.goto(base_url, wait_until="domcontentloaded")
                page.wait_for_selector("#tab-optimal_control", timeout=20000)

                # 1. Abrir bancada de Controle Ótimo
                page.click("#tab-optimal_control")
                page.wait_for_selector("#optimal-control-bench:not([hidden])", timeout=10000)

                # Verificar que EPI NÃO é método padrão e malha tradicional permanece intacta
                assert page.locator("#optimal-mode").input_value() == "grid"
                checks["default_not_epi"] = True

                # 2. Carregar exemplo térmico 6D da galeria
                page.select_option("#optimal-example", "meshless-thermal")
                page.click("#optimal-load-example")
                assert page.locator("#optimal-mode").input_value() == "meshless"
                assert (
                    page.locator("#optimal-meshless-training-method").input_value() != "epi_webgpu"
                )
                assert page.locator("#optimal-states-count").input_value() == "6"
                assert page.locator("#optimal-actions-count").input_value() == "2"
                checks["thermal_6d_loaded"] = True

                # 3. Selecionar EPI (experimental)
                page.select_option("#optimal-meshless-training-method", "epi_webgpu")
                page.wait_for_selector("#optimal-epi-panel:not([hidden])", timeout=10000)

                # Verificar seletor padrão = fixed e ausência de *_critic
                selector_options = page.locator("#optimal-epi-selector-mode option").evaluate_all(
                    "els => els.map(e => e.value)"
                )
                assert page.locator("#optimal-epi-selector-mode").input_value() == "fixed"
                assert not any("critic" in v for v in selector_options), selector_options
                assert page.locator(".optimal-engine-row").is_hidden()
                checks["epi_panel_and_selectors_clean"] = True

                # Aguardar sonda WebGPU identificar software/SwiftShader ou dispositivo ativo
                page.wait_for_function(
                    """() => {
                        const el = document.querySelector('#optimal-epi-device-banner');
                        return el && el.dataset.state && el.dataset.state !== 'pending';
                    }""",
                    timeout=15000,
                )
                device_state = page.locator("#optimal-epi-device-banner").get_attribute(
                    "data-state"
                )
                device_text = page.locator("#optimal-epi-device-banner").inner_text()
                assert device_state in {"software_emulated", "physical", "unidentified"}, (
                    device_text
                )
                checks["webgpu_probe_state"] = device_state

                # 4. Configurar orçamento rápido e verificar sistema AST->WGSL
                page.fill("#optimal-epi-policies", "8")
                page.fill("#optimal-epi-generations", "3")
                page.fill("#optimal-epi-basis-units", "16")
                page.fill("#optimal-epi-collocation-points", "128")
                page.locator("#optimal-epi-advanced summary").click()
                page.fill("#optimal-epi-eval-sweeps", "6")
                page.click("#optimal-prepare")
                page.wait_for_function(
                    """() => (document.querySelector('#optimal-preview')?.textContent || '').includes('AST→WGSL')""",
                    timeout=15000,
                )
                preview_text = page.locator("#optimal-preview").inner_text()
                assert "6 estados, 2 ações" in preview_text
                checks["thermal_6d_ast_wgsl_prepared"] = True

                # 5 & 6. Treinar em WebGPU e acompanhar progresso + resultados
                page.click("#optimal-solve")
                page.wait_for_function(
                    """() => (document.querySelector('#optimal-status')?.textContent || '').includes('Treinamento EPI concluído')""",
                    timeout=120000,
                )
                status_after_train = page.locator("#optimal-status").inner_text()
                assert page.locator("#optimal-epi-post-train").is_visible()
                assert page.locator("#optimal-solve-result svg.epi-cost-plot").count() >= 1
                assert page.locator("#optimal-solve-result svg.epi-specialist-plot").count() >= 1
                assert page.locator("#optimal-solve-result .optimal-time-charts svg").count() >= 2
                sci_text = (
                    page.locator("#optimal-solve-result .epi-scientific-drawer").text_content()
                    or ""
                )
                assert "user_ast_wgsl" in sci_text, sci_text
                checks["thermal_6d_trained_and_rendered"] = status_after_train
                checks["thermal_6d_kernel_used_user_ast_wgsl"] = True

                # 7. Simular nova condição inicial e trocar seletor sem retreinar
                page.select_option("#optimal-epi-active-selector", "switch_opt")
                page.fill("#optimal-epi-custom-start", "0,4; 0,3; 0,2; -0,3; -0,2; 0,1")
                page.click("#optimal-epi-resimulate")
                page.wait_for_function(
                    """() => (document.querySelector('#optimal-status')?.textContent || '').includes('Simulação EPI concluída')""",
                    timeout=30000,
                )
                assert "Chaveamento completo" in page.locator("#optimal-status").inner_text()
                checks["resimulate_custom_start_no_retrain"] = True

                # 8. Comparar os 5 seletores sem retreinar
                page.fill("#optimal-epi-custom-start", "")
                page.click("#optimal-epi-compare")
                page.wait_for_function(
                    """() => document.querySelectorAll('#optimal-solve-result .epi-comparison-section tbody tr').length === 5""",
                    timeout=60000,
                )
                checks["compare_5_selectors_no_retrain"] = True

                # 9. Salvar .ctrlab (aguardando motor Pyodide ficar pronto) e reabrir projeto
                page.wait_for_function(
                    """() => {
                        const btn = document.querySelector('#btn-header-export-ctrlab');
                        return btn && !btn.disabled;
                    }""",
                    timeout=120000,
                )
                page.click("#btn-header-export-ctrlab")
                page.wait_for_selector("#controllab-export-modal:not([hidden])", timeout=30000)
                with page.expect_download(timeout=30000) as dl_info:
                    page.click("#export-modal-download")
                download = dl_info.value
                page.click("#export-modal-close")
                ctrlab_path = tmp_dir / "epi_thermal_6d.ctrlab"
                download.save_as(str(ctrlab_path))
                assert ctrlab_path.exists() and ctrlab_path.stat().st_size > 1000
                with zipfile.ZipFile(ctrlab_path) as zf:
                    assert "exports/epi_control.json" in zf.namelist()
                    epi_json = json.loads(zf.read("exports/epi_control.json").decode("utf-8"))
                    assert epi_json["schema"] == "controllab-epi-workbench/1"
                    assert epi_json["production_enabled"] is False
                checks["ctrlab_saved_with_epi_artifact"] = True

                # Recarregar página e reabrir o .ctrlab salvo
                page.reload(wait_until="domcontentloaded")
                page.wait_for_function(
                    """() => {
                        const btn = document.querySelector('#btn-header-open-ctrlab');
                        return btn && !btn.disabled;
                    }""",
                    timeout=120000,
                )
                page.set_input_files("#ctrlab-file-input", str(ctrlab_path))
                page.wait_for_selector("#optimal-epi-post-train:not([hidden])", timeout=30000)
                assert (
                    page.locator("#optimal-meshless-training-method").input_value() == "epi_webgpu"
                )
                assert page.locator("#optimal-states-count").input_value() == "6"
                checks["ctrlab_reopened_epi_restored"] = True

                # 10. Repetir simulação após reabertura sem retreinamento
                page.select_option("#optimal-epi-active-selector", "memory")
                page.click("#optimal-epi-resimulate")
                page.wait_for_function(
                    """() => (document.querySelector('#optimal-status')?.textContent || '').includes('Simulação EPI concluída')""",
                    timeout=30000,
                )
                checks["repeat_simulation_after_reopen"] = True

                # Verificar detecção de alteração incompatível no problema após treino
                orig_dyn = page.locator("#optimal-dynamics-0").input_value()
                page.fill("#optimal-dynamics-0", f"{orig_dyn} - 0,05*x1")
                page.wait_for_selector("#optimal-epi-stale-notice:not([hidden])", timeout=5000)
                assert page.locator("#optimal-epi-resimulate").is_disabled()
                checks["stale_controller_detected_and_blocked"] = True

                # 11. Problema personalizado 4D fora dos benchmarks internos
                page.select_option("#optimal-states-count", "4")
                page.select_option("#optimal-actions-count", "2")
                custom_dynamics = [
                    "-0,35*x1 + 0,45*x2 + 1,3*u1",
                    "-0,45*x2 + 0,2*x3 - 0,1*x2^3",
                    "-0,35*x3 + 0,45*x4 + 1,3*u2",
                    "-0,5*x4 + 0,2*x1",
                ]
                for idx, expr in enumerate(custom_dynamics):
                    page.fill(f"#optimal-dynamics-{idx}", expr)
                    page.fill(f"#optimal-target-lower-{idx}", "-0,22")
                    page.fill(f"#optimal-target-upper-{idx}", "0,22")
                page.select_option("#optimal-cost-mode", "quadratic")
                page.fill("#optimal-cost-constant", "0,25")
                for idx in range(4):
                    page.fill(f"#optimal-cost-state-{idx}", "0,8")
                page.fill("#optimal-cost-action-0-0", "0,2")
                page.fill("#optimal-cost-action-1-1", "0,2")
                page.fill("#optimal-dt", "0,2")
                page.locator("details:has(#optimal-meshless-arrival) summary").click()
                page.fill("#optimal-meshless-arrival", "4")
                page.fill("#optimal-meshless-starts", "0,6; -0,4; 0,5; -0,3\n-0,5; 0,4; -0,4; 0,5")
                page.fill("#optimal-epi-policies", "8")
                page.fill("#optimal-epi-generations", "2")
                page.fill("#optimal-epi-basis-units", "12")
                page.fill("#optimal-epi-collocation-points", "96")
                page.click("#optimal-prepare")
                page.wait_for_function(
                    """() => (document.querySelector('#optimal-preview')?.textContent || '').includes('4 estados, 2 ações')""",
                    timeout=15000,
                )
                page.click("#optimal-solve")
                page.wait_for_function(
                    """() => (document.querySelector('#optimal-status')?.textContent || '').includes('Treinamento EPI concluído')""",
                    timeout=120000,
                )
                checks["custom_4d_problem_trained_in_webgpu"] = page.locator(
                    "#optimal-status"
                ).inner_text()

                # 12. Cancelar um treinamento EPI em andamento
                page.fill("#optimal-epi-policies", "32")
                page.fill("#optimal-epi-generations", "25")
                page.fill("#optimal-epi-basis-units", "32")
                page.fill("#optimal-epi-collocation-points", "384")
                page.click("#optimal-solve")
                page.wait_for_function(
                    """() => !document.querySelector('#optimal-cancel')?.disabled""",
                    timeout=10000,
                )
                page.wait_for_timeout(400)
                page.click("#optimal-cancel")
                page.wait_for_function(
                    """() => (document.querySelector('#optimal-status')?.textContent || '').includes('cancelada')""",
                    timeout=15000,
                )
                assert not page.locator("#optimal-solve").is_disabled()
                checks["cancel_epi_training_clean"] = True

                # 13. Verificar ausência de regressão nos demais métodos (voltar para malha)
                page.select_option("#optimal-mode", "grid")
                assert page.locator("#optimal-epi-panel").is_hidden()
                assert page.locator(".optimal-engine-row").is_visible()
                page.select_option("#optimal-example", "0")
                page.click("#optimal-load-example")
                page.click("#optimal-prepare")
                page.wait_for_function(
                    """() => (document.querySelector('#optimal-preview')?.textContent || '').includes('Malha inicial')""",
                    timeout=30000,
                )
                checks["traditional_grid_no_regression"] = True

                # Verificar responsividade em desktop, tablet e móvel
                page.select_option("#optimal-example", "meshless-thermal")
                page.click("#optimal-load-example")
                page.select_option("#optimal-meshless-training-method", "epi_webgpu")
                viewports = report["viewports"]
                assert isinstance(viewports, dict)
                for label, width, height in [
                    ("desktop", 1280, 800),
                    ("tablet", 768, 1024),
                    ("mobile", 390, 844),
                ]:
                    page.set_viewport_size({"width": width, "height": height})
                    page.wait_for_timeout(150)
                    metrics = page.evaluate(
                        """() => {
                            const panel = document.querySelector('#optimal-epi-panel');
                            const rect = panel.getBoundingClientRect();
                            return {
                                scrollWidth: document.documentElement.scrollWidth,
                                clientWidth: document.documentElement.clientWidth,
                                panelWidth: rect.width,
                                panelVisible: !panel.hidden && rect.height > 0,
                            };
                        }"""
                    )
                    assert metrics["panelVisible"] is True
                    assert metrics["scrollWidth"] <= metrics["clientWidth"] + 2, (label, metrics)
                    viewports[label] = metrics

                ctx.close()

                # ================================================================
                # Contexto 2: WebGPU indisponível (navegador sem WebGPU no Worker)
                # ================================================================
                browser_no_gpu = p.chromium.launch(
                    headless=True,
                    args=["--disable-features=Vulkan,WebGPU", "--disable-gpu"],
                )
                try:
                    ctx_no_gpu = browser_no_gpu.new_context(viewport={"width": 1280, "height": 800})
                    page_no_gpu = ctx_no_gpu.new_page()
                    page_no_gpu.on("pageerror", lambda err: page_errors.append(str(err)))
                    page_no_gpu.goto(base_url, wait_until="domcontentloaded")
                    page_no_gpu.wait_for_selector("#tab-optimal_control", timeout=20000)
                    page_no_gpu.click("#tab-optimal_control")
                    page_no_gpu.select_option("#optimal-example", "meshless-thermal")
                    page_no_gpu.click("#optimal-load-example")
                    page_no_gpu.select_option("#optimal-meshless-training-method", "epi_webgpu")
                    page_no_gpu.wait_for_function(
                        """() => document.querySelector('#optimal-epi-device-banner')?.dataset.state === 'unavailable'""",
                        timeout=15000,
                    )
                    banner_msg = page_no_gpu.locator("#optimal-epi-device-banner").inner_text()
                    assert "WebGPU" in banner_msg
                    assert "não é substituído" in banner_msg

                    # Tentar treinar deve reportar indisponibilidade sem substituir silenciosamente
                    page_no_gpu.click("#optimal-solve")
                    page_no_gpu.wait_for_function(
                        """() => (document.querySelector('#optimal-status')?.textContent || '').includes('WebGPU')""",
                        timeout=15000,
                    )
                    assert page_no_gpu.locator("#optimal-epi-post-train").is_hidden()

                    # Usuário consegue escolher outro método normalmente
                    page_no_gpu.select_option("#optimal-meshless-training-method", "harmonic_vi")
                    assert page_no_gpu.locator("#optimal-epi-panel").is_hidden()
                    checks["webgpu_unavailable_handled_without_silent_fallback"] = True
                    ctx_no_gpu.close()
                finally:
                    browser_no_gpu.close()
            finally:
                browser.close()
    finally:
        server.shutdown()
        server.server_close()

    assert len(page_errors) == 0, f"Erros de página inesperados: {page_errors}"
    return report


def test_epi_workbench_e2e(tmp_path: Path) -> None:
    """Executa toda a bateria E2E §3.9 via pytest."""
    report = run_epi_workbench_e2e(tmp_path)
    assert report["checks"]["thermal_6d_trained_and_rendered"]
    assert report["checks"]["custom_4d_problem_trained_in_webgpu"]
    assert report["checks"]["ctrlab_reopened_epi_restored"]
    assert report["checks"]["webgpu_unavailable_handled_without_silent_fallback"]


if __name__ == "__main__":
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        result = run_epi_workbench_e2e(Path(tmp))
    print(json.dumps(result, indent=2, ensure_ascii=False))
