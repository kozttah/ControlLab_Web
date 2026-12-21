"""Run with OPENBLAS_NUM_THREADS=1 python -m tests.unit.f6.rust_cov_adapt_profile."""

from time import perf_counter
from statistics import median
from control_lab.core.optimal_control import OptimalControlProblem
from control_lab.optimization.optimal_control.adaptive import solve_adaptive
from control_lab.optimization.optimal_control.rust_bridge import (
    advance_transport_native,
    solve_howard_native,
)
from tests.performance.rust_cov_python_baseline import adaptive_case, uniform_case

if __name__ == "__main__":
    for d in (1, 2, 3):
        raw = adaptive_case() if d == 2 else uniform_case(d)
        raw["grid"]["kind"] = "adaptive"
        raw["options"] = {"max_refinements": 2, "adaptive_tolerance": 0.01 if d == 2 else 1e-6}
        p = OptimalControlProblem.from_dict(raw)
        for mode in ("python", "hybrid"):
            rows = []
            for trial in range(6):
                r = {}
                a = perf_counter()
                opts = (
                    dict(
                        engine="rust_wasm",
                        advance_kernel=advance_transport_native,
                        howard_kernel=solve_howard_native,
                    )
                    if mode == "hybrid"
                    else {}
                )
                solve_adaptive(p, rust_report=r, **opts)
                ss = [level["stages"] for level in r["adaptive_levels"]]
                rows.append(
                    [
                        perf_counter() - a,
                        *[
                            sum(s[k]["seconds"] for s in ss)
                            for k in ("transport", "howard", "indicators")
                        ],
                        sum(
                            s.get("python_mark_refine_seconds", 0)
                            + s.get("python_prolongation_seconds", 0)
                            for s in ss
                        ),
                        r.get("rust_advance_seconds", 0),
                    ]
                )
                ds = [s["indicators"]["details"] for s in ss]
                rows[-1].extend(
                    sum(q.get(k, 0) for q in ds)
                    for k in (
                        "advance_bridge_and_validation_seconds",
                        "python_initial_interpolation_seconds",
                        "python_successor_stencil_seconds",
                        "python_bellman_score_and_min_seconds",
                    )
                )
            print(
                d,
                mode,
                "total/table/howard/indicator/refine+prolong/kernel-advance",
                *[round(median(col[1:]) * 1000, 2) for col in zip(*rows)],
                "calls",
                r.get("rust_advance_calls", 0),
            )
