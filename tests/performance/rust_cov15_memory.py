"""Supplemental process-tree memory probe, never run concurrently with timing."""

import json
import os
from pathlib import Path
from uuid import uuid4

from scripts.browser_harness import browser_harness
from tests.performance.rust_cov_python_baseline import uniform_case
from tests.performance.test_optimal_control_budget import _measure


def main():
    with_browser = browser_harness.__wrapped__()
    h = next(with_browser)
    out = {}
    try:
        for profile in ("desktop", "mobile"):
            h.page.set_viewport_size(
                {"width": 1180 if profile == "desktop" else 390, "height": 850}
            )
            case = uniform_case(5)
            case["grid"]["profile"] = profile
            for engine in ("python", "rust_wasm", "auto"):
                req = {
                    "api_version": "1.0",
                    "request_id": str(uuid4()),
                    "project_id": "f9-cov15-memory",
                    "project_revision": 1,
                    "operation": "optimal_control.solve",
                    "payload": {"problem": case, "engine": engine},
                    "options": {},
                    "timeout_policy": {"hard_timeout_ms": 120000},
                }
                key = f"{profile}-{engine}"
                try:
                    response, measured = _measure(h.page, req)
                    out[key] = {"response": response, "memory": measured, "input": case}
                except Exception as exc:
                    out[key] = {"exception": repr(exc), "input": case}
                Path(os.environ["COV15_MEMORY_RESULT"]).write_text(json.dumps(out, indent=2))
    finally:
        with_browser.close()


if __name__ == "__main__":
    main()
