"""Verifica os coeficientes e margens da exportação da Aba 7, sem solver."""
from pathlib import Path
import runpy

import numpy as np

script = runpy.run_path(str(Path(__file__).with_name("observador.py")))
x, constraints = script["x"], script["constraints"]
assert len(constraints) == 7
expected = np.array([
    [1, 0, 0], [-0.4, 32, 0], [5.6, 36, 0], [5.6, 0, 36],
    [11.6, 0, 40], [5.2, 36, 32], [17.2, 40, 36],
])

def evaluate(point):
    x.value = point
    return np.array([cone.args[0].value.item() for cone in constraints])

origin = evaluate(np.zeros(3))
actual = np.column_stack([evaluate(point) - origin for point in np.eye(3)])
error = np.max(np.abs(actual - expected))
assert np.max(np.abs(origin + 1e-4)) < 1e-9, origin
assert error < 1e-9, actual
print(f"T-PH15-05F CVXPY: 7 restrições; margem -1e-4; erro máximo {error:g}")
