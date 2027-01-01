"""Structural session and lifecycle test; synthetic packets, not GPU evidence."""

import numpy as np
import pytest

from control_lab.core.optimal_webgpu_product_session import (
    N,
    V,
    S,
    CRITIC_P,
    ACTOR_P,
    begin_product_session,
    product_descriptor,
    product_begin_update,
    product_permutation,
    product_commit,
    product_stop,
    product_finalize_critic,
    product_close,
    product_actor_order,
    product_status,
    product_confirm_source_closed,
    product_actor_commit,
    product_finalize_actor,
    product_webgpu_train_response,
)
from control_lab.diagnostics import CancelledError, ValidationError
from tests.unit.f1.test_optimal_webgpu_product_admission import problem


def _limits():
    return dict(
        max_buffer_size=64 * 1024**2,
        max_storage_binding=64 * 1024**2,
        max_workgroups=65535,
        max_invocations=256,
        max_workgroup_size_x=256,
        max_storage_buffers=8,
    )


def _packet(network, *, clock, score=0.5):
    return b"".join(
        (
            network,
            np.full(S, score, dtype="<f4").tobytes(),
            np.ones(S, dtype="<u4").tobytes(),
            np.asarray([clock], dtype="<u4").tobytes(),
        )
    )


def _network(desc):
    p = np.concatenate(
        [np.asarray(x, dtype="<f4").ravel() for x in desc["inputs"]["model"]["params"]]
    )
    return p.tobytes() + bytes(8 * CRITIC_P)


