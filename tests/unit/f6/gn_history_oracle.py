"""Run manually: compares the refactored GN with the unchanged historical source."""

import subprocess
import sys
import types

import numpy as np

from control_lab.optimization.optimal_control.meshless_greedy import greedy_action


def verify():
    historical = types.ModuleType("legacy_gn_unmodified")
    sys.modules[historical.__name__] = historical
    original = subprocess.check_output(
        ["git", "show", "512fa27:control_lab/optimization/optimal_control/meshless_greedy.py"]
    )
    exec(compile(original, "<512fa27:meshless_greedy.py>", "exec"), vars(historical))
    rng = np.random.default_rng(41)
    for i in range(300):
        lo, hi = np.array([-2.0, -0.4]), np.array([0.8, 1.7])
        if i % 7 == 0:
            hi[1] = lo[1]
        base = rng.uniform(lo, hi)
        options = [rng.uniform(lo, hi) for _ in range(3)]
        optimum = rng.uniform(lo, hi)
        captured = []

        def step(u, i=i, optimum=optimum, captured=captured):
            captured.append(u.copy())
            if (i % 5 == 0 and u[0] < -1.4) or (i % 21 == 0 and u[1] > 0.9):
                return None
            return (
                u.copy(),
                float(0.2 + (u - optimum) @ (u - optimum)),
                bool(i % 4 == 0 and u[0] < 0.13),
            )

        def value(x):
            return float(0.35 + 0.1 * np.tanh(x[1]))

        def logit(x, i=i):
            if i % 13 == 0 and x[1] < 0.8:
                raise ValueError("adversarial logit")
            return float(-0.3 + 0.15 * x[1])

        opts = dict(use_gauss_newton=i % 9 != 0, logit=logit if i % 3 else None)
        a = historical.greedy_action(lo, hi, base, options, step, value, **opts)
        old = np.asarray(captured).copy()
        captured.clear()
        b = greedy_action(lo, hi, base, options, step, value, **opts)
        np.testing.assert_array_equal(old, np.asarray(captured))
        for key in vars(a):
            np.testing.assert_array_equal(getattr(a, key), getattr(b, key))
    print("300 historical cases: commands and outcomes are bit-for-bit identical.")


if __name__ == "__main__":
    verify()
