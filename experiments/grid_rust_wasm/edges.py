"""Native checks outside the timing loop."""

from dataclasses import replace

import numpy as np

from bench import build_transport, graph, prepare, problem, read, solve_policy
from cases import OptimalControlProblem

p = problem("osc")
for i, j in [(1, 10000), (100, 1)]:
    case = replace(p, max_policy_iterations=i, max_value_iterations=j)
    ref = solve_policy(case, build_transport(case))
    assert prepare(0, graph(case))
    y = read("solve", case.tolerance, i, j)
    print(ref.status, y[0])
    assert {3: "policy_iteration_limit", 1: "value_iteration_limit"}[y[0]] == ref.status
    assert np.max(abs(y[1 : 1 + len(ref.values)] - ref.values)) < 1e-12


def scalar(expr):
    return OptimalControlProblem.from_dict(
        {
            "states": [{"name": "x", "lower": -1, "upper": 1}],
            "actions": [{"name": "u", "lower": -1, "upper": 1}],
            "dt": 0.125,
            "grid": {"points": [17], "action_points": [3]},
            "target": {"lower": [0], "upper": [0]},
            "dynamics": [expr],
        }
    )


# Strong stable drift, Picard fails even though the implicit equation has a root.
stiff = scalar("-32*x+u")
assert not prepare(0, graph(stiff))
print("fallback", solve_policy(stiff, build_transport(stiff)).status)
p = scalar("0*x + 0*u")
assert prepare(0, graph(p))
y = read("solve", 1e-8, 100, 10000)
assert np.array_equal(y[1:18], solve_policy(p, build_transport(p)).values)
assert (y[1:18] == 1).sum() == 16
print("unreachable OK")
