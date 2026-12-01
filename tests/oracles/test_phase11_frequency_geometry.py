"""Include the independent SVG geometry probes in the pytest acceptance run."""

from pathlib import Path
import subprocess


def test_phase11_frequency_geometry_oracles():
    oracle = Path(__file__).with_name("phase11_frequency_geometry.test.mjs")
    result = subprocess.run(
        ["node", "--test", str(oracle)],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr
