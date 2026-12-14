import numpy as np
import pytest

from control_lab.diagnostics import DimensionMismatchError
from control_lab.fuzzy._symbolic_plant import (
    active_premises,
    assemble_block_batch,
    build_ast_varying_mask,
    parse_symbolic_plant,
)


def test_plant_layout_defaults_and_order_of_premises() -> None:
    plant = parse_symbolic_plant([["b", 2], [3, 4]], [[5], [6]], None, None, {"Dzw": [["a", 7]]})
    bounds = {"unused": (-3, 3), "a": (-1, 1), "b": (-2, 2)}
    assert active_premises(plant, bounds) == (["a", "b"], [])
    assert (plant.n, plant.m, plant.p, plant.nw, plant.nz) == (2, 1, 2, 2, 1)
    batch = assemble_block_batch(plant, {"a": np.array([1.0, 2.0]), "b": np.array([3.0, 4.0])}, 2)
    expected = np.array(
        [[3, 2, 5, 0, 0], [3, 4, 6, 0, 0], [1, 0, 0, 0, 0], [0, 1, 0, 0, 0], [0, 0, 0, 1, 7]]
    )
    np.testing.assert_array_equal(batch[0], expected)
    expected[0, 0], expected[4, 3] = 4, 2
    np.testing.assert_array_equal(batch[1], expected)
    np.testing.assert_array_equal(np.argwhere(build_ast_varying_mask(plant)), [[0, 0], [4, 3]])


def test_generalized_channels_must_agree_on_disturbance_dimension() -> None:
    with pytest.raises(DimensionMismatchError, match="Dimensão nw inconsistente em Dyw"):
        parse_symbolic_plant([[1]], [[1]], None, None, {"Bw": [[1, 2]], "Dyw": [[3]]})
