"""MAX19A: observed execution and future selection in the real preview."""

import hashlib
import json
import os
import re
from contextlib import contextmanager
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import pytest
from playwright.sync_api import expect

from tests.e2e.test_optimal_control_e2e import (
    DIST,
    TAP,
    PreviewHandler,
    preview_browser,  # noqa: F401
    rpc_results,
    select_example,
    wait_rpc,
)

PREPARE = "optimal_control.prepare"
SOLVE = "optimal_control.solve"
ROLLOUT = "optimal_control.rollout"
ABI_PATH = "wasm/optimal_control_rust.wasm"


def send_count(page):
    return page.evaluate("f9Rpc.sent.length")


def last_payload(page, operation):
    return page.evaluate(
        "(op) => f9Rpc.sent.filter(x => x.operation === op).at(-1).payload",
        operation,
    )


def receipt(case, **facts):
    # Standard E/G still run the same assertions; only the pinned off-ref gate
    # requests these additional private witnesses. Do not require an env var
    # in standard CI or write raw Worker DTOs, tokens, or project archives here.
    root = os.environ.get("MAX19A_PRIVATE_RECEIPTS")
    if root is None:
        return
    directory = Path(root)
    assert directory.is_dir()
    with (directory / (case + ".json")).open("x", encoding="utf-8") as handle:
        json.dump({"case": case, "scope": "ui_functional_only", **facts}, handle, sort_keys=True)
        handle.write("\n")


def open_bench(browser, origin, width):
    page = browser.new_page(viewport={"width": width, "height": 850}, service_workers="block")
    page.add_init_script(f"({TAP})();")
    page.goto(origin + "/preview/")
    page.locator("#tab-optimal_control").click()
    select_example(page, "Integrador 1D")
    expect(page.locator("#optimal-grid-kind")).to_have_value("uniform")
    expect(page.locator("#optimal-target-kind")).to_have_value("box")
    selector = page.locator("#optimal-engine-select")
    status = page.locator("#optimal-engine-diagnostic")
    expect(selector).to_have_attribute("aria-describedby", "optimal-engine-diagnostic")
    expect(status).to_have_attribute("role", "status")
    expect(status).to_have_attribute("aria-live", "polite")
    return page, selector, status


def set_key(selector, key, value):
    selector.focus()
    selector.press(key)
    expect(selector).to_have_value(value)


def visible_qualification(section):
    expect(section).to_contain_text("não percentuais de tempo")
    expect(section).to_contain_text("não comprovam ganho de velocidade")
    expect(section).not_to_contain_text(re.compile(r"\d+(?:[,.]\d+)?\s*%"))


def no_rust_provenance(prov, requested):
    assert prov["engine_requested"] == requested
    assert prov["engine_effective"] == "python"
    assert prov["execution_verified"] is True
    assert prov["executed_in_rust"] is False
    for row in (prov, *prov["stages"].values()):
        assert row["executed_in_rust"] is False
        assert not any(
            count > 0
            for key, count in row["operation_counts"].items()
            if key.startswith(("rust_", "wasm_"))
        )


def solve(page, choice):
    n_prep = len(rpc_results(page, PREPARE))
    n_solve = len(rpc_results(page, SOLVE))
    page.locator("#optimal-solve").click()
    prepared = wait_rpc(page, PREPARE, n_prep + 1)
    solved = wait_rpc(page, SOLVE, n_solve + 1)
    for op, response in ((PREPARE, prepared), (SOLVE, solved)):
        assert response["error"] is None
        payload = last_payload(page, op)
        if choice == "python":
            assert "engine" not in payload  # legacy Python omission
        else:
            assert payload["engine"] == choice
    result = solved["result"]
    assert result["solution_token"]
    assert result["policy_status"] == "converged"
    expect(page.locator("#optimal-rollout")).to_be_enabled()
    return result


def roll(page, token, choice):
    rollout_count = len(rpc_results(page, ROLLOUT))
    page.locator("#optimal-rollout").click()
    response = wait_rpc(page, ROLLOUT, rollout_count + 1)
    payload = last_payload(page, ROLLOUT)
    assert payload["solution_token"] == token
    assert payload["engine"] == choice
    expect(page.locator("#optimal-rollout")).to_be_enabled()
    return response


def simulation_section(page):
    return page.locator(".optimal-engine-execution").filter(has_text="Simulação em malha fechada")


