"""Specialize the existing validated expression graph ahead of time."""

import subprocess
import sys
from pathlib import Path

from control_lab.optimization.optimal_control.reverse_gpi_tape import ReverseTape

from cases import CASES, problem


def generate(name):
    p = problem(name)
    n = len(p.states)
    h = p.critic_hidden_layers[0]
    assert p.actor_hidden_layers == p.critic_hidden_layers == (h, h)
    assert len(p.actions) == 2 and p.substeps == 1 and p.cost is None
    assert all(v.lower == -1 and v.upper == 1 for v in (*p.states, *p.actions))
    assert all(a == -b for a, b in zip(p.target_lower, p.target_upper, strict=True))
    t = ReverseTape(p.dynamics, [v.name for v in (*p.states, *p.actions)])
    v = []
    rev = []
    for i, (op, a, b, c, _) in enumerate(t.ops):
        x, y = f"v[{a}]", f"v[{b}]"
        if op == "symbol":
            expr = f"x[{a}]" if a < n else f"u[{a - n}]"
            rev.append(f"out[{a}]+=d[{i}];")
        elif op == "const":
            expr = repr(float(c))
        else:
            if op == "^":
                assert t.ops[b][0] == "const" and t.ops[b][3] == 3
                expr = f"{x}*{x}*{x}"
                partials = [f"3.0*{x}*{x}"]
            else:
                expr, partials = {
                    "+": (f"{x}+{y}", ["1.0", "1.0"]),
                    "-": (f"{x}-{y}", ["1.0", "-1.0"]),
                    "neg": (f"-{x}", ["-1.0"]),
                    "*": (f"{x}*{y}", [y, x]),
                    "/": (f"{x}/{y}", [f"1.0/{y}", f"-{x}/({y}*{y})"]),
                    "sin": (f"{x}.sin()", [f"{x}.cos()"]),
                }[op]
            for j, part in zip([a, b], partials):
                if t.ops[j][-1]:
                    rev.append(f"d[{j}]+=d[{i}]*({part});")
        v.append(f"v[{i}]={expr};")
    out = ",".join(f"v[{i}]" for i in t.outputs)
    seed = "".join(f"d[{i}]+=g[{k}];" for k, i in enumerate(t.outputs))
    return f"""
const N:usize={n}; const H:usize={h}; const DT:f64={p.dt};
const BOX:X={list(p.target_upper)};
const T:usize={len(v)}; type Tape=[f64;T];
fn dynamics(x:X,u:U,v:&mut Tape)->X{{{"".join(v)}[{out}]}}
fn vjp(v:&Tape,g:X)->[f64;N+2]{{
let mut d=[0.0;{len(v)}];let mut out=[0.0;N+2];{seed}{"".join(reversed(rev))}out}}
"""


if __name__ == "__main__":
    Path("out").mkdir(exist_ok=True)
    for name in sys.argv[1:] or CASES:
        assert name in CASES
        path = Path("out") / (name + ".rs")
        path.write_text(generate(name) + Path("kernel.rs").read_text())
        for kind, ext, flags in [
            ("native", "so", []),
            ("scalar", "wasm", ["--target", "wasm32-unknown-unknown", "-Ctarget-feature=-simd128"]),
            (
                "heap",
                "wasm",
                [
                    "--target",
                    "wasm32-unknown-unknown",
                    "-Ctarget-feature=+simd128",
                    "--cfg",
                    "heap_scratch",
                ],
            ),
            (
                "compact",
                "wasm",
                [
                    "-Cstrip=symbols",
                    "--target",
                    "wasm32-unknown-unknown",
                    "-Ctarget-feature=+simd128",
                ],
            ),
            ("simd", "wasm", ["--target", "wasm32-unknown-unknown", "-Ctarget-feature=+simd128"]),
        ]:
            subprocess.run(
                [
                    "rustc",
                    "--edition=2021",
                    "--crate-type=cdylib",
                    "-O",
                    "-Cpanic=abort",
                    *flags,
                    str(path),
                    "-o",
                    f"out/{name}-{kind}.{ext}",
                ],
                check=True,
            )
