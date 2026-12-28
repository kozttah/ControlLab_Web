"""Actual bounded short native composition cells, no full R80 or actor quality."""

from __future__ import annotations

import importlib.util
import inspect
import json
import os
from pathlib import Path
import sys
import tempfile
import types

from source_gate import A2, verify, need, sha, load_a2
import derive_short

OUTPUT = Path(os.environ["RVA_FUSED_SHORT_RECEIPT"])
ROSTER = [(s, v, m) for s in (0, 9) for v in ("modular", "fused") for m in ("lean", "audit")]


def emit(state):
    raw = (
        json.dumps(state, allow_nan=False, sort_keys=True, separators=(",", ":")) + "\n"
    ).encode()
    need(len(raw) <= 1024 * 1024, "receipt_bound")
    p = OUTPUT.with_suffix(".tmp")
    p.write_bytes(raw)
    p.chmod(0o600)
    p.replace(OUTPUT)


def load_a2_browser(folder):
    os.environ["RVA_QUALITY_RECEIPT"] = str(folder / "a2-unused.json")
    # The short gate intentionally skips old_regression; establish the exact
    # private unused legacy release import context before loading its verifier.
    os.environ["RVI03_RECEIPT"] = str(folder / "legacy-release-unused.json")
    if "RVA_COMPOSE_SETUP_STARTED" in os.environ:
        os.environ["RVT_SETUP_STARTED"] = os.environ["RVA_COMPOSE_SETUP_STARTED"]
    sys.path.insert(0, str(A2))
    sys.modules["source_gate"] = load_a2()
    # Explicitly use A2 module source and normal import route; source verifier
    # replaced only via already verified new source map passed to its helpers.
    spec = importlib.util.spec_from_file_location("_fused_a2_browser", A2 / "browser_gate.py")
    a = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = a
    spec.loader.exec_module(a)
    base = a.derive
    a.derive = types.SimpleNamespace(
        rep=base.rep,
        dynamic_layout=base.dynamic_layout,
        worker_body=lambda: derive_short.worker_body(base),
        compose_native=lambda: derive_short.compose_native(base),
        r2_native=lambda: derive_short.native_epoch(base),
    )
    # Reuse every A2 source path/Worker validation and ActorStore numerical
    # check. Replace only actual short result handling and fixture variant.
    src = inspect.getsource(a.run_lane)
    start = src.index('        if mode not in ("lean", "audit"):')
    end = src.index("        # Historical full source science", start)
    src = (
        src[:start]
        + """        need(result["fault"] == {"reason":"cancelled","retained_epoch":2,"epochs":2,"clock":store.clock,"actual":True}
             and len(store.epochs)==2 and store.pre==ref["witness"]
             and bounded(result["raw"]["network"],4056)==store.prior,
             "short_cancel_atomic")
        actor=result["actor"]
        need(actor["checkpoint"]["epoch"]==2 and actor["checkpoint"]["clock"]==store.clock
             and actor["checkpoint"]["network_sha256"]==sha(store.prior),"short_actor_identity")
"""
        + src[end:]
    )
    start = src.index("        capture = {}")
    end = src.index("        # Summarize per-epoch hashes/metrics", start)
    src = src[:start] + src[end:]
    start = src.index('            source_quality=sr["quality"],')
    end = src.index("            teacher_sha256=", start)
    src = src[:start] + '            source_digest=result["final_digest"],\n' + src[end:]
    src = derive_short.rep(src, "            quality_derivative=quality_hash,\n", "")
    src = derive_short.rep(
        src,
        "            cleanup=True,\n        )",
        '            cleanup=True, variant=result["variant"], fault=result["fault"],\n        )',
    )
    src = derive_short.rep(
        src, "        return summary, pack_params(store.prior), capture", "        return summary"
    )
    src = derive_short.rep(
        src,
        '                result = page.evaluate(script, {"updates": 40})',
        '                result = page.evaluate(script, {"updates": 40})\n                if isinstance(result,dict) and result.get("success") is not True: _short_failure.update(_safe_failure(result))',
    )
    a.__dict__["_short_failure"] = {}
    a.__dict__["_safe_failure"] = safe_failure
    exec(compile(src, str(A2 / "browser_gate.py"), "exec"), a.__dict__)
    create = a.create_site

    def create_site(gate, site, seed, mode):
        builds, uploads, identity = create(gate, site, seed, mode)
        fp = site / "session_fixture.json"
        x = json.loads(fp.read_text())
        x["experimentalFused"] = a.fused_mode
        fp.write_bytes(gate.jsbytes(x))
        builds["r80_fixture"] = sha(fp.read_bytes())
        return builds, uploads, identity

    a.create_site = create_site
    return a


