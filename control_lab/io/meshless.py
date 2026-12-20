"""Passive, independently versioned persistence for actor/critic projects."""

from __future__ import annotations

import itertools
import json
from collections.abc import Mapping
from typing import Any

from control_lab.core.meshless import VERSION, MeshlessProblem, _digest, _vector
from control_lab.core.optimal_control import _invalid, _list, _object
from control_lab.diagnostics import ResourceLimitError, strict_json_dumps
from control_lab.io._document_json import _load_document_json
from control_lab.io.ctrlab import export_ctrlab_bytes, load_ctrlab_objects
from control_lab.io.optimal_control import MAX_RECORD_BYTES, passive_terminal_evidence

ARTIFACT_PATH = "exports/meshless_control.json"


def _network(
    raw: Any, field: str, inputs: int, outputs: int, hidden_layers: tuple[int, ...]
) -> dict[str, Any]:
    data = _object(raw, field, {"weights", "biases"})
    widths = (inputs, *hidden_layers, outputs)
    shapes = tuple(itertools.pairwise(widths))
    matrices = _list(data.get("weights"), f"{field}.weights", len(shapes))
    vectors = _list(data.get("biases"), f"{field}.biases", len(shapes))
    return {
        "weights": [
            [
                _vector(row, f"{field}.weights[{i}]", b)
                for row in _list(matrix, f"{field}.weights[{i}]", a)
            ]
            for i, (matrix, (a, b)) in enumerate(zip(matrices, shapes, strict=True))
        ],
        "biases": [
            _vector(vec, f"{field}.biases[{i}]", b)
            for i, (vec, (_, b)) in enumerate(zip(vectors, shapes, strict=True))
        ],
    }


def build_critic_snapshot(problem: MeshlessProblem, raw: Any) -> dict[str, Any]:
    """Create the portable identity already understood by actor-only refit."""
    config_hash = problem.critic_config_hash
    if config_hash is None:
        raise _invalid("weights", "Crítico independente exige harmonic_vi.")
    critic = _network(raw, "critic", len(problem.states), 1, problem.critic_hidden_layers)
    return {
        "critic_config_hash": config_hash,
        "critic_weights_hash": _digest(critic),
        "critic": critic,
    }


def validate_refit_critic(problem: MeshlessProblem, raw: Any) -> dict[str, Any]:
    """Bind frozen critic weights to the VI inputs without reusing the old actor."""
    if problem.critic_config_hash is None or not isinstance(raw, Mapping):
        raise _invalid("weights", "O reajuste com crítico congelado exige harmonic_vi.")
    if raw.get("critic_config_hash") != problem.critic_config_hash:
        raise _invalid(
            "weights.critic_config_hash", "Recalcule o crítico para a configuração atual."
        )
    critic = _network(
        raw.get("critic"), "weights.critic", len(problem.states), 1, problem.critic_hidden_layers
    )
    if raw.get("critic_weights_hash") != _digest(critic):
        raise _invalid("weights.critic_weights_hash", "A assinatura do crítico não confere.")
    return critic


