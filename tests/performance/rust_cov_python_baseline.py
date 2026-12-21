"""CPython grid reference timings. One cold then five sequential warm trials."""

import json
import platform
from time import perf_counter

from control_lab.core.optimal_control import OptimalControlProblem
from control_lab.optimization.optimal_control.adaptive import solve_adaptive
from control_lab.optimization.optimal_control.policy import solve_policy
from control_lab.optimization.optimal_control.transport import build_transport


def uniform_case(d):
    names = [f"x{i}" for i in range(d)]
    return {
        "states": [{"name": x, "lower": -1, "upper": 1} for x in names],
        "actions": [{"name": u, "lower": -1, "upper": 1} for u in ("u", "v")],
        "dynamics": [
            f"-{x} + 0.1*{names[(i + 1) % d]} + {('u', 'v')[i % 2]}" for i, x in enumerate(names)
        ],
        "target": {"lower": [-0.24] * d, "upper": [0.24] * d},
        "grid": {"points": [5] * d, "action_points": [3, 3]},
        "dt": 0.125,
        "cost": "1+0.1*x0^2+0.01*u^2+0.01*v^2",
    }


def adaptive_case():
    return {
        "states": [{"name": x, "lower": -1, "upper": 1} for x in ("x", "v")],
        "actions": [{"name": "u", "lower": -1, "upper": 1}],
        "dynamics": ["v", "-x-0.5*v+u"],
        "target": {"lower": [-0.25] * 2, "upper": [0.25] * 2},
        "grid": {"kind": "adaptive", "points": [7, 7], "action_points": [3]},
        "dt": 0.125,
        "cost": "1+x^2+0.1*u^2",
        "options": {"max_refinements": 2, "adaptive_tolerance": 0.01},
    }


def measure(name, options):
    p = OptimalControlProblem.from_dict(options)
    out = []
    for trial in range(6):
        start = perf_counter()
        row = {"cold": trial == 0}
        if options["grid"].get("kind") == "adaptive":
            result = solve_adaptive(p, engine="python")
            row["levels"] = [[h.level, h.nodes, h.cells, h.sampled_defect] for h in result.history]
            solution = result.solution
            row["adaptive_status"] = result.status
        else:
            transport = build_transport(p, engine="python")
            built = perf_counter()
            solution = solve_policy(p, transport, engine="python")
            row["transport_seconds"] = built - start
            row["nodes"] = len(transport.mesh.nodes)
        row.update(
            seconds=perf_counter() - start,
            status=solution.status,
            bellman=solution.history[-1].bellman_residual,
        )
        out.append(row)
    return {"case": name, "input": options, "runs": out}


if __name__ == "__main__":
    cases = [(f"uniform-{d}d", uniform_case(d)) for d in range(1, 6)]
    cases.append(("adaptive-2d-two-refinements", adaptive_case()))
    for d in (1, 3):
        opts = uniform_case(d)
        opts["grid"]["kind"] = "adaptive"
        opts["options"] = {"max_refinements": 2, "adaptive_tolerance": 1e-6}
        cases.append((f"adaptive-tensor-{d}d", opts))
    print(
        json.dumps(
            {"python": platform.python_version(), "runs": [measure(*c) for c in cases]},
            indent=2,
            allow_nan=False,
        )
    )
