"""Render the raw COV15 timings in Markdown; no failed pair is dropped."""

import json
import sys
from pathlib import Path
from statistics import median


def stage_times(rows, engine, stages):
    arms = [row["arms"][engine] for row in rows]
    if any(any(stage not in arm for stage in stages) for arm in arms):
        return None
    return median(sum(arm[s]["seconds"] for s in stages) for arm in arms)


def fmt(value):
    return "n/d" if value is None else f"{value:.3f}".replace(".", ",")


for path in sorted(Path(sys.argv[1]).glob("*.json")):
    raw = json.loads(path.read_bytes())
    summary, rows = raw.get("summary", {}), raw["warm_pairs"]
    good = sum(pair["parity_error"] is None for pair in rows)
    modes = ("python", "rust_wasm")
    resolve = raw["profile"]
    all_ok = good == len(rows) == 5 and bool(summary)
    whole = [fmt(median(r[f"{e}_s"] for r in rows)) for e in modes] if all_ok else ["n/d"] * 2
    names = rows[0]["arms"]["python"].keys() if rows else ()
    main = [k for k in names if k not in {"diagnose", "transport_failure"}]
    train = [fmt(stage_times(rows, e, main)) for e in modes] if all_ok else ["n/d"] * 2
    verified = "sim" if all_ok else "não"
    auto = [
        stage.get("rpc", {})
        .get("result", {})
        .get("engine_provenance", {})
        .get("engine_effective", "?")
        for stage in raw.get("automatic", {}).values()
        if stage.get("rpc", {}).get("result")
    ]
    gn = raw["input"].get("use_gauss_newton")
    label = "n/a" if gn is None or "direct_gpi" in resolve else "ligado" if gn else "desligado"
    print(
        f"| {resolve} | {label} | {good}/{len(rows)} ({verified}) | {' → '.join(train)} | "
        f"{' → '.join(whole)} | {fmt(summary.get('median_paired_ratio'))} | "
        f"{fmt(summary.get('iqr'))} | {' / '.join(auto) or 'n/d'} |"
    )
    for row in rows:
        if row["parity_error"] is not None:
            print(f"<!-- {resolve} par {row['ordinal']}: {row['parity_error']!r} -->")
