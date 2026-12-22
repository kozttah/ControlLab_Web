"""Real Worker faulted assets and phase cancellation; no simulated native work."""

import copy
import hashlib
import importlib
from contextlib import contextmanager
from uuid import uuid4

from scripts.browser_harness import browser_harness  # noqa: F401
from tests.unit.f7.rust_cov_route_browser import send
from tests.unit.f7.rust_point_joint_browser import (
    assert_composed_joint,
    assert_control_response,
    assert_forged_wire_refusal,
    compare_envelopes,
    frozen_critic,
    assert_selector,
    compare_training,
    joint_problem,
)


@contextmanager
def faulty_release(mode):
    """Verify unchanged disk manifest, serve one controlled differing asset.

    Each case uses the production Worker on its own fresh test-origin. Faulted
    byte hashes/deltas are returned to the independent evidence collector.
    These negative arms must never be represented as positive release bytes.
    """
    module = importlib.import_module("scripts.browser_harness")
    original = module.ReleaseHandler
    hits = []

    class Faulted(original):
        def do_GET(self):
            path = self.path.split("?")[0]
            worker_fault = mode.startswith("marker") or mode.startswith("version")
            expected = (
                "/worker/pyodide_worker.js" if worker_fault else "/wasm/optimal_control_rust.wasm"
            )
            if not path.endswith(expected):
                return super().do_GET()
            source = (module.DIST / expected.lstrip("/")).read_bytes()
            before = hashlib.sha256(source).hexdigest()
            if mode == "404":
                hits.append({"asset": expected, "before": before, "status": 404})
                return self.send_error(404)
            if worker_fault:
                old, new = {
                    "marker_missing": (b", point_joint_vi_attempted=True", b""),
                    "version_bool": (
                        b", point_joint_vi_version=1",
                        b", point_joint_vi_version=True",
                    ),
                    "version_string": (
                        b", point_joint_vi_version=1",
                        b", point_joint_vi_version='1'",
                    ),
                    "version_float": (
                        b", point_joint_vi_version=1",
                        b", point_joint_vi_version=1.0",
                    ),
                }[mode]
                assert source.count(old) == 1
            else:
                old = {
                    "missing_domain": b"cl_vi_rk4_domain_retain_batch",
                    "missing_terminal": b"cl_terminal_lqr_batch",
                    "missing_retained": b"cl_vi_rk4_retained_vjp_batch",
                    "missing_mlp_vjp": b"cl_actor_mlp_vjp_batch",
                }[mode]
                new = b"x" + old[1:]
                assert old in source and len(old) == len(new)
            count = source.count(old)
            faulted = source.replace(old, new)
            assert faulted != source
            hits.append(
                {
                    "asset": expected,
                    "before": before,
                    "after": hashlib.sha256(faulted).hexdigest(),
                    "before_bytes": len(source),
                    "after_bytes": len(faulted),
                    "replacements": count,
                    "status": 200,
                    "fault": mode,
                }
            )
            self.send_response(200)
            self.send_header(
                "Content-Type", "application/javascript" if worker_fault else "application/wasm"
            )
            self.send_header("Content-Length", str(len(faulted)))
            self.end_headers()
            self.wfile.write(faulted)

    module.ReleaseHandler = Faulted
    # Close the underlying generator deterministically, even on refusal failure.
    harnesses = module.browser_harness.__wrapped__()
    try:
        yield next(harnesses), hits
        # Normal completion also executes harness no-external-network assertion.
        assert next(harnesses, None) is None
    finally:
        try:
            harnesses.close()
        finally:
            module.ReleaseHandler = original


def failure_case(mode):
    with faulty_release(mode) as (h, hits):
        p = joint_problem("joint-actor", "quadratic-quadratic", "RBCDE")
        failed = send(h, "meshless_train", p, "rust_wasm")
        assert hits
        assert failed["error"]["code"] == "UNSUPPORTED_MODEL"
        assert failed["error"]["parameters"]["reason"] == "wasm_unavailable"
        assert failed["status"] == "failure" and failed["result"] is None
        # Wire claims are unknown public fields, never a native authority.
        forged = assert_forged_wire_refusal(h, p)
        plain_response = send(h, "meshless_train", p, "python")
        plain = assert_control_response(plain_response)
        assert plain["weights"]
        refit = joint_problem("refit-enum", "quadratic-quadratic", "RBCDE")
        frozen = frozen_critic(h, refit)
        original = copy.deepcopy(frozen)
        refit_result = send(h, "meshless_train", refit, "rust_wasm", phase="actor", weights=frozen)
        if mode.startswith(("marker", "version")):
            # Joint marker/version alone is not the external-refit authority:
            # all v1 refit capabilities remain live in this faulted build.
            py_response = send(h, "meshless_train", refit, "python", phase="actor", weights=frozen)
            py, refitted = compare_envelopes(py_response, refit_result)
            assert_control_response(py_response, refit=True)
            assert_composed_joint(refitted, "refit-enum", "RBCDE")
            assert_selector(refit, refitted, "enumeration")
            compare_training(py, refitted, frozen)
        else:
            assert refit_result["error"]["code"] == "UNSUPPORTED_MODEL"
            assert refit_result["error"]["parameters"]["reason"] == "wasm_unavailable"
            assert refit_result["status"] == "failure" and refit_result["result"] is None
        assert frozen == original
        return {
            "input": p,
            "faults": hits,
            "failed": failed,
            "forged": forged,
            "python": plain,
            "refit_input": refit,
            "refit_result": refit_result,
            "frozen": frozen,
        }


