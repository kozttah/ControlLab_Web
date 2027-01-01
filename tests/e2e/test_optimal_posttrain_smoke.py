"""Focused real Worker journey for post-training inspection (F9)."""

from playwright.sync_api import expect

from tests.e2e.test_optimal_control_e2e import (
    TAP,
    preview_browser,  # noqa: F401
    rpc_results,
    select_example,
    wait_rpc,
)


def test_grid_posttrain_view_and_rollout(preview_browser):  # noqa: F811
    browser, origin = preview_browser
    page = browser.new_page(viewport={"width": 390, "height": 850}, service_workers="block")
    page.set_default_timeout(30_000)
    page.add_init_script(f"({TAP})();")

    def field(name):
        return page.locator("#optimal-" + name)

    def view(op, count, mode):
        field("value-mode").select_option(mode)
        field("value-update").click()
        reply = wait_rpc(page, op, count)
        assert reply["status"] in ("success", "warning"), reply
        return reply["result"]

    try:
        page.goto(origin + "/preview/")
        page.locator("#tab-optimal_control").click()
        page.wait_for_function("() => f9Rpc.initialized.length > 0", timeout=120_000)
        select_example(page, "Sistema acoplado 2D")
        field("grid-kind").select_option("adaptive")
        page.get_by_text("Tolerâncias e limites de iteração", exact=True).click()
        field("max_refinements").fill("0")
        field("adaptive_tolerance").fill("0,0000001")
        field("engine-select").select_option("python")
        field("solve").click()
        solved = wait_rpc(page, "optimal_control.solve", 1)["result"]
        assert solved["policy_status"] == "converged"
        native = page.get_by_role("img", name="Função valor harmônica em 2D")
        expect(native).to_be_visible()
        page.get_by_label("Mostrar elementos da malha adaptativa").check()
        expect(native.locator("path.optimal-mesh")).to_be_visible()
        field("value-axis-y").select_option("0")
        field("value-axis-x").select_option("1")
        a = view("optimal_control.value_view", 1, "section")
        b = view("optimal_control.value_view", 2, "projection")
        assert a["axes"] == b["axes"] == [1, 0]
        assert a["plot"] == b["plot"] and b["hidden_samples"] == 1 and not b["approximate"]
        expect(page.get_by_role("img", name="Projeção 2D dos conjuntos de nível")).to_be_visible()
        field("initial-0").fill("0,25")
        field("rollout").click()
        r = wait_rpc(page, "optimal_control.rollout", 1)
        assert r["status"] in ("success", "warning") and r["result"]["states"][0][0] == 0.25
        assert len(rpc_results(page, "optimal_control.solve")) == 1
    finally:
        page.close()


def test_meshless_posttrain_view_and_rollout(preview_browser):  # noqa: F811
    browser, origin = preview_browser
    page = browser.new_page(viewport={"width": 390, "height": 850}, service_workers="block")
    page.set_default_timeout(30_000)
    page.add_init_script(f"({TAP})();")

    def field(name):
        return page.locator("#optimal-" + name)

    def view(op, count, mode):
        field("value-mode").select_option(mode)
        field("value-update").click()
        reply = wait_rpc(page, op, count)
        assert reply["status"] in ("success", "warning"), reply
        return reply["result"]

    try:
        page.goto(origin + "/preview/")
        page.locator("#tab-optimal_control").click()
        page.wait_for_function("() => f9Rpc.initialized.length > 0", timeout=120_000)
        field("example").select_option("meshless-demo")
        field("load-example").click()
        field("meshless-updates").fill("2")
        field("meshless-points").fill("1600")
        field("engine-select").select_option("python")
        field("prepare").click()
        assert wait_rpc(page, "optimal_control.meshless_prepare", 1)["status"] == "success"
        field("solve").click()
        trained = wait_rpc(page, "optimal_control.meshless_train", 1)
        assert trained["status"] in ("success", "warning"), trained
        h = trained["result"]["weights"]["weights_hash"]
        field("value-axis-x").select_option("4")
        field("value-axis-y").select_option("2")
        field("value-mode").select_option("section")
        field("value-fixed-0").fill("0,33")
        section = view("optimal_control.meshless_value_view", 1, "section")
        projected = view("optimal_control.meshless_value_view", 2, "projection")
        assert section["axes"] == projected["axes"] == [4, 2]
        assert (
            section["hidden_samples"] == 1
            and projected["approximate"]
            and projected["hidden_samples"] > 1
        )
        expect(page.get_by_text("Projeção aproximada:", exact=False)).to_be_visible()
        field("initial-0").fill("0,2")
        field("rollout").click()
        r = wait_rpc(page, "optimal_control.meshless_rollout", 1)
        assert r["status"] in ("success", "warning"), r
        assert r["result"]["weights_hash"] == h and r["result"]["trajectory"]["states"][0][0] == 0.2
        assert len(rpc_results(page, "optimal_control.meshless_train")) == 1
        expect(
            field("rollout-result").get_by_text("Simulação avulsa:", exact=False)
        ).to_be_visible()
    finally:
        page.close()
