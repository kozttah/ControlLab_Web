"""Keep stock regressions intact and rerun the complete suite under the exact overlay."""

from __future__ import annotations

from pathlib import Path
import subprocess
import tempfile

from a4_source import ROOT, BASE, a3, git, historical_recipe, need, sha

F7 = ROOT / "tests/unit/f7"
GUARD = b"if(!finite(n)){atomicOr(&pr[4],1u);return;}"
TERM_ANCHOR = b"let n=inputs_buf[0];let base=c_ctl[65]*64u;"
TERM_GUARDED = TERM_ANCHOR.replace(b"let base=", GUARD + b"let base=")
PINNED = {
    "webgpu_actor_c_term.test.ts": "f753aeec6fdb2e76c87df3a005f5448d14ea87f29e1fb4abd55dbcdd5362051b",
    "webgpu_actor_c_tanh.test.ts": "48518a40e1172d0c15010da56360e7f8cb4cc96292d016fb8a5dcc1604862193",
}


def once(raw, old, new):
    need(raw.count(old) == 1, "historical_test_anchor")
    return raw.replace(old, new, 1)


def overlay_expectation(name, raw):
    """Derive a throwaway test copy by one exact expectation change.

    Stock tests are still run in their original byte-exact form. The two
    copies only reverse the additionally approved guard before reproducing
    the historic source/score identities; all other assertions are identical.
    """
    need(sha(raw) == PINNED[name], "historical_test_pin")
    if name == "webgpu_actor_c_term.test.ts":
        adapted = once(raw, TERM_ANCHOR, TERM_GUARDED)
        need(once(adapted, TERM_GUARDED, TERM_ANCHOR) == raw, "test_reverse_exact")
    else:
        line = b' let term=once(source("optimal_webgpu_actor_c_term.ts"),importLine,"");\n'
        added = b" term=once(term,'" + TERM_GUARDED + b"','" + TERM_ANCHOR + b"');\n"
        adapted = once(raw, line, line + added)
        need(once(adapted, line + added, line) == raw, "test_reverse_exact")
    return adapted


def run():
    roster = sorted(F7.glob("*webgpu*test.ts"))
    need(set(PINNED) <= {p.name for p in roster}, "historical_test_roster")
    originals = {path: git("show", BASE + ":" + path) for path in a3.OVERLAYS}
    build = historical_recipe()
    corrected = {path: build(a3.OVERLAYS[path], raw) for path, raw in originals.items()}
    need(
        all((ROOT / p).read_bytes() == value for p, value in corrected.items()),
        "exact_overlay_before_node",
    )
    for p in roster:
        need(
            p.read_bytes() == git("show", BASE + ":" + str(p.relative_to(ROOT))),
            "stock_node_test_pin",
        )
    # The old source identity tests are meaningful on the original source;
    # execute the complete suite without any edits to these tracked tests.
    try:
        for path, raw in originals.items():
            (ROOT / path).write_bytes(raw)
        subprocess.run(["node", "--test", *map(str, roster)], cwd=ROOT, check=True)
    finally:
        for path, corrected_bytes in corrected.items():
            (ROOT / path).write_bytes(corrected_bytes)
    # Repeat all tests on the guarded source. Only the two exact-byte
    # reversal assertions require knowledge of the new 43-byte insertion.
    generated = []
    try:
        replacement = []
        for p in roster:
            if p.name not in PINNED:
                replacement.append(p)
                continue
            with tempfile.NamedTemporaryFile(
                mode="wb", prefix=".rvc-a4-", suffix=".ts", dir=F7, delete=False
            ) as f:
                target = Path(f.name)
                generated.append(target)
                f.write(overlay_expectation(p.name, p.read_bytes()))
            replacement.append(target)
        need(len(replacement) == len(roster) and len(generated) == 2, "overlay_test_roster")
        subprocess.run(["node", "--test", *map(str, replacement)], cwd=ROOT, check=True)
    finally:
        for p in generated:
            p.unlink()
    need(
        all((ROOT / p).read_bytes() == value for p, value in corrected.items()),
        "exact_overlay_after_node",
    )
