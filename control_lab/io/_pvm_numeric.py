"""Projeção numérica, extração LTI e simulação de grafos PathView validados."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Mapping

import numpy as np
import scipy.integrate

from control_lab.core.models import StateSpace
from control_lab.core.tensors import (
    check_dt_compatible,
    ensure_finite_float64,
    tensor_to_array,
)
from control_lab.diagnostics import (
    ControlLabError,
    DimensionMismatchError,
    HypothesisViolatedError,
    ImportUntrustedCodeError,
    NumericalInconclusiveError,
    Provenance,
    Result,
    UnsupportedModelError,
    ValidationError,
    WarningItem,
    build_provenance,
)
from control_lab.io.pvm_official import (
    restore_numeric_projection,
)
from control_lab.statespace.simulation import simulate_lti

from ._pvm_common import (
    _is_non_neg_int,
    _is_real_number,
)
from ._pvm_inspection import (
    load_pvm,
    validate_pvm_structure,
)


def _ensure_numeric_param(
    val: Any,
    *,
    node_id: str,
    param_name: str,
    ndim: int | None = None,
    shape: tuple[int, ...] | None = None,
) -> np.ndarray:
    if isinstance(val, str):
        raise ImportUntrustedCodeError(
            message=(
                f"Parâmetro {param_name!r} do nó {node_id!r} contém expressão textual não numérica; "
                "execução dinâmica proibida."
            ),
            parameters={"node_id": node_id, "param": param_name},
        )
    if isinstance(val, list):
        for item in val:
            if isinstance(item, str) or (
                isinstance(item, list) and any(isinstance(sub, str) for sub in item)
            ):
                raise ImportUntrustedCodeError(
                    message=(
                        f"Parâmetro {param_name!r} do nó {node_id!r} contém elemento string; "
                        "avaliação via eval é proibida."
                    ),
                    parameters={"node_id": node_id, "param": param_name},
                )
    return ensure_finite_float64(val, ndim=ndim, shape=shape, name=f"{node_id}.{param_name}")


def _coerce_matrix_2d(
    val: Any,
    *,
    node_id: str,
    param_name: str,
    empty_shape: tuple[int, int] | None = None,
) -> np.ndarray:
    if isinstance(val, list) and len(val) == 0 and empty_shape is not None and empty_shape[0] == 0:
        return np.zeros(empty_shape, dtype=np.float64)
    return _ensure_numeric_param(val, node_id=node_id, param_name=param_name, ndim=2)


class _CompiledPVMNetwork:
    """Representação algébrico-dinâmica compilada puramente de graph.nodes/connections."""

    def __init__(self, validated_pvm: dict[str, Any]) -> None:
        validated_pvm = restore_numeric_projection(validated_pvm)
        self.pvm = validated_pvm
        nodes_list: list[dict[str, Any]] = validated_pvm["graph"]["nodes"]
        conns_list: list[dict[str, Any]] = validated_pvm["graph"]["connections"]

        self.nodes_by_id: dict[str, dict[str, Any]] = {str(n["id"]): n for n in nodes_list}
        self.node_order: list[str] = [str(n["id"]) for n in nodes_list]

        # Mapa de chegada: (dst_id, dst_port) -> (src_id, src_port)
        self.incoming: dict[tuple[str, int], tuple[str, int]] = {}
        for c in conns_list:
            self.incoming[(str(c["targetNodeId"]), int(c["targetPortIndex"]))] = (
                str(c["sourceNodeId"]),
                int(c["sourcePortIndex"]),
            )

        self.plant_nodes: list[dict[str, Any]] = []
        self.ctrl_nodes: list[dict[str, Any]] = []
        self.source_nodes: list[dict[str, Any]] = []
        self.scope_nodes: list[dict[str, Any]] = []
        self.sat_nodes: list[dict[str, Any]] = []
        self.parsed_params: dict[str, dict[str, Any]] = {}
        self.port_dims: dict[tuple[str, int], int] = {}

        resolved_dt: float | None = None
        has_dt_owner = False

        for nid in self.node_order:
            node = self.nodes_by_id[nid]
            ntype = str(node["type"])
            params = node["params"]

            if ntype == "Source":
                dim = params.get("dim")
                if not _is_non_neg_int(dim) or int(dim) < 1:
                    raise ValidationError(f"Source {nid!r} requer dim >= 1.")
                d_int = int(dim)
                val_arr = _ensure_numeric_param(
                    params.get("value", [0.0] * d_int),
                    node_id=nid,
                    param_name="value",
                    ndim=1,
                    shape=(d_int,),
                )
                self.parsed_params[nid] = {"dim": d_int, "value": val_arr}
                self.port_dims[(nid, 0)] = d_int
                self.source_nodes.append(node)

            elif ntype == "StateSpace":
                A = _coerce_matrix_2d(params["A"], node_id=nid, param_name="A", empty_shape=(0, 0))
                n_s = A.shape[0]
                if A.shape != (n_s, n_s):
                    raise DimensionMismatchError(
                        f"StateSpace {nid!r}: A deve ser quadrada, recebido {A.shape}."
                    )
                D = _coerce_matrix_2d(params["D"], node_id=nid, param_name="D")
                p_s, m_s = D.shape
                B = _coerce_matrix_2d(
                    params["B"], node_id=nid, param_name="B", empty_shape=(n_s, m_s)
                )
                if B.shape != (n_s, m_s):
                    raise DimensionMismatchError(
                        f"StateSpace {nid!r}: B shape {B.shape} != ({n_s}, {m_s})."
                    )
                C = _coerce_matrix_2d(
                    params["C"], node_id=nid, param_name="C", empty_shape=(p_s, n_s)
                )
                if C.shape != (p_s, n_s):
                    raise DimensionMismatchError(
                        f"StateSpace {nid!r}: C shape {C.shape} != ({p_s}, {n_s})."
                    )
                x0 = _ensure_numeric_param(
                    params.get("initial_state", [0.0] * n_s),
                    node_id=nid,
                    param_name="initial_state",
                    ndim=1,
                    shape=(n_s,),
                )
                dt_n = params.get("dt")
                if not has_dt_owner:
                    resolved_dt = dt_n
                    has_dt_owner = True
                else:
                    check_dt_compatible(resolved_dt, dt_n, label_a="pvm_node", label_b=nid)

                self.parsed_params[nid] = {
                    "A": A,
                    "B": B,
                    "C": C,
                    "D": D,
                    "x0": x0,
                    "dt": dt_n,
                    "n": n_s,
                    "m": m_s,
                    "p": p_s,
                }
                self.port_dims[(nid, 0)] = p_s
                if len(node["outputs"]) >= 2:
                    self.port_dims[(nid, 1)] = n_s
                self.plant_nodes.append(node)

            elif ntype == "DynamicController":
                Ac = _coerce_matrix_2d(
                    params["Ac"], node_id=nid, param_name="Ac", empty_shape=(0, 0)
                )
                nc = Ac.shape[0]
                if Ac.shape != (nc, nc):
                    raise DimensionMismatchError(
                        f"DynamicController {nid!r}: Ac deve ser quadrada."
                    )
                Dc = _coerce_matrix_2d(params["Dc"], node_id=nid, param_name="Dc")
                n_out, n_in = Dc.shape
                Bc = _coerce_matrix_2d(
                    params["Bc"], node_id=nid, param_name="Bc", empty_shape=(nc, n_in)
                )
                if Bc.shape != (nc, n_in):
                    raise DimensionMismatchError(
                        f"DynamicController {nid!r}: Bc shape {Bc.shape} != ({nc}, {n_in})."
                    )
                Cc = _coerce_matrix_2d(
                    params["Cc"], node_id=nid, param_name="Cc", empty_shape=(n_out, nc)
                )
                if Cc.shape != (n_out, nc):
                    raise DimensionMismatchError(
                        f"DynamicController {nid!r}: Cc shape {Cc.shape} != ({n_out}, {nc})."
                    )
                xc0 = _ensure_numeric_param(
                    params.get("initial_state", [0.0] * nc),
                    node_id=nid,
                    param_name="initial_state",
                    ndim=1,
                    shape=(nc,),
                )
                dt_c = params.get("dt")
                if not has_dt_owner:
                    resolved_dt = dt_c
                    has_dt_owner = True
                else:
                    check_dt_compatible(resolved_dt, dt_c, label_a="pvm_node", label_b=nid)

                ports_meta = params.get("ports")
                if not isinstance(ports_meta, Mapping):
                    raise ValidationError(f"DynamicController {nid!r} requer params.ports.")
                in_ports_m = ports_meta.get("inputs", [])
                out_ports_m = ports_meta.get("outputs", [])
                in_sizes = [int(pt["size"]) for pt in in_ports_m]
                out_sizes = [int(pt["size"]) for pt in out_ports_m]
                if sum(in_sizes) != Bc.shape[1]:
                    raise DimensionMismatchError(
                        f"DynamicController {nid!r}: soma das portas de entrada ({sum(in_sizes)}) != Bc.shape[1] ({Bc.shape[1]})."
                    )
                if sum(out_sizes) != Cc.shape[0]:
                    raise DimensionMismatchError(
                        f"DynamicController {nid!r}: soma das portas de saída ({sum(out_sizes)}) != Cc.shape[0] ({Cc.shape[0]})."
                    )
                for p_idx, sz in enumerate(out_sizes):
                    self.port_dims[(nid, p_idx)] = sz

                self.parsed_params[nid] = {
                    "Ac": Ac,
                    "Bc": Bc,
                    "Cc": Cc,
                    "Dc": Dc,
                    "x0": xc0,
                    "dt": dt_c,
                    "nc": nc,
                    "in_sizes": in_sizes,
                    "out_sizes": out_sizes,
                }
                self.ctrl_nodes.append(node)

            elif ntype == "MatrixGain":
                G = _ensure_numeric_param(params["gain"], node_id=nid, param_name="gain", ndim=2)
                self.parsed_params[nid] = {"G": G, "rows": G.shape[0], "cols": G.shape[1]}
                self.port_dims[(nid, 0)] = G.shape[0]

            elif ntype == "Adder":
                signs_raw = params.get("signs")
                if not isinstance(signs_raw, list) or len(signs_raw) < 1:
                    raise ValidationError(f"Adder {nid!r} requer lista não vazia 'signs'.")
                if len(signs_raw) != len(node["inputs"]):
                    raise DimensionMismatchError(
                        f"Adder {nid!r}: len(signs)={len(signs_raw)} difere de len(inputs)={len(node['inputs'])}."
                    )
                sign_vals: list[float] = []
                for s_ch in signs_raw:
                    if s_ch == "+":
                        sign_vals.append(1.0)
                    elif s_ch == "-":
                        sign_vals.append(-1.0)
                    else:
                        raise ValidationError(
                            f"Adder {nid!r}: sinal inválido {s_ch!r} (use '+' ou '-')."
                        )
                self.parsed_params[nid] = {"sign_vals": sign_vals}

            elif ntype == "Saturation":
                enabled = params.get("enabled", True)
                if not isinstance(enabled, bool):
                    raise ValidationError(f"Saturation {nid!r}.enabled deve ser booleano.")
                u_min = _ensure_numeric_param(
                    params["u_min"], node_id=nid, param_name="u_min", ndim=1
                )
                u_max = _ensure_numeric_param(
                    params["u_max"], node_id=nid, param_name="u_max", ndim=1, shape=u_min.shape
                )
                if np.any(u_min > u_max):
                    raise ValidationError(f"Saturation {nid!r}: u_min > u_max.")
                self.parsed_params[nid] = {
                    "enabled": enabled,
                    "u_min": u_min,
                    "u_max": u_max,
                    "dim": int(u_min.shape[0]),
                }
                self.port_dims[(nid, 0)] = int(u_min.shape[0])
                self.sat_nodes.append(node)

            elif ntype == "Scope":
                dim = params.get("dim")
                if not _is_non_neg_int(dim) or int(dim) < 1:
                    raise ValidationError(f"Scope {nid!r} requer dim >= 1.")
                self.parsed_params[nid] = {"dim": int(dim)}
                self.scope_nodes.append(node)

            else:
                raise UnsupportedModelError(
                    f"Tipo de bloco não suportado para avaliação: {ntype!r}."
                )

        # Resolver dimensões de saída de Adders (inferidas de suas entradas)
        changed = True
        while changed:
            changed = False
            for nid in self.node_order:
                node = self.nodes_by_id[nid]
                if node["type"] == "Adder" and (nid, 0) not in self.port_dims:
                    for i_idx in range(len(node["inputs"])):
                        src = self.incoming.get((nid, i_idx))
                        if src is not None and src in self.port_dims:
                            self.port_dims[(nid, 0)] = self.port_dims[src]
                            changed = True
                            break

        for nid in self.node_order:
            node = self.nodes_by_id[nid]
            if node["type"] == "Adder" and (nid, 0) not in self.port_dims:
                raise DimensionMismatchError(
                    f"Não foi possível inferir dimensão do nó Adder {nid!r}."
                )

        # Validar compatibilidade dimensional de todas as portas e conexões
        for nid in self.node_order:
            node = self.nodes_by_id[nid]
            ntype = node["type"]
            pinfo = self.parsed_params[nid]
            expected_in_dims: list[int] = []
            if ntype == "Source":
                expected_in_dims = []
            elif ntype == "StateSpace":
                expected_in_dims = [pinfo["m"]]
            elif ntype == "DynamicController":
                expected_in_dims = list(pinfo["in_sizes"])
            elif ntype == "MatrixGain":
                expected_in_dims = [pinfo["cols"]]
            elif ntype == "Adder":
                expected_in_dims = [self.port_dims[(nid, 0)]] * len(node["inputs"])
            elif ntype == "Saturation":
                expected_in_dims = [pinfo["dim"]]
            elif ntype == "Scope":
                expected_in_dims = [pinfo["dim"]]

            for p_idx, exp_dim in enumerate(expected_in_dims):
                src = self.incoming.get((nid, p_idx))
                if src is None:
                    raise ValidationError(
                        f"Porta de entrada desconectada no grafo PVM: {nid}[{p_idx}]."
                    )
                if src not in self.port_dims:
                    raise DimensionMismatchError(f"Dimensão indefinida na origem {src}.")
                if self.port_dims[src] != exp_dim:
                    raise DimensionMismatchError(
                        message=(
                            f"Incompatibilidade dimensional na conexão {src[0]}:{src[1]} -> {nid}:{p_idx}: "
                            f"{self.port_dims[src]} != {exp_dim}."
                        ),
                        parameters={"source": list(src), "target": [nid, p_idx]},
                    )

        self.dt = resolved_dt
        self.has_enabled_saturation = any(
            self.parsed_params[n["id"]]["enabled"] for n in self.sat_nodes
        )

        # Estado aumentado: [x_plants..., x_ctrls...]
        self.state_slices: dict[str, slice] = {}
        self.n_plant_states = 0
        self.n_ctrl_states = 0
        offset = 0
        for pnode in self.plant_nodes:
            nid = str(pnode["id"])
            ns = self.parsed_params[nid]["n"]
            self.state_slices[nid] = slice(offset, offset + ns)
            offset += ns
            self.n_plant_states += ns
        for cnode in self.ctrl_nodes:
            nid = str(cnode["id"])
            nc = self.parsed_params[nid]["nc"]
            self.state_slices[nid] = slice(offset, offset + nc)
            offset += nc
            self.n_ctrl_states += nc
        self.n_states_total = offset

        # Entradas exógenas (Sources)
        self.source_slices: dict[str, slice] = {}
        r_off = 0
        for snode in self.source_nodes:
            nid = str(snode["id"])
            d_int = self.parsed_params[nid]["dim"]
            self.source_slices[nid] = slice(r_off, r_off + d_int)
            r_off += d_int
        self.n_ref_total = r_off

        # Sinais internos w (todas as portas de saída de todos os nós)
        self.sig_slices: dict[tuple[str, int], slice] = {}
        self.sat_sig_slices: list[
            tuple[str, slice, slice]
        ] = []  # (node_id, w_out_slice, w_in_slice)
        s_off = 0
        for nid in self.node_order:
            node = self.nodes_by_id[nid]
            for p_idx in range(len(node["outputs"])):
                dim = self.port_dims[(nid, p_idx)]
                self.sig_slices[(nid, p_idx)] = slice(s_off, s_off + dim)
                s_off += dim
        self.n_signals = s_off

        # Montar matrizes globais de acoplamento:
        # w_all = L_ww w_all + L_wx x_aug + L_wr r + nl_sat_override
        self.L_ww: np.ndarray = np.zeros((self.n_signals, self.n_signals), dtype=np.float64)
        self.L_wx: np.ndarray = np.zeros((self.n_signals, self.n_states_total), dtype=np.float64)
        self.L_wr: np.ndarray = np.zeros((self.n_signals, self.n_ref_total), dtype=np.float64)
        self.A_state: np.ndarray = np.zeros(
            (self.n_states_total, self.n_states_total), dtype=np.float64
        )
        self.B_sig: np.ndarray = np.zeros((self.n_states_total, self.n_signals), dtype=np.float64)

        for nid in self.node_order:
            node = self.nodes_by_id[nid]
            ntype = node["type"]
            pinfo = self.parsed_params[nid]

            if ntype == "Source":
                ws = self.sig_slices[(nid, 0)]
                rs = self.source_slices[nid]
                self.L_wr[ws, rs] = np.eye(pinfo["dim"], dtype=np.float64)

            elif ntype == "StateSpace":
                xs = self.state_slices[nid]
                u_in_src = self.incoming[(nid, 0)]
                us = self.sig_slices[u_in_src]
                # x_dot / x_next = A x + B u
                if pinfo["n"] > 0:
                    self.A_state[xs, xs] = pinfo["A"]
                    self.B_sig[xs, us] = pinfo["B"]
                # port 0: y = C x + D u
                wy = self.sig_slices[(nid, 0)]
                if pinfo["n"] > 0:
                    self.L_wx[wy, xs] = pinfo["C"]
                self.L_ww[wy, us] = pinfo["D"]
                # port 1 (se existir): x = I x
                if (nid, 1) in self.sig_slices:
                    wx = self.sig_slices[(nid, 1)]
                    if pinfo["n"] > 0:
                        self.L_wx[wx, xs] = np.eye(pinfo["n"], dtype=np.float64)

            elif ntype == "DynamicController":
                xs = self.state_slices[nid]
                Ac, Bc, Cc, Dc = pinfo["Ac"], pinfo["Bc"], pinfo["Cc"], pinfo["Dc"]
                in_col_off = 0
                for p_idx, in_sz in enumerate(pinfo["in_sizes"]):
                    src_sig = self.sig_slices[self.incoming[(nid, p_idx)]]
                    if pinfo["nc"] > 0:
                        self.B_sig[xs, src_sig] += Bc[:, in_col_off : in_col_off + in_sz]
                    in_col_off += in_sz
                if pinfo["nc"] > 0:
                    self.A_state[xs, xs] = Ac

                out_row_off = 0
                for p_idx, out_sz in enumerate(pinfo["out_sizes"]):
                    wo = self.sig_slices[(nid, p_idx)]
                    if pinfo["nc"] > 0:
                        self.L_wx[wo, xs] = Cc[out_row_off : out_row_off + out_sz, :]
                    in_col_off = 0
                    for in_idx, in_sz in enumerate(pinfo["in_sizes"]):
                        src_sig = self.sig_slices[self.incoming[(nid, in_idx)]]
                        self.L_ww[wo, src_sig] += Dc[
                            out_row_off : out_row_off + out_sz,
                            in_col_off : in_col_off + in_sz,
                        ]
                        in_col_off += in_sz
                    out_row_off += out_sz

            elif ntype == "MatrixGain":
                wo = self.sig_slices[(nid, 0)]
                wi = self.sig_slices[self.incoming[(nid, 0)]]
                self.L_ww[wo, wi] = pinfo["G"]

            elif ntype == "Adder":
                wo = self.sig_slices[(nid, 0)]
                dim = self.port_dims[(nid, 0)]
                eye_d = np.eye(dim, dtype=np.float64)
                for p_idx, s_val in enumerate(pinfo["sign_vals"]):
                    wi = self.sig_slices[self.incoming[(nid, p_idx)]]
                    self.L_ww[wo, wi] += s_val * eye_d

            elif ntype == "Saturation":
                wo = self.sig_slices[(nid, 0)]
                wi = self.sig_slices[self.incoming[(nid, 0)]]
                if not pinfo["enabled"]:
                    self.L_ww[wo, wi] = np.eye(pinfo["dim"], dtype=np.float64)
                else:
                    self.sat_sig_slices.append((nid, wo, wi))

        # Saída observada (Scope ou porta y da primeira planta)
        if self.scope_nodes:
            out_chunks = [
                self.sig_slices[self.incoming[(str(sc["id"]), 0)]] for sc in self.scope_nodes
            ]
        elif self.plant_nodes:
            out_chunks = [self.sig_slices[(str(self.plant_nodes[0]["id"]), 0)]]
        else:
            raise ValidationError(
                "Grafo PVM não possui Scope nem StateSpace para observação de saída."
            )

        self.n_outputs_total = sum(sl.stop - sl.start for sl in out_chunks)
        self.C_sig = np.zeros((self.n_outputs_total, self.n_signals), dtype=np.float64)
        y_off = 0
        for sl in out_chunks:
            dim = sl.stop - sl.start
            self.C_sig[y_off : y_off + dim, sl] = np.eye(dim, dtype=np.float64)
            y_off += dim

        # Sinal de entrada de controle u entrando na primeira planta (para retorno diagnóstico)
        if self.plant_nodes:
            first_plant_id = str(self.plant_nodes[0]["id"])
            self.plant_u_slice = self.sig_slices[self.incoming[(first_plant_id, 0)]]
        else:
            self.plant_u_slice = slice(0, 0)

    def default_x0(self) -> np.ndarray:
        if self.n_states_total == 0:
            return np.zeros((0,), dtype=np.float64)
        parts = [self.parsed_params[str(p["id"])]["x0"] for p in self.plant_nodes]
        parts.extend(self.parsed_params[str(c["id"])]["x0"] for c in self.ctrl_nodes)
        return np.concatenate(parts)

    def default_r_constant(self) -> np.ndarray:
        if self.n_ref_total == 0:
            return np.zeros((0,), dtype=np.float64)
        return np.concatenate(
            [self.parsed_params[str(s["id"])]["value"] for s in self.source_nodes]
        )

    def extract_linear_maps(self) -> dict[str, np.ndarray]:
        """Resolve (I - L_ww) w = L_wx x + L_wr r via np.linalg.solve (sem inv)."""
        if self.has_enabled_saturation:
            raise UnsupportedModelError(
                "Grafo .pvm possui bloco Saturation com enabled=True; use simulate_pvm_graph.",
                next_step="Desative a saturação para extração LTI exata ou execute simulate_pvm_graph.",
            )
        M = np.eye(self.n_signals, dtype=np.float64) - self.L_ww
        svals = np.linalg.svd(M, compute_uv=False)
        s_max = float(svals[0]) if svals.size > 0 else 1.0
        s_min = float(svals[-1]) if svals.size > 0 else 1.0
        if not np.all(np.isfinite(svals)) or s_min <= 1e-12 * max(1.0, s_max):
            raise HypothesisViolatedError(
                message=(
                    f"Loop algébrico do grafo .pvm é singular ou mal posto (sigma_min={s_min:.3e})."
                ),
                parameters={"min_singular_value": s_min, "max_singular_value": s_max},
            )
        rhs = np.hstack([self.L_wx, self.L_wr])
        W = np.linalg.solve(M, rhs)
        W_x = W[:, : self.n_states_total]
        W_r = W[:, self.n_states_total :]

        Acl = self.A_state + self.B_sig @ W_x
        Bcl = self.B_sig @ W_r
        Ccl = self.C_sig @ W_x
        Dcl = self.C_sig @ W_r
        return {
            "Acl": Acl,
            "Bcl": Bcl,
            "Ccl": Ccl,
            "Dcl": Dcl,
            "W_x": W_x,
            "W_r": W_r,
        }

    def build_nonlinear_evaluator(
        self,
    ) -> Callable[[np.ndarray, np.ndarray], tuple[np.ndarray, np.ndarray, np.ndarray]]:
        """Constrói avaliador (x_next_or_dot, y, w_all) com blocos Saturation ativos."""
        sat_mask: np.ndarray = np.zeros((self.n_signals,), dtype=bool)
        sat_mins: list[np.ndarray] = []
        sat_maxs: list[np.ndarray] = []
        sat_out_indices: list[int] = []
        sat_in_indices: list[int] = []

        for nid, wo, wi in self.sat_sig_slices:
            sat_mask[wo] = True
            pinfo = self.parsed_params[nid]
            sat_mins.append(pinfo["u_min"])
            sat_maxs.append(pinfo["u_max"])
            sat_out_indices.extend(range(wo.start, wo.stop))
            sat_in_indices.extend(range(wi.start, wi.stop))

        lin_idx = np.where(~sat_mask)[0]
        sat_out_idx = np.asarray(sat_out_indices, dtype=np.int64)
        sat_in_idx = np.asarray(sat_in_indices, dtype=np.int64)
        u_min_all = np.concatenate(sat_mins)
        u_max_all = np.concatenate(sat_maxs)

        M_ll = np.eye(lin_idx.size, dtype=np.float64) - self.L_ww[np.ix_(lin_idx, lin_idx)]
        svals = np.linalg.svd(M_ll, compute_uv=False)
        s_max = float(svals[0]) if svals.size > 0 else 1.0
        s_min = float(svals[-1]) if svals.size > 0 else 1.0
        if not np.all(np.isfinite(svals)) or s_min <= 1e-12 * max(1.0, s_max):
            raise HypothesisViolatedError("Subrede linear do grafo .pvm é singular.")

        rhs = np.hstack(
            [
                self.L_wx[lin_idx, :],
                self.L_wr[lin_idx, :],
                self.L_ww[np.ix_(lin_idx, sat_out_idx)],
            ]
        )
        W_l = np.linalg.solve(M_ll, rhs)
        c1 = self.n_states_total
        c2 = c1 + self.n_ref_total
        W_lx = W_l[:, :c1]
        W_lr = W_l[:, c1:c2]
        W_ls = W_l[:, c2:]

        # Mapear índices de sat_in_idx dentro de lin_idx
        lin_pos_lookup = {int(g_i): l_i for l_i, g_i in enumerate(lin_idx.tolist())}
        if any(int(idx) not in lin_pos_lookup for idx in sat_in_idx.tolist()):
            # Caso raro: saturação ligada diretamente em série com outra saturação
            raise UnsupportedModelError(
                "Saturações em cascata direta sem nó intermediário não suportadas."
            )
        in_pos_in_lin = np.asarray(
            [lin_pos_lookup[int(i)] for i in sat_in_idx.tolist()], dtype=np.int64
        )

        M_x = W_lx[in_pos_in_lin, :]
        M_r = W_lr[in_pos_in_lin, :]
        M_s = W_ls[in_pos_in_lin, :]
        has_sat_algebraic_loop = bool(np.max(np.abs(M_s)) > 1e-14) if M_s.size > 0 else False

        def _solve_sat_loop(u_base: np.ndarray) -> np.ndarray:
            m_sat = u_base.shape[0]
            # 1. Testar solução linear pura (conjunto ativo vazio) antes de iterar
            M_loop = np.eye(m_sat, dtype=np.float64) - M_s
            sv_loop = np.linalg.svd(M_loop, compute_uv=False)
            smax_l = float(sv_loop[0]) if sv_loop.size > 0 else 1.0
            smin_l = float(sv_loop[-1]) if sv_loop.size > 0 else 1.0
            if smin_l > 1e-12 * max(1.0, smax_l):
                w_lin = np.linalg.solve(M_loop, u_base)
                if np.all(w_lin >= u_min_all - 1e-13) and np.all(w_lin <= u_max_all + 1e-13):
                    w_cand = np.clip(w_lin, u_min_all, u_max_all)
                    if (
                        float(
                            np.max(
                                np.abs(
                                    np.clip(u_base + M_s @ w_cand, u_min_all, u_max_all) - w_cand
                                )
                            )
                        )
                        <= 1e-11
                    ):
                        return w_cand

            # 2. Newton semissuave (conjunto ativo exato para sistema afim por partes)
            w_cur = np.clip(u_base, u_min_all, u_max_all)
            seen_masks: set[tuple[int, ...]] = set()
            for _ in range(max(32, 4 * m_sat + 8)):
                z = u_base + M_s @ w_cur
                w_clip = np.clip(z, u_min_all, u_max_all)
                if float(np.max(np.abs(w_clip - w_cur))) <= 1e-12:
                    return w_clip
                mask = tuple(
                    -1 if z[i] <= u_min_all[i] else (1 if z[i] >= u_max_all[i] else 0)
                    for i in range(m_sat)
                )
                if mask in seen_masks:
                    break
                seen_masks.add(mask)
                free_idx = np.asarray([i for i, mk in enumerate(mask) if mk == 0], dtype=np.int64)
                w_next = np.where(
                    np.asarray(mask) < 0,
                    u_min_all,
                    np.where(np.asarray(mask) > 0, u_max_all, 0.0),
                )
                if free_idx.size > 0:
                    fixed_idx = np.asarray(
                        [i for i, mk in enumerate(mask) if mk != 0], dtype=np.int64
                    )
                    rhs_f = u_base[free_idx]
                    if fixed_idx.size > 0:
                        rhs_f = rhs_f + M_s[np.ix_(free_idx, fixed_idx)] @ w_next[fixed_idx]
                    J_ff = np.eye(free_idx.size, dtype=np.float64) - M_s[np.ix_(free_idx, free_idx)]
                    sv_ff = np.linalg.svd(J_ff, compute_uv=False)
                    if sv_ff.size == 0 or float(sv_ff[-1]) <= 1e-12 * max(1.0, float(sv_ff[0])):
                        break
                    w_next[free_idx] = np.linalg.solve(J_ff, rhs_f)
                w_cur = w_next
                z_chk = u_base + M_s @ w_cur
                if float(np.max(np.abs(np.clip(z_chk, u_min_all, u_max_all) - w_cur))) <= 1e-12:
                    return np.clip(z_chk, u_min_all, u_max_all)

            # 3. Fallback de ponto fixo (Picard puro quando contrativo, amortecido apenas se oscilar)
            w_pf = np.clip(u_base, u_min_all, u_max_all)
            prev_diff = float("inf")
            alpha = 1.0
            for it in range(500):
                w_raw = np.clip(u_base + M_s @ w_pf, u_min_all, u_max_all)
                diff = float(np.max(np.abs(w_raw - w_pf)))
                if diff <= 1e-11:
                    return w_raw
                if it > 0 and diff > 1.05 * prev_diff:
                    alpha = max(0.2, 0.5 * alpha)
                prev_diff = diff
                w_pf = (1.0 - alpha) * w_pf + alpha * w_raw

            raise NumericalInconclusiveError(
                "Loop algébrico com saturação não convergiu na avaliação do grafo .pvm."
            )

        def _eval(
            x_vec: np.ndarray, r_vec: np.ndarray
        ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
            u_base = M_x @ x_vec + M_r @ r_vec
            if not has_sat_algebraic_loop:
                w_sat = np.clip(u_base, u_min_all, u_max_all)
            else:
                w_sat = _solve_sat_loop(u_base)

            w_lin = W_lx @ x_vec + W_lr @ r_vec + W_ls @ w_sat
            w_all: np.ndarray = np.zeros((self.n_signals,), dtype=np.float64)
            w_all[lin_idx] = w_lin
            w_all[sat_out_idx] = w_sat
            x_rhs = self.A_state @ x_vec + self.B_sig @ w_all
            y_out = self.C_sig @ w_all
            return x_rhs, y_out, w_all

        return _eval


def extract_lti_from_pvm(pvm: Mapping[str, Any] | str | bytes | Path) -> StateSpace:
    """Reconstrói StateSpace linear de malha fechada exclusivamente a partir do grafo .pvm."""
    pvm_dict = load_pvm(pvm) if not isinstance(pvm, Mapping) else validate_pvm_structure(pvm)
    compiled = _CompiledPVMNetwork(pvm_dict)
    maps = compiled.extract_linear_maps()

    state_names: list[str] = []
    for pnode in compiled.plant_nodes:
        snames = pnode["params"].get("state_names")
        if (
            isinstance(snames, list)
            and len(snames) == compiled.parsed_params[str(pnode["id"])]["n"]
        ):
            state_names.extend(str(s) for s in snames)
        else:
            state_names.extend(
                f"xp{i + 1}" for i in range(compiled.parsed_params[str(pnode["id"])]["n"])
            )
    for cnode in compiled.ctrl_nodes:
        snames = cnode["params"].get("state_names")
        if (
            isinstance(snames, list)
            and len(snames) == compiled.parsed_params[str(cnode["id"])]["nc"]
        ):
            state_names.extend(str(s) for s in snames)
        else:
            state_names.extend(
                f"xc{i + 1}" for i in range(compiled.parsed_params[str(cnode["id"])]["nc"])
            )

    in_names: list[str] = []
    for snode in compiled.source_nodes:
        cnames = snode["params"].get("channel_names")
        d_int = compiled.parsed_params[str(snode["id"])]["dim"]
        if isinstance(cnames, list) and len(cnames) == d_int:
            in_names.extend(str(c) for c in cnames)
        else:
            in_names.extend(f"r{i + 1}" for i in range(d_int))

    out_names: list[str] = []
    if compiled.scope_nodes:
        for sc in compiled.scope_nodes:
            cnames = sc["params"].get("channel_names")
            d_int = compiled.parsed_params[str(sc["id"])]["dim"]
            if isinstance(cnames, list) and len(cnames) == d_int:
                out_names.extend(str(c) for c in cnames)
            else:
                out_names.extend(f"y{i + 1}" for i in range(d_int))
    elif compiled.plant_nodes:
        p0 = compiled.plant_nodes[0]
        p_dim = compiled.parsed_params[str(p0["id"])]["p"]
        out_names.extend(
            str(c) for c in p0["params"].get("output_names", [f"y{i + 1}" for i in range(p_dim)])
        )

    return StateSpace(
        A=maps["Acl"],
        B=maps["Bcl"],
        C=maps["Ccl"],
        D=maps["Dcl"],
        dt=compiled.dt,
        state_names=state_names,
        input_names=in_names,
        output_names=out_names,
        provenance={"source": "pvm_graph_extractor", "code_executed": False},
    )


def simulate_pvm_graph(
    pvm: Mapping[str, Any] | str | bytes | Path,
    t: Any,
    r: Any = None,
    x0: Any = None,
    *,
    method: str = "auto",
    rtol: float = 1e-9,
    atol: float = 1e-12,
    raise_on_error: bool = False,
) -> Result:
    """Simula grafo `.pvm` reconstruindo equações puramente da topologia e `params` (sem exec/eval)."""
    prov: Provenance = build_provenance("control_lab.io.simulate_pvm_graph")
    assumptions: dict[str, Any] = {
        "code_executed": False,
        "structural_graph_evaluation": True,
    }
    diagnostics: dict[str, Any] = {"code_executed": False}
    warnings_out: list[WarningItem] = []

    try:
        pvm_dict = load_pvm(pvm) if not isinstance(pvm, Mapping) else validate_pvm_structure(pvm)
        if pvm_dict["codeContext"]["code"].strip():
            warnings_out.append(
                WarningItem(
                    code="UNTRUSTED_CODE_CONTEXT_IGNORED",
                    message="simulate_pvm_graph ignorou codeContext.code e reconstruiu apenas de graph.nodes/connections.",
                    details={"code_executed": False},
                )
            )

        compiled = _CompiledPVMNetwork(pvm_dict)
        t_arr = ensure_finite_float64(t, ndim=1, name="t")
        N = t_arr.shape[0]
        if N < 1:
            raise ValidationError("Vetor de tempo t deve ter ao menos 1 amostra.")
        if N >= 2 and not np.all(np.diff(t_arr) > 0.0):
            raise ValidationError("Vetor de tempo t deve ser estritamente crescente.")

        # Resolver estado inicial x0
        if x0 is None:
            x0_full = compiled.default_x0()
        else:
            x0_arr = ensure_finite_float64(x0, name="x0")
            if x0_arr.ndim == 2 and 1 in x0_arr.shape:
                x0_arr = x0_arr.ravel()
            elif x0_arr.ndim != 1:
                raise DimensionMismatchError(f"x0 deve ser 1D, recebido shape={x0_arr.shape}.")
            if x0_arr.shape[0] == compiled.n_states_total:
                x0_full = x0_arr
            elif compiled.n_ctrl_states > 0 and x0_arr.shape[0] == compiled.n_plant_states:
                ctrl_x0 = np.concatenate(
                    [compiled.parsed_params[str(c["id"])]["x0"] for c in compiled.ctrl_nodes]
                )
                x0_full = np.concatenate([x0_arr, ctrl_x0])
            else:
                raise DimensionMismatchError(
                    f"x0 tem dimensão {x0_arr.shape[0]}, esperado {compiled.n_states_total} "
                    f"(ou {compiled.n_plant_states} para estados da planta)."
                )

        # Resolver sinal de referência r
        m_ref = compiled.n_ref_total
        r_callable: Callable[[float], Any] | None = None
        if r is None:
            r_const = compiled.default_r_constant()
            r_arr = np.tile(r_const, (N, 1))
        elif callable(r):
            if compiled.dt is not None:
                raise ValidationError("Entrada r callable só é suportada em sistema contínuo.")
            r_fn = r
            r_callable = r

            def _eval_r(tau: float) -> np.ndarray:
                raw_r = r_fn(float(tau))
                if m_ref == 1 and _is_real_number(raw_r):
                    return np.array([float(raw_r)], dtype=np.float64)
                arr_r = ensure_finite_float64(raw_r, name="r(t)")
                if arr_r.ndim == 0 and m_ref == 1:
                    return arr_r.reshape((1,))
                if arr_r.ndim == 2 and arr_r.shape in ((m_ref, 1), (1, m_ref)):
                    return arr_r.reshape((m_ref,))
                if arr_r.ndim == 1 and arr_r.shape == (m_ref,):
                    return arr_r
                raise DimensionMismatchError(
                    f"r({tau}) retornou shape inválido {arr_r.shape}, esperado ({m_ref},)."
                )

            r_arr = np.vstack([_eval_r(float(tk)) for tk in t_arr])
        else:
            r_raw = ensure_finite_float64(r, name="r")
            if r_raw.ndim == 1:
                if m_ref != 1:
                    raise DimensionMismatchError(
                        f"Entrada r 1D exige m_ref=1, grafo possui {m_ref}."
                    )
                if r_raw.shape[0] != N:
                    raise DimensionMismatchError(f"len(r)={r_raw.shape[0]} difere de len(t)={N}.")
                r_arr = r_raw.reshape((N, 1))
            elif r_raw.ndim == 2:
                if r_raw.shape != (N, m_ref):
                    raise DimensionMismatchError(
                        f"r tem shape {r_raw.shape}, esperado ({N}, {m_ref})."
                    )
                r_arr = r_raw
            else:
                raise DimensionMismatchError(f"r deve ser 1D ou 2D, recebido {r_raw.ndim}D.")

        if not compiled.has_enabled_saturation:
            maps = compiled.extract_linear_maps()
            cl_ss = extract_lti_from_pvm(pvm_dict)
            sim_res = simulate_lti(
                cl_ss,
                t_arr,
                u=r_callable if r_callable is not None else r_arr,
                x0=x0_full,
                method=method,
                rtol=rtol,
                atol=atol,
                raise_on_error=True,
            )
            assert sim_res.data is not None
            x_traj = tensor_to_array(sim_res.data["x"], dtype="float64")
            y_traj = tensor_to_array(sim_res.data["y"], dtype="float64")
            W_x_u = maps["W_x"][compiled.plant_u_slice, :]
            W_r_u = maps["W_r"][compiled.plant_u_slice, :]
            u_traj = (x_traj @ W_x_u.T) + (r_arr @ W_r_u.T)
            used_method = f"pvm_linear.{sim_res.diagnostics['method_used']}"
        else:
            eval_fn = compiled.build_nonlinear_evaluator()
            n_tot = compiled.n_states_total
            x_traj = np.zeros((N, n_tot), dtype=np.float64)
            if n_tot > 0:
                x_traj[0, :] = x0_full
            y_traj = np.zeros((N, compiled.n_outputs_total), dtype=np.float64)
            m_u = compiled.plant_u_slice.stop - compiled.plant_u_slice.start
            u_traj = np.zeros((N, m_u), dtype=np.float64)

            if not isinstance(method, str) or not method.strip():
                raise ValidationError(f"method inválido em simulate_pvm_graph: {method!r}.")
            method_norm = method.strip().lower()

            if compiled.dt is not None:
                if method_norm not in ("auto", "discrete", "recurrence"):
                    raise UnsupportedModelError(
                        message=f"Método {method!r} não suportado para simulação discreta com saturação.",
                        parameters={"method": method, "dt": compiled.dt},
                    )
                if N >= 2:
                    diffs = np.diff(t_arr)
                    if not np.allclose(diffs, compiled.dt, rtol=1e-6, atol=1e-12):
                        raise HypothesisViolatedError(
                            f"Espaçamento de t incompatível com dt={compiled.dt} do grafo .pvm."
                        )
                used_method = "pvm_nonlinear_discrete_saturation"
                for k in range(N):
                    x_next, y_k, w_k = eval_fn(x_traj[k, :], r_arr[k, :])
                    y_traj[k, :] = y_k
                    u_traj[k, :] = w_k[compiled.plant_u_slice]
                    if k < N - 1 and n_tot > 0:
                        if not np.all(np.isfinite(x_next)) or float(np.max(np.abs(x_next))) > 1e150:
                            raise NumericalInconclusiveError(
                                "Divergência numérica na simulação discreta com saturação."
                            )
                        x_traj[k + 1, :] = x_next
            else:
                if method_norm in ("expm", "zoh", "foh"):
                    raise UnsupportedModelError(
                        message=(
                            f"Método linear {method!r} não é aplicável em grafo .pvm com saturação ativa; "
                            "use 'auto', 'solve_ivp', 'rk45', 'dop853', 'radau' ou 'bdf'."
                        ),
                        parameters={"method": method, "saturation_enabled": True},
                    )
                ivp_map = {
                    "auto": "RK45",
                    "solve_ivp": "RK45",
                    "ivp": "RK45",
                    "rk45": "RK45",
                    "dop853": "DOP853",
                    "radau": "Radau",
                    "bdf": "BDF",
                }
                if method_norm not in ivp_map:
                    raise ValidationError(
                        f"method inválido em simulate_pvm_graph: {method!r}. "
                        "Use 'auto', 'solve_ivp', 'rk45', 'dop853', 'radau' ou 'bdf'."
                    )
                resolved_ivp = ivp_map[method_norm]
                used_method = f"pvm_nonlinear_saturation.{resolved_ivp}"

                def _interp_r(tau: float) -> np.ndarray:
                    if tau <= t_arr[0]:
                        return r_arr[0]
                    if tau >= t_arr[-1]:
                        return r_arr[-1]
                    idx = int(np.searchsorted(t_arr, tau, side="right")) - 1
                    idx = max(0, min(idx, N - 2))
                    alpha = (tau - float(t_arr[idx])) / (float(t_arr[idx + 1]) - float(t_arr[idx]))
                    return (1.0 - alpha) * r_arr[idx] + alpha * r_arr[idx + 1]

                if n_tot > 0 and N >= 2:

                    def _rhs(tau: float, x_vec: np.ndarray) -> np.ndarray:
                        r_t = _eval_r(tau) if r_callable is not None else _interp_r(float(tau))
                        x_dot, _, _ = eval_fn(x_vec, r_t)
                        return x_dot

                    sol = scipy.integrate.solve_ivp(
                        _rhs,
                        (float(t_arr[0]), float(t_arr[-1])),
                        x0_full,
                        method=resolved_ivp,
                        t_eval=t_arr,
                        rtol=float(rtol),
                        atol=float(atol),
                    )
                    if (
                        not sol.success
                        or sol.y.shape != (n_tot, N)
                        or not np.all(np.isfinite(sol.y))
                    ):
                        raise NumericalInconclusiveError(
                            f"Integrador {resolved_ivp} falhou na simulação não linear .pvm: {sol.message}"
                        )
                    x_traj = np.array(sol.y.T, dtype=np.float64)

                for k in range(N):
                    _, y_k, w_k = eval_fn(x_traj[k, :], r_arr[k, :])
                    y_traj[k, :] = y_k
                    u_traj[k, :] = w_k[compiled.plant_u_slice]

        x_plant = x_traj[:, : compiled.n_plant_states]
        x_ctrl = x_traj[:, compiled.n_plant_states :]
        assumptions.update(
            {
                "domain": "continuous" if compiled.dt is None else "discrete",
                "dt": compiled.dt,
                "saturation_enabled": compiled.has_enabled_saturation,
            }
        )
        diagnostics.update(
            {
                "method_used": used_method,
                "saturation_enabled": compiled.has_enabled_saturation,
                "n_samples": N,
                "n_plant_states": compiled.n_plant_states,
                "n_controller_states": compiled.n_ctrl_states,
                "n_total_states": compiled.n_states_total,
            }
        )
        return Result(
            status="warning" if warnings_out else "success",
            data={
                "t": t_arr,
                "x": x_traj,
                "x_plant": x_plant,
                "x_controller": x_ctrl,
                "u": u_traj,
                "r": r_arr,
                "y": y_traj,
                "dt": compiled.dt,
            },
            assumptions=assumptions,
            diagnostics=diagnostics,
            provenance=build_provenance(
                f"control_lab.io.simulate_pvm_graph.{used_method}",
                tolerances={"rtol": float(rtol), "atol": float(atol)},
            ),
            warnings=tuple(warnings_out),
            error=None,
        )
    except ControlLabError as exc:
        if raise_on_error:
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
