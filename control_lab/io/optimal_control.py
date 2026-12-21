"""Passive .ctrlab extension for the versioned optimal control bench."""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING
from typing import Any

from control_lab.core.optimal_control import (
    CONTRACT_VERSION,
    GRID_LIMITS,
    OptimalControlProblem,
    _count,
    _invalid,
    _list,
    _number,
    _object,
    _text,
)
from control_lab.diagnostics import ResourceLimitError, strict_json_dumps
from control_lab.io._document_json import _load_document_json
from control_lab.io.ctrlab import export_ctrlab_bytes, load_ctrlab_objects

if TYPE_CHECKING:
    from control_lab.core.meshless import MeshlessProblem

MEMBER = "exports/optimal_control.json"
MAX_RECORD_BYTES = 1024 * 1024


def _result(problem: OptimalControlProblem, value: Any) -> dict[str, Any]:
    r = _object(
        value,
        "result",
        {"status", "stop_reason", "nodes", "actions", "iterations", "residual", "values", "policy"},
    )
    status = r.get("status")
    if status not in ("converged", "partial"):
        raise _invalid("result.status", "Resultado deve ser completo ou explicitamente parcial.")
    budget = problem.grid_budget()
    expected_nodes = budget["nodes"]
    max_nodes, _, max_pairs, _ = GRID_LIMITS[problem.profile]
    upper = (
        expected_nodes
        if problem.grid_kind == "uniform"
        else min(max_nodes, max_pairs // budget["actions"])
    )
    n = _count(r.get("nodes"), "result.nodes", expected_nodes, upper)
    m = _count(r.get("actions"), "result.actions", budget["actions"], budget["actions"])
    # Growth is strict: an adaptive level beyond zero contributes at least one new node.
    # Use the last archived grid as well as the validated profile caps, never an unbounded multiplier.
    refinements = n - expected_nodes if problem.grid_kind == "adaptive" else 0
    if problem.max_refinements is not None:
        refinements = min(refinements, problem.max_refinements)
    iterations = _count(
        r.get("iterations"),
        "result.iterations",
        0,
        problem.max_policy_iterations * (refinements + 1),
    )
    residual = _number(r.get("residual"), "result.residual")
    if not 0 <= residual <= 1:
        raise _invalid("result.residual", "Resíduo harmônico deve estar em [0, 1].")
    normalized = {
        "status": status,
        "stop_reason": _text(r.get("stop_reason"), "result.stop_reason", 80),
        "nodes": n,
        "actions": m,
        "iterations": iterations,
        "residual": residual,
    }
    if "values" in r:
        values = [
            _number(x, f"result.values[{i}]")
            for i, x in enumerate(_list(r["values"], "result.values", n))
        ]
        if any(not 0 <= x <= 1 for x in values):
            raise _invalid("result.values", "Valores harmônicos devem estar em [0, 1].")
        normalized["values"] = values
    if "policy" in r:
        normalized["policy"] = [
            _count(x, f"result.policy[{i}]", -1, m - 1)
            for i, x in enumerate(_list(r["policy"], "result.policy", n))
        ]
    return normalized


def _observation(problem: OptimalControlProblem, value: Any) -> dict[str, Any]:
    o = _object(value, "observation", {"initial_state", "horizon", "step"})
    x = [
        _number(y, f"observation.initial_state[{i}]")
        for i, y in enumerate(
            _list(o.get("initial_state"), "observation.initial_state", len(problem.states))
        )
    ]
    if any(not v.lower <= y <= v.upper for v, y in zip(problem.states, x, strict=True)):
        raise _invalid("observation.initial_state", "Condição inicial fora do domínio.")
    horizon = _number(o.get("horizon"), "observation.horizon")
    step = _number(o.get("step"), "observation.step")
    if horizon < 0 or step <= 0 or horizon / step > 100_000:
        raise _invalid(
            "observation", "Defina horizonte não negativo, passo positivo e até 100.000 passos."
        )
    return {"initial_state": x, "horizon": horizon, "step": step}


def passive_terminal_evidence(
    problem: OptimalControlProblem | MeshlessProblem, evidence: Any
) -> dict[str, Any]:
    """Validate shape only; imported diagnostics never authorize controller execution."""
    target = problem.terminal_lqr
    if target is None:
        raise _invalid("target_lqr", "Evidências só se aplicam ao alvo por ponto.")
    scalar = {"rho", "dynamics_residual", "map_residual", "riccati_residual", "spectral_radius"}
    e = _object(
        evidence, "target_lqr", scalar | {"x", "u", "active", "a", "b", "p", "k", "verification"}
    )
    n, m = len(problem.states), len(problem.actions)
    active = [i for i in range(n) if i not in target.constant_indices]
    na = len(active)

    def vector(value: Any, field: str, size: int) -> list[float]:
        return [_number(v, field) for v in _list(value, field, size)]

    x = vector(e.get("x"), "target_lqr.x", n)
    if tuple(x) != target.point or e.get("active") != active:
        raise _invalid("target_lqr", "Ponto ou coordenadas físicas incompatíveis.")
    u = vector(e.get("u"), "target_lqr.u", m)
    if any(not v.lower <= a <= v.upper for a, v in zip(u, problem.actions, strict=True)):
        raise _invalid("target_lqr.u", "Equilíbrio fora da caixa de comandos.")
    normalized: dict[str, Any] = {"x": x, "u": u, "active": active}
    for field in sorted(scalar):
        normalized[field] = _number(e.get(field), f"target_lqr.{field}")
    for field, rows, cols in (("a", na, na), ("b", na, m), ("p", na, na), ("k", m, na)):
        normalized[field] = [
            vector(row, f"target_lqr.{field}", cols)
            for row in _list(e.get(field), f"target_lqr.{field}", rows)
        ]
    verification = e.get("verification")
    if not isinstance(verification, Mapping) or verification.get("method") != "sampled_numerical":
        raise _invalid("target_lqr.verification", "Exija verificação numérica por amostragem.")
    try:
        if len(strict_json_dumps(verification).encode()) > 8192:
            raise _invalid("target_lqr.verification", "Evidência excede o limite.")
    except (TypeError, ValueError, OverflowError, RecursionError) as exc:
        raise _invalid(
            "target_lqr.verification", "A evidência deve conter apenas JSON finito."
        ) from exc
    normalized["verification"] = dict(verification)
    return normalized


def validate_optimal_control_record(value: Any, *, config_only: bool = False) -> dict[str, Any]:
    """Normalize record shapes, not a claim of numerical convergence or validity."""
    from control_lab.core.optimal_rust_contract import (
        validate_engine_selection,
        validate_execution_provenance,
    )

    d = _object(
        value,
        "record",
        {
            "version",
            "problem",
            "result",
            "observation",
            "requires_recalculation",
            "target_lqr",
            "engine_selection",
            "engine_provenance",
        },
    )
    if d.get("version", CONTRACT_VERSION) != CONTRACT_VERSION:
        raise _invalid("record.version", "Versão de registro não suportada.")
    problem = OptimalControlProblem.from_dict(d.get("problem"))
    record: dict[str, Any] = {
        "version": CONTRACT_VERSION,
        "problem": problem.to_dict(),
        "requires_recalculation": True,
    }
    if d.get("engine_selection") is not None:
        record["engine_selection"] = validate_engine_selection(d["engine_selection"])
    if d.get("observation") is not None:
        record["observation"] = _observation(problem, d["observation"])
    if not config_only and d.get("result") is not None:
        # Reported convergence and numerical arrays are passive snapshots,
        # not proof of a valid policy. Reopening always requires recalculation.
        record["result"] = _result(problem, d["result"])
    if not config_only and d.get("target_lqr") is not None:
        record["target_lqr"] = passive_terminal_evidence(problem, d["target_lqr"])
    if not config_only and d.get("engine_provenance") is not None:
        record["engine_provenance"] = validate_execution_provenance(d["engine_provenance"])
    if len(strict_json_dumps(record).encode("utf-8")) > MAX_RECORD_BYTES:
        raise ResourceLimitError(
            "Registro de controle ótimo excede o limite. Exporte apenas a configuração.",
            parameters={"field": "result", "max_bytes": MAX_RECORD_BYTES},
        )
    return record


def export_optimal_control_ctrlab(
    record: Any, project: Mapping[str, Any] | None = None, *, config_only: bool = False
) -> bytes:
    """Store under the standard hashed additional-export namespace, without a ZIP migration."""
    return export_ctrlab_bytes(
        with_optimal_control_record(project, record, config_only=config_only)
    )


def with_optimal_control_record(
    project: Mapping[str, Any] | None, record: Any, *, config_only: bool = False
) -> dict[str, Any]:
    normalized = validate_optimal_control_record(record, config_only=config_only)
    # Use compact UTF-8 so the limit matches the stored member, not a prettified variant.
    project_out = dict(project or {})
    exports = project_out.get("exports") or {}
    if not isinstance(exports, Mapping) or MEMBER in exports or "optimal_control.json" in exports:
        raise _invalid("exports", "Os exports não podem substituir o membro de controle ótimo.")
    project_out["exports"] = {
        **exports,
        "optimal_control.json": strict_json_dumps(normalized, sort_keys=True),
    }
    return project_out


def load_optimal_control_ctrlab(source: bytes) -> dict[str, Any]:
    """Use the existing guarded ZIP/hash loader first; never dispatch stored expressions."""
    loaded = load_ctrlab_objects(source)
    return optimal_control_from_artifacts(loaded["artifacts"])


def optimal_control_from_artifacts(artifacts: Mapping[str, Any]) -> dict[str, Any]:
    item = artifacts.get(MEMBER)
    if not isinstance(item, Mapping) or not isinstance(item.get("content"), str):
        raise _invalid("record", "Registro de controle ótimo ausente ou não UTF-8.")
    content = item["content"]
    if len(content.encode("utf-8")) > MAX_RECORD_BYTES:
        raise ResourceLimitError(
            "Registro de controle ótimo excede o limite.",
            parameters={"field": "record", "max_bytes": MAX_RECORD_BYTES},
        )
    return validate_optimal_control_record(_load_document_json(content, context=MEMBER))
