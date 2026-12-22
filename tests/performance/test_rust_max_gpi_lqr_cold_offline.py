"""Offline falsifiers only; never launches Chromium."""

from copy import deepcopy
from types import SimpleNamespace

import pytest

from tests.performance import rust_max_gpi_lqr_cold as pilot
from tests.performance.test_rust_max_gpi_lqr_metadata_producer import arm


def cold_arm(side, *, seconds=2, port=9000, mode="rust_wasm"):
    return {
        "origin": f"http://127.0.0.1:{port}",
        "browser": "fixture",
        "viewport": pilot.VIEWPORT,
        "build": {"source": side},
        "payload_sha256": "dto",
        "child_returncode": 0,
        "isolation": {
            "browser_seen_pid_starttimes": [(1, "1")],
            "survivors": [],
            "observed_scans_with_ownership_errors": 0,
        },
        "started_monotonic": 100,
        "before_rpc_monotonic": 107,
        "after_rpc_monotonic": 107 + 2 * seconds,
        "preparation_s": 1,
        "browser_launch_s": 2,
        "context_mount_worker_init_s": 3,
        "cold_pipeline_s": 7 + 2 * seconds,
        "through_teardown_s": 8 + 2 * seconds,
        "supervisor_wall_s": 9 + 2 * seconds,
        "stages": arm(side, mode=mode, seconds=seconds),
    }


def test_no_warm_substitution_or_promotion():
    a = cold_arm("A")
    b = cold_arm("B", seconds=1)
    py = cold_arm("A", mode="python")["stages"]
    cmp = pilot.compare_cold(a, b, py)
    assert cmp["measures"]["A"]["boot_s"] == 5
    assert cmp["measures"]["B"]["cold_pipeline_s"] == 9
    rows = [{"order": o, "comparison": cmp, "parity": "pass"} for o in pilot.ORDER]
    assert pilot.summarize(rows)["metrics"]["cold_pipeline_s"]["median_s"] == -2
    assert not pilot.summarize(rows)["acceptance_evidence"]
    assert not pilot.summarize(rows)["authorizes_auto"]
    with pytest.raises(AssertionError):
        pilot.summarize(rows[:4])
    wrong = deepcopy(b)
    wrong["cold_pipeline_s"] = 1
    with pytest.raises(AssertionError):
        pilot.compare_cold(a, wrong, py)


def test_provenance_and_origin_fail_closed():
    a = cold_arm("A")
    origins, env = set(), []
    pilot.checked_arm(a, a["build"], origins, env, "dto")
    with pytest.raises(AssertionError, match="Repeated"):
        pilot.checked_arm(a, a["build"], origins, env, "dto")
    b = cold_arm("B", port=9001)
    b["isolation"]["survivors"] = [{"pid": 1, "status": "unknown"}]
    with pytest.raises(AssertionError):
        pilot.checked_arm(b, b["build"], origins, env, "dto")
    b = cold_arm("B", port=9002)
    b["browser"] = "different"
    with pytest.raises(AssertionError, match="Browser"):
        pilot.checked_arm(b, b["build"], origins, env, "dto")


def test_monitor_failure_retention_and_stop(tmp_path, monkeypatch):
    from json import loads

    class Worker:
        pid = 9876

        def poll(self):
            return None

    killed = []

    def fail(*_, **_kw):
        raise OSError("fixture monitor failure")

    monkeypatch.setattr(pilot.subprocess, "Popen", lambda *a, **k: Worker())
    monkeypatch.setattr(pilot, "read_identity", lambda *_: (1, "2"))
    monkeypatch.setattr(pilot, "ownership", fail)
    monkeypatch.setattr(pilot, "terminate_group", lambda p: killed.append(p.pid) or {"rc": -15})
    monkeypatch.setattr(pilot, "observed_survivors", lambda *_: [])
    r = pilot.collect(
        {"root": tmp_path, "source": "A", "manifest": "M"},
        "point-zero-gn-1",
        "rust_wasm",
        tmp_path / "arm",
        1,
    )
    assert killed == [9876]
    assert "monitor failure" in r["failure"]
    assert loads((tmp_path / "arm/result.json").read_text())["bounded_group_cleanup"] == {"rc": -15}
    calls = []
    monkeypatch.setattr(pilot, "collect", lambda *a: calls.append(a) or r)
    assert not pilot.profile_run(
        SimpleNamespace(timeout=1),
        "point-zero-gn-1",
        {"A": {}, "B": {}},
        {"A": {}, "B": {}},
        tmp_path / "profile",
        set(),
        [],
    )
    assert len(calls) == 1


def test_ownership_and_dto_falsifiers():
    a = cold_arm("A")
    a["isolation"]["observed_scans_with_ownership_errors"] = 1000
    with pytest.raises(AssertionError, match="ownership"):
        pilot.checked_arm(a, a["build"], set(), [], "dto")
    a = cold_arm("A")
    with pytest.raises(AssertionError, match="DTO"):
        pilot.checked_arm(a, a["build"], set(), [], "other")


@pytest.mark.parametrize(
    "field,value",
    [
        ("preparation_s", 1000),
        ("before_rpc_monotonic", 108.5),
        ("after_rpc_monotonic", 1000),
    ],
)
def test_cold_clock_falsifiers(field, value):
    a, b = cold_arm("A"), cold_arm("B", seconds=1)
    b[field] = value
    with pytest.raises(AssertionError):
        pilot.compare_cold(a, b, cold_arm("A", mode="python")["stages"])
