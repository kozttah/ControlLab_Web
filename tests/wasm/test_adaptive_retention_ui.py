"""Independent actual UI retention gate; separate Playwright fixture lifecycle."""

import re

import pytest
from playwright.sync_api import expect

from tests.e2e.test_actor_loss_close import _open
from tests.e2e.test_optimal_control_e2e import (
    preview_browser,  # noqa: F401
    select_example,
    rpc_results,
)  # noqa: F401
from tests.wasm.test_adaptive_retention_integrated import emit, usable


@pytest.mark.parametrize(
    "width,tol,policy_tol", [(390, "0,02", "0,0000001"), (1180, "0,001", "0,00000001")]
)
def test_ui_adaptive_retained(preview_browser, width, tol, policy_tol):  # noqa: F811
    browser, origin = preview_browser
    page = _open(browser, origin)
    page.set_viewport_size({"width": width, "height": 850})
    try:
        select_example(page, "Sistema acoplado 2D")
        page.locator("#optimal-engine-select").select_option("python")
        page.locator("#optimal-grid-kind").select_option("adaptive")
        page.get_by_text("Tolerâncias e limites de iteração", exact=True).click()
        page.locator("#optimal-max_refinements").fill("")
        page.locator("#optimal-adaptive_tolerance").fill(tol)
        page.locator("#optimal-tolerance").fill(policy_tol)
        page.locator("#optimal-solve").focus()
        page.keyboard.press("Enter")
        page.wait_for_function(
            """()=>{const ids=new Set(f9Rpc.sent.filter(r=>r.operation==="optimal_control.solve").map(r=>r.request_id));return f9Rpc.received.some(r=>ids.has(r.request_id));}""",
            timeout=140000,
        )
        wire = page.evaluate(
            '()=>f9Rpc.sent.filter(r=>r.operation==="optimal_control.solve").at(-1)'
        )
        assert wire["timeout_policy"] == {
            "hard_timeout_ms": 120000,
            "soft_timeout_ms": 105000,
        }
        assert wire["payload"]["problem"]["options"]["max_refinements"] is None
        reply = rpc_results(page, "optimal_control.solve")[-1]
        out = usable(reply)
        assert out["adaptive_status"] in (
            "indicator_tolerance",
            "resource_limit",
            "numerical_inconclusive",
        )
        panel = page.locator("#optimal-solve-result")
        if out["status"] == "partial":
            expect(panel).to_contain_text("Resultado parcial")
            if out.get("adaptive_resource_reason") == "adaptive_deadline":
                expect(panel).to_contain_text("prazo de cálculo")
            elif out["adaptive_status"] == "numerical_inconclusive":
                expect(panel).to_contain_text("falha numérica")
        else:
            assert out["adaptive_status"] == "indicator_tolerance"
        expect(
            page.get_by_role("img", name=re.compile("Função valor harmônica em 2D"))
        ).to_be_visible()
        expect(page.locator("#optimal-rollout")).to_be_enabled()
        page.locator("#optimal-rollout").focus()
        page.keyboard.press("Enter")
        page.wait_for_function(
            """()=>{const ids=new Set(f9Rpc.sent.filter(r=>r.operation==="optimal_control.rollout").map(r=>r.request_id));return f9Rpc.received.some(r=>ids.has(r.request_id));}""",
            timeout=130000,
        )
        assert rpc_results(page, "optimal_control.rollout")[-1]["error"] is None
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
        emit(
            "ui_" + str(width),
            status=out["adaptive_status"],
            partial=out["status"] == "partial",
            reason=out.get("adaptive_resource_reason"),
            rollout=True,
            rpc_count=2,
        )
    finally:
        page.close()
