from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

spec = spec_from_file_location(
    "resource_pairs", Path(__file__).with_name("rust_cov15_resource_pairs.py")
)
assert spec is not None and spec.loader is not None
resource = module_from_spec(spec)
spec.loader.exec_module(resource)


def proc_row(proc, pid, ppid, executable, rss, pss):
    path = proc / str(pid)
    path.mkdir()
    fields = ["S", str(ppid), str(pid), str(pid)] + ["0"] * 16
    (path / "stat").write_text(f"{pid} (some name) " + " ".join(fields))
    (path / "exe").symlink_to(Path("/usr/bin") / executable)
    (path / "smaps_rollup").write_text(f"Rss: {rss} kB\nPss: {pss} kB\n")


def test_only_owned_browser(tmp_path):
    proc_row(tmp_path, 100, 1, "python", 100, 10)
    proc_row(tmp_path, 101, 100, "node", 100, 10)
    proc_row(tmp_path, 102, 101, "chrome", 200, 80)
    proc_row(tmp_path, 103, 102, "chrome", 100, 40)
    proc_row(tmp_path, 200, 1, "chrome", 9999, 9999)
    row = resource.sample(100, "0", tmp_path)
    assert row["valid"] and row["rss_kib"] == 300 and row["pss_kib"] == 120
    (tmp_path / "103" / "smaps_rollup").unlink()
    row = resource.sample(100, "0", tmp_path)
    assert not row["valid"] and row["rss_kib"] is None and row["errors"]


def test_coverage_and_gap():
    a = {"before_rpc_monotonic": 0, "after_rpc_monotonic": 0.10}
    baseline = {"valid": True, "pss_kib": 50, "rss_kib": 60}
    ticks = [
        {
            "started_monotonic": t,
            "completed_monotonic": t + 0.005,
            "valid": True,
            "pss_kib": 90,
            "rss_kib": 120,
        }
        for t in [0.01, 0.035, 0.060, 0.085]
    ]
    summary = resource.resource_summary(a, baseline, ticks)
    assert summary["status"] == "sampled"
    assert summary["observed_delta_pss_kib"] == 40
    ticks[1]["valid"] = False
    summary = resource.resource_summary(a, baseline, ticks)
    assert summary["status"] == "partial_ND" and summary["observed_delta_pss_kib"] is None
    assert resource.resource_summary(a, baseline, [])["status"] == "partial_ND"


def test_malformed_descendant_fails_closed(tmp_path):
    proc_row(tmp_path, 100, 1, "python", 100, 10)
    proc_row(tmp_path, 101, 100, "chrome", 200, 80)
    proc_row(tmp_path, 102, 101, "chrome", 300, 120)
    (tmp_path / "102" / "stat").write_text("malformed")
    row = resource.sample(100, "0", tmp_path)
    assert not row["valid"] and row["rss_kib"] is None and row["errors"]
    assert not resource.sample(100, "different", tmp_path)["valid"]


def test_observed_survivors(tmp_path):
    proc_row(tmp_path, 100, 1, "python", 100, 10)
    assert resource.observed_survivors([(100, "0")], tmp_path)[0]["status"] == "live"
    assert resource.observed_survivors([(100, "2"), (101, "0")], tmp_path) == []
    (tmp_path / "100" / "stat").write_text("malformed")
    assert resource.observed_survivors([(100, "0")], tmp_path)[0]["status"] == "unknown"


def test_complete_diagnostic_fail_closed():
    arm = {"isolation": {"survivors": []}, "resource": {"status": "sampled"}}
    pairs = [{"parity_error": None, "arms": {"python": arm, "rust_wasm": arm}} for _ in range(5)]
    result = {"mode": "memory", "pairs": pairs}
    assert resource.complete_diagnostic(result)
    arm["resource"]["status"] = "partial_ND"
    assert not resource.complete_diagnostic(result)
    result["mode"] = "cold"
    assert resource.complete_diagnostic(result)
    arm["isolation"]["survivors"] = [{"pid": 42}]
    assert not resource.complete_diagnostic(result)
    arm["isolation"]["survivors"] = []
    pairs[2]["parity_error"] = "failed"
    assert not resource.complete_diagnostic(result)
    pairs[2]["parity_error"] = None
    pairs.pop()
    assert not resource.complete_diagnostic(result)


def test_missing_supervisor_identity(tmp_path):
    owned, browser, errors = resource.ownership(100, None, tmp_path)
    assert not owned and not browser and errors
    assert not resource.sample(100, None, tmp_path)["valid"]


def test_bounded_monitor_failure_retained(tmp_path, monkeypatch):
    from types import SimpleNamespace

    class Worker:
        pid = 12345
        returncode = None

        def poll(self):
            return self.returncode

        def wait(self, timeout):
            assert timeout == 5
            self.returncode = -15
            return self.returncode

    worker = Worker()
    monkeypatch.setattr(resource.subprocess, "Popen", lambda *a, **k: worker)
    monkeypatch.setattr(resource, "read_identity", lambda p: (1, "123"))
    monkeypatch.setattr(resource, "observed_survivors", lambda seen: [])
    killed = []
    monkeypatch.setattr(resource.os, "killpg", lambda pid, sig: killed.append(pid))

    def broken_monitor(*a, **k):
        raise OSError("injected monitor failure")

    monkeypatch.setattr(resource, "sample", broken_monitor)
    args = SimpleNamespace(mode="memory", timeout=100, source="sha", manifest_sha="manifest")
    out = tmp_path / "arm"
    result = resource.collect(args, "uniform-1d", "python", out)
    failure = resource.json.loads((out / "supervisor_failure.json").read_text())
    assert killed == [worker.pid]
    assert "injected monitor failure" in failure["failure"]
    assert failure["bounded_group_cleanup"]["returncode"] == -15
    assert result["isolation_stop"] and result["failure"]
    assert (out / "samples.json").is_file()
