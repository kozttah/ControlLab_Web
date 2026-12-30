"""Independent F6 adapter for the shared-score frozen component fixture.

Keep the historical native score comparator intact; independently check
the raw64 reference against the stock adjoint and the DS metadata against
its actually represented state/action inputs and original physics.
"""

from __future__ import annotations

import numpy as np

from rvb_score_fixtures import cases, expected
from rvb_score_numeric import (
    TOL64,
    close,
    compare as historical_compare,
    decode,
    exact,
    mask,
    require,
)
from control_lab.optimization.optimal_control.meshless_gpi import _network_from_weights
from control_lab.optimization.optimal_control.meshless_model import MeshlessModel
from control_lab.optimization.optimal_control.reverse_objective import adjoint_problem_score
from control_lab.optimization.optimal_control.webgpu_rvi_selective_precision import (
    masked_evaluate,
)


def stock_check(c, raw):
    """Independent stock evaluation on all original frozen physical rows."""
    matches = [row for row in cases() if row[0] == c["name"]]
    require(len(matches) == 1, "stock_fixture_name")
    _, problem, params, x, u, labels, kind = matches[0]
    exact(x, c["x"], "stock_fixture_states")
    exact(u, c["u"], "stock_fixture_actions")
    require(labels == c["labels"] and kind == c["kind"], "stock_fixture_kind")
    model = MeshlessModel.from_problem(problem)
    cp = tuple(a.astype("<f8") for a in params)
    critic = _network_from_weights(
        problem,
        model,
        "critic",
        dict(weights=[a.tolist() for a in cp[::2]], biases=[a.tolist() for a in cp[1::2]]),
    )
    objective = adjoint_problem_score(problem, model, critic, batched=False)
    values, gradients = [], []
    for i, (state, action) in enumerate(zip(x, u, strict=True)):
        a = objective(state, action)
        require(
            bool(raw["valid"][i]) == a.valid and bool(raw["terminal"][i]) == a.terminal,
            "stock_reference_branch",
        )
        values.append(a.value)
        gradients.append(a.du)
    close(raw["value"], values, "stock_reference_value", TOL64)
    close(raw["du"], gradients, "stock_reference_du", TOL64)
    return {
        "stock_value_error": float(np.max(abs(raw["value"] - values), initial=0)),
        "stock_du_error": float(np.max(abs(raw["du"] - gradients), initial=0)),
    }


def compare(c, record):
    # This retains historic TOL32, conditional VJP, masks, terminal/invalid
    # behavior, unresolved DS refusal and smooth-branch finite differences.
    out = historical_compare(c, record)
    reference = expected(c)
    out.update(stock_check(c, reference["raw64"]))
    active = reference["active"]
    _, meta = decode(record["meta"], len(c["x"]), 100, "shared_meta")
    checked, error = 0, 0.0
    if active.any():
        raw = reference["raw_hk"]
        rep = reference["rep_hk"]
        got = masked_evaluate(
            c["raw_model"],
            c["x32"][active].astype("<f8"),
            c["u32"][active].astype("<f8"),
        )
        require(got["valid"].all() and not got["terminal"].any(), "hybrid_branch")
        raw_hk = np.column_stack((raw["hidden_h"], raw["hidden_k"]))
        rep_hk = np.column_stack((rep["hidden_h"], rep["hidden_k"]))
        hybrid_hk = np.column_stack((got["hidden_h"], got["hidden_k"]))
        exact(raw_hk > 0, rep_hk > 0, "hybrid_raw_rep_sign")
        exact(raw_hk > 0, hybrid_hk > 0, "hybrid_raw_sign")
        # Status 4 is separately an explicit unresolved refusal; do not
        # claim recovered gradients or count it as recovered DS.
        for i, lane in enumerate(np.flatnonzero(active)):
            m = meta[lane]
            if m[0] != 3:
                continue
            used = np.concatenate((mask(m[11]), mask(m[12])))
            ds = m[41:69].astype("<f8") + m[69:97].astype("<f8")
            exact(ds > 0, used, "hybrid_ds_used_mask")
            exact(used, hybrid_hk[i] > 0, "hybrid_ds_sign")
            e = float(np.max(abs(ds - hybrid_hk[i])))
            require(e <= 1e-9, "hybrid_ds_magnitude")
            checked += 1
            error = max(error, e)
    out.update(hybrid_ds_checked=checked, hybrid_ds_error=error)
    return out
