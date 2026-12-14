import numpy as np
import pytest

from control_lab.optimization.backends._native_cones import (
    _assemble_scalar_cone,
    _InternalConeBlock,
)


@pytest.mark.parametrize("n_variables", [3, 10_000])
def test_native_scalar_cone_preserves_rows_in_dense_and_sparse_layouts(n_variables: int) -> None:
    scalar_blocks = [
        _InternalConeBlock("a", 1, np.array([[3.0]]), {2: np.array([[-4.0]])}),
        _InternalConeBlock("b", 1, np.array([[5.0]]), {0: np.array([[6.0]])}),
    ]
    storage = _assemble_scalar_cone(scalar_blocks, [1, 0], n_variables)
    np.testing.assert_array_equal(storage.offset, [5.0, 3.0])
    np.testing.assert_array_equal(storage.row_norms, [6.0, 4.0])
    expected = np.zeros((2, n_variables))
    expected[0, 0], expected[1, 2] = 6.0, -4.0
    if n_variables == 3:
        assert storage.csr is None and storage.csc is None
        assert storage.scaled is not None and storage.scaled.shape == expected.shape
        np.testing.assert_array_equal(storage.dense, expected)
    else:
        assert storage.dense is None and storage.scaled is None
        assert storage.csr is not None and storage.csc is not None
        np.testing.assert_array_equal(storage.csr.toarray(), expected)
        np.testing.assert_array_equal(storage.csc.toarray(), expected)
