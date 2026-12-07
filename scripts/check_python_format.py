"""Fail on new Ruff format debt without a noisy repository-wide rewrite.

The committed baseline counts exact unformatted edit blocks per file. Line
numbers and surrounding context are deliberately excluded, so unrelated edits
do not invalidate old debt. Fixing a block requires pruning its old entry;
`--prune` cannot add entries. New files must be formatted outright.
"""

from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
BASELINE = ROOT / "scripts/check_python_format_baseline.json"
# Check only checked-in project Python roots, not virtualenvs or build artifacts.
SOURCES = ("control_lab", "docs", "scripts", "tests")


def source_args() -> tuple[str, ...]:
    return (*SOURCES, *sorted(p.name for p in ROOT.glob("*.py")))


HEX = re.compile(r"^[0-9a-f]{64}$")


def parse_diff(output: str) -> dict[str, Counter[str]]:
    """Fingerprint consecutive changed lines in each unified diff hunk."""
    edits: dict[str, Counter[str]] = {}
    pending: list[str] = []
    path = ""
    expected_header = False
    old_count = new_count = 0
    header = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")

    def flush() -> None:
        if pending:
            digest = hashlib.sha256("\n".join(pending).encode("utf-8")).hexdigest()
            edits.setdefault(path, Counter())[digest] += 1
            pending.clear()

    for line in output.split("\n"):
        if old_count or new_count:
            match line[:1]:
                case "-":
                    old_count -= 1
                    pending.append(line)
                case "+":
                    new_count -= 1
                    pending.append(line)
                case " ":
                    flush()
                    old_count -= 1
                    new_count -= 1
                case "\\":
                    if line != r"\ No newline at end of file":
                        raise ValueError(f"Invalid Ruff diff line: {line}")
                    pending.append(line)
                case _:
                    raise ValueError(f"Truncated Ruff diff for {path}.")
            if min(old_count, new_count) < 0:
                raise ValueError(f"Invalid Ruff diff hunk length for {path}.")
        elif line == r"\ No newline at end of file" and pending:
            pending.append(line)
        elif line.startswith("--- ") and not expected_header:
            flush()
            path = line[4:].removeprefix("./")
            if not any(path == arg or path.startswith(arg + "/") for arg in source_args()):
                raise ValueError(f"Unexpected Ruff source path: {path}")
            expected_header = True
        elif expected_header:
            if line != "+++ " + path:
                raise ValueError(f"Unmatched Ruff diff header for {path}: {line}")
            expected_header = False
        elif match := header.match(line):
            flush()
            if not path:
                raise ValueError("Ruff diff hunk without a source path.")
            old_count = int(match.group(2) or "1")
            new_count = int(match.group(4) or "1")
        elif not line:
            flush()
        else:
            raise ValueError(f"Unrecognized Ruff output: {line}")
    if old_count or new_count or expected_header:
        raise ValueError(f"Truncated Ruff diff for {path}.")
    flush()
    return edits


def collect() -> dict[str, Counter[str]]:
    proc = subprocess.run(
        [sys.executable, "-m", "ruff", "format", "--diff", "--quiet", *source_args()],
        cwd=ROOT,
        capture_output=True,
        encoding="utf-8",
        check=False,
    )
    if proc.returncode not in (0, 1) or proc.stderr:
        raise ValueError(f"Ruff did not finish cleanly: {proc.stderr.strip()}")
    edits = parse_diff(proc.stdout)
    if (proc.returncode == 1) != bool(edits):
        raise ValueError("Ruff exit code did not match its parsed formatting diff.")
    return edits


def load_baseline() -> dict[str, Counter[str]]:
    raw = json.loads(BASELINE.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("Invalid Ruff baseline.")
    result = {}
    for path, digests in raw.items():
        if (
            not isinstance(digests, list)
            or not digests
            or not all(isinstance(digest, str) and HEX.fullmatch(digest) for digest in digests)
        ):
            raise ValueError(f"Invalid formatting baseline for {path}.")
        result[path] = Counter(digests)
    return result


def save_baseline(edits: dict[str, Counter[str]]) -> None:
    data = {path: sorted(digests.elements()) for path, digests in sorted(edits.items())}
    BASELINE.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prune", action="store_true", help="Remove fixed baseline entries only.")
    args = parser.parse_args()
    try:
        expected, actual = load_baseline(), collect()
    except (OSError, ValueError) as exc:
        print(f"Python format gate: {exc}", file=sys.stderr)
        return 1
    additional = {
        path: (digests - expected.get(path, Counter())).total() for path, digests in actual.items()
    }
    for path, count in sorted(additional.items()):
        if count:
            print(f"{path}: {count} unbaselined formatting block(s)")
    if any(additional.values()):
        print("Run python -m ruff format on the affected files.")
        return 1
    if expected != actual:
        if not args.prune:
            print("Formatting debt decreased. Run python scripts/check_python_format.py --prune.")
            return 1
        save_baseline(actual)
    print(
        f"Python format: {sum(c.total() for c in actual.values())} legacy blocks across "
        f"{len(actual)} files; no new formatting debt."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
