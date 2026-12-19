from control_lab.core.optimal_control import OptimalControlProblem

SIZES = {
    "integrator": (1, 17, 3),
    "gallery": (2, 9, 3),
    "osc": (2, 41, 7),
    "cubic": (3, 17, 5),
    "five": (5, 7, 3),
    "large": (5, 9, 3),
}


def problem(name):
    d, n, m = SIZES[name]

    def variable(x):
        return {"name": x, "lower": -1, "upper": 1}

    target = [0.0 if d == 1 else 0.25] * d
    fields = {
        "actions": [variable("u")],
        "target": {"lower": [-v for v in target], "upper": target},
        "dt": 0.125,
        "grid": {"points": [n] * d, "action_points": [m]},
    }
    if d == 1:
        fields.update(states=[variable("x")], dynamics=["u"])
    elif d == 2:
        fields.update(
            states=[variable("x"), variable("v")],
            dynamics=["v", "-x - 0.5*v + u"],
            cost={"constant": 1, "state_weights": [1, 0], "action_matrix": [[0.1]]},
        )
    else:
        dyn = []
        for i in range(d):
            f = f"-0.65*x{i} + 0.28*(x{(i + 1) % d}-x{i}) - 0.06*x{i}^3"
            dyn.append(f + ("+u" if i == 0 else ""))
        fields.update(
            states=[variable(f"x{i}") for i in range(d)],
            dynamics=dyn,
            cost={"constant": 0.05, "state_weights": [1] * d, "action_matrix": [[0.1]]},
        )
    return OptimalControlProblem.from_dict(fields)
