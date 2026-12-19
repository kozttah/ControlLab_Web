"""Summarize paired jobs. Keep full outputs locally for independent inspection."""

import json
from pathlib import Path

import numpy as np

from cases import CASES


def read(key):
    return json.loads((Path("out") / (key + ".json")).read_text())


def maxerr(a, b):
    a, b = np.asarray(a), np.asarray(b)
    assert a.shape == b.shape and np.isfinite(a).all() and np.isfinite(b).all()
    return float(np.max(np.abs(a - b)))


def compare(a, b):
    for key in ("mask", "invalid", "admitted", "count"):
        assert a[key] == b[key], key
    errors = {
        k: maxerr(a[k], b[k]) for k in ("scores", "actions", "dx", "loss", "grad", "one_step")
    }
    for k, delta in errors.items():
        if delta > (1e-7 if k == "actions" else 1e-8):
            raise AssertionError((k, delta))
    return errors


def weights(r, model):
    return np.concatenate([np.ravel(w) for key in ("weights", "biases") for w in r[model][key]])


def main():
    data = {"probes": {}, "training": {}, "paired_training": {}}
    for name in CASES:
        probe = data["probes"][name] = {}
        for key in ["cpu-ref", "cpu-native", "ref-probe", "scalar-probe", "simd-probe"]:
            b = read(name + "-" + key)
            a = read(name + ("-cpu-ref" if key.startswith("cpu") else "-ref-probe"))
            probe[key] = {k: b[k] for k in ("vi_ms", "bptt_ms", "count", "admitted", "invalid")}
            probe[key]["max_abs_error"] = compare(a, b)
    for f in sorted(Path("out").glob("*.json")):
        key = f.stem
        if not ("-full" in key or "-short" in key):
            continue
        r = read(key)
        data["training"][key] = {
            k: v for k, v in r.items() if k not in ("history", "actor", "critic")
        }
        if "-compact-" in key or "-simd-" in key or "-heap-" in key or "-scalar-" in key:
            parts = key.split("-")
            if len(parts) > 3:
                continue
            parts[1] = "ref"
            ref = "-".join(parts)
            if not (Path("out") / (ref + ".json")).exists():
                continue
            base = read(ref)
            data["paired_training"][key] = dict(
                speedup=base["total_s"] / r["total_s"],
                same_contacts=r["times"] == base["times"],
                same_stays=r["stays"] == base["stays"],
                **{
                    model + "_parameter_delta": maxerr(weights(base, model), weights(r, model))
                    for model in ("actor", "critic")
                },
            )
    Path("results.json").write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")
    for k, v in data["training"].items():
        print(k, round(v["total_s"], 3), v["stays"], v["times"])
    print(data["paired_training"])


if __name__ == "__main__":
    main()
