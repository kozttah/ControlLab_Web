"""Conversão de modelos e controladores canônicos para a topologia PathView."""

from __future__ import annotations

import copy
from typing import Any, Literal, Mapping, overload

import numpy as np

from control_lab.core.controllers import (
    DynamicController,
    PDCController,
    StateFeedbackController,
)
from control_lab.core.interconnect import validate_interconnection
from control_lab.core.models import FuzzySystem, StateSpace, TSStateSpace
from control_lab.core.tensors import (
    validate_non_empty_str,
)
from control_lab.diagnostics import (
    ControlLabError,
    Provenance,
    Result,
    SchemaUnsupportedError,
    UnsupportedModelError,
    ValidationError,
    WarningItem,
    build_provenance,
    ensure_json_finite,
)
from control_lab.io.pvm_official import (
    lower_to_official,
)

from ._pvm_common import (
    _TS_PDC_ADAPTER_PROFILE,
    DEFAULT_PVM_TIMESTAMP,
    PATHVIEW_SPEC_VERSION,
    TS_PDC_RUNTIME_PROFILE,
    _build_simulation_settings,
    _coerce_numeric_input,
    _format_np_array_code,
    _parse_saturation_spec,
    _port,
    _resolve_initial_state,
    _resolve_reference_signal_spec,
)
from ._pvm_inspection import (
    validate_pvm_structure,
)
from ._pvm_ts_pdc import (
    _make_ts_pdc_pvm,
)


@overload
def make_pvm(
    plant: Any,
    controller: Any = None,
    scenario: Mapping[str, Any] | None = None,
    target_spec_version: str = "1.0.0",
    *,
    created_at: str | None = None,
    modified_at: str | None = None,
    name: str | None = None,
    return_result: Literal[False] = False,
    raise_on_error: bool = False,
    runtime_profile: str = "official",
) -> dict[str, Any]: ...


@overload
def make_pvm(
    plant: Any,
    controller: Any = None,
    scenario: Mapping[str, Any] | None = None,
    target_spec_version: str = "1.0.0",
    *,
    created_at: str | None = None,
    modified_at: str | None = None,
    name: str | None = None,
    return_result: Literal[True],
    raise_on_error: bool = False,
    runtime_profile: str = "official",
) -> Result: ...


@overload
def make_pvm(
    plant: Any,
    controller: Any = None,
    scenario: Mapping[str, Any] | None = None,
    target_spec_version: str = "1.0.0",
    *,
    created_at: str | None = None,
    modified_at: str | None = None,
    name: str | None = None,
    return_result: bool = False,
    raise_on_error: bool = False,
    runtime_profile: str = "official",
) -> dict[str, Any] | Result: ...