@pytest.mark.parametrize("width", [390, 1180])
def test_max19a_keyboard_rust_and_saved_selection(preview_browser, width, tmp_path):  # noqa: F811
    browser, origin = preview_browser
    page, selector, status = open_bench(browser, origin, width)
    try:
        start = send_count(page)
        set_key(selector, "Home", "python")
        set_key(selector, "ArrowDown", "rust_wasm")
        expect(status).to_contain_text("Motor solicitado: Rust/WASM")
        expect(status).not_to_contain_text("Motor efetivo:")
        expect(status).not_to_contain_text("Executado em")
        expect(status).to_contain_text("pode executar etapas em Python")
        assert send_count(page) == start

        result = solve(page, "rust_wasm")
        prov = result["engine_provenance"]
        assert prov["engine_requested"] == "rust_wasm"
        assert prov["execution_verified"] is True and prov["executed_in_rust"] is True
        assert prov["engine_effective"] in {"rust_wasm", "hybrid"}
        transport = prov["stages"]["transport"]
        assert transport["executed_in_rust"] is True
        tables = transport["operation_counts"]["rust_transport_tables"]
        assert type(tables) is int and tables > 0
        assert prov["operation_counts"]["rust_transport_tables"] == tables
        token = result["solution_token"]
        expect(status).to_contain_text("Síntese em malha")
        expect(status).to_contain_text("Motor solicitado: Rust/WASM")
        expect(status).to_contain_text("Motor efetivo:")
        transport_ui = status.locator(".optimal-engine-stages li").filter(
            has_text="Transporte em malha"
        )
        expect(transport_ui).to_have_count(1)
        expect(transport_ui).to_contain_text("Rust/WASM:")
        expect(transport_ui).to_contain_text(f"tabelas de transporte: {tables}")
        visible_qualification(status)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")

        response = roll(page, token, "rust_wasm")
        assert response["error"] is None
        sim_result = response["result"]
        assert sim_result["stop_reason"] == "target_reached"
        sim = sim_result["engine_provenance"]
        assert sim["engine_requested"] == "rust_wasm"
        assert sim["engine_effective"] == "hybrid"
        assert sim["execution_verified"] is True and sim["executed_in_rust"] is True
        stage = sim["stages"]["rollout"]
        assert stage["engine_effective"] == "hybrid" and stage["executed_in_rust"] is True
        rust_rows = stage["operation_counts"]["rust_sim_ok_rows"]
        assert type(rust_rows) is int and rust_rows > 0
        assert sim["operation_counts"]["rust_sim_ok_rows"] == rust_rows
        assert stage["operation_counts"]["python_rollout_actions"] > 0
        section = simulation_section(page)
        expect(section).to_have_count(1)
        expect(section).to_contain_text("Motor solicitado: Rust/WASM")
        expect(section).to_contain_text("Motor efetivo: Híbrido (Rust/WASM + Python)")
        expect(section.locator(".optimal-engine-stages li")).to_contain_text(
            f"linhas de simulação aceitas: {rust_rows}"
        )
        visible_qualification(section)
        expect(status).to_contain_text("Síntese em malha")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")

        set_key(selector, "End", "auto")
        expect(status).to_contain_text("Motor selecionado para a próxima operação: Automático")
        expect(status).to_contain_text("Motor solicitado: Rust/WASM")
        assert len(rpc_results(page, SOLVE)) == 1
        page.locator("#optimal-workspace-save").click()
        page.locator("#btn-header-export-ctrlab").click()
        with page.expect_download() as event:
            page.locator("#export-modal-download").click()
        archive = tmp_path / "private-optimal.ctrlab"
        event.value.save_as(archive)
        page.locator("#ctrlab-file-input").set_input_files(archive)
        restored = wait_rpc(page, "io.import_ctrlab", 1)
        assert restored["error"] is None
        if page.locator("#tab-optimal_control").get_attribute("aria-selected") != "true":
            page.locator("#tab-optimal_control").click()
        expect(selector).to_have_value("auto")
        expect(status).to_contain_text("Síntese salva")
        expect(status).to_contain_text("Motor solicitado: Rust/WASM")
        expect(status).to_contain_text("Motor selecionado para a próxima operação: Automático")
        expect(page.locator("#optimal-rollout")).to_be_disabled()
        assert len(rpc_results(page, SOLVE)) == 1
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
        archive.unlink()
        receipt(
            f"keyboard_{width}",
            width=width,
            solve_requested="rust_wasm",
            solve_effective=prov["engine_effective"],
            rollout_requested="rust_wasm",
            rollout_effective="hybrid",
            rust_transport_tables=tables,
            rust_sim_ok_rows=rust_rows,
            prospective=True,
            own_token=True,
            qualification_copy=True,
            saved_selection=True,
            no_implicit_solve=True,
            viewport_ok=True,
            rpc_count=sum(
                len(rpc_results(page, op)) for op in (PREPARE, SOLVE, ROLLOUT, "io.import_ctrlab")
            ),
        )
    finally:
        page.context.close()


