"""Product checks against F9's frozen scalar recurrence, plus profile rejection."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import numpy as np
import pytest

from control_lab.core.controllers import DynamicController
from control_lab.core.models import StateSpace
from control_lab.diagnostics import (
    CancelledError,
    DimensionMismatchError,
    HypothesisViolatedError,
    ValidationError,
)
from control_lab.statespace.experiment import (
    build_experiment_pi,
    run_experiment,
    validate_experiment_bindings,
)

FIXTURE = Path(__file__).resolve().parents[3] / "contracts" / "fixtures" / "phase16" / "scalar-cases.json"
ORACLE = json.loads(FIXTURE.read_text(encoding="utf-8"))
ATOL = ORACLE["absolute_tolerance"]


def _ref(model):
    return {"kind": model.kind, "id": model.id, "revision": model.revision}


def _maps(plant, a, b):
    return (
        {(plant.id, plant.revision): plant},
        {(a.id, a.revision): a, (b.id, b.revision): b},
    )


def _step(step):
    return {"initial": step["before"], "final": step["after"], "index": step["index"]}


def _case(problem):
    plant = problem["plant"]
    dt = problem["sample_time"]
    p = StateSpace([[plant["a"]]], [[plant["b"]]], [[plant["c"]]], [[0.0]], dt, id="p", revision=3)
    a = build_experiment_pi(*problem["gains"], dt, id="a", revision=1)
    b = build_experiment_pi(*problem["gains"], dt, id="b", revision=2)
    bounds = problem["bounds"]
    settling = problem["settling"]
    scenario = {
        "id": "nominal", "x0": [plant["x0"]],
        "reference": _step(problem["reference"]), "disturbance": _step(problem["disturbance"]),
        "saturation": None if bounds is None else {"lower": bounds[0], "upper": bounds[1]},
        "settling_window": settling["min_samples"],
        **(
            {"settling_fraction": settling["width"] / 100}
            if settling["mode"] == "percent"
            else {"settling_absolute": settling["width"]}
        ),
    }
    defn = {
        "kind": "ExperimentDefinition", "id": "experiment", "revision": 9,
        "schema_version": "1.0.0", "metrics_version": "1.0.0",
        "dt": dt, "n_steps": problem["samples"] - 1, "units": {"input": "", "output": ""},
        "plant_ref": _ref(p), "controller_refs": [_ref(a), _ref(b)], "scenarios": [scenario],
    }
    return defn, p, a, b


@pytest.mark.parametrize("oracle", ORACLE["cases"], ids=lambda row: row["id"])
def test_matches_f9_gold_with_zero_relative_tolerance(oracle):
    definition, p, a, b = _case(oracle["problem"])
    source = copy.deepcopy(definition)
    result = run_experiment(definition, *_maps(p, a, b))
    assert definition == source
    assert [cell["controller_ref"]["id"] for cell in result["cells"]] == ["a", "b"]
    for cell in result["cells"]:
        assert cell["status"] == "success", cell
        for key, data in oracle["series"].items():
            assert cell["series"][key] == pytest.approx(data, rel=0.0, abs=ATOL)
        for engine, gold in (
            ("iae", "iae"), ("peak_u", "peak_u"), ("peak_v", "peak_v"),
            ("overshoot_percent", "overshoot_pct"), ("settling_time", "settling_s"),
        ):
            expected = oracle["metrics"][gold]
            if engine == "peak_v" and oracle["problem"]["bounds"] is None:
                expected = None
            actual = cell["metrics"][engine]
            if expected is None:
                assert actual is None
            else:
                assert actual == pytest.approx(expected, rel=0.0, abs=ATOL)


def _named(case_id):
    return _case(next(row["problem"] for row in ORACLE["cases"] if row["id"] == case_id))


def test_pi_zero_gain_uses_zero_states_and_integral_is_forward_euler():
    p = build_experiment_pi(2.0, 0.0, 0.125)
    assert p.n_states == 0
    assert p.Ac.shape == (0, 0) and p.Bc.shape == (0, 1) and p.Cc.shape == (1, 0)
    assert p.Dc.tolist() == [[2.0]]
    assert p.ports == {
        "inputs": [{"name": "e", "role": "error", "size": 1}],
        "outputs": [{"name": "u", "role": "u", "size": 1}],
    }
    pi = build_experiment_pi(2.0, 3.0, 0.125)
    assert pi.Ac.tolist() == [[1.0]]
    assert pi.Bc.tolist() == [[0.125]]
    assert pi.Cc.tolist() == [[3.0]]
    assert pi.Dc.tolist() == [[2.0]]
    assert pi.initial_state.tolist() == [0.0]
    assert pi.feedback_sign == "negative" and pi.dt == 0.125
    for invalid in (float("nan"), float("inf"), True, "0"):
        with pytest.raises(ValidationError):
            build_experiment_pi(invalid, 0.0, 0.125)
    with pytest.raises(ValidationError):
        build_experiment_pi(2.0, 3.0, 0.0)


def test_batch_order_requirements_and_scenario_failure_wait_independent():
    definit, nominal, a, b = _named("P05")
    definit["scenarios"][0]["requirements"] = [
        {"metric": "iae", "sense": "upper", "limit": 1.99, "tolerance": 0.01},
        {"metric": "peak_u", "sense": "lower", "limit": 0.52, "tolerance": 0.01},
        {"metric": "settling_time", "sense": "upper", "limit": 10, "tolerance": 0},
        {"metric": "peak_v", "sense": "upper", "limit": 1, "tolerance": 0},
    ]
    variant = StateSpace([[0.5]], [[2]], [[1]], [[0]], nominal.dt, id=nominal.id, revision=4)
    invalid = StateSpace([[0.5]], [[2]], [[1]], [[1]], nominal.dt, id=nominal.id, revision=5)
    for scenario_id, model in (("same-id-new-revision", variant), ("feedthrough", invalid)):
        definit["scenarios"].append(
            {**definit["scenarios"][0], "id": scenario_id, "plant_ref": _ref(model)}
        )
    plants, ctrls = _maps(nominal, a, b)
    plants.update({(model.id, model.revision): model for model in (variant, invalid)})
    progress = []
    cells = run_experiment(definit, plants, ctrls, progress=lambda d, t: progress.append((d, t)))["cells"]
    assert progress == [(k, 6) for k in range(7)]
    assert [(cell["controller_ref"]["id"], cell["plant_ref"]["revision"]) for cell in cells] == [
        (ctrl, revision) for ctrl in ("a", "b") for revision in (3, 4, 5)
    ]
    first = cells[0]
    assert [r["status"] for r in first["requirements"]] == [
        "met", "not_met", "not_met", "not_applicable",
    ]
    assert cells[1]["series"]["y"][1] == pytest.approx(1.0)
    assert cells[1]["series"]["t"] == first["series"]["t"]
    for failure in cells[2::3]:
        assert failure["status"] == "failure"
        assert failure["series"] is None and failure["metrics"] is None
        assert {r["status"] for r in failure["requirements"]} == {"no_result"}
        assert failure["diagnostics"][0]["code"] == "HYPOTHESIS_VIOLATED"


def test_no_false_stability_and_no_false_overflow_results():
    definition, nominal, _, b = _named("P05")
    unstable = build_experiment_pi(-1.0, 0, nominal.dt, id="unstable")
    definition["controller_refs"][0] = _ref(unstable)
    run = run_experiment(definition, *_maps(nominal, unstable, b))["cells"]
    assert run[0]["status"] == "success"
    assert any(d["code"] == "UNSATURATED_LOOP_NOT_ASYMPTOTICALLY_STABLE" for d in run[0]["diagnostics"])
    extreme = build_experiment_pi(1e308, 0, nominal.dt, id="overflow")
    definition["controller_refs"][0] = _ref(extreme)
    run = run_experiment(definition, *_maps(nominal, extreme, b))["cells"]
    assert run[0]["status"] == "failure"
    assert run[0]["series"] is None and run[0]["metrics"] is None
    assert run[0]["diagnostics"][0]["code"] == "NUMERICAL_INCONCLUSIVE"
    assert run[1]["status"] == "success"
    json.dumps(run, allow_nan=False)


def test_rejects_bad_period_unit_sign_and_nonzero_initial_state_without_reinterpretation():
    definition, nominal, _, b = _named("P05")
    cases = [
        build_experiment_pi(1, 0, nominal.dt / 2, id="dt"),
        DynamicController(
            np.empty((0, 0)), np.empty((0, 1)), np.empty((1, 0)), [[1]],
            feedback_sign="positive", interconnection_scheme="error_feedback", dt=nominal.dt,
        ),
        DynamicController(
            [[0.5]], [[1]], [[1]], [[1]], initial_state=[1],
            feedback_sign="negative", interconnection_scheme="error_feedback", dt=nominal.dt,
        ),
        DynamicController(
            [[0.5]], [[1]], [[1]], [[1]], units={"outputs": ["volt"], "inputs": ["m"]},
            feedback_sign="negative", interconnection_scheme="error_feedback", dt=nominal.dt,
        ),
    ]
    for a in cases:
        definition["controller_refs"][0] = _ref(a)
        run = run_experiment(definition, *_maps(nominal, a, b))["cells"]
        assert run[0]["status"] == "failure"
        assert run[1]["status"] == "success"


def test_exact_historical_reference_missing_is_not_replaced_by_current():
    definition, p, a, b = _named("P025")
    replacement = StateSpace([[0.5]], [[1]], [[1]], [[0]], p.dt, id=p.id, revision=p.revision + 1)
    with pytest.raises(ValidationError, match="Revisão exata da planta"):
        run_experiment(definition, *_maps(replacement, a, b))
    plants, controllers = _maps(p, a, b)
    controllers[(a.id, a.revision)] = b
    with pytest.raises(ValidationError, match="Revisão exata do controlador"):
        run_experiment(definition, plants, controllers)


def test_cooperative_cancellation_during_first_cell_yields_no_result():
    definition, p, a, b = _named("P05")
    definition["n_steps"] = 200
    progress = []
    checks = []

    def cancelled():
        checks.append(True)
        return len(checks) >= 5

    with pytest.raises(CancelledError):
        run_experiment(
            definition, *_maps(p, a, b), cancelled=cancelled,
            progress=lambda completed, total: progress.append((completed, total)),
        )
    assert progress == [(0, 2)]


def test_terminal_sample_in_peak_but_not_in_integrated_error():
    definition, p, a, b = _named("P05")
    definition["scenarios"][0]["reference"] = {"initial": 0, "final": 12, "index": 3}
    first = run_experiment(definition, *_maps(p, a, b))["cells"][0]
    assert first["series"]["r"] == [0, 0, 0, 12]
    assert first["metrics"]["iae"] == 0
    assert first["metrics"]["peak_u"] == 6
    assert first["metrics"]["settling_time"] is None


@pytest.mark.parametrize(
    "patch",
    [
        {"x0": [0], "reference": {"initial": 0, "final": 0, "index": 0}},
        {"reference": {"initial": 0, "final": 1, "index": 100}},
        {"reference": {"initial": 0, "final": float("nan"), "index": 0}},
        {"disturbance": {"initial": 1, "final": 0, "index": 0}},
        {"saturation": {"lower": 0.5, "upper": -0.5}},
    ],
)
def test_bad_shared_scenario_rejected_before_any_trajectory(patch):
    definition, p, a, b = _named("P05")
    definition["scenarios"][0].update(patch)
    callbacks = []
    with pytest.raises(ValidationError):
        run_experiment(definition, *_maps(p, a, b), progress=lambda *args: callbacks.append(args))
    assert not callbacks


def test_strict_bind_only_hook_reuses_profile_checks_without_running(monkeypatch):
    from control_lab.statespace import experiment

    def no_simulation(*args, **kwargs):
        pytest.fail("The strict archival binding check must not simulate.")

    monkeypatch.setattr(experiment, "_generate_series", no_simulation)
    definition, p, a, b = _named("P05")
    before = copy.deepcopy(definition)
    assert validate_experiment_bindings(definition, *_maps(p, a, b)) is None
    assert definition == before

    mismatch = build_experiment_pi(1, 0, p.dt / 2, id="wrong-ts")
    definition["controller_refs"][0] = _ref(mismatch)
    with pytest.raises(HypothesisViolatedError, match="mesmo período"):
        validate_experiment_bindings(definition, *_maps(p, mismatch, b))

    definition["controller_refs"][0] = _ref(a)
    definition["scenarios"][0]["x0"] = [0, 1]
    with pytest.raises(DimensionMismatchError, match="x0"):
        validate_experiment_bindings(definition, *_maps(p, a, b))
