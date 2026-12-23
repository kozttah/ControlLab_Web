"""Independent actual Worker and UI retention gate; no performance claim."""

from copy import deepcopy
from uuid import uuid4
import os
import json
from pathlib import Path
import re

import numpy as np
import pytest
from playwright.sync_api import expect

from scripts.browser_harness import browser_harness  # noqa: F401
from tests.e2e.test_actor_loss_close import _open
from tests.e2e.test_optimal_control_e2e import (
    preview_browser,  # noqa: F401
    select_example,
    rpc_results,
)  # noqa: F401
from tests.unit.f1.test_adaptive_retained_rpc import _problem
from tests.wasm import test_rust_cov15_adapt as adapt


def request(h, op, raw, engine, *, hard=120000, soft=None, **args):
    timeout = {"hard_timeout_ms": hard}
    if soft is not None:
        timeout["soft_timeout_ms"] = soft
    rid = str(uuid4())
    reply = h.rpc(
        dict(
            api_version="1.0",
            request_id=rid,
            project_id="adaptive-retention-f9",
            project_revision=0,
            operation="optimal_control." + op,
            payload={"problem": deepcopy(raw), "engine": engine, **args},
            options={},
            timeout_policy=timeout,
        )
    )
    assert reply["request_id"] == rid
    return reply


def emit(case, **summary):
    path = Path(os.environ["ADAPTIVE_RETENTION_RECEIPTS"]) / (case + ".json")
    with path.open("x") as f:
        json.dump(
            {"case": case, "scope": "functional_only", **summary},
            f,
            sort_keys=True,
            allow_nan=False,
        )


def usable(reply, reason=None):
    assert reply["error"] is None
    out = reply["result"]
    assert out["policy_status"] == "converged" and out["solution_token"]
    if reason:
        assert reply["status"] == "inconclusive" and out["status"] == "partial"
        assert out["adaptive_status"] == out["stop_reason"] == reason
        assert out["adaptive_policy_level"] < out["adaptive_failed_level"]
        assert out["adaptive_history"][-1]["level"] == out["adaptive_policy_level"]
        assert "adaptive_indicator_not_met" in reply["warnings"]
    return out


def rollout(h, raw, engine, out):
    r = request(
        h,
        "rollout",
        raw,
        engine,
        solution_token=out["solution_token"],
        initial_state=[0.5, 0.5],
        horizon=0.125,
        step=0.0625,
    )
    assert r["error"] is None and r["result"]["states"]
    return r["result"]


def compare_retained(reference, out):
    for key in ("nodes", "actions", "iterations", "policy_status"):
        assert out[key] == reference[key]
    np.testing.assert_allclose(out["residual"], reference["residual"], atol=1e-8, rtol=0)
    for a, b in zip(reference["adaptive_history"], out["adaptive_history"], strict=True):
        assert (a["level"], a["nodes"], a["cells"]) == (
            b["level"],
            b["nodes"],
            b["cells"],
        )
        np.testing.assert_allclose(a["sampled_defect"], b["sampled_defect"], atol=1e-8, rtol=0)
    assert out["plot"] == reference["plot"]  # identical engine and committed policy
    assert out["workspace_snapshot"]["result"]["iterations"] == out["iterations"]


def test_natural_python_retention(browser_harness):  # noqa: F811
    h = browser_harness
    # Diagnostic-only extended hard budget, no UI deadline. Same budget both.
    base = usable(request(h, "solve", _problem(12), "python", hard=900000))
    assert base["adaptive_status"] == "refinement_limit"
    a = rollout(h, _problem(12), "python", base)
    uncapped = _problem(None)
    out = usable(request(h, "solve", uncapped, "python", hard=900000), "numerical_inconclusive")
    assert out["adaptive_failed_stage"] == "indicators" and out["adaptive_numerical_reason"]
    assert out["history_total"] > out["iterations"]
    b = rollout(h, uncapped, "python", out)
    compare_retained(base, out)
    for key in ("states", "actions", "times", "accumulated_cost"):
        np.testing.assert_allclose(a[key], b[key], atol=1e-8, rtol=1e-7)
    emit(
        "natural_python",
        policy_level=out["adaptive_policy_level"],
        failed_level=out["adaptive_failed_level"],
        nodes=out["nodes"],
        rpc_count=4,
        status=out["adaptive_status"],
        rollout=True,
    )


@pytest.mark.parametrize("engine", ("python", "rust_wasm"))
def test_soft_deadline_retains_within_engine(browser_harness, engine):  # noqa: F811
    h = browser_harness
    raw = _problem(None)
    out = usable(request(h, "solve", raw, engine, soft=10000), "resource_limit")
    assert out["adaptive_resource_reason"] == "adaptive_deadline"
    level = out["adaptive_policy_level"]
    a = rollout(h, raw, engine, out)
    base = usable(request(h, "solve", _problem(level), engine))
    b = rollout(h, _problem(level), engine, base)
    compare_retained(base, out)
    if engine == "rust_wasm":
        adapt.strict_provenance(out, engine, "solve")
    for key in ("states", "actions", "times"):
        np.testing.assert_allclose(a[key], b[key], atol=1e-8, rtol=1e-7)
    emit(
        "deadline_" + engine,
        level=level,
        failed_level=out["adaptive_failed_level"],
        status="resource_limit",
        reason="adaptive_deadline",
        rollout=True,
        rpc_count=4,
    )


def test_early_deadline_invalid_and_cancel(browser_harness):  # noqa: F811
    h = browser_harness
    raw = _problem(None)
    r = request(h, "solve", raw, "python", soft=1)
    assert r["result"] is None and r["error"]["code"] == "RESOURCE_LIMIT"
    assert r["error"]["parameters"]["resource_reason"] == "adaptive_deadline"
    bad = deepcopy(raw)
    bad["grid"]["points"] = [0, 9]
    r = request(h, "solve", bad, "python", soft=10000)
    assert r["result"] is None and r["error"]["code"] == "VALIDATION_ERROR"
    accepted, reply = h.page.evaluate(
        """async p=>{
      const req={api_version:"1.0",request_id:crypto.randomUUID(),project_id:"adaptive-cancel",
      project_revision:0,operation:"optimal_control.solve",payload:{problem:p,engine:"python"},
      options:{},timeout_policy:{hard_timeout_ms:120000,soft_timeout_ms:10000}};
      const result=app.client.execute(req,{commitOnSuccess:false});
      await new Promise(r=>setTimeout(r,0));
      const ok=await app.client.cancel(req.request_id,{forceTerminate:true});
      return [ok,await result];
    }""",
        raw,
    )
    assert accepted and reply["error"]["code"] == "CANCELLED" and reply["result"] is None
    emit(
        "early_invalid_cancel",
        rpc_count=3,
        early="RESOURCE_LIMIT",
        invalid="VALIDATION_ERROR",
        cancel="CANCELLED",
    )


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
