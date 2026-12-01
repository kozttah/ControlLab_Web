"""F9 multi-output ANFIS reference from known laws and independent least squares."""

import itertools

import numpy as np

from control_lab.core.rpc import dispatch_rpc


def target(points):
    position, speed = points.T
    return np.column_stack(
        (position + 0.3 * speed + 0.6 * position * speed, 0.5 * position - speed + 0.4 * speed**2)
    )


def membership(term, points):
    if term["mf"] == "gaussian":
        center, width = term["params"]
        return np.exp(-0.5 * ((points - center) / width) ** 2)
    assert term["mf"] == "bell"
    width, shape, center = term["params"]
    return 1 / (1 + np.abs((points - center) / width) ** (2 * shape))


def independent_regression(system, points):
    """Read the exported rules as explicit sums of weighted affine consequents."""
    memberships = {
        variable["name"]: {
            term["name"]: membership(term, points[:, index]) for term in variable["terms"]
        }
        for index, variable in enumerate(system["input_variables"])
    }
    terms = {
        output["name"]: {term["name"]: term for term in output["terms"]}
        for output in system["output_variables"]
    }
    rules = system["rules"]
    firing = np.column_stack(
        [
            np.prod([memberships[name][term] for name, term in rule["antecedents"].items()], axis=0)
            for rule in rules
        ]
    )
    assert (firing.sum(axis=1) > 0).all()
    weights = firing / firing.sum(axis=1, keepdims=True)
    affine_points = np.column_stack((points, np.ones(len(points))))
    regressor = np.hstack([affine_points * weight[:, None] for weight in weights.T])
    coefficients = []
    for rule in rules:
        assert rule["connector"] == "and" and rule["weight"] == 1
        rule_terms = [named_terms[rule["consequents"][name]] for name, named_terms in terms.items()]
        assert all(term["type"] == "linear" and term["bias_last"] for term in rule_terms)
        coefficients.append(np.column_stack([term["params"] for term in rule_terms]))
    return regressor, np.vstack(coefficients)


def test_heterogeneous_multi_output_anfis_reproduces_both_independent_laws():
    train = np.array(list(itertools.product(np.linspace(-1, 1, 15), np.linspace(-1, 1, 13))))
    valid = np.array(
        list(itertools.product(np.linspace(-0.96, 0.95, 12), np.linspace(-0.93, 0.94, 11)))
    )
    names = ["forca", "momento"]
    response = dispatch_rpc(
        {
            "api_version": "1.0",
            "request_id": "f9-phase11-anfis",
            "project_id": "f9-phase11",
            "project_revision": 0,
            "operation": "fuzzy.fit_anfis",
            "payload": {
                "X": train.tolist(),
                "y": target(train).tolist(),
                "X_val": valid.tolist(),
                "y_val": target(valid).tolist(),
                "input_names": ["posicao", "velocidade"],
                "output_names": names,
                "n_mfs": [2, 3],
                "mf_type": ["gaussian", "bell"],
                "max_epochs": 12,
                "learning_rate": 0.01,
                "seed": 2026,
            },
            "options": {},
            "timeout_policy": {"hard_timeout_ms": 30000},
        }
    )
    assert response["status"] == "success", response.get("error") or response.get("warnings")
    data = response["result"]
    diagnostics = response["diagnostics"]
    system = data["fuzzy_system"]
    inputs = system["input_variables"]
    outputs = system["output_variables"]
    assert system["inference_type"] == "ts" and not system["is_dynamic_model"]
    assert [len(variable["terms"]) for variable in inputs] == [2, 3]
    assert [[term["mf"] for term in variable["terms"]] for variable in inputs] == [
        ["gaussian"] * 2,
        ["bell"] * 3,
    ]
    assert [variable["name"] for variable in outputs] == data["output_names"] == names
    expected_grid = itertools.product(*[[term["name"] for term in v["terms"]] for v in inputs])
    observed_grid = [
        tuple(rule["antecedents"][variable["name"]] for variable in inputs)
        for rule in system["rules"]
    ]
    assert sorted(observed_grid) == sorted(expected_grid)
    for rule in system["rules"]:
        assert set(rule["consequents"]) == set(names)

    phi_train, exported = independent_regression(system, train)
    phi_val, _ = independent_regression(system, valid)
    reference, _, rank, _ = np.linalg.lstsq(phi_train, target(train), rcond=1e-10)
    assert rank == diagnostics["regressor_rank"] == diagnostics["regressor_columns"] == 18
    assert diagnostics["n_train"] == len(train) and diagnostics["n_val"] == len(valid)
    for split, design, points in [("train", phi_train, train), ("val", phi_val, valid)]:
        actual = design @ exported
        np.testing.assert_allclose(actual, design @ reference, rtol=0, atol=1e-10)
        np.testing.assert_allclose(actual, data[f"y_pred_{split}"], rtol=0, atol=1e-10)
        error = actual - target(points)
        per_output_rmse = np.sqrt(np.mean(error**2, axis=0))
        assert (per_output_rmse < 0.02).all(), per_output_rmse
        np.testing.assert_allclose(
            per_output_rmse,
            [data["metrics"][f"rmse_{split}_per_output"][name] for name in names],
            rtol=0,
            atol=1e-12,
        )
        np.testing.assert_allclose(
            data["metrics"][f"{split}_rmse"], np.sqrt(np.mean(error**2)), rtol=0, atol=1e-12
        )
