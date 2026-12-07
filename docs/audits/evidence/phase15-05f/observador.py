# ControlLab Web | Canonical SDP (offline coefficient snapshot).
# Every cone is F0 + sum(x(k) * Fk) >= 0 (PSD); strict margins are already in F0.
# Coordinates skipped by DSL guards or canonical fusion are already omitted.
# Decision-vector mapping (zero-based indices; matrix coordinates are row, column):
# P: x(0..0), (0,0); off-diagonal entries are mirrored
# N[1]: x(1..1), (0,0)
# N[2]: x(2..2), (0,0)

import cvxpy as cp
import numpy as np
from scipy.sparse import coo_matrix

BLOCKS = [
    ('lmi_0', 1, [[-0.0001]], [(0, [0], [0], [1])]),
    ('lmi_1_i=1,k=1', 1, [[-0.0001]], [(0, [0], [0], [-0.4]), (1, [0], [0], [32])]),
    ('lmi_2_i=1,k=2', 1, [[-0.0001]], [(0, [0], [0], [5.6]), (1, [0], [0], [36])]),
    ('lmi_3_i=2,k=1', 1, [[-0.0001]], [(0, [0], [0], [5.6]), (2, [0], [0], [36])]),
    ('lmi_4_i=2,k=2', 1, [[-0.0001]], [(0, [0], [0], [11.6]), (2, [0], [0], [40])]),
    ('lmi_5_i=1,j=2,k=1', 1, [[-0.0001]], [(0, [0], [0], [5.2]), (1, [0], [0], [36]), (2, [0], [0], [32])]),
    ('lmi_6_i=1,j=2,k=2', 1, [[-0.0001]], [(0, [0], [0], [17.2]), (1, [0], [0], [40]), (2, [0], [0], [36])]),
]

def build_problem():
    x = cp.Variable(3, name="x")
    constraints = []
    block_names = []
    def append_block(block_id):
        name, dim, f0, terms = BLOCKS[block_id]
        f = cp.Constant(np.asarray(f0, dtype=float))
        for k, rows, cols, values in terms:
            fk = coo_matrix((values, (rows, cols)), shape=(dim, dim)).tocsc()
            f = f + x[k] * fk
        constraints.append(f >> 0)
        block_names.append(name)

    # Unquantified constraint.
    level0 = [0]
    for block_id in level0:
        append_block(block_id)

    # Canonical bindings: i, k.
    level0 = [(1, [(1, [1]), (2, [2])]), (2, [(1, [3]), (2, [4])])]
    for index1, level1 in level0:
        for index2, level2 in level1:
            for block_id in level2:
                append_block(block_id)

    # Canonical bindings: i, j, k.
    level0 = [(1, [(2, [(1, [5]), (2, [6])])])]
    for index1, level1 in level0:
        for index2, level2 in level1:
            for index3, level3 in level2:
                for block_id in level3:
                    append_block(block_id)

    objective = cp.Minimize(np.asarray([0, 0, 0], dtype=float) @ x + 0)
    return cp.Problem(objective, constraints), x, constraints, block_names

problem, x, constraints, block_names = build_problem()
# To solve, call problem.solve(solver=...) with an installed SDP solver.
