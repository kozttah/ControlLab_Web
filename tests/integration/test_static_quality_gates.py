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
