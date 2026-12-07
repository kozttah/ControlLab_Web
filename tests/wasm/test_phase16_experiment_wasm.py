"""T-PH16-03: pinned-release Worker/Wasm parity, cell failure, and cancel."""

from __future__ import annotations

import os

import pytest

from control_lab.core import StateSpace, dispatch
from control_lab.statespace.experiment import build_experiment_pi


def _ref(dto):
    return {key: dto[key] for key in ("kind", "id", "revision")}


def _batch():
    plants = [
        StateSpace([[pole]], [[1]], [[1]], [[0]], dt=1, id="parity-plant", revision=i).to_dict()
        for i, pole in enumerate((0.5, 0.25, 1e100), start=1)
    ]
    controllers = [
        build_experiment_pi(kp, ki, 1, id=name, revision=1).to_dict()
        for kp, ki, name in ((0.25, 0, "p025"), (0.5, 0.125, "pi050"))
    ]
    criteria = [
        {"metric": metric, "sense": "upper", "limit": limit, "tolerance": 0}
        for metric, limit in (("iae", 4), ("peak_u", 0.25), ("settling_time", 2))
    ]
    nominal = {
        "id": "nominal",
        "x0": [0],
        "reference": {"initial": 0, "final": 1, "index": 0},
        "requirements": criteria,
    }
    loaded = {
        **nominal,
        "id": "loaded",
        "plant_ref": _ref(plants[1]),
        "disturbance": {"initial": 0, "final": -0.25, "index": 1},
        "saturation": {"lower": -1, "upper": 0.25},
    }
    overflow = {**nominal, "id": "overflow", "plant_ref": _ref(plants[2]), "x0": [1]}
    definition = {
        "kind": "ExperimentDefinition",
        "schema_version": "1.0.0",
        "id": "parity-compare",
        "revision": 1,
        "dt": 1,
        "n_steps": 4,
        "plant_ref": _ref(plants[0]),
        "controller_refs": [_ref(c) for c in controllers],
        "scenarios": [nominal, loaded, overflow],
        "units": {"input": "1", "output": "1"},
        "metrics_version": "1.0.0",
    }
    return {"experiment": definition, "plants": plants, "controllers": controllers}


def _assert_parity(browser_cell, python_cell):
    for key in ("controller_ref", "scenario_id", "plant_ref", "status"):
        assert browser_cell[key] == python_cell[key]
    assert [d["code"] for d in browser_cell["diagnostics"]] == [
        d["code"] for d in python_cell["diagnostics"]
    ]
    for actual, expected in zip(browser_cell["requirements"], python_cell["requirements"], strict=True):
        assert actual["metric"] == expected["metric"]
        assert actual["status"] == expected["status"]
        assert actual["value"] == (
            pytest.approx(expected["value"], abs=1e-10, rel=0)
            if expected["value"] is not None else None
        )
    for part in ("series", "metrics"):
        expected = python_cell[part]
        actual = browser_cell[part]
        if expected is None:
            assert actual is None
            continue
        assert set(actual) == set(expected)
        for key, target in expected.items():
            assert actual[key] == (pytest.approx(target, abs=1e-10, rel=0) if target is not None else None)


