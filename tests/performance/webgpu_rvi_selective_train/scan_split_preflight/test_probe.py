"""Synthetic verifier negatives only, no native proof."""

import importlib.util
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("probe", Path(__file__).with_name("probe.py"))
assert spec is not None and spec.loader is not None
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


def phase(name, state, ms):
    return dict(name=name, state=state, ms=ms, overDeadline=False)


def base(phases, opened=False):
    counts = dict.fromkeys(
        (
            "device",
            "new",
            "destroy",
            "device_destroy",
            "module",
            "compile_info",
            "pipeline",
            "bind",
            "write",
            "encoder",
            "dispatch",
            "copy",
            "submit",
            "map",
            "range",
            "unmap",
            "sync_pipeline",
            "indirect",
        ),
        0,
    )
    actual = [(x["name"], x["state"]) for x in phases[1:-1]]
    counts.update(
        module=sum(name.startswith("module_") and st == "start" for name, st in actual),
        compile_info=sum(name.startswith("compile_") and st == "start" for name, st in actual),
        pipeline=sum(name.startswith("pipeline_") and st == "end" for name, st in actual),
    )
    if ("device", "end") in actual:
        counts.update(device=1, device_destroy=1)
    if ("last_buffer", "end") in actual:
        counts.update(new=21, destroy=21)
    return dict(
        diagnostic=True,
        software=True,
        remaining_python=0,
        proxies=0,
        native_errors=0,
        liveProxyAtNative=0,
        counts=counts,
        phases=phases,
        opened=opened,
        reason=None if opened else "timeout",
    )


def prefix(label, ended=False):
    p = [phase("opening", "start", 0)]
    for n in probe.ORDER:
        p.append(phase(n, "start", len(p)))
        if n == label and not ended:
            break
        p.append(phase(n, "end", len(p)))
        if n == label:
            break
    p.append(phase("opening", "error", 75000))
    return p


@pytest.mark.parametrize("label", ["adapter", "device", "compile_vjp", "pipeline_score_lanes"])
def test_one_actual_await(label):
    p = prefix(label)
    assert probe.classify(base(p)) == ("ND_localized_timeout", label)


@pytest.mark.parametrize("label", ["first_buffer", "module_vjp"])
def test_unfinished_sync_is_nd(label):
    p = prefix(label)
    assert probe.classify(base(p)) == ("ND_ambiguous_timeout", None)


def test_host_gap_and_ambiguity_nd():
    p = prefix("device", True)
    assert probe.classify(base(p)) == ("ND_ambiguous_timeout", None)
    p.insert(-1, phase("compile_vjp", "start", 10))
    p.insert(-1, phase("pipeline_score_lanes", "start", 20))
    with pytest.raises(RuntimeError):
        probe.classify(base(p))


def test_full_open_completes_preflight():
    names = ["opening", "adapter", "device", "first_buffer", "last_buffer"]
    names.extend(
        [
            x
            for x in (
                "module_vjp",
                "compile_vjp",
                "module_score",
                "compile_score",
                "module_reduce",
                "compile_reduce",
            )
        ]
    )
    names.extend(f"pipeline_{x}" for x in probe.PIPELINES[:4])
    for x in probe.MODULES[3:]:
        names.extend((f"module_{x}", f"compile_{x}", f"pipeline_{x}"))
    p = [phase("opening", "start", 0)]
    for name in names[1:]:
        p.extend([phase(name, "start", len(p)), phase(name, "end", len(p) + 1)])
    p.append(phase("opening", "end", len(p)))
    r = base(p, True)
    r["counts"].update(
        device=1,
        device_destroy=1,
        new=21,
        destroy=21,
        module=9,
        compile_info=9,
        pipeline=10,
        bind=7,
        write=5,
    )
    assert probe.classify(r) == ("initialized", None)
    r["phases"][-1].update(ms=75000, overDeadline=True)
    assert probe.classify(r) == ("ND_opened_after_deadline", None)


@pytest.mark.parametrize(
    "change",
    [
        "leak",
        "dispatch",
        "bad_order",
        "wrong_reason",
        "untrusted_label",
        "bad_time",
        "empty",
        "wrong_scope",
        "repeat",
    ],
)
def test_invalid(change):
    p = [
        phase("opening", "start", 0),
        phase("pipeline_score_lanes", "start", 1),
        phase("opening", "error", 75000),
    ]
    r = base(p)
    if change == "leak":
        r["counts"]["new"] = 1
    elif change == "dispatch":
        r["counts"]["dispatch"] = 1
    elif change == "bad_order":
        p[1]["name"] = "pipeline_scan"
    elif change == "wrong_reason":
        r["reason"] = "compute_failed"
    elif change == "untrusted_label":
        p[1]["name"] = "shader-code"
    elif change == "bad_time":
        p[1]["ms"] = 75001
    elif change == "empty":
        r["phases"] = []
    elif change == "wrong_scope":
        r["diagnostic"] = False
    elif change == "repeat":
        p.insert(2, p[1].copy())
    with pytest.raises(RuntimeError):
        probe.classify(r)


def test_early_timeout_is_nd():
    p = prefix("pipeline_score_lanes")
    p[-1]["ms"] = 74999
    assert probe.classify(base(p)) == ("ND_ambiguous_timeout", None)


@pytest.mark.parametrize(
    "mutation",
    [
        "extra_count",
        "bool_count",
        "negative_count",
        "missing_count",
        "noninteger_count",
        "too_large_count",
        "opened_int",
        "cleanup_bool",
    ],
)
def test_strict_count_and_status_schema(mutation):
    r = base(prefix("pipeline_score_lanes"))
    if mutation == "extra_count":
        r["counts"]["rawExtra"] = 0
    elif mutation == "bool_count":
        r["counts"]["device"] = True
    elif mutation == "negative_count":
        r["counts"]["bind"] = -1
    elif mutation == "missing_count":
        del r["counts"]["write"]
    elif mutation == "noninteger_count":
        r["counts"]["bind"] = 0.5
    elif mutation == "too_large_count":
        r["counts"]["bind"] = 22
    elif mutation == "opened_int":
        r["opened"] = 0
    elif mutation == "cleanup_bool":
        r["proxies"] = False
    with pytest.raises(RuntimeError):
        probe.classify(r)
