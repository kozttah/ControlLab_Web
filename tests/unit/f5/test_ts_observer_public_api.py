"""Contract for the legacy import facade used also by the Worker RPC."""

import numpy as np
import pytest

from control_lab import fuzzy
from control_lab.diagnostics import ValidationError
from control_lab.fuzzy import ts_observer


def test_observer_exports_remain_available_from_both_public_paths():
    expected = {
        "SUPPORTED_TS_OBSERVER_METHODS",
        "TSUnmeasuredObserverSpec",
        "build_dmvt_nonlinearity_spec",
        "build_gradient_factorization_spec",
        "build_ts_observer_simulation_callbacks",
        "derive_ts_unmeasured_observer_spec",
        "simulate_ts_unmeasured_observer",
    }
    assert set(ts_observer.__all__) == expected
    assert all(getattr(fuzzy, name) is getattr(ts_observer, name) for name in expected)


def test_rpc_weight_helper_remains_available_from_facade():
    from control_lab.fuzzy._ts_observer_simulation import _eval_full_ts_weights_from_state

    assert ts_observer._eval_full_ts_weights_from_state is _eval_full_ts_weights_from_state


def test_facade_keeps_validation_and_derivation_compatible_with_simulation():
    spec = ts_observer.build_dmvt_nonlinearity_spec(
        [[[-2.0]]], [[[1.0]]], jacobian_min=[[0.0]], jacobian_max=[[0.0]]
    )
    assert isinstance(spec, ts_observer.TSUnmeasuredObserverSpec)
    assert spec.measured_indices == (0,)
    assert spec.unmeasured_indices == ()
    assert not spec.A_vertices[0].flags.writeable
    simulation = fuzzy.simulate_ts_unmeasured_observer(
        spec, [[[1.0]]], x0=[1.0], x_hat0=[0.0], t_span=(0.0, 0.1), dt=0.1
    )
    # One classical RK4 update of error dynamics e_dot = (A-LC)e = -3e.
    z = -0.3
    expected = 1 + z + z**2 / 2 + z**3 / 6 + z**4 / 24
    np.testing.assert_allclose(simulation["x"][-1] - simulation["x_hat"][-1], [expected])
    with pytest.raises(ValidationError, match="spec deve ser uma instância"):
        fuzzy.simulate_ts_unmeasured_observer(
            None, [[[1.0]]], x0=[1.0], x_hat0=[0.0], t_span=(0.0, 0.1), dt=0.1
        )
