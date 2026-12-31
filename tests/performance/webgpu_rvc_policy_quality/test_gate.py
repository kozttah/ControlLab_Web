"""Small structural smoke; no optimizer equivalence assertions."""

import copy
import hashlib
import importlib.util
from pathlib import Path

import numpy as np
import pytest

SPEC = importlib.util.spec_from_file_location(
    "policy_gate", Path(__file__).with_name("browser_gate.py")
)
gate = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(gate)


def worker_result(profile):
    raw = np.zeros(3 * 338, dtype="<f4").tobytes()
    return dict(
        success=True,
        profile=profile,
        software=True,
        cleanup=True,
        fallback=False,
        route="trainPrivateRVAC",
        sourceUpdates=40,
        sourceClock=960,
        epochs=80,
        trainedEpochs=80,
        actorClock=1920,
        actor=dict(
            epochs=80,
            batches=1920,
            updates=1920,
            skipped=0,
            teacherTransferred=True,
            teacherUploads=0,
            checkpointReads=80,
            auditReads=0,
        ),
        critic=dict(minibatches=960, dispatches=1, checkpointReads=40),
        handoff=dict(teacherTransfers=1),
        native=dict(
            devices=1,
            destroyed=1,
            errors=0,
            packMaps=80,
            adam=960,
            score_lanes=1,
            actor_adam=1920,
            actor_c_score=30720 if profile == "C" else 0,
            actor_shared_score=32640 if profile == "RBC" else 0,
            actor_rb_forward=1920 if profile == "RBC" else 0,
            actor_rb_r_vjp=1920 if profile == "RBC" else 0,
            actor_rb_b_vjp=1920 if profile == "RBC" else 0,
            actor_c_pack=80,
        ),
        proxies=0,
        remaining=0,
        network=list(raw),
        networkSha=hashlib.sha256(raw).hexdigest(),
    )


@pytest.mark.parametrize("profile", ["C", "RBC"])
def test_worker_final_parameters_and_rejects_incomplete_or_hidden_work(profile):
    r = worker_result(profile)
    assert sum(x.size for x in gate.verify_worker(r, profile)) == 338
    for key, value in (
        ("epochs", 2),
        ("fallback", True),
        ("cleanup", False),
        ("actorClock", 0),
        ("remaining", 1),
    ):
        bad = copy.deepcopy(r)
        bad[key] = value
        with pytest.raises(ValueError):
            gate.verify_worker(bad, profile)
    bad = copy.deepcopy(r)
    bad["native"]["actor_c_score" if profile == "C" else "actor_shared_score"] = 0
    with pytest.raises(ValueError):
        gate.verify_worker(bad, profile)
    if profile == "RBC":
        for entry in ("actor_rb_forward", "actor_rb_r_vjp", "actor_rb_b_vjp"):
            bad = copy.deepcopy(r)
            bad["native"][entry] = 0
            with pytest.raises(ValueError):
                gate.verify_worker(bad, profile)
    bad = copy.deepcopy(r)
    bad["network"][0] = 1
    with pytest.raises(ValueError):
        gate.verify_worker(bad, profile)
