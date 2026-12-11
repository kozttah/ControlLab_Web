"""Serialização determinística e pacote de exportação PathView."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any, Mapping

from control_lab.diagnostics import (
    ResourceLimitError,
    Result,
    ValidationError,
    strict_json_dumps,
)

from ._pvm_common import (
    DEFAULT_MAX_PVM_BYTES,
    TS_PDC_RUNTIME_PROFILE,
)
from ._pvm_conversion import (
    make_pvm,
)


def export_pvm(
    plant: Any,
    controller: Any = None,
    scenario: Mapping[str, Any] | None = None,
    target_spec_version: str = "1.0.0",
    *,
    output_path: str | Path | None = None,
    created_at: str | None = None,
    modified_at: str | None = None,
    name: str | None = None,
    raise_on_error: bool = False,
    runtime_profile: str = "official",
) -> Result:
    """Exporta `.pvm` v1.0.0 no perfil externo solicitado (opcionalmente gravando em disco)."""
    if runtime_profile == "legacy_numeric":
        error = ValidationError(
            "runtime_profile='legacy_numeric' é exclusivo do avaliador interno."
        )
        if raise_on_error:
            raise error
        return Result(status="failure", error=error.to_typed_error())
    res = make_pvm(
        plant,
        controller=controller,
        scenario=scenario,
        target_spec_version=target_spec_version,
        created_at=created_at,
        modified_at=modified_at,
        name=name,
        return_result=True,
        raise_on_error=raise_on_error,
        runtime_profile=runtime_profile,
    )
    if res.status == "failure" or res.data is None:
        return res

    pvm_dict = res.data["pvm"]
    pvm_json = strict_json_dumps(pvm_dict, indent=2, sort_keys=True) + "\n"
    raw = pvm_json.encode("utf-8")
    if runtime_profile == TS_PDC_RUNTIME_PROFILE and len(raw) > DEFAULT_MAX_PVM_BYTES:
        size_error = ResourceLimitError(
            f"Arquivo .pvm TS/PDC excede {DEFAULT_MAX_PVM_BYTES} bytes."
        )
        if raise_on_error:
            raise size_error
        return Result(
            status="failure",
            error=size_error.to_typed_error(),
            assumptions=res.assumptions,
            diagnostics=res.diagnostics,
            provenance=res.provenance,
        )
    sha256 = hashlib.sha256(raw).hexdigest()
    data_out: dict[str, Any] = {
        "pvm": pvm_dict,
        "pvm_json": pvm_json,
        "sha256": sha256,
    }
    if output_path is not None:
        out_p = Path(output_path)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(pvm_json, encoding="utf-8")
        data_out["output_path"] = str(out_p)

    return Result(
        status=res.status,
        data=data_out,
        assumptions=res.assumptions,
        diagnostics=res.diagnostics,
        provenance=res.provenance,
        warnings=res.warnings,
        error=None,
    )
