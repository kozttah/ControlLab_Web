"""Additive public operations for explicit experimental WebGPU meshless VI.

The ordinary Python dispatcher can perform the passive profile admission
only. Actual training belongs to the Worker, which calls the owner-scoped
session and obtains an envelope only after its observed native completion.
No Auto, Rust or Python training substitution is implied.
"""

from __future__ import annotations

from typing import Any

from control_lab.diagnostics import UnsupportedModelError, build_provenance
from .optimal_control import _object
from .optimal_webgpu_product_admission import ProductVIAdmission, admit_vi_product_problem
from .rpc_support import _build_rpc_response

PREPARE = "optimal_control.meshless_webgpu_prepare"
TRAIN = "optimal_control.meshless_webgpu_train"


def admit_public_product(payload: Any) -> ProductVIAdmission:
    """Static C-only public eligibility; no browser/device/session access."""
    row = _object(payload, "payload", {"problem"})
    admitted = admit_vi_product_problem(row.get("problem"))
    if admitted.mode != "C":
        raise UnsupportedModelError(
            "O motor WebGPU experimental executa inicialmente apenas a perda C.",
            parameters={
                "engine": "webgpu",
                "reason": "unsupported_profile",
                "field": "actor_loss.pretrain.weights",
            },
        )
    return admitted


def handle(req: dict[str, Any], store: Any) -> dict[str, Any]:
    del store
    admitted = admit_public_product(req["payload"])
    if req["operation"] == TRAIN:
        raise UnsupportedModelError(
            "O treinamento WebGPU requer o Worker com GPU física candidata.",
            parameters={"engine": "webgpu", "reason": "requires_webgpu_worker"},
        )
    problem = admitted.problem
    return _build_rpc_response(
        request_id=req["request_id"],
        project_id=req["project_id"],
        project_revision=req["project_revision"],
        status="success",
        result={
            "problem": problem.to_dict(),
            "config_hash": problem.synthesis_hash,
            "budget": admitted.public_budget,
            "product_admission": admitted.to_dict(),
            "engine_requested": "webgpu",
            "engine_effective": None,
        },
        assumptions={
            "model_based": True,
            "approximation": True,
            "physical_gpu_attested": False,
        },
        diagnostics={},
        provenance=build_provenance(PREPARE, model_revision=problem.model_revision),
        warnings=["webgpu_experimental"],
        error=None,
        fallback_algorithm=PREPARE,
    )
