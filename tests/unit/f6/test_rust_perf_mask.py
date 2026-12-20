"""Mixed row admissibility must not trigger scalar execution."""

import numpy as np
import pytest

from control_lab.diagnostics import ValidationError
from control_lab.optimization.optimal_control.harmonic_batch import _proposals
from control_lab.optimization.optimal_control.harmonic_gn import propose
from control_lab.optimization.optimal_control.meshless_model import MeshlessModel
from control_lab.optimization.optimal_control.reverse_objective import adjoint_problem_score
from control_lab.core.meshless import MeshlessProblem
from control_lab.optimization.optimal_control.meshless_gpi import Network


@pytest.mark.parametrize("quadratic", [False, True])
@pytest.mark.parametrize("gn", [False, True])
def test_mixed_rows_preserve_scalar_scores_and_batch_execution(quadratic, gn):
    cost = (
        {
            "constant": 1.0,
            "q": np.eye(6).tolist(),
            "r": [[0.1]],
            "state_reference": [0.0] * 6,
            "action_reference": [0.0],
        }
        if quadratic
        else None
    )
    p = MeshlessProblem.from_dict(
        {
            "mode": "meshless",
            "training_method": "harmonic_vi",
            "states": [{"name": f"x{i}", "lower": -1, "upper": 1} for i in range(6)],
            "actions": [{"name": "u", "lower": -1, "upper": 2}],
            "dynamics": ["u", "0", "0", "0", "0", "0"],
            "target": {"lower": [-0.2] * 6, "upper": [0.2] * 6},
            "dt": 0.2,
            "substeps": 2,
            "cost": cost,
            "test_battery": {
                "initial_states": [[0.3] * 6, [-0.3] * 6],
                "arrival_timeout": 1,
                "post_contact_window": 1,
            },
        }
    )
    critic = Network(6, 1, np.random.default_rng(35), hidden_layers=[4, 3])
    model = MeshlessModel.from_problem(p)
    x = np.zeros((2, 6))
    x[:, 0] = [0.45, 0.95]
    u = np.array([[0.20], [1.0]])

    def vi(_dyn, _cost, states, actions, **_kw):
        y = states.copy()
        y[:, 0] += model.dt * actions[:, 0]
        ok = (np.abs(y) <= 1).all(1)
        return y, np.where(ok, model.dt, np.inf), ok, np.zeros(len(y), dtype=bool)

    def vjp(dyn, cost_ir, states, actions, cot_x, cot_g, **kw):
        y, g, ok, _ = vi(dyn, cost_ir, states, actions, **kw)
        assert np.isfinite(cot_x).all() and np.isfinite(cot_g).all()
        return y, g, cot_x, model.dt * cot_x[:, :1], ok

    trace = {}
    ctx = dict(
        vi_fn=vi, vjp_fn=vjp, dyn_ir=None, cost_ir=None, counters=trace, is_quadratic_cost=quadratic
    )
    s = adjoint_problem_score(p, model, critic)
    b = adjoint_problem_score(p, model, critic, batched=True, rust_context=ctx).batch
    py = adjoint_problem_score(p, model, critic, batched=True).batch

    class GN:
        propose_batch = staticmethod(propose)

        def __call__(self, *_):
            pytest.fail("inadmissible row must not cause scalar GN fallback")

    with np.errstate(over="raise", invalid="raise", divide="raise"):
        _, g, ok, _ = b.hold(x, u)
    assert ok.tolist() == [True, False]
    assert g[1] == 0
    if gn:
        np.testing.assert_allclose(
            _proposals(GN(), b, x, u), _proposals(GN(), py, x, u), rtol=1e-9, atol=1e-9
        )

    def no_scalar(*_):
        pytest.fail("inadmissible row must not cause scalar score fallback")

    got = b.evaluate(no_scalar, x, u)
    expected = [s(xi, ui) for xi, ui in zip(x, u, strict=True)]
    for field in ("value", "dx", "du", "valid"):
        np.testing.assert_allclose(
            getattr(got, field), [getattr(q, field) for q in expected], rtol=1e-10, atol=1e-10
        )
    assert trace.get("python_scalar_fallbacks", 0) == 0
    assert trace["rust_actor_vjp_batches"] == 1

    def broken(*_, **_kw):
        raise ValidationError("genuine backend error")

    ctx["vi_fn"] = broken
    with pytest.raises(ValidationError, match="genuine backend error"):
        b.hold(x, u)
