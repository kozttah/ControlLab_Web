"""Independent time-domain references for the two audited sector models.

Use original plant equations and gains registered by the synthesis interface.
No exported vertices, generated Python, PathSim, or ControlLab evaluators.
"""

import numpy as np
from scipy.integrate import solve_ivp


def pendulum_equations(x, gains, sign):
    theta, omega = x
    c = np.cos(theta)
    a = (np.sinc(theta / np.pi) - np.sin(1)) / (1 - np.sin(1))
    b = (c - np.cos(1)) / (1 - np.cos(1))
    weights = np.array([a * b, a * (1 - b), (1 - a) * b, (1 - a) * (1 - b)])
    u = sign * ((weights @ gains[:, 0, :]) @ x)
    dx = [omega, -9.81 * np.sin(theta) - (0.4 + 0.15 * c) * omega + (1 + 0.2 * c) * u]
    return dx, [u], [theta]


def affine_mimo_equations(x, gains, sign):
    p = x[0]
    first_weight = (1 + p) / 2
    gain = first_weight * gains[0] + (1 - first_weight) * gains[1]
    u = sign * (gain @ x)
    a = np.array([[-1 + 0.2 * p, 0.3], [0.1 * p, -0.9]])
    b = np.array([[1.0, 0.2 * p], [0.4, 0.7]])
    c = np.array([[1, 0.3 * p], [0.1, 0.9]])
    d = np.array([[0.3, 0.2 * p], [0.1, 0.2]])
    return a @ x + b @ u, u, c @ x + d @ u


def reference_trajectory(sample_times, initial_state, gains, sign, equations):
    sol = solve_ivp(
        lambda _time, x: equations(x, gains, sign)[0],
        (float(sample_times[0]), float(sample_times[-1])),
        initial_state,
        t_eval=sample_times,
        method="DOP853",
        atol=1e-13,
        rtol=1e-11,
    )
    assert sol.success, sol.message
    u_and_y = []
    for x in sol.y.T:
        _, u, y = equations(x, gains, sign)
        u_and_y.append(np.concatenate((u, y)))
    return np.vstack((sol.y, np.asarray(u_and_y).T))
