import numpy as np
import pytest

from control_lab.diagnostics import ValidationError
from control_lab.fuzzy.symbolic_qlpv import evaluate_scalar, parse_expression
from control_lab.optimization.optimal_control.reverse_gpi_tape import ReverseTape


@pytest.mark.parametrize(
    "fn",
    "sin cos tan asin acos atan sinh cosh tanh exp log sqrt abs sign sinc_rad cos1m_div_u".split(),
)
def test_batch_vjp_against_scalar_oracle(fn):
    expr = parse_expression(f"{fn}(x)+x*x*u+x^u/(u+x)")
    tape = ReverseTape([expr, expr], ["x", "u"])
    x = np.array([[0.3, 0.4], [0.6, 0.7]])
    q = np.array([[2.0, -1.0], [1.0, 2.0]])
    y, vjp = tape.value_and_vjp(x, q)

    def f(z):
        return np.array([evaluate_scalar(expr, {"x": a, "u": b}) for a, b in z])

    np.testing.assert_allclose(y[:, 0], f(x))
    for i in range(2):
        delta = 1e-6 * np.eye(2)[i]
        np.testing.assert_allclose(
            vjp[:, i], q.sum(1) * (f(x + delta) - f(x - delta)) / 2e-6, rtol=1e-6, atol=1e-8
        )


def test_quinas_and_inactive_singularity():
    t = ReverseTape([parse_expression(e) for e in ["abs(x)+sign(x)", "sqrt(x)", "x^2"]], ["x"])
    _, v = t.value_and_vjp(np.array([0.0]), np.array([1.0, 0.0, 1.0]))
    assert v[0] == 0
    with pytest.raises(ValidationError, match="derivada"):
        t.value_and_vjp(np.array([0.0]), np.ones(3))