@pytest.mark.parametrize("plateau", [False, True])
@pytest.mark.parametrize("resolved", [False, True])
def test_product_session_structural_lifecycle(plateau, resolved):
    raw = problem(updates=2 if plateau else 1)
    token = begin_product_session("owner", raw, max_bytes=64 * 1024**2, device_limits=_limits())
    assert type(token) is str and len(token) == 48
    try:
        with pytest.raises(ValidationError):
            product_descriptor("other", token)
        d = product_descriptor("owner", token)
        assert d["identity"]["token"] == token
        assert not d["admission"]["runtime_available"]
        assert d["schedule"]["seed"] == 42
        assert d["reservation"]["graph_nodes"] < 90
        with pytest.raises(ValidationError):
            product_begin_update("other", token)
        t = product_begin_update("owner", token)
        perm = product_permutation("owner", token, t, N, V, validation_unchanged=False)
        assert len(set(perm["indices"])) == N
        network = _network(d)
        with pytest.raises(ValidationError):
            product_commit("owner", token, t, _packet(network, clock=23), perm["digest"])
        c = product_commit("owner", token, t, _packet(network, clock=24), perm["digest"])
        assert c["update"] == 1 and c["clock"] == 24
        with pytest.raises(ValidationError):
            product_commit("owner", token, t, _packet(network, clock=24), perm["digest"])
        if plateau:
            t = product_begin_update("owner", token)
            decision = product_permutation("owner", token, t, N, V, validation_unchanged=True)
            assert decision["status"] == "validation_stop_pending"
            c = product_stop(
                "owner",
                token,
                t,
                np.full(V, 0.5, dtype="<f4").tobytes() + np.ones(V, dtype="<u4").tobytes(),
            )
            assert c["state"] == "stopped"
        count = S if plateau else N
        rows = np.zeros((count, 24), dtype="<f4")
        rows[:, 0] = 0.5
        rows[:, 1] = 1
        rows[:, 3] = 1
        telemetry = np.tile(np.array([5, 0, 1, 1], dtype="<f4"), (count, 1))
        metadata = np.zeros((count, 100), dtype="<f4")
        metadata[:, 0] = 2
        witness = np.zeros((count, 9), dtype="<u4")
        witness[:, 8] = 31
        progress = dict(
            processed=count,
            active=N,
            validation=V if plateau else 0,
            updates=1,
            clock=24,
            batches=0,
            error=0,
            unresolved=0,
            disagreement=0,
            noProposal=0,
            terminal=0,
            unguarded=count,
            resolved=0,
            initial=5 * count,
            descent=0,
            initialVjp=count,
            finalVjp=count,
        )
        if resolved:
            # Structural witness only: one resolved row has a corrected
            # activation mask. Native validation of that choice belongs to F7.
            metadata[0, 0] = 3
            metadata[0, 11] = 1
            metadata[0, 69] = 1e-8
            progress.update(resolved=1, unguarded=count - 1, disagreement=1)
        for bad_disagreement in (1 - progress["disagreement"], -1, True, None):
            with pytest.raises(ValidationError, match="divergências resolvidas"):
                product_finalize_critic(
                    "owner",
                    token,
                    rows.tobytes(),
                    telemetry.tobytes(),
                    metadata.tobytes(),
                    witness.tobytes(),
                    {**progress, "disagreement": bad_disagreement},
                    network,
                )
        with pytest.raises(ValidationError, match="progresso final incompatível"):
            product_finalize_critic(
                "owner",
                token,
                rows.tobytes(),
                telemetry.tobytes(),
                metadata.tobytes(),
                witness.tobytes(),
                {**progress, "unresolved": 1},
                network,
            )
        invalid_metadata = metadata.copy()
        invalid_metadata[0, 0] = 4
        with pytest.raises(ValidationError, match="metadados finais incompatíveis"):
            product_finalize_critic(
                "owner",
                token,
                rows.tobytes(),
                telemetry.tobytes(),
                invalid_metadata.tobytes(),
                witness.tobytes(),
                progress,
                network,
            )
        seal = product_finalize_critic(
            "owner",
            token,
            rows.tobytes(),
            telemetry.tobytes(),
            metadata.tobytes(),
            witness.tobytes(),
            progress,
            network,
        )
        assert seal["active_rows"] == N
        assert seal["handoff"] == "validated_host_readback"
        assert not seal["gpu_execution_attested"]
        assert (
            len(seal["teacher_le"]) == N * 9 * 4 and seal["source_checkpoint_digest"] == c["digest"]
        )
        with pytest.raises(ValidationError):
            product_actor_order("owner", token, 0)
        with pytest.raises(ValidationError):
            product_confirm_source_closed("owner", token, 7, 6, 14, 14)
        product_confirm_source_closed("owner", token, 7, 7, 14, 14)
        actor_params = np.concatenate(
            [np.asarray(x, dtype="<f4").ravel() for x in seal["actor_params"]]
        )
        actor_net = actor_params.tobytes() + bytes(8 * ACTOR_P)
        # No synthetic science claim: represent a structurally skipped epoch
        # with valid visit counters and unchanged native parameter pack.
        pack = np.zeros(56, dtype="<u4")
        pack[0] = pack[1] = N
        pack[5] = pack[7] = 24
        pack[38] = 3
        pack[44] = N * 16
        pack[45] = pack[46] = pack[47] = 64 * 16
        pack[55] = N
        packed = actor_net + bytes(16 * ACTOR_P) + pack.tobytes()
        for epoch in range(seal["actor_epochs"]):
            order = product_actor_order("owner", token, epoch)
            assert len(set(order["indices"])) == N
            with pytest.raises(ValidationError):
                product_actor_order("owner", token, epoch)
            with pytest.raises(ValidationError):
                product_actor_commit("owner", token, epoch, packed, "wrong")
            product_actor_commit("owner", token, epoch, packed, order["digest"])
        with pytest.raises(CancelledError):
            product_finalize_actor("owner", token, cancelled=lambda: True)
        final = product_finalize_actor("owner", token)
        assert final["weights_hash"] == final["workspace_snapshot"]["snapshot"]["weights_hash"]
        assert len(final["diagnostic"]["runs"]) == 2
        assert final["product_provenance"]["gpu_execution_attested"] is False
        observed = np.asarray(final["weights"]["actor"]["weights"][0], dtype="<f4")
        np.testing.assert_array_equal(observed, np.asarray(seal["actor_params"][0], dtype="<f4"))
        request = {
            "request_id": "r",
            "project_id": "p",
            "project_revision": 3,
            "api_version": "1.0",
            "operation": "optimal_control.meshless_webgpu_train",
            "payload": {"problem": raw},
            "options": {},
            "timeout_policy": {"hard_timeout_ms": 30000},
        }
        observations = dict(
            adapter="hardware_candidate",
            kernel=dict(buffersCreated=7, buffersDestroyed=7, dispatches=0),
            critic=dict(
                buffersCreated=14,
                buffersDestroyed=14,
                dispatches=100,
                teacherDispatches=30,
                minibatches=24,
            ),
            actor=dict(
                buffersCreated=18,
                buffersDestroyed=18,
                dispatches=100,
                epochs=seal["actor_epochs"],
                updates=0,
                batches=24 * seal["actor_epochs"],
                skipped=24 * seal["actor_epochs"],
                teacherUploads=1,
            ),
        )
        with pytest.raises(ValidationError):
            product_webgpu_train_response(
                "owner", token, request, {**observations, "adapter": "software"}
            )
        response = product_webgpu_train_response("owner", token, request, observations)
        assert response["request_id"] == "r"
        assert (
            response["result"]["engine_requested"]
            == response["result"]["engine_effective"]
            == "webgpu"
        )
        assert response["result"]["weights_hash"] == final["weights_hash"]
        assert response["result"]["product_provenance"]["adapter"] == "hardware_candidate"
        assert not response["result"]["product_provenance"]["physical_gpu_attested"]
        with pytest.raises(ValidationError):
            product_webgpu_train_response("owner", token, request, observations)
        with pytest.raises(ValidationError):
            product_finalize_actor("owner", token)
        with pytest.raises(ValidationError):
            product_finalize_critic(
                "owner",
                token,
                rows.tobytes(),
                telemetry.tobytes(),
                metadata.tobytes(),
                witness.tobytes(),
                progress,
                network,
            )
    finally:
        product_close("owner", token)
    with pytest.raises(ValidationError):
        product_status("owner", token)
