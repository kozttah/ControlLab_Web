"""Self-tests for the F9 quality gate, independent of producer source changes."""

from pathlib import Path
import subprocess
import sys

import pytest

from scripts import check_python_format as formatting

ROOT = Path(__file__).resolve().parents[2]


def _example_sources(tmp_path, monkeypatch):
    (tmp_path / "control_lab").mkdir()
    for root in ("docs", "scripts", "tests"):
        (tmp_path / root).mkdir()
    monkeypatch.setattr(formatting, "ROOT", tmp_path)
    clean = tmp_path / "control_lab/clean.py"
    dirty = tmp_path / "control_lab/old.py"
    clean.write_text("x = 1\n", encoding="utf-8")
    dirty.write_text("x=1\n", encoding="utf-8")
    return clean, dirty


def test_strict_check_preserves_legacy_but_rejects_any_dirty_clean_file(tmp_path, monkeypatch):
    clean, dirty = _example_sources(tmp_path, monkeypatch)
    result = formatting.collect()
    assert list(result) == ["control_lab/old.py"]
    assert formatting.check_clean_sources(result) == 1
    clean.write_text("x=1\n", encoding="utf-8")
    with pytest.raises(ValueError, match=r"strict format check failed.+clean\.py"):
        formatting.check_clean_sources(result)
    dirty.write_text("x = 1\n", encoding="utf-8")
    next_debt = formatting.collect()
    assert list(next_debt) == ["control_lab/clean.py"]
    assert formatting.check_clean_sources(next_debt) == 1


def test_clean_project_checks_all_files_without_exclusions(tmp_path, monkeypatch):
    _, dirty = _example_sources(tmp_path, monkeypatch)
    dirty.write_text("x = 1\n", encoding="utf-8")
    assert formatting.collect() == {}
    assert formatting.check_clean_sources({}) == 2


def test_mypy_resolves_an_internal_module_signature(tmp_path):
    probe = tmp_path / "type_boundary.py"
    probe.write_text(
        "from control_lab.core.models import StateSpace\n"
        'StateSpace.from_dict("not a model mapping")\n',
        encoding="utf-8",
    )
    result = subprocess.run(
        [sys.executable, "-m", "mypy", str(probe)],
        cwd=ROOT,
        capture_output=True,
        encoding="utf-8",
        check=False,
    )
    assert result.returncode == 1, result.stdout + result.stderr
    assert "Argument 1" in result.stdout and "[arg-type]" in result.stdout, result.stdout


def test_historical_diagnostics_roster_is_exact_and_fails_closed(tmp_path):
    import hashlib
    import json

    from scripts.ci_gate import historical_diagnostics

    path = "tests/performance/webgpu_example/test_old.py"
    workflow = ".github/workflows/wg-example.yml"
    (tmp_path / path).parent.mkdir(parents=True)
    (tmp_path / path).write_text("def test_old(): pass\n")
    (tmp_path / workflow).parent.mkdir(parents=True)
    (tmp_path / workflow).write_text(
        "workflow_dispatch: true\nCANDIDATE_SHA: pinned\n" + path + "\n"
    )
    (tmp_path / "scripts").mkdir()
    roster = tmp_path / "scripts/ci_historical_diagnostics.json"
    row = {
        "path": path,
        "sha256": hashlib.sha256((tmp_path / path).read_bytes()).hexdigest(),
        "workflow": workflow,
        "workflow_sha256": hashlib.sha256((tmp_path / workflow).read_bytes()).hexdigest(),
    }
    roster.write_text(json.dumps([row]))
    (tmp_path / path).with_name("test_new.py").write_text("def test_new(): pass\n")
    assert historical_diagnostics(tmp_path) == [path]
    roster.write_text(json.dumps([row, row]))
    with pytest.raises(ValueError, match="Duplicate"):
        historical_diagnostics(tmp_path)
    roster.write_text(json.dumps([{**row, "path": "tests/performance/test_current.py"}]))
    with pytest.raises(ValueError, match="exact private"):
        historical_diagnostics(tmp_path)
    roster.write_text(json.dumps([row]))
    (tmp_path / path).write_text("def test_changed(): pass\n")
    with pytest.raises(ValueError, match="changed"):
        historical_diagnostics(tmp_path)
    (tmp_path / path).write_text("def test_old(): pass\n")
    (tmp_path / workflow).unlink()
    with pytest.raises(ValueError, match="Missing"):
        historical_diagnostics(tmp_path)


def test_current_historical_roster_does_not_exclude_policy_quality():
    from scripts.ci_gate import historical_diagnostics

    paths = historical_diagnostics(ROOT)
    assert len(paths) == 31
    assert "tests/performance/webgpu_rvc_policy_quality/test_gate.py" not in paths