def make_pvm(
    plant: Any,
    controller: Any = None,
    scenario: Mapping[str, Any] | None = None,
    target_spec_version: str = "1.0.0",
    *,
    created_at: str | None = None,
    modified_at: str | None = None,
    name: str | None = None,
    return_result: bool = False,
    raise_on_error: bool = False,
    runtime_profile: str = "official",
) -> dict[str, Any] | Result:
    """Build an official PathView graph, or an explicit internal legacy graph.

    ``runtime_profile="legacy_numeric"`` is a migration/testing facility for the
    passive numerical evaluator, not an external PathView export. The public
    ``export_pvm`` uses the official linear profile by default. Pass
    ``runtime_profile="ts_pdc"`` for the opt-in continuous TS/PDC profile.
    Single-rate discrete
    systems use one shared SampleHold register and explicit component state
    transitions, preserving synchronous updates without an upstream fork.
    """
    prov: Provenance = build_provenance(
        "control_lab.io.make_pvm",
        model_revision=getattr(plant, "revision", None),
        target_spec_version=str(target_spec_version),
    )
    assumptions: dict[str, Any] = {
        "external_pathview_verified": False,
        "validation_gate": "G-0D",
        "validation_scope": "per_file_execution",
        "code_executed": False,
    }
    diagnostics: dict[str, Any] = {
        "external_pathview_verified": False,
        "validation_gate": "G-0D",
        "validation_scope": "per_file_execution",
        "block_registry_version": PATHVIEW_SPEC_VERSION,
    }
    warnings_out: list[WarningItem] = [
        WarningItem(
            code="EXTERNAL_PATHVIEW_NOT_VERIFIED",
            message=(
                "Exportação .pvm gerada para PathView 0.21.0 com registro oficial fixado; "
                "este arquivo ainda requer abertura e execução externa para validar seu cenário específico."
            ),
            details={"external_pathview_verified": False, "gate": "G-0D"},
        )
    ]

    try:
        if not isinstance(target_spec_version, str) or target_spec_version != PATHVIEW_SPEC_VERSION:
            raise SchemaUnsupportedError(
                message=(
                    f"target_spec_version .pvm não suportada: {target_spec_version!r} "
                    f"(suportada: {PATHVIEW_SPEC_VERSION!r})."
                ),
                parameters={"target_spec_version": target_spec_version},
                next_step="Use target_spec_version='1.0.0'.",
            )

        if runtime_profile == TS_PDC_RUNTIME_PROFILE:
            pvm = _make_ts_pdc_pvm(plant, controller, scenario, created_at, modified_at, name)
            if not return_result:
                return pvm
            assumptions["requires_explicit_user_execution"] = True
            meta = pvm["metadata"]
            diagnostics.update(
                runtime_profile=TS_PDC_RUNTIME_PROFILE,
                adapter_profile=_TS_PDC_ADAPTER_PROFILE,
                interconnection_kind="ts_pdc",
                representation_kind=meta["representation_kind"],
                time_domain=meta["time_domain"],
                dt=meta["dt"],
                tracking_mode=meta["tracking_mode"],
                feedback_sign=controller.feedback_sign,
                code_preview=pvm["codeContext"]["code"],
                pathview_target_version="0.21.0",
                pathsim_target_version="0.31.0",
                code_executed=False,
            )
            return Result(
                status="warning",
                data={"pvm": pvm},
                assumptions=assumptions,
                diagnostics=diagnostics,
                provenance=prov,
                warnings=tuple(warnings_out),
                error=None,
            )

        if isinstance(plant, (TSStateSpace, FuzzySystem)) or isinstance(
            controller, (PDCController, FuzzySystem)
        ):
            raise UnsupportedModelError(
                message=(
                    "O perfil padrão .pvm cobre modelos lineares. Para TS/PDC setorial, "
                    "selecione explicitamente runtime_profile='ts_pdc' (ADR-013 / DEC-OPEN-07)."
                ),
                parameters={
                    "plant_type": type(plant).__name__,
                    "controller_type": type(controller).__name__
                    if controller is not None
                    else None,
                    "decision_ref": "DEC-OPEN-07",
                },
                next_step="Use generate_pathsim_script(plant, controller, scenario) como fallback CPython/PathSim.",
            )

        if not isinstance(plant, StateSpace):
            raise UnsupportedModelError(
                message=f"make_pvm suporta StateSpace; recebido {type(plant).__name__}.",
                parameters={"plant_type": type(plant).__name__},
                next_step="Converta TransferFunction via .to_state_space() antes de chamar make_pvm.",
            )

        if controller is not None and not isinstance(
            controller, (StateFeedbackController, DynamicController)
        ):
            raise UnsupportedModelError(
                message=f"Controlador não suportado em make_pvm: {type(controller).__name__}.",
                parameters={"controller_type": type(controller).__name__},
            )

        if scenario is not None and not isinstance(scenario, Mapping):
            raise ValidationError("scenario deve ser um Mapping ou None.")
        sc = ensure_json_finite(dict(scenario), path="$.scenario") if scenario is not None else {}

        wiring = sc.get("wiring")
        if wiring is not None and not isinstance(wiring, Mapping):
            raise ValidationError("scenario['wiring'] deve ser um Mapping.")
        wiring_dict = dict(wiring) if wiring is not None else {}
        if "reference_map" in wiring_dict and wiring_dict["reference_map"] is not None:
            wiring_dict["reference_map"] = _coerce_numeric_input(
                wiring_dict["reference_map"], ndim=2, name="wiring.reference_map"
            )
        if (
            "reference_map" in sc
            and "reference_map" not in wiring_dict
            and sc["reference_map"] is not None
        ):
            wiring_dict["reference_map"] = _coerce_numeric_input(
                sc["reference_map"], ndim=2, name="scenario.reference_map"
            )
        sign_convention = sc.get("sign_convention")
        if sign_convention is not None and not isinstance(sign_convention, str):
            raise ValidationError("scenario['sign_convention'] deve ser string ou None.")

        if controller is not None:
            validate_interconnection(
                plant,
                controller,
                wiring=wiring_dict if wiring_dict else None,
                sign_convention=sign_convention,
                raise_on_error=True,
            )

        if not isinstance(runtime_profile, str) or runtime_profile not in {
            "official",
            "legacy_numeric",
        }:
            raise ValidationError(
                "runtime_profile must be 'official', 'legacy_numeric', or 'ts_pdc'."
            )
        if runtime_profile == "legacy_numeric":
            warnings_out = [
                WarningItem(
                    code="LEGACY_NUMERIC_PVM_ONLY",
                    message="Internal legacy numeric graph only; this graph is NOT compatible with official PathView export.",
                    details={"external_compatible": False, "runtime_profile": "legacy_numeric"},
                )
            ]
            assumptions.update({"runtime_profile": "legacy_numeric", "external_compatible": False})
            diagnostics.update({"runtime_profile": "legacy_numeric", "external_compatible": False})

        n, m, p = plant.n_states, plant.n_inputs, plant.n_outputs
        x_p0 = _resolve_initial_state(sc, n)
        sat_spec = _parse_saturation_spec(sc, m)
        sim_settings = _build_simulation_settings(plant, sc)

        created_ts = validate_non_empty_str(
            created_at if created_at is not None else sc.get("created_at", DEFAULT_PVM_TIMESTAMP),
            field_name="created_at",
        )
        modified_ts = validate_non_empty_str(
            modified_at if modified_at is not None else sc.get("modified_at", created_ts),
            field_name="modified_at",
        )

        nodes: list[dict[str, Any]] = []
        connections: list[dict[str, Any]] = []
        conn_counter = 0

        def _connect(src_id: str, src_port: int, dst_id: str, dst_port: int) -> None:
            nonlocal conn_counter
            conn_counter += 1
            connections.append(
                {
                    "id": f"conn_{conn_counter:03d}",
                    "sourceNodeId": src_id,
                    "sourcePortIndex": int(src_port),
                    "targetNodeId": dst_id,
                    "targetPortIndex": int(dst_port),
                }
            )

        def _make_plant_node(x_pos: float, y_pos: float, *, expose_state: bool) -> dict[str, Any]:
            nid = "plant_ss"
            outs = [_port(nid, "output", 0, "y")]
            if expose_state:
                outs.append(_port(nid, "output", 1, "x"))
            return {
                "id": nid,
                "type": "StateSpace",
                "name": plant.id,
                "position": {"x": float(x_pos), "y": float(y_pos)},
                "inputs": [_port(nid, "input", 0, "u")],
                "outputs": outs,
                "params": {
                    "A": [[float(v) for v in row] for row in plant.A.tolist()],
                    "B": [[float(v) for v in row] for row in plant.B.tolist()],
                    "C": [[float(v) for v in row] for row in plant.C.tolist()],
                    "D": [[float(v) for v in row] for row in plant.D.tolist()],
                    "initial_state": x_p0,
                    "dt": plant.dt,
                    "state_names": list(plant.state_names),
                    "input_names": list(plant.input_names),
                    "output_names": list(plant.output_names),
                    "expose_state": bool(expose_state),
                },
            }

        def _make_scope_node(x_pos: float, y_pos: float) -> dict[str, Any]:
            nid = "scope_y"
            return {
                "id": nid,
                "type": "Scope",
                "name": "OutputScope",
                "position": {"x": float(x_pos), "y": float(y_pos)},
                "inputs": [_port(nid, "input", 0, "y")],
                "outputs": [],
                "params": {
                    "dim": int(p),
                    "channel_names": list(plant.output_names),
                    "units": list(plant.units.get("outputs", [""] * p)),
                },
            }

        def _maybe_insert_saturation(
            upstream_id: str, upstream_port: int, x_pos: float, y_pos: float
        ) -> tuple[str, int]:
            if sat_spec is None:
                return upstream_id, upstream_port
            sat_id = "actuator_sat"
            nodes.append(
                {
                    "id": sat_id,
                    "type": "Saturation",
                    "name": "ActuatorSaturation",
                    "position": {"x": float(x_pos), "y": float(y_pos)},
                    "inputs": [_port(sat_id, "input", 0, "in")],
                    "outputs": [_port(sat_id, "output", 0, "out")],
                    "params": {
                        "enabled": bool(sat_spec["enabled"]),
                        "u_min": list(sat_spec["u_min"]),
                        "u_max": list(sat_spec["u_max"]),
                        "dim": int(m),
                    },
                }
            )
            _connect(upstream_id, upstream_port, sat_id, 0)
            return sat_id, 0

        code_lines = [
            "import numpy as np",
            _format_np_array_code("A_plant", plant.A),
            _format_np_array_code("B_plant", plant.B),
            _format_np_array_code("C_plant", plant.C),
            _format_np_array_code("D_plant", plant.D),
            f"dt_plant = {plant.dt!r}",
            _format_np_array_code("x0_plant", np.asarray(x_p0, dtype=np.float64)),
        ]

        interconnection_kind = "open_loop"
        resolved_sign: str | None = None

        if controller is None:
            default_name = f"ControlLab_OpenLoop_{plant.id}"
            src_id = "src_u"
            ref_spec = _resolve_reference_signal_spec(sc, m, plant.input_names)
            nodes.append(
                {
                    "id": src_id,
                    "type": "Source",
                    "name": "InputSource",
                    "position": {"x": 100.0, "y": 200.0},
                    "inputs": [],
                    "outputs": [_port(src_id, "output", 0, "u_ext")],
                    "params": ref_spec,
                }
            )
            u_src_id, u_src_port = _maybe_insert_saturation(src_id, 0, 340.0, 200.0)
            plant_x = 580.0 if sat_spec is not None else 360.0
            scope_x = 820.0 if sat_spec is not None else 620.0
            expose_x = bool(sc.get("expose_state", False))
            nodes.append(_make_plant_node(plant_x, 200.0, expose_state=expose_x))
            nodes.append(_make_scope_node(scope_x, 200.0))
            _connect(u_src_id, u_src_port, "plant_ss", 0)
            _connect("plant_ss", 0, "scope_y", 0)

        elif isinstance(controller, StateFeedbackController):
            interconnection_kind = "state_feedback"
            resolved_sign = (
                sign_convention if sign_convention is not None else controller.feedback_sign
            )
            default_name = f"ControlLab_LQR_{plant.id}"

            ref_mat = controller.reference_matrix
            ref_names = controller.reference_names
            if ref_mat is None and wiring_dict.get("reference_map") is not None:
                ref_mat = _coerce_numeric_input(
                    wiring_dict["reference_map"], ndim=2, name="reference_map"
                )
            p_ref = int(ref_mat.shape[1]) if ref_mat is not None else m
            src_names = (
                list(ref_names)
                if ref_names is not None
                else (
                    [f"r{i + 1}" for i in range(p_ref)]
                    if ref_mat is not None
                    else list(plant.input_names)
                )
            )
            ref_spec = _resolve_reference_signal_spec(sc, p_ref, src_names)

            src_id = "src_ref"
            nodes.append(
                {
                    "id": src_id,
                    "type": "Source",
                    "name": "ReferenceSource",
                    "position": {"x": 80.0, "y": 200.0},
                    "inputs": [],
                    "outputs": [_port(src_id, "output", 0, "r")],
                    "params": ref_spec,
                }
            )

            ff_src_id, ff_src_port = src_id, 0
            if ref_mat is not None:
                gain_n_id = "gain_N"
                nodes.append(
                    {
                        "id": gain_n_id,
                        "type": "MatrixGain",
                        "name": "Prefilter_N",
                        "position": {"x": 280.0, "y": 200.0},
                        "inputs": [_port(gain_n_id, "input", 0, "r")],
                        "outputs": [_port(gain_n_id, "output", 0, "u_ff")],
                        "params": {
                            "gain": [[float(v) for v in row] for row in ref_mat.tolist()],
                            "shape": [int(ref_mat.shape[0]), int(ref_mat.shape[1])],
                            "role": "prefilter",
                            "label": "N",
                        },
                    }
                )
                _connect(src_id, 0, gain_n_id, 0)
                ff_src_id, ff_src_port = gain_n_id, 0

            adder_id = "sum_feedback"
            fb_sign_char = "-" if resolved_sign == "negative" else "+"
            nodes.append(
                {
                    "id": adder_id,
                    "type": "Adder",
                    "name": f"ControlSum_{resolved_sign}",
                    "position": {"x": 480.0, "y": 200.0},
                    "inputs": [
                        _port(adder_id, "input", 0, "u_ff"),
                        _port(adder_id, "input", 1, "Kx"),
                    ],
                    "outputs": [_port(adder_id, "output", 0, "u_cmd")],
                    "params": {
                        "signs": ["+", fb_sign_char],
                        "feedback_sign": resolved_sign,
                        "dim": int(m),
                    },
                }
            )
            _connect(ff_src_id, ff_src_port, adder_id, 0)

            u_src_id, u_src_port = _maybe_insert_saturation(adder_id, 0, 680.0, 200.0)
            plant_x = 880.0 if sat_spec is not None else 700.0
            scope_x = 1100.0 if sat_spec is not None else 940.0

            # Sempre expor porta 1 = x (indispensável quando C != I ou D != 0)
            nodes.append(_make_plant_node(plant_x, 200.0, expose_state=True))
            nodes.append(_make_scope_node(scope_x, 200.0))
            _connect(u_src_id, u_src_port, "plant_ss", 0)
            _connect("plant_ss", 0, "scope_y", 0)

            gain_k_id = "gain_K"
            nodes.append(
                {
                    "id": gain_k_id,
                    "type": "MatrixGain",
                    "name": "FeedbackGain_K",
                    "position": {"x": 680.0, "y": 420.0},
                    "inputs": [_port(gain_k_id, "input", 0, "x")],
                    "outputs": [_port(gain_k_id, "output", 0, "Kx")],
                    "params": {
                        "gain": [[float(v) for v in row] for row in controller.K.tolist()],
                        "shape": [int(controller.K.shape[0]), int(controller.K.shape[1])],
                        "role": "feedback_gain",
                        "label": "K",
                    },
                }
            )
            _connect("plant_ss", 1, gain_k_id, 0)
            _connect(gain_k_id, 0, adder_id, 1)

            code_lines.append(f"feedback_sign = {resolved_sign!r}")
            code_lines.append(_format_np_array_code("K_feedback", controller.K))
            if ref_mat is not None:
                code_lines.append(_format_np_array_code("N_prefilter", ref_mat))

        else:
            assert isinstance(controller, DynamicController)
            interconnection_kind = "dynamic_controller"
            resolved_sign = (
                sign_convention if sign_convention is not None else controller.feedback_sign
            )
            scheme = wiring_dict.get("scheme") or controller.resolved_scheme
            default_name = f"ControlLab_Dynamic_{scheme}_{plant.id}"

            # Mapear portas do DynamicController exatamente na ordem declarada em controller.ports
            in_ports_spec = controller.ports["inputs"]
            out_ports_spec = controller.ports["outputs"]

            u_out_indices = [idx for idx, pt in enumerate(out_ports_spec) if pt["role"] == "u"]
            if len(u_out_indices) != 1:
                raise UnsupportedModelError(
                    "Exportação .pvm exige exatamente uma porta de saída com role='u' no DynamicController."
                )
            u_port_idx = u_out_indices[0]

            ctrl_id = "ctrl_dynamic"
            ctrl_inputs = [
                _port(ctrl_id, "input", idx, str(pt["name"]))
                for idx, pt in enumerate(in_ports_spec)
            ]
            ctrl_outputs = [
                _port(ctrl_id, "output", idx, str(pt["name"]))
                for idx, pt in enumerate(out_ports_spec)
            ]
            ctrl_params: dict[str, Any] = {
                "Ac": [[float(v) for v in row] for row in controller.Ac.tolist()],
                "Bc": [[float(v) for v in row] for row in controller.Bc.tolist()],
                "Cc": [[float(v) for v in row] for row in controller.Cc.tolist()],
                "Dc": [[float(v) for v in row] for row in controller.Dc.tolist()],
                "initial_state": [float(v) for v in controller.initial_state.tolist()],
                "dt": controller.dt,
                "feedback_sign": resolved_sign,
                "ports": copy.deepcopy(controller.ports),
                "interconnection_scheme": scheme,
                "resolved_scheme": controller.resolved_scheme,
                "state_names": (
                    list(controller.state_names)
                    if controller.state_names is not None
                    else [f"xc{i + 1}" for i in range(controller.n_states)]
                ),
            }

            fb_sign_char = "-" if resolved_sign == "negative" else "+"
            s_val = -1.0 if resolved_sign == "negative" else 1.0

            if scheme in ("output_feedback", "observer_based"):
                y_in_indices = [idx for idx, pt in enumerate(in_ports_spec) if pt["role"] == "y"]
                if len(y_in_indices) != 1:
                    raise UnsupportedModelError(
                        "Exportação .pvm para output_feedback/observer_based exige uma única porta 'y'."
                    )
                y_port_idx = y_in_indices[0]
                ref_spec = _resolve_reference_signal_spec(sc, m, plant.input_names)

                nodes.append(
                    {
                        "id": "src_ref",
                        "type": "Source",
                        "name": "ReferenceSource",
                        "position": {"x": 100.0, "y": 200.0},
                        "inputs": [],
                        "outputs": [_port("src_ref", "output", 0, "r")],
                        "params": ref_spec,
                    }
                )
                nodes.append(
                    {
                        "id": "sum_feedback",
                        "type": "Adder",
                        "name": f"ControlSum_{resolved_sign}",
                        "position": {"x": 320.0, "y": 200.0},
                        "inputs": [
                            _port("sum_feedback", "input", 0, "r"),
                            _port("sum_feedback", "input", 1, "u_ctrl"),
                        ],
                        "outputs": [_port("sum_feedback", "output", 0, "u_cmd")],
                        "params": {
                            "signs": ["+", fb_sign_char],
                            "feedback_sign": resolved_sign,
                            "dim": int(m),
                        },
                    }
                )
                _connect("src_ref", 0, "sum_feedback", 0)
                u_src_id, u_src_port = _maybe_insert_saturation("sum_feedback", 0, 540.0, 200.0)
                plant_x = 760.0 if sat_spec is not None else 560.0
                scope_x = 980.0 if sat_spec is not None else 800.0
                nodes.append(_make_plant_node(plant_x, 200.0, expose_state=False))
                nodes.append(_make_scope_node(scope_x, 200.0))
                nodes.append(
                    {
                        "id": ctrl_id,
                        "type": "DynamicController",
                        "name": controller.id,
                        "position": {"x": 540.0, "y": 420.0},
                        "inputs": ctrl_inputs,
                        "outputs": ctrl_outputs,
                        "params": ctrl_params,
                    }
                )
                _connect(u_src_id, u_src_port, "plant_ss", 0)
                _connect("plant_ss", 0, "scope_y", 0)
                _connect("plant_ss", 0, ctrl_id, y_port_idx)
                _connect(ctrl_id, u_port_idx, "sum_feedback", 1)

            elif scheme == "error_feedback":
                e_in_indices = [
                    idx for idx, pt in enumerate(in_ports_spec) if pt["role"] == "error"
                ]
                if not e_in_indices:
                    e_in_indices = [
                        idx for idx, pt in enumerate(in_ports_spec) if pt["role"] == "y"
                    ]
                if len(e_in_indices) != 1:
                    raise UnsupportedModelError(
                        "Exportação .pvm para error_feedback exige exatamente uma porta de entrada de erro."
                    )
                e_port_idx = e_in_indices[0]
                ref_spec = _resolve_reference_signal_spec(sc, p, plant.output_names)

                nodes.append(
                    {
                        "id": "src_ref",
                        "type": "Source",
                        "name": "ReferenceSource",
                        "position": {"x": 100.0, "y": 200.0},
                        "inputs": [],
                        "outputs": [_port("src_ref", "output", 0, "r")],
                        "params": ref_spec,
                    }
                )
                nodes.append(
                    {
                        "id": "sum_error",
                        "type": "Adder",
                        "name": f"ErrorSum_{resolved_sign}",
                        "position": {"x": 300.0, "y": 200.0},
                        "inputs": [
                            _port("sum_error", "input", 0, "r"),
                            _port("sum_error", "input", 1, "y"),
                        ],
                        "outputs": [_port("sum_error", "output", 0, "e")],
                        "params": {
                            "signs": ["+", fb_sign_char],
                            "feedback_sign": resolved_sign,
                            "dim": int(p),
                        },
                    }
                )
                nodes.append(
                    {
                        "id": ctrl_id,
                        "type": "DynamicController",
                        "name": controller.id,
                        "position": {"x": 520.0, "y": 200.0},
                        "inputs": ctrl_inputs,
                        "outputs": ctrl_outputs,
                        "params": ctrl_params,
                    }
                )
                _connect("src_ref", 0, "sum_error", 0)
                _connect("sum_error", 0, ctrl_id, e_port_idx)
                u_src_id, u_src_port = _maybe_insert_saturation(ctrl_id, u_port_idx, 740.0, 200.0)
                plant_x = 960.0 if sat_spec is not None else 760.0
                scope_x = 1180.0 if sat_spec is not None else 1000.0
                nodes.append(_make_plant_node(plant_x, 200.0, expose_state=False))
                nodes.append(_make_scope_node(scope_x, 200.0))
                _connect(u_src_id, u_src_port, "plant_ss", 0)
                _connect("plant_ss", 0, "scope_y", 0)
                _connect("plant_ss", 0, "sum_error", 1)

            elif scheme == "two_dof":
                y_in_indices = [idx for idx, pt in enumerate(in_ports_spec) if pt["role"] == "y"]
                r_in_indices = [idx for idx, pt in enumerate(in_ports_spec) if pt["role"] == "r"]
                if len(y_in_indices) != 1 or len(r_in_indices) != 1:
                    raise UnsupportedModelError(
                        "Exportação .pvm para two_dof exige exatamente uma porta 'y' e uma porta 'r'."
                    )
                y_port_idx = y_in_indices[0]
                r_port_idx = r_in_indices[0]
                p_ref = int(in_ports_spec[r_port_idx]["size"])
                ref_spec = _resolve_reference_signal_spec(
                    sc, p_ref, [f"r{i + 1}" for i in range(p_ref)]
                )

                nodes.append(
                    {
                        "id": "src_ref",
                        "type": "Source",
                        "name": "ReferenceSource",
                        "position": {"x": 100.0, "y": 200.0},
                        "inputs": [],
                        "outputs": [_port("src_ref", "output", 0, "r")],
                        "params": ref_spec,
                    }
                )
                nodes.append(
                    {
                        "id": ctrl_id,
                        "type": "DynamicController",
                        "name": controller.id,
                        "position": {"x": 340.0, "y": 200.0},
                        "inputs": ctrl_inputs,
                        "outputs": ctrl_outputs,
                        "params": ctrl_params,
                    }
                )
                _connect("src_ref", 0, ctrl_id, r_port_idx)
                u_src_id, u_src_port = _maybe_insert_saturation(ctrl_id, u_port_idx, 560.0, 200.0)
                plant_x = 780.0 if sat_spec is not None else 580.0
                scope_x = 1000.0 if sat_spec is not None else 820.0
                nodes.append(_make_plant_node(plant_x, 200.0, expose_state=False))
                nodes.append(_make_scope_node(scope_x, 200.0))

                sign_mat = s_val * np.eye(p, dtype=np.float64)
                sign_y_id = "gain_feedback_sign_y"
                nodes.append(
                    {
                        "id": sign_y_id,
                        "type": "MatrixGain",
                        "name": f"FeedbackSign_y_{resolved_sign}",
                        "position": {"x": 560.0, "y": 420.0},
                        "inputs": [_port(sign_y_id, "input", 0, "y")],
                        "outputs": [_port(sign_y_id, "output", 0, "y_signed")],
                        "params": {
                            "gain": [[float(v) for v in row] for row in sign_mat.tolist()],
                            "shape": [int(p), int(p)],
                            "role": "feedback_sign",
                            "label": f"{resolved_sign}_I",
                        },
                    }
                )
                _connect(u_src_id, u_src_port, "plant_ss", 0)
                _connect("plant_ss", 0, "scope_y", 0)
                _connect("plant_ss", 0, sign_y_id, 0)
                _connect(sign_y_id, 0, ctrl_id, y_port_idx)
            else:
                raise UnsupportedModelError(
                    f"Esquema de DynamicController não suportado para .pvm: {scheme!r}."
                )

            code_lines.extend(
                [
                    f"feedback_sign = {resolved_sign!r}",
                    f"controller_scheme = {scheme!r}",
                    _format_np_array_code("Ac", controller.Ac),
                    _format_np_array_code("Bc", controller.Bc),
                    _format_np_array_code("Cc", controller.Cc),
                    _format_np_array_code("Dc", controller.Dc),
                    _format_np_array_code("x0_controller", controller.initial_state),
                ]
            )

        if sat_spec is not None:
            code_lines.extend(
                [
                    f"saturation_enabled = {bool(sat_spec['enabled'])!r}",
                    _format_np_array_code("u_min", np.asarray(sat_spec["u_min"], dtype=np.float64)),
                    _format_np_array_code("u_max", np.asarray(sat_spec["u_max"], dtype=np.float64)),
                ]
            )

        resolved_name = validate_non_empty_str(
            name if name is not None else sc.get("name", default_name),
            field_name="name",
        )
        raw_events = sc.get("events", [])
        if not isinstance(raw_events, list):
            raise ValidationError("scenario['events'] deve ser uma lista.")

        pvm_doc: dict[str, Any] = {
            "version": PATHVIEW_SPEC_VERSION,
            "metadata": {
                "created": created_ts,
                "modified": modified_ts,
                "name": resolved_name,
                "generator": "ControlLab Web",
                "spec_version": PATHVIEW_SPEC_VERSION,
                "external_pathview_verified": False,
                "validation_gate": "G-0D",
                "validation_scope": "per_file_execution",
                "interconnection_kind": interconnection_kind,
                "feedback_sign": resolved_sign,
                "plant_ref": {"id": plant.id, "revision": plant.revision},
                "controller_ref": (
                    {"id": controller.id, "revision": controller.revision}
                    if controller is not None
                    else None
                ),
            },
            "graph": {
                "nodes": nodes,
                "connections": connections,
                "annotations": [
                    {
                        "id": "ann_controllab_spec",
                        "text": (
                            f"ControlLab {interconnection_kind} | sign={resolved_sign} | "
                            "external_pathview_verified=False (execução externa deste arquivo não realizada)"
                        ),
                    }
                ],
            },
            "events": copy.deepcopy(raw_events),
            "codeContext": {"code": "\n".join(code_lines) + "\n"},
            "simulationSettings": sim_settings,
        }

        if runtime_profile == "legacy_numeric":
            pvm_doc["metadata"].update(
                {"runtime_profile": "legacy_numeric", "external_compatible": False}
            )
            pvm_doc["graph"]["annotations"][0]["text"] += (
                " | INTERNAL LEGACY NUMERIC ONLY; NOT AN OFFICIAL PATHVIEW EXPORT"
            )
            validated = validate_pvm_structure(pvm_doc, require_known_blocks=False)
        else:
            validated = validate_pvm_structure(
                lower_to_official(pvm_doc), require_known_blocks=True
            )
        diagnostics.update(
            {
                "node_count": len(validated["graph"]["nodes"]),
                "connection_count": len(validated["graph"]["connections"]),
                "interconnection_kind": interconnection_kind,
                "feedback_sign": resolved_sign,
                "saturation_enabled": bool(sat_spec["enabled"]) if sat_spec is not None else False,
            }
        )
        if not return_result:
            return validated

        return Result(
            status="warning",
            data={"pvm": validated},
            assumptions=assumptions,
            diagnostics=diagnostics,
            provenance=prov,
            warnings=tuple(warnings_out),
            error=None,
        )
    except ControlLabError as exc:
        if not return_result or raise_on_error:
            raise
        return Result(
            status="failure",
            data=None,
            assumptions=assumptions,
            diagnostics=diagnostics,
            provenance=prov,
            warnings=tuple(warnings_out),
            error=exc.to_typed_error(),
        )
