"""Adaptive requests past level eight through the real Chromium/Pyodide panel."""

from playwright.sync_api import expect

from tests.e2e.test_actor_loss_close import _open
from tests.e2e.test_optimal_control_e2e import preview_browser, select_example, wait_rpc  # noqa: F401


def test_numeric_ninth_refinement_and_uncapped_wire(preview_browser):  # noqa: F811
    browser, origin = preview_browser
    page = _open(browser, origin)
    try:
        select_example(page, "Integrador 1D")
        page.locator("#optimal-engine-select").select_option("python")
        page.locator("#optimal-state-lower-0").fill("0")
        page.locator("#optimal-state-points-0").fill("5")
        page.locator("#optimal-action-points-0").fill("2")
        page.locator("#optimal-target-upper-0").fill("0,125")
        page.locator("#optimal-grid-kind").select_option("adaptive")
        page.locator("#optimal-profile").select_option("mobile")
        page.get_by_text("Tolerâncias e limites de iteração", exact=True).click()
        limit = page.locator("#optimal-max_refinements")
        expect(limit).to_have_value("")
        page.locator("#optimal-adaptive_tolerance").fill("0,000001")
        page.locator("#optimal-prepare").click()
        prepared = wait_rpc(page, "optimal_control.prepare", 1)
        assert prepared["status"] == "success", prepared
        assert prepared["result"]["problem"]["options"]["max_refinements"] is None

        limit.fill("9")
        page.locator("#optimal-solve").click()
        solved = wait_rpc(page, "optimal_control.solve", 1)["result"]
        assert solved["problem"]["options"]["max_refinements"] == 9
        assert solved["adaptive_status"] == "refinement_limit"
        assert solved["policy_status"] == "converged"
        assert solved["adaptive_history"][-1]["level"] == 9
        assert solved["nodes"] == 21
        page.locator("#optimal-rollout").click()
        rollout = wait_rpc(page, "optimal_control.rollout", 1)["result"]
        assert rollout["stop_reason"] == "target_reached"
        # The native resource budget is untouched. Prove the blank/UI-null path
        # itself crosses level eight, then stop the still-running request.
        limit.fill("")
        page.locator("#optimal-solve").click()
        page.wait_for_function(
            """() => {
              const req = f9Rpc.sent.filter(r => r.operation === 'optimal_control.solve').at(-1);
              return req?.payload.problem.options.max_refinements === null &&
                f9Rpc.progress.some(e => e.request_id === req.request_id &&
                  e.progress?.kind === 'adaptive' && e.progress.level >= 9);
            }"""
        )
        page.locator("#optimal-cancel").click()
        expect(page.locator("#optimal-status")).to_contain_text(
            "Operação cancelada", timeout=45_000
        )
        expect(page.locator("#optimal-rollout")).to_be_disabled()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
    finally:
        page.close()
