"""Safe gate diagnostic. Emit only source-known test base names and counts."""

import argparse
import ast
from collections import Counter, defaultdict
import json
from pathlib import Path
import subprocess
import xml.etree.ElementTree as ET

SOURCE = "f766e005589a665b88380d0a1b8b60dfe2f57f90"
SUITES = {
    "F": ("tests/security",),
    "Bcore": (*[f"tests/unit/f{i}" for i in range(1, 6)], "tests/oracles", "tests/integration"),
}
PHASES = {
    "F": (
        "install",
        "npm_ci",
        "npm_audit",
        "browser_install",
        "browser_binaries",
        "wasm_target",
        "build",
        "gate",
    ),
    "Bcore": ("venv", "install", "dependency_check", "rust_tests", "gate"),
}
F_NAMES = {
    ("tests.security.test_real_browser_security", "test_offline_real_calculation_after_reload"),
    ("tests.security.test_real_browser_security", "test_passive_zip_fml_pvm_in_pyodide"),
    (
        "tests.security.test_real_browser_security",
        "test_shipped_csp_blocks_inline_and_external_without_breaking_runtime",
    ),
    (
        "tests.security.test_repository_protection",
        "test_personal_repository_controls_and_f9_evidence",
    ),
    ("tests.security.test_repository_protection", "test_missing_file_control_rejected"),
    (
        "tests.security.test_repository_protection",
        "test_native_gate_requires_numeric_and_export_evidence",
    ),
}


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()


def source_names(root, gate):
    if gate == "F":
        return F_NAMES
    # Names are extracted only from exact checked-in Python test function
    # definitions, never copied from a runtime XML string.
    known = set()
    for rel in git(root, "ls-tree", "-r", "--name-only", SOURCE, "--", *SUITES[gate]).splitlines():
        p = Path(rel)
        if p.suffix != ".py" or not p.name.startswith("test_"):
            continue
        module = ".".join(p.with_suffix("").parts)
        source = subprocess.check_output(
            ["git", "-C", str(root), "show", f"{SOURCE}:{rel}"], text=True
        )
        tree = ast.parse(source)
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith(
                "test_"
            ):
                known.add((module, node.name))
            if isinstance(node, ast.ClassDef) and node.name.startswith("Test"):
                for method in node.body:
                    if isinstance(
                        method, (ast.FunctionDef, ast.AsyncFunctionDef)
                    ) and method.name.startswith("test_"):
                        known.add((module + "." + node.name, method.name))
    return known


def source_aliases(known):
    out = defaultdict(set)
    for module, name in known:
        canonical = module + "::" + name
        # pytest may use package names or top-level module names. Ambiguous
        # suffixes are deliberately not emitted.
        parts = module.split(".")
        for i in range(len(parts)):
            out[(".".join(parts[i:]), name)].add(canonical)
    return {k: next(iter(v)) for k, v in out.items() if len(v) == 1}


def summarize(root, gate, phase, rc, report):
    assert gate in SUITES and phase in PHASES[gate]
    assert git(root, "rev-parse", "HEAD") == SOURCE
    out = {
        "scope": "gate_diagnostic_only",
        "source": SOURCE,
        "tree": git(root, "rev-parse", "HEAD^{tree}"),
        "gate": gate,
        "last_phase": phase,
        "returncode": rc,
        "xml_present": False,
        "xml_valid": False,
        "counts": {},
        "known_source_failure_groups": [],
        "unknown_failure_count": 0,
        "acceptance_evidence": False,
    }
    xml = report / ("F.xml" if gate == "F" else "B-core_no_sdp.xml")
    if not xml.exists():
        return out
    out["xml_present"] = True
    if xml.stat().st_size > 64 * 1024**2:
        return out
    try:
        tree = ET.parse(xml)
    except (ET.ParseError, OSError):
        return out
    out["xml_valid"] = True
    aliases = source_aliases(source_names(root, gate))
    counts = Counter()
    failures = Counter()
    for row in tree.findall(".//testcase"):
        # Never emit parameter suffix, XML fields, paths, messages or raw IDs.
        status = next(
            (k for k in ("error", "failure", "skipped") if row.find(k) is not None), "passed"
        )
        counts[status] += 1
        if status == "passed":
            continue
        key = (row.get("classname", ""), row.get("name", "").split("[", 1)[0])
        known = aliases.get(key)
        if known is None:
            out["unknown_failure_count"] += 1
        else:
            failures[(known, status)] += 1
    out["counts"] = {k: counts[k] for k in ("passed", "failure", "error", "skipped")}
    out["total_cases"] = sum(out["counts"].values())
    out["known_source_failure_groups"] = [
        {"source_test": name, "status": status, "count": n}
        for (name, status), n in sorted(failures.items())
    ]
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--gate", choices=SUITES, required=True)
    p.add_argument("--phase", required=True)
    p.add_argument("--rc", type=int, required=True)
    p.add_argument("--reports", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    assert 0 <= a.rc <= 255
    d = summarize(a.root, a.gate, a.phase, a.rc, a.reports)
    with a.output.open("x") as f:
        json.dump(d, f, sort_keys=True, allow_nan=False)


if __name__ == "__main__":
    main()
