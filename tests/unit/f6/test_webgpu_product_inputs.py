"""Product input preparation with two non-roster scientific fixtures."""

import numpy as np
import pytest

from control_lab.core.meshless import MeshlessProblem
from control_lab.diagnostics import ValidationError
from control_lab.optimization.optimal_control.meshless_gpi import Network
from control_lab.optimization.optimal_control.meshless_model import MeshlessModel
from control_lab.optimization.optimal_control.webgpu_product_inputs import (
    actor_epoch_orders,
    prepare_vi_product_inputs,
)


def _problem(seed, asymmetric=False):
    lo, hi = (-0.8, 0.9) if asymmetric else (-1.0, 1.0)
    return MeshlessProblem.from_dict(
        {
            "version": "1.0",
            "mode": "meshless",
            "training_method": "harmonic_vi",
            "states": [dict(name=f"x{i}", lower=lo, upper=hi) for i in range(6)],
            "actions": [dict(name=f"u{i}", lower=lo, upper=hi) for i in range(2)],
            "dynamics": [
                f"-0.5*x{i}+0.13*x{(i + 1) % 6}+0.2*u{i % 2}"
                + (f"+0.08*sin(x{(i - 1) % 6})/2" if asymmetric else "")
                for i in range(6)
            ],
            "target": dict(lower=[-0.2] * 6, upper=[0.3 if asymmetric else 0.2] * 6),
            "dt": 0.125 if asymmetric else 0.18,
            "substeps": 1,
            "nominal_action": [0.15, -0.1] if asymmetric else [0.0, 0.0],
            "cost": None,
            "use_gauss_newton": False,
            "profile": "mobile",
            "actor_hidden_layers": [14, 14],
            "critic_hidden_layers": [14, 14],
            "training": dict(
                points=1536,
                validation_points=96,
                updates=4,
                warmup=0,
                block_size=5,
                batch_size=64,
                seed=seed,
            ),
            "actor_loss": dict(
                horizon=16,
                pretrain=dict(epochs=1, weights=dict(c=1)),
                refinement=dict(epochs=0),
            ),
            "test_battery": dict(
                initial_states=[[-0.5] * 6, [0.5] * 6],
                arrival_timeout=2,
                post_contact_window=1,
                substeps=1,
                seed=1,
            ),
        }
    )


@pytest.mark.parametrize("seed,asymmetric", [(123, False), (97531, True)])
def test_product_geometry_splits_network_and_permutation(seed, asymmetric):
    problem = _problem(seed, asymmetric)
    data = prepare_vi_product_inputs(problem)
    model = data["model"]
    center = np.array([(s.lower + s.upper) / 2 for s in problem.states])
    scale = np.array([(s.upper - s.lower) / 2 for s in problem.states])
    np.testing.assert_array_equal(model["center"], center.astype("<f4"))
    np.testing.assert_array_equal(model["scale"], scale.astype("<f4"))
    assert model["dt"] == problem.dt
    np.testing.assert_array_equal(data["nominal"], np.asarray(problem.nominal_action, dtype="<f4"))
    layout = {label: (offset, count) for label, offset, count in data["physics_layout"]}
    k = len(model["ir"]["nodes"])
    assert layout["ir_constants"] == (0, k)
    assert data["physical_raw"].shape == (k + 46,)
    offset, count = layout["nominal"]
    np.testing.assert_array_equal(
        data["physical_raw"][offset : offset + count], problem.nominal_action
    )
    hi, lo = data["physics_hi_lo"].astype("<f8")
    np.testing.assert_array_equal(data["represented"], hi)
    np.testing.assert_array_equal(data["physics_residual"], data["physical_raw"] - (hi + lo))
    raw = MeshlessModel.from_problem(problem).sample_splits(1536, 96, 1, seed)
    for key in ("train", "validation", "test"):
        a = data["split"][key]
        np.testing.assert_array_equal(a, raw[key].astype("<f4"))
        assert not a.flags.writeable
        with pytest.raises(ValueError):
            a.flags.writeable = True
    crng, arng = [np.random.default_rng(s) for s in np.random.SeedSequence(seed).spawn(2)]
    critic = Network(6, 1, crng, hidden_layers=(14, 14))
    actor = Network(6, 2, arng, actor=True, hidden_layers=(14, 14))
    for actual, oracle in zip(model["params"], critic.params, strict=True):
        np.testing.assert_array_equal(actual, oracle.astype("<f4"))
    for actual, oracle in zip(data["actor_params"], actor.params, strict=True):
        np.testing.assert_array_equal(actual, oracle.astype("<f4"))
    # Compaction can produce a row count neither historical nor batch-aligned.
    for order in actor_epoch_orders(problem, 1497, 2):
        np.testing.assert_array_equal(order, arng.permutation(1497).astype("<u4"))
        assert not order.flags.writeable
    with pytest.raises(ValidationError):
        tuple(actor_epoch_orders(problem, 1537, 1))


def test_dynamic_teacher_compaction_preserves_physical_actions_and_ids():
    from control_lab.optimization.optimal_control.webgpu_product_teacher import (
        compact_vi_product_teacher,
        seal_vi_product_teacher,
    )
    import struct

    problem = _problem(987, True)
    data = prepare_vi_product_inputs(problem)
    x = data["split"]["train"]
    # Deliberately irregular non-roster mask, and distinct observed labels.
    active = np.arange(1536) % 3 != 0
    A = int(np.count_nonzero(active))
    rows = np.zeros((1536, 24), dtype="<f4")
    rows[:, 0] = 1
    rows[:, 4:10] = x
    rows[:, 21:23] = data["nominal"]
    rows[active, 0] = np.linspace(0.1, 0.9, A)
    rows[active, 1] = rows[active, 3] = 1
    rows[active, 21:23] = [0.75, -0.7]
    compact = compact_vi_product_teacher(problem, x, rows.tobytes(), A)
    expected = np.column_stack([x[active], rows[active, 21:23], rows[active, 0]]).astype("<f4")
    assert compact["teacher_le"] == expected.tobytes()
    assert compact["active_le"] == np.flatnonzero(active).astype("<u4").tobytes()
    # A future zero-copy lease can seal this same data independently of
    # the private seed roster; the session supplies its committed critic.
    net = bytes(12 * 323)
    witness = (
        expected.tobytes()
        + np.flatnonzero(active).astype("<u4").tobytes()
        + net
        + net[: 4 * 323]
        + struct.pack("<8I", 1536, A, A, 323, 969, 0, 1536 - A, 0)
    )
    seal = seal_vi_product_teacher(problem, x, net, witness, A)
    assert seal["teacher_hash"] == compact["teacher_hash"]
    assert seal["active_sha256"] == compact["active_sha256"]
    # Forged score and guard cannot pass, nor a changed frozen source.
    with pytest.raises(ValidationError):
        compact_vi_product_teacher(problem, x, rows.tobytes(), A - 1)
    rows[1, 23] = 1
    with pytest.raises(ValidationError):
        compact_vi_product_teacher(problem, x, rows.tobytes(), A)
    with pytest.raises(ValidationError):
        seal_vi_product_teacher(problem, x, b"\x01" + net[1:], witness, A)
    with pytest.raises(ValidationError):
        tuple(actor_epoch_orders(problem, 338, 1))