def test_max19a_auto_point_not_promoted(preview_browser):  # noqa: F811
    browser, origin = preview_browser
    page, selector, status = open_bench(browser, origin, 390)
    try:
        page.locator("#optimal-target-kind").select_option("point_lqr")
        page.locator("#optimal-target-point-0").fill("0")
        set_key(selector, "Home", "python")
        set_key(selector, "End", "auto")
        result = solve(page, "auto")
        prov = result["engine_provenance"]
        no_rust_provenance(prov, "auto")
        assert prov["fallback_reason"] == "auto_profile_not_promoted"
        assert prov["operation_counts"]["python_transport_tables"] > 0
        assert prov["operation_counts"]["python_howard_solves"] > 0
        expect(status).to_contain_text("Motor solicitado: Automático")
        expect(status).to_contain_text("Motor efetivo: Python (referência)")
        expect(status).to_contain_text("ainda não foi habilitado")
        visible_qualification(status)
        response = roll(page, result["solution_token"], "auto")
        assert response["error"] is None
        sim = response["result"]["engine_provenance"]
        no_rust_provenance(sim, "auto")
        assert sim["fallback_reason"] == "auto_profile_not_promoted"
        expect(simulation_section(page)).to_contain_text("Motor efetivo: Python (referência)")
        expect(status).to_contain_text("Síntese em malha")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
        receipt(
            "auto_point",
            width=390,
            solve_requested="auto",
            solve_effective="python",
            solve_reason="auto_profile_not_promoted",
            rollout_requested="auto",
            rollout_effective="python",
            rollout_reason="auto_profile_not_promoted",
            zero_rust=True,
            own_token=True,
            qualification_copy=True,
            viewport_ok=True,
            rpc_count=sum(len(rpc_results(page, op)) for op in (PREPARE, SOLVE, ROLLOUT)),
        )
    finally:
        page.context.close()


@contextmanager
def missing_binary_origin():
    manifest = json.loads((DIST / "release-manifest.json").read_bytes())
    matches = [asset for asset in manifest["assets"] if asset["path"] == ABI_PATH]
    assert len(matches) == 1
    binary = (DIST / ABI_PATH).read_bytes()
    assert len(binary) == matches[0]["size"]
    assert hashlib.sha256(binary).hexdigest() == matches[0]["sha256"]
    hits = []

    class NoWasm(PreviewHandler):
        def do_GET(self):
            if self.path.split("?", 1)[0] == "/preview/" + ABI_PATH:
                hits.append(1)
                self.send_error(404)
                return
            super().do_GET()

    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(NoWasm, directory=DIST))
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}", hits
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def test_max19a_real_binary_404_explicit_refusal_and_auto_python(preview_browser):  # noqa: F811
    browser, _ = preview_browser
    with missing_binary_origin() as (origin, hits):
        page, selector, status = open_bench(browser, origin, 390)
        try:
            set_key(selector, "Home", "python")
            result = solve(page, "python")
            no_rust_provenance(result["engine_provenance"], "python")
            token = result["solution_token"]
            expect(status).to_contain_text("Motor efetivo: Python (referência)")
            set_key(selector, "ArrowDown", "rust_wasm")
            failed = roll(page, token, "rust_wasm")
            assert failed["error"]["code"] == "UNSUPPORTED_MODEL"
            assert failed["error"]["parameters"]["reason"] == "wasm_unavailable"
            assert failed["result"] is None
            assert hits, "no actual Rust binary 404"
            expect(status).to_contain_text("Motor solicitado: Python")
            expect(simulation_section(page)).to_have_count(0)
            set_key(selector, "End", "auto")
            recovered = roll(page, token, "auto")
            assert recovered["error"] is None
            sim = recovered["result"]["engine_provenance"]
            no_rust_provenance(sim, "auto")
            assert sim["fallback_reason"] == "auto_profile_not_promoted"
            expect(simulation_section(page)).to_contain_text("Motor efetivo: Python (referência)")
            expect(status).to_contain_text("Motor solicitado: Python")
            assert len(rpc_results(page, SOLVE)) == 1
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
            receipt(
                "binary_404",
                width=390,
                solve_requested="python",
                solve_effective="python",
                refused_requested="rust_wasm",
                refusal_code="UNSUPPORTED_MODEL",
                refusal_reason="wasm_unavailable",
                rollout_requested="auto",
                rollout_effective="python",
                rollout_reason="auto_profile_not_promoted",
                binary_404_hits=len(hits),
                zero_rust=True,
                own_token=True,
                no_implicit_solve=True,
                viewport_ok=True,
                rpc_count=sum(len(rpc_results(page, op)) for op in (PREPARE, SOLVE, ROLLOUT)),
            )
        finally:
            page.context.close()
