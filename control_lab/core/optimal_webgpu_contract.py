"""Private WebGPU integration boundary; not a public RPC or workspace schema.

Request JSON is a preference only. Observations are supplied by trusted Worker
code after a batch completes, not decoded from request/project JSON. I02
defines the vocabulary; no solver route is enabled until I03/I04 gates.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from control_lab.diagnostics import UnsupportedModelError, ValidationError

CONTRACT_VERSION = "optimal-webgpu-private/1.0"
# Exact across JSON/JavaScript; also prevents oversized integer telemetry.
_MAX_SAFE_INTEGER = (1 << 53) - 1
_REFERENCE_ENGINES = ("python", "rust_wasm")
_FAILURES = (
    "gate_closed",
    "unsupported_profile",
    "adapter_unavailable",
    "device_lost",
    "timeout",
    "cancelled",
    "resource_limit",
    "invalid_readback",
    "numerically_uncertain",
)


def _count(value: Any, field: str) -> int:
    if type(value) is not int or not 0 <= value <= _MAX_SAFE_INTEGER:
        raise ValidationError(f"WebGPU privado: contador inválido: {field}.")
    return value


def _label(value: Any, field: str, limit: int) -> None:
    if type(value) is not str or not value.strip() or len(value) > limit:
        raise ValidationError(f"WebGPU privado: identificador inválido: {field}.")


@dataclass(frozen=True)
class WebGPUPreference:
    reference_engine: Literal["python", "rust_wasm"]

    def __post_init__(self) -> None:
        if (
            type(self.reference_engine) is not str
            or self.reference_engine not in _REFERENCE_ENGINES
        ):
            raise ValidationError("WebGPU privado: motor de referência inválido.")

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": CONTRACT_VERSION,
            "engine": "webgpu",
            "reference_engine": self.reference_engine,
        }


def parse_webgpu_preference(value: Any) -> WebGPUPreference:
    """Strict opt-in envelope, never a source of capabilities or observations."""
    if (
        type(value) is not dict
        or set(value) != {"version", "engine", "reference_engine"}
        or type(value["version"]) is not str
        or value["version"] != CONTRACT_VERSION
        or type(value["engine"]) is not str
        or value["engine"] != "webgpu"
    ):
        raise ValidationError("WebGPU privado: preferência explícita inválida.")
    return WebGPUPreference(reference_engine=value["reference_engine"])


def refuse_unqualified_webgpu(preference: WebGPUPreference) -> None:
    """Unconditional I02 gate: even a valid explicit preference cannot run."""
    if type(preference) is not WebGPUPreference:
        raise ValidationError("WebGPU privado: preferência não validada.")
    raise UnsupportedModelError(
        "A integração experimental WebGPU ainda não foi qualificada.",
        parameters={"engine": "webgpu", "reason": "gate_closed"},
    )


@dataclass(frozen=True)
class WebGPUStageObservation:
    """Internal observation only; construction is not a device attestation.

    Rows count decision rows (not individual action candidates). Submissions
    count queue.submit calls; readbacks count successful nonempty validated
    decision-group reads (at most one per submit, at least one row per read).
    Accepted rows are GPU-certified proposals consumed by the solver and
    require exact f64 replay. Rechecked rows count complete reference searches
    when certification was unavailable (including no GPU attempt), disjoint
    from accepted rows. Reference rows are exactly rechecked rows plus
    accepted-row f64 replay. Every full reference search requires an explicit
    fallback reason, even if no GPU work was attempted. The
    observation's owner must count each row once per decision group.
    Outcome is pending before work, complete only when all rows are classified,
    or incomplete with a reason and at least one outstanding row. A partial
    observation does not authorize committing stage output.
    Resource bytes are a measured peak across CPU/GPU/staging allocations
    attributable to this stage, or None if not measured (never implied zero).
    """

    task_id: str
    stage: str
    reference_engine: Literal["python", "rust_wasm"]
    adapter_available: bool
    total_rows: int
    outcome: Literal["pending", "complete", "incomplete"] = "pending"
    gpu_submissions: int = 0
    gpu_readbacks: int = 0
    gpu_readback_rows: int = 0
    gpu_accepted_rows: int = 0
    f64_rechecked_rows: int = 0
    reference_rows: int = 0
    peak_bytes: int | None = None
    fallback_reason: str | None = None

    def __post_init__(self) -> None:
        _label(self.task_id, "task_id", 128)
        _label(self.stage, "stage", 64)
        if (
            type(self.reference_engine) is not str
            or self.reference_engine not in _REFERENCE_ENGINES
        ):
            raise ValidationError("WebGPU privado: referência inválida.")
        if type(self.adapter_available) is not bool:
            raise ValidationError("WebGPU privado: disponibilidade deve ser booleana.")
        for field in (
            "total_rows",
            "gpu_submissions",
            "gpu_readbacks",
            "gpu_readback_rows",
            "gpu_accepted_rows",
            "f64_rechecked_rows",
            "reference_rows",
        ):
            _count(getattr(self, field), field)
        if self.peak_bytes is not None:
            _count(self.peak_bytes, "peak_bytes")
        if type(self.outcome) is not str or self.outcome not in (
            "pending",
            "complete",
            "incomplete",
        ):
            raise ValidationError("WebGPU privado: estado da etapa inválido.")
        if self.fallback_reason is not None and (
            type(self.fallback_reason) is not str or self.fallback_reason not in _FAILURES
        ):
            raise ValidationError("WebGPU privado: motivo de fallback inválido.")
        inconsistent = (
            (self.gpu_submissions > 0 and not self.adapter_available)
            or self.gpu_readbacks > self.gpu_submissions
            or bool(self.gpu_readbacks) != bool(self.gpu_readback_rows)
            or self.gpu_readbacks > self.gpu_readback_rows
            or self.gpu_readback_rows > self.total_rows
            or self.gpu_accepted_rows > self.gpu_readback_rows
            or self.gpu_accepted_rows + self.f64_rechecked_rows != self.reference_rows
            or self.reference_rows > self.total_rows
            or (self.f64_rechecked_rows > 0 and self.fallback_reason is None)
            or (self.fallback_reason == "adapter_unavailable" and self.adapter_available)
            or (
                self.outcome == "pending"
                and (
                    self.gpu_submissions > 0
                    or self.reference_rows > 0
                    or self.fallback_reason is not None
                )
            )
            or (
                self.outcome == "complete"
                and (
                    self.reference_rows != self.total_rows
                    or bool(self.f64_rechecked_rows) != (self.fallback_reason is not None)
                )
            )
            or (
                self.outcome == "incomplete"
                and (self.reference_rows >= self.total_rows or self.fallback_reason is None)
            )
            or (
                self.fallback_reason
                in ("gate_closed", "unsupported_profile", "adapter_unavailable")
                and self.gpu_submissions > 0
            )
        )
        if inconsistent:
            raise ValidationError("WebGPU privado: observação de etapa inconsistente.")


def build_webgpu_stage_provenance(
    *, preference: WebGPUPreference, observation: WebGPUStageObservation
) -> dict[str, Any]:
    """Build a diagnostic, never a new admission or a persisted execution token.

    Only trusted runtime call sites may supply observations; no dict-to-
    observation importer exists. In I02 there are no such solver call sites.
    """
    if type(preference) is not WebGPUPreference or type(observation) is not WebGPUStageObservation:
        raise ValidationError("WebGPU privado: origem da observação inválida.")
    if preference.reference_engine != observation.reference_engine:
        raise ValidationError("WebGPU privado: referência divergente.")
    row = observation
    if row.gpu_accepted_rows:
        effective = "webgpu_hybrid"
    elif row.reference_rows:
        effective = row.reference_engine
    else:
        effective = None
    return {
        "version": CONTRACT_VERSION,
        "task_id": row.task_id,
        "stage": row.stage,
        "engine_requested": "webgpu",
        "engine_effective": effective,
        "reference_engine": row.reference_engine,
        "adapter_available": row.adapter_available,
        "gpu_readback_observed": row.gpu_readbacks > 0,
        "gpu_contribution_observed": row.gpu_accepted_rows > 0,
        "outcome": row.outcome,
        "total_rows": row.total_rows,
        "unfinished_rows": row.total_rows - row.reference_rows,
        "gpu_submissions": row.gpu_submissions,
        "gpu_readbacks": row.gpu_readbacks,
        "gpu_readback_rows": row.gpu_readback_rows,
        "gpu_accepted_rows": row.gpu_accepted_rows,
        "f64_rechecked_rows": row.f64_rechecked_rows,
        "reference_rows": row.reference_rows,
        "peak_bytes": row.peak_bytes,
        "fallback_reason": row.fallback_reason,
    }
