"""Small, fixed benchmark families. No code is compiled from untrusted text."""

import json
from pathlib import Path

from control_lab.core.meshless import MeshlessProblem

CASES = ["thermal", "vant", "ring12", "ring20"]


def problem(name, epochs=1, gn=False, seed=0):
    assert name in CASES
    raw = json.loads(Path("vant.json" if name == "vant" else "thermal.json").read_text())
    if name.startswith("ring"):
        n = int(name[4:])
        raw["states"] = [dict(name=f"x{i}", lower=-1, upper=1) for i in range(n)]
        raw["dynamics"] = []
        for i in range(n):
            a, b = f"(x{(i - 1) % n}-x{i})", f"(x{(i + 1) % n}-x{i})"
            drive = {0: "+1.6*u1", n // 2: "+1.6*u2"}.get(i, "")
            raw["dynamics"].append(f"0.8*({a}+{b})+0.12*({a}^3+{b}^3)-0.2*x{i}{drive}")
        raw["target"] = dict(lower=[-0.18] * n, upper=[0.18] * n)
        raw["test_battery"]["initial_states"] = [
            (x * 4)[:n] for x in raw["test_battery"]["initial_states"]
        ]
    raw.update(training_method="harmonic_vi", use_gauss_newton=gn)
    raw["training"].update(warmup=0, seed=seed, updates=epochs)
    return MeshlessProblem.from_dict(raw)
