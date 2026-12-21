"""Run against a manifest-verified preview build; emits raw browser baseline JSON."""

import hashlib
import json
from pathlib import Path
from time import perf_counter

from tests.e2e.test_actor_loss_close import _open
from tests.e2e.test_optimal_control_e2e import (
    preview_browser,
    rpc_results,
    select_example,
    wait_rpc,
)


def capture(browser, origin, mode):
    page = _open(browser, origin)
    try:
        select_example(page, "Integrador 1D")
        page.locator("#optimal-engine-select").select_option(mode)
        page.locator("#optimal-prepare").click()
        assert wait_rpc(page, "optimal_control.prepare", 1)["status"] == "success"
        samples = []
        for i in range(6):
            started = perf_counter()
            page.locator("#optimal-solve").click()
            solve = wait_rpc(page, "optimal_control.solve", i + 1)
            elapsed = perf_counter() - started
            payload = page.evaluate(
                "() => f9Rpc.sent.filter(x=>x.operation==='optimal_control.solve').at(-1).payload"
            )
            assert solve["status"] == "success"
            result = solve["result"]
            assert result["policy_status"] == "converged"
            samples.append(
                {
                    "seconds": elapsed,
                    "wire_engine": payload.get("engine"),
                    "provenance": result.get("engine_provenance"),
                    "bellman": result["history"][-1]["bellman_residual"],
                }
            )
        page.locator("#optimal-rollout").click()
        wait_rpc(page, "optimal_control.rollout", 1)
        rollout = rpc_results(page, "optimal_control.rollout")[-1]["result"]
        assert rollout["stop_reason"] == "target_reached"
        assert rollout["times"][-1] == rollout["accumulated_cost"] == 0.5
        return {"requested": mode, "samples": samples, "arrival_s": rollout["times"][-1]}
    finally:
        page.context.close()


def main():
    fixture = preview_browser.__wrapped__()
    try:
        browser, origin = next(fixture)
        print(
            json.dumps(
                {
                    "browser": browser.version,
                    "manifest": hashlib.sha256(
                        Path("web/dist/release-manifest.json").read_bytes()
                    ).hexdigest(),
                    "runs": [capture(browser, origin, name) for name in ("python", "rust_wasm")],
                },
                indent=2,
            )
        )
    finally:
        fixture.close()


if __name__ == "__main__":
    main()
