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


def test_vanished_member_during_read(tmp_path, monkeypatch):
    import shutil

    proc_row(tmp_path, 100, 1, "python", 100, 10)
    proc_row(tmp_path, 101, 100, "chrome", 200, 80)
    actual = resource.read_memory_member

    def vanish(proc, pid, identity):
        shutil.rmtree(proc / str(pid))
        return actual(proc, pid, identity)

    monkeypatch.setattr(resource, "read_memory_member", vanish)
    row = resource.sample(100, "0", tmp_path)
    assert not row["valid"] and row["rss_kib"] is None
    assert row["member_reads"][0]["error"]
    assert any("membership/identity changed" in error for error in row["errors"])


def test_changed_membership_during_read(tmp_path, monkeypatch):
    proc_row(tmp_path, 100, 1, "python", 100, 10)
    proc_row(tmp_path, 101, 100, "chrome", 200, 80)
    actual = resource.read_memory_member

    def add(proc, pid, identity):
        read = actual(proc, pid, identity)
        proc_row(proc, 102, 101, "chrome", 300, 120)
        return read

    monkeypatch.setattr(resource, "read_memory_member", add)
    row = resource.sample(100, "0", tmp_path)
    assert not row["valid"] and row["pss_kib"] is None
    assert row["owned_after_pid_starttimes"][102] == "0"
    assert any("membership/identity changed" in error for error in row["errors"])


def test_bounded_concurrent_reads_and_raw_times(tmp_path, monkeypatch):
    from threading import Barrier, Lock
    from time import sleep

    proc_row(tmp_path, 100, 1, "python", 100, 10)
    for pid in range(101, 109):
        proc_row(tmp_path, pid, 100, "chrome", 200, 80)
    actual = resource.read_memory_member
    barrier = Barrier(resource.SMAPS_READ_WORKERS, timeout=3)
    lock = Lock()
    active = peak = 0

    def delay(proc, pid, identity):
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(peak, active)
        try:
            # Two waves of four have to arrive concurrently, without relying on wall-speed assertions.
            barrier.wait()
            sleep(0.005)
            return actual(proc, pid, identity)
        finally:
            with lock:
                active -= 1

    monkeypatch.setattr(resource, "read_memory_member", delay)
    row = resource.sample(100, "0", tmp_path)
    assert peak == resource.SMAPS_READ_WORKERS == 4
    assert row["valid"] and row["rss_kib"] == 1600 and row["pss_kib"] == 640
    assert len(row["member_reads"]) == 8
    assert all(
        read["smaps_completed_monotonic"]
        >= read["smaps_started_monotonic"]
        >= read["started_monotonic"]
        for read in row["member_reads"]
    )
    assert row["parallel_reads_wall_seconds"] > 0


def test_pid_identity_change_with_valid_smaps(tmp_path, monkeypatch):
    proc_row(tmp_path, 100, 1, "python", 100, 10)
    proc_row(tmp_path, 101, 100, "chrome", 200, 80)
    real = resource.read_identity
    calls = 0

    def switched(path):
        nonlocal calls
        ppid, identity = real(path)
        if path.name == "101":
            calls += 1
            if calls == 3:  # pre-scan, member pre-read, member post-read
                return ppid, "changed"
        return ppid, identity

    monkeypatch.setattr(resource, "read_identity", switched)
    row = resource.sample(100, "0", tmp_path)
    assert not row["valid"] and row["pss_kib"] is None
    assert "identity or parent changed" in row["member_reads"][0]["error"]


def test_cold_confirmed_prior_departure(tmp_path, monkeypatch):
    import shutil

    proc_row(tmp_path, 100, 1, "python", 100, 10)
    proc_row(tmp_path, 101, 100, "chrome", 200, 80)
    original = Path.readlink

    def vanish(path):
        if path.parent.name == "101":
            shutil.rmtree(path.parent)
            raise FileNotFoundError("fixture disappearance")
        return original(path)

    prior = {(100, "0"), (101, "0")}
    monkeypatch.setattr(Path, "readlink", vanish)
    departures = []
    owned, browser, errors = resource.ownership(
        100, "0", tmp_path, prior_seen=prior, departures=departures
    )
    assert owned == {100: "0", 101: "0"} and not browser and not errors
    assert len(departures) == 1
    assert departures[0]["pid"] == 101 and departures[0]["starttime"] == "0"
    assert "stat and PID directory absent" in departures[0]["observation"]
    assert resource.observed_survivors([(101, "0")], tmp_path) == []


def test_missing_exe_keeps_genuine_ownership_errors(tmp_path, monkeypatch):
    import shutil

    original = Path.readlink

    # Separate fixtures permit extant PID, reuse, reparent, inaccessible stat,
    # unknown old identity, unobserved child, and legacy strict mode.
    for behavior in (
        "extant",
        "reuse",
        "reparent",
        "stat_denied",
        "exe_denied",
        "not_prior",
        "child_extant",
        "strict",
    ):
        proc = tmp_path / behavior
        proc.mkdir()
        proc_row(proc, 100, 1, "python", 100, 10)
        proc_row(proc, 101, 100, "chrome", 200, 80)
        if behavior == "child_extant":
            proc_row(proc, 102, 101, "chrome", 300, 120)

        def missing(path):
            if path.parent.name == "101":
                if behavior in ("reuse", "reparent"):
                    fields = (path.parent / "stat").read_text().rsplit(")", 1)[1].split()
                    if behavior == "reuse":
                        fields[19] = "999"
                    else:
                        fields[1] = "1"
                    (path.parent / "stat").write_text("101 (name) " + " ".join(fields))
                elif behavior == "stat_denied":
                    (path.parent / "stat").unlink()  # PID directory exists: uncertain
                elif behavior == "exe_denied":
                    raise PermissionError("fixture denied")
                elif behavior in ("not_prior", "child_extant", "strict"):
                    shutil.rmtree(path.parent)
                raise FileNotFoundError("fixture missing exe")
            return original(path)

        monkeypatch.setattr(Path, "readlink", missing)
        departures = []
        kwargs = (
            {}
            if behavior == "strict"
            else {
                "prior_seen": set() if behavior == "not_prior" else {(101, "0")},
                "departures": departures,
            }
        )
        _, _, errors = resource.ownership(100, "0", proc, **kwargs)
        assert errors, behavior
        if behavior == "child_extant":
            assert len(departures) == 1
            assert any("extant or unknown descendant" in e for e in errors)
        else:
            assert not departures, behavior