def test_rust_cov15_joint_missing_marker():
    # All faults use fresh Workers; no forging an accepted capability.
    for mode in ("marker_missing", "version_bool", "version_string", "version_float"):
        failure_case(mode)


def test_rust_cov15_joint_missing_domain():
    failure_case("missing_domain")


def test_rust_cov15_joint_missing_terminal():
    failure_case("missing_terminal")


def test_rust_cov15_joint_missing_retained():
    failure_case("missing_retained")


def test_rust_cov15_joint_missing_mlp_vjp():
    failure_case("missing_mlp_vjp")


def test_rust_cov15_joint_absent_wasm_http404():
    failure_case("404")


def cancel_retry(h, mode, phase):
    p = joint_problem(mode, "quadratic-quadratic", "RBCDE")
    p["actor_loss"]["refinement"]["epochs"] = 3
    # The public progress DTO contains no phase, but known fixture totals
    # are distinct: critic 2 updates, actor refinement 3 epochs.
    assert p["training"]["updates"] == 2
    target_total = 2 if phase == "vi" else 3
    frozen = frozen_critic(h, p) if mode == "refit-enum" else None
    original = copy.deepcopy(frozen)
    args = {"phase": "actor", "weights": frozen} if frozen else {}
    req = {
        "api_version": "1.0",
        "request_id": str(uuid4()),
        "project_id": "cov13-route",
        "project_revision": 0,
        "operation": "optimal_control.meshless_train",
        "payload": {"problem": p, "engine": "rust_wasm", **args},
        "options": {},
        "timeout_policy": {"hard_timeout_ms": 120000},
    }
    stopped = h.page.evaluate(
        """async ({req,total}) => {
            let completed=null, stop;
            const done=new Promise(resolve=>stop=resolve);
            const unsubscribe=app.client.subscribeMeshlessProgress(e=>{
              if (e.request_id!==req.request_id || e.progress.kind!=='meshless_train' ||
                  e.progress.total!==total || e.progress.completed<1 || completed!==null) return;
              completed=e.progress.completed;
              stop(app.client.cancel(req.request_id,{forceTerminate:true}));
            });
            try {
              const response=await app.client.execute(req,{commitOnSuccess:false});
              return {completed,total,response,accepted:completed!==null&&await done};
            } finally { unsubscribe(); }
        }""",
        {"req": req, "total": target_total},
    )
    assert stopped["accepted"] is True and stopped["completed"] >= 1
    rejected = stopped["response"]
    assert rejected["error"]["code"] == "CANCELLED" and rejected["result"] is None
    rs_response = send(h, "meshless_train", p, "rust_wasm", **args)
    py_response = send(h, "meshless_train", p, "python", **args)
    py, rs = compare_envelopes(py_response, rs_response)
    assert_control_response(py_response, refit=frozen is not None)
    assert_composed_joint(rs, mode, "RBCDE")
    compare_training(py, rs, frozen)
    assert_selector(p, rs, "enumeration" if mode.endswith("enum") else "actor")
    assert frozen == original
    return {"input": p, "cancel": stopped, "retry": rs, "python": py, "frozen": frozen}


def test_rust_cov15_joint_joint_cancel_vi_retry(browser_harness):  # noqa: F811
    cancel_retry(browser_harness, "joint-actor", "vi")


def test_rust_cov15_joint_joint_cancel_actor_retry(browser_harness):  # noqa: F811
    cancel_retry(browser_harness, "joint-enum", "actor")


def test_rust_cov15_joint_refit_cancel_retry(browser_harness):  # noqa: F811
    cancel_retry(browser_harness, "refit-enum", "actor")