def compare(lanes):
    need(len(lanes) == 4, "four_short_cells")
    first = lanes[0]
    digests = [x["source_digest"] for x in lanes]
    need(
        len(set(digests)) == 4
        and all(
            type(x) is str and len(x) == 64 and all(c in "0123456789abcdef" for c in x)
            for x in digests
        ),
        "own_source_session_digests",
    )
    for x in lanes[1:]:
        need(
            all(
                x[k] == first[k]
                for k in (
                    "teacher_sha256",
                    "witness_sha256",
                    "network_sha256",
                    "clock",
                )
            )
            and [e["pack_sha256"] for e in x["epochs"]]
            == [e["pack_sha256"] for e in first["epochs"]],
            "cross_variant_exact",
        )
    need(lanes[1]["audit_sha256"] == lanes[3]["audit_sha256"], "cross_variant_exact_audit")


def safe_failure(r):
    # Only bounded status labels, never error messages or raw payloads.
    out = {}
    for k in ("stage", "reason", "check"):
        x = r.get(k)
        if (
            type(x) is str
            and 0 < len(x) <= 80
            and x.isascii()
            and x.replace("_", "").replace("-", "").isalnum()
        ):
            out[k] = x
    return out


def main():
    v = verify()
    state = dict(
        source=v["source"],
        fused_reverse=v["fused_reverse"],
        reverse=v["reverse"],
        setup_reverse=v["setup_reverse"],
        success=False,
        stage="opening",
        results=[],
        hardware=False,
        qualified=False,
        full_r80=False,
    )
    emit(state)
    with tempfile.TemporaryDirectory(prefix="fused-short-") as t:
        folder = Path(t)
        a = load_a2_browser(folder)
        legacy, old = a.setup_ancestor(v, folder)
        # Direct actual small synthetic shader canaries are called before cells.
        from canaries import run_canaries

        state["stage"] = "canaries"
        emit(state)
        state["canaries"] = run_canaries(folder)
        emit(state)
        for seed, variant, mode in ROSTER:
            state["stage"] = f"{seed}-{variant}-{mode}"
            emit(state)
            a.fused_mode = variant == "fused"
            path = folder / f"{variant}-{mode}"
            path.mkdir(exist_ok=True)
            a._short_failure.clear()
            try:
                lane = a.run_lane(v, legacy, old, path, seed, mode)
            except Exception as error:
                state["failure"] = {
                    "exception": type(error).__name__
                    if type(error).__name__
                    in (
                        "ValueError",
                        "AssertionError",
                        "KeyError",
                        "RuntimeError",
                        "Error",
                        "TimeoutError",
                        "CalledProcessError",
                    )
                    else "Other",
                    **a._short_failure,
                }
                if (
                    type(error) is ValueError
                    and len(error.args) == 1
                    and error.args[0]
                    in (
                        "short_cancel_atomic",
                        "short_actor_identity",
                        "r80_source_actual",
                        "historical_final_source",
                        "worker_result",
                    )
                ):
                    state["failure"]["label"] = error.args[0]
                emit(state)
                raise
            need(lane["variant"] == variant, "actual_fused_variant")
            state["results"].append(lane)
            emit(state)
            if mode == "audit" and variant == "fused":
                compare(state["results"][-4:])
        state.update(stage="complete", success=True)
        emit(state)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("Fused short failure:", type(e).__name__, flush=True)
        sys.exit(1)