def test_phase16_experiment_wasm_batch_parity_isolation_and_cancellation(browser_harness):
    project = "f9-phase16-wasm"
    request = {
        "api_version": "1.0",
        "request_id": "phase16-parity",
        "project_id": project,
        "project_revision": 1,
        "operation": "statespace.run_experiment",
        "payload": _batch(),
        "options": {},
        "timeout_policy": {"hard_timeout_ms": 60000},
    }
    direct = dispatch(request)
    assert direct["status"] == "warning", direct
    page = browser_harness.page
    blocked = []

    def local_only(route):
        if route.request.url.startswith(browser_harness.origin + "/"):
            route.continue_()
        else:
            blocked.append(route.request.url)
            route.abort()

    page.context.route("**/*", local_only)
    try:
        evidence = page.evaluate(
            """async request => {
                const {payload, ...ctx} = request;
                const client = app.client;
                const project = ctx.project_id;
                for (const dto of [...payload.plants, ...payload.controllers]) {
                    await client.registerObject(project, dto.id, dto.revision, dto);
                }
                await client.commitProject(project, ctx.project_revision);
                const baseline = await client.exportProject(project);
                const beforeRevision = client.getCommittedRevision(project);
                const parity = await client.runExperiment(ctx, {experiment: payload.experiment});
                const uncommitted = parity.result ? await client.getObject(
                    project, parity.result.result.id, parity.result.result.revision) : null;
                const next = {...ctx, request_id: 'phase16-cancel', project_revision: 2};
                const long = {...payload.experiment, n_steps: 10000};
                const phases = [];
                let signalled;
                const unsub = client.subscribeExperimentProgress(event => {
                    if (event.request_id !== next.request_id) return;
                    phases.push(event.progress.stage);
                    if (event.progress.stage === "computing") signalled = client.cancel(event.request_id);
                });
                try {
                    const cancelled = await client.runExperiment(next, {experiment: long}, {
                        commitOnSuccess: true, experimentId: "cancelled"
                    });
                    const cancellationAccepted = await signalled;
                    const after = await client.exportProject(project);
                    const afterRevision = client.getCommittedRevision(project);
                    const healthy = await client.runExperiment({...ctx, request_id: 'phase16-after', project_revision: 3}, {
                        experiment: payload.experiment
                    });
                    return {parity, uncommitted, phases, cancellationAccepted, cancelled,
                        baselineObjects: baseline.objects, afterObjects: after.objects,
                        baselineRevision: beforeRevision,
                        afterRevision,
                        healthy, stats: await client.getWorkerStats()};
                } finally { unsub(); }
            }""",
            request,
        )
    finally:
        page.context.unroute("**/*", local_only)

    assert not blocked, blocked
    assert evidence["parity"]["status"] == "warning", evidence["parity"]
    actual = evidence["parity"]["result"]["result"]["cells"]
    expected = direct["result"]["result"]["cells"]
    assert [(c["controller_ref"]["id"], c["scenario_id"], c["status"]) for c in actual] == [
        (candidate, scenario, "failure" if scenario == "overflow" else "success")
        for candidate in ("p025", "pi050")
        for scenario in ("nominal", "loaded", "overflow")
    ]
    for actual_cell, expected_cell in zip(actual, expected, strict=True):
        _assert_parity(actual_cell, expected_cell)
        if actual_cell["status"] == "failure":
            assert all(r["status"] == "no_result" for r in actual_cell["requirements"])
    # Independent hand oracle, not an expected value synthesized by the executor.
    assert actual[0]["series"]["y"][:4] == pytest.approx([0, 0.25, 0.3125, 0.328125], abs=1e-10, rel=0)
    assert evidence["uncommitted"] is None
    assert evidence["cancelled"]["error"]["code"] == "CANCELLED", evidence["cancelled"]
    assert evidence["cancelled"]["result"] is None
    assert evidence["phases"] == ["validating", "computing"]
    assert evidence["cancellationAccepted"]
    assert evidence["baselineRevision"] == evidence["afterRevision"] == 1
    assert evidence["afterObjects"] == evidence["baselineObjects"]
    assert evidence["healthy"]["status"] == "warning", evidence["healthy"]
    assert evidence["healthy"]["result"]["result"]["cells"] == actual
    assert not evidence["stats"]["active_request_ids"]
    browser = os.getenv("CONTROLLAB_BROWSER", "chromium")
    browser_harness.record(f"phase16-wasm-batch-parity-{browser}", {
        "numeric_tolerance_absolute": 1e-10,
        "cells": actual,
        "cancellation_stages": evidence["phases"],
        "committed_revision_before_and_after": evidence["afterRevision"],
        "external_network_blocked": True,
        "external_network_attempts": blocked,
    })