def validate_meshless_record(value: Any, *, config_only: bool = False) -> dict[str, Any]:
    from control_lab.core.optimal_rust_contract import (
        validate_engine_selection,
        validate_execution_provenance,
    )

    raw = _object(
        value,
        "record",
        {
            "version",
            "problem",
            "snapshot",
            "diagnostic",
            "target_lqr",
            "engine_selection",
            "engine_provenance",
        },
    )
    if raw.get("version", VERSION) != VERSION:
        raise _invalid("record.version", "Versão de registro sem malha não suportada.")
    problem = MeshlessProblem.from_dict(raw.get("problem"))
    snapshot = None
    diagnostic: dict[str, Any] = {"status": "pending"}
    if not config_only and raw.get("snapshot") is not None:
        s = _object(
            raw["snapshot"],
            "snapshot",
            {
                "synthesis_hash",
                "weights_hash",
                "actor",
                "critic",
                "history",
                "critic_config_hash",
                "critic_weights_hash",
                "vi_history",
            },
        )
        if s.get("synthesis_hash") == problem.synthesis_hash:
            actor = _network(
                s.get("actor"),
                "snapshot.actor",
                len(problem.states),
                len(problem.actions),
                problem.actor_hidden_layers,
            )
            critic = _network(
                s.get("critic"),
                "snapshot.critic",
                len(problem.states),
                1,
                problem.critic_hidden_layers,
            )
            weights_hash = _digest([actor, critic])
            if s.get("weights_hash", weights_hash) != weights_hash:
                raise _invalid("snapshot.weights_hash", "Assinatura dos pesos não confere.")
            history = s.get("history", [])
            if not isinstance(history, (tuple, list)) or len(history) > 512:
                raise _invalid("snapshot.history", "Histórico deve conter até 512 entradas.")
            critic_identity = {}
            if problem.critic_config_hash is not None:
                critic_identity = {
                    "critic_config_hash": problem.critic_config_hash,
                    "critic_weights_hash": _digest(critic),
                }
                if any(s.get(k, v) != v for k, v in critic_identity.items()):
                    raise _invalid("snapshot.critic", "Identidade do crítico incompatível.")
            vi_history = {}
            if "vi_history" in s:
                rows = s["vi_history"]
                if not isinstance(rows, (list, tuple)) or len(rows) > 256:
                    raise _invalid(
                        "snapshot.vi_history", "Histórico VI deve conter até 256 entradas."
                    )
                vi_history["vi_history"] = rows
            snapshot = {
                "synthesis_hash": problem.synthesis_hash,
                "weights_hash": weights_hash,
                "actor": actor,
                "critic": critic,
                "history": history,
                **critic_identity,
                **vi_history,
            }
            if raw.get("diagnostic") is not None:
                d = _object(raw["diagnostic"], "diagnostic", {"battery_hash", "status", "runs"})
                battery_hash = problem.battery_hash(weights_hash)
                if d.get("battery_hash") == battery_hash:
                    status, runs = d.get("status"), d.get("runs", [])
                    if status not in (
                        "pending",
                        "incomplete",
                        "completed_with_issues",
                        "completed_without_issues",
                    ):
                        raise _invalid("diagnostic.status", "Estado do diagnóstico inválido.")
                    count = len(problem.test_battery.initial_states)
                    if not isinstance(runs, (list, tuple)) or len(runs) > count:
                        raise _invalid("diagnostic.runs", "Partidas incompatíveis com a bateria.")
                    causes = {
                        "observation_complete",
                        "arrival_timeout",
                        "domain_exit",
                        "invalid_action",
                        "no_admissible_action",
                        "numerical_failure",
                        "cancelled",
                        "infrastructure_error",
                    }
                    reasons = [
                        run.get("reason") if isinstance(run, Mapping) else None for run in runs
                    ]
                    if any(not isinstance(r, str) or r not in causes for r in reasons):
                        raise _invalid("diagnostic.runs", "Motivo de parada inválido.")
                    if status.startswith("completed"):
                        if len(runs) != count or any(
                            reason in ("cancelled", "infrastructure_error") for reason in reasons
                        ):
                            raise _invalid(
                                "diagnostic.status",
                                "Bateria interrompida ou sem todas as partidas.",
                            )
                        issues = any(
                            reason != "observation_complete" or run.get("uninterrupted") is not True
                            for reason, run in zip(reasons, runs, strict=True)
                        )
                        if issues != (status == "completed_with_issues"):
                            raise _invalid(
                                "diagnostic.status", "Resumo não corresponde às partidas."
                            )
                    diagnostic = {"battery_hash": battery_hash, "status": status, "runs": runs}
    evidence: dict[str, Any] = {}
    if not config_only and snapshot is not None and raw.get("target_lqr") is not None:
        evidence["target_lqr"] = passive_terminal_evidence(problem, raw["target_lqr"])
    if raw.get("engine_selection") is not None:
        evidence["engine_selection"] = validate_engine_selection(raw["engine_selection"])
    if not config_only and raw.get("engine_provenance") is not None:
        evidence["engine_provenance"] = validate_execution_provenance(raw["engine_provenance"])
    try:
        text = strict_json_dumps(
            {
                "version": VERSION,
                "problem": problem.to_dict(),
                "snapshot": snapshot,
                "diagnostic": diagnostic,
                **evidence,
            }
        )
    except (TypeError, ValueError, OverflowError, RecursionError) as exc:
        raise _invalid("record", "Registro deve conter somente JSON finito.") from exc
    if len(text.encode()) > MAX_RECORD_BYTES:
        raise ResourceLimitError("O registro excede o limite; exporte somente a configuração.")
    return json.loads(text)


def export_meshless_ctrlab(
    value: Any, project: Mapping[str, Any] | None = None, *, config_only: bool = False
) -> bytes:
    out = dict(project or {})
    exports = out.get("exports") or {}
    name = ARTIFACT_PATH.removeprefix("exports/")
    if not isinstance(exports, Mapping) or name in exports or ARTIFACT_PATH in exports:
        raise _invalid("exports", "Os exports não podem substituir o registro sem malha.")
    out["exports"] = {
        **exports,
        name: strict_json_dumps(
            validate_meshless_record(value, config_only=config_only), sort_keys=True
        ),
    }
    return export_ctrlab_bytes(out)


def load_meshless_ctrlab(source: bytes) -> dict[str, Any]:
    return meshless_from_artifacts(load_ctrlab_objects(source)["artifacts"])


def meshless_from_artifacts(artifacts: Mapping[str, Any]) -> dict[str, Any]:
    item = artifacts.get(ARTIFACT_PATH)
    if not isinstance(item, Mapping) or not isinstance(item.get("content"), str):
        raise _invalid("record", "Artefato de controle sem malha não encontrado.")
    content = item["content"]
    if len(content.encode()) > MAX_RECORD_BYTES:
        raise ResourceLimitError("Artefato de controle sem malha excede o limite.")
    return validate_meshless_record(_load_document_json(content, context=ARTIFACT_PATH))
