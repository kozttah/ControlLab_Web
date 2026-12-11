"""Inspeção e importação passiva de documentos PathView, sem execução de código."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping, Sequence

from control_lab.core.tensors import (
    validate_non_empty_str,
)
from control_lab.diagnostics import (
    ControlLabError,
    Provenance,
    ResourceLimitError,
    Result,
    SchemaUnsupportedError,
    UnsupportedModelError,
    ValidationError,
    WarningItem,
    build_provenance,
    ensure_json_finite,
    strict_json_loads,
)

from ._pvm_common import (
    _NUMERIC_PARAM_KEYS,
    _PVM_ROOT_KEYS,
    _SIM_SETTINGS_REQUIRED_KEYS,
    DEFAULT_MAX_PVM_BYTES,
    PATHVIEW_BLOCK_REGISTRY,
    PATHVIEW_SPEC_VERSION,
    _is_non_neg_int,
    _is_real_number,
)


def _safe_strict_json_loads(
    raw: str | bytes | bytearray | memoryview, *, context: str = ".pvm"
) -> Any:
    if isinstance(raw, (bytes, bytearray, memoryview)):
        try:
            text = bytes(raw).decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValidationError(
                message=f"Conteúdo {context} não é UTF-8 válido: {exc}",
                parameters={"context": context},
            ) from exc
        return strict_json_loads(text)
    return strict_json_loads(raw)


def validate_pvm_structure(
    pvm: Mapping[str, Any],
    *,
    require_known_blocks: bool = False,
) -> dict[str, Any]:
    """Valida passivamente estrutura .pvm v1.0.0 contra pvm.schema.json e invariantes de grafo."""
    if not isinstance(pvm, Mapping):
        raise ValidationError("PVM deve ser um objeto JSON (Mapping).")

    clean = ensure_json_finite(dict(pvm), path="$")

    if "version" not in clean:
        raise ValidationError("Campo obrigatório ausente em PVM: 'version'.")
    version = clean["version"]
    if not isinstance(version, str):
        raise ValidationError("PVM.version deve ser string.")
    if version != PATHVIEW_SPEC_VERSION:
        raise SchemaUnsupportedError(
            message=f"Versão .pvm não suportada: {version!r} (suportada: {PATHVIEW_SPEC_VERSION!r}).",
            parameters={"version": version, "supported_version": PATHVIEW_SPEC_VERSION},
            next_step="Forneça um arquivo .pvm v1.0.0 compatível.",
        )

    keys = set(clean.keys())
    extra = keys - _PVM_ROOT_KEYS
    if extra:
        raise ValidationError(f"Campos extras proibidos na raiz do PVM: {sorted(extra)}")
    missing = _PVM_ROOT_KEYS - keys
    if missing:
        raise ValidationError(f"Campos obrigatórios ausentes na raiz do PVM: {sorted(missing)}")

    # metadata
    meta = clean["metadata"]
    if not isinstance(meta, Mapping):
        raise ValidationError("PVM.metadata deve ser objeto JSON.")
    for req_m in ("created", "modified", "name"):
        if req_m not in meta or not isinstance(meta[req_m], str) or not meta[req_m]:
            raise ValidationError(f"PVM.metadata.{req_m} deve ser string não vazia.")

    # events
    if not isinstance(clean["events"], list):
        raise ValidationError("PVM.events deve ser lista.")

    # codeContext (validação estrutural passiva: JAMAIS executa)
    cc = clean["codeContext"]
    if not isinstance(cc, Mapping) or "code" not in cc or not isinstance(cc["code"], str):
        raise ValidationError("PVM.codeContext deve conter campo string 'code'.")

    # simulationSettings
    sim = clean["simulationSettings"]
    if not isinstance(sim, Mapping):
        raise ValidationError("PVM.simulationSettings deve ser objeto JSON.")
    missing_sim = _SIM_SETTINGS_REQUIRED_KEYS - set(sim.keys())
    if missing_sim:
        raise ValidationError(
            f"Campos obrigatórios ausentes em PVM.simulationSettings: {sorted(missing_sim)}"
        )
    for str_or_num_key in ("duration", "dt", "atol", "rtol", "ftol", "dt_min", "dt_max"):
        v = sim[str_or_num_key]
        if isinstance(v, bool) or not isinstance(v, (str, int, float)):
            raise ValidationError(
                f"PVM.simulationSettings.{str_or_num_key} deve ser string ou número."
            )
    if not isinstance(sim["solver"], str) or not sim["solver"]:
        raise ValidationError("PVM.simulationSettings.solver deve ser string não vazia.")
    if not isinstance(sim["adaptive"], bool) or not isinstance(sim["plotResults"], bool):
        raise ValidationError("PVM.simulationSettings adaptive e plotResults devem ser booleanos.")
    if not _is_non_neg_int(sim["ghostTraces"]):
        raise ValidationError("PVM.simulationSettings.ghostTraces deve ser inteiro >= 0.")

    # graph
    graph = clean["graph"]
    if not isinstance(graph, Mapping) or "nodes" not in graph or "connections" not in graph:
        raise ValidationError("PVM.graph deve conter 'nodes' e 'connections'.")
    if not isinstance(graph["nodes"], list) or not isinstance(graph["connections"], list):
        raise ValidationError("PVM.graph.nodes e PVM.graph.connections devem ser listas.")
    if "annotations" in graph and not isinstance(graph["annotations"], list):
        raise ValidationError("PVM.graph.annotations deve ser uma lista.")

    node_map: dict[str, dict[str, Any]] = {}
    seen_positions: set[tuple[float, float]] = set()
    known_blocks = set(PATHVIEW_BLOCK_REGISTRY["blocks"].keys())

    for n_idx, node in enumerate(graph["nodes"]):
        if not isinstance(node, Mapping):
            raise ValidationError(f"graph.nodes[{n_idx}] deve ser objeto JSON.")
        for req_n in ("id", "type", "name", "position", "inputs", "outputs", "params"):
            if req_n not in node:
                raise ValidationError(
                    f"Campo obrigatório ausente em graph.nodes[{n_idx}]: {req_n!r}"
                )
        nid = validate_non_empty_str(node["id"], field_name=f"graph.nodes[{n_idx}].id")
        if nid in node_map:
            raise ValidationError(
                message=f"ID de nó duplicado em PVM: {nid!r}.",
                parameters={"node_id": nid},
            )
        ntype = validate_non_empty_str(node["type"], field_name=f"graph.nodes[{n_idx}].type")
        validate_non_empty_str(node["name"], field_name=f"graph.nodes[{n_idx}].name")
        if require_known_blocks and ntype not in known_blocks:
            raise UnsupportedModelError(
                f"Tipo de bloco desconhecido no registro PathView v{PATHVIEW_SPEC_VERSION}: {ntype!r}."
            )

        pos = node["position"]
        if not isinstance(pos, Mapping) or "x" not in pos or "y" not in pos:
            raise ValidationError(f"graph.nodes[{n_idx}].position requer 'x' e 'y'.")
        if not _is_real_number(pos["x"]) or not _is_real_number(pos["y"]):
            raise ValidationError(
                f"Posição do nó {nid!r} deve conter coordenadas numéricas finitas."
            )
        pos_pair = (float(pos["x"]), float(pos["y"]))
        if pos_pair in seen_positions:
            raise ValidationError(
                message=f"Sobreposição visual detectada: múltiplos nós na posição {pos_pair}.",
                parameters={"node_id": nid, "position": list(pos_pair)},
            )
        seen_positions.add(pos_pair)

        if not isinstance(node["params"], Mapping):
            raise ValidationError(f"graph.nodes[{n_idx}].params deve ser objeto JSON.")

        for dir_key, expected_dir in (("inputs", "input"), ("outputs", "output")):
            ports = node[dir_key]
            if not isinstance(ports, list):
                raise ValidationError(f"graph.nodes[{n_idx}].{dir_key} deve ser lista.")
            for p_idx, port in enumerate(ports):
                if not isinstance(port, Mapping):
                    raise ValidationError(f"Porta {nid}.{dir_key}[{p_idx}] deve ser objeto JSON.")
                for req_p in ("nodeId", "direction", "index"):
                    if req_p not in port:
                        raise ValidationError(
                            f"Campo obrigatório ausente em porta {nid}.{dir_key}[{p_idx}]: {req_p!r}"
                        )
                if port["nodeId"] != nid:
                    raise ValidationError(
                        f"Porta {nid}.{dir_key}[{p_idx}] tem nodeId={port['nodeId']!r} divergente de {nid!r}."
                    )
                if port["direction"] != expected_dir:
                    raise ValidationError(
                        f"Porta {nid}.{dir_key}[{p_idx}] tem direction={port['direction']!r}, esperado {expected_dir!r}."
                    )
                if not _is_non_neg_int(port["index"]) or int(port["index"]) != p_idx:
                    raise ValidationError(
                        f"Porta {nid}.{dir_key}[{p_idx}] deve ter index contíguo {p_idx}, recebido {port['index']!r}."
                    )
                if "name" in port and not isinstance(port["name"], str):
                    raise ValidationError(f"Porta {nid}.{dir_key}[{p_idx}].name deve ser string.")

        node_map[nid] = dict(node)

    seen_conn_ids: set[str] = set()
    seen_target_ports: set[tuple[str, int]] = set()
    for c_idx, conn in enumerate(graph["connections"]):
        if not isinstance(conn, Mapping):
            raise ValidationError(f"graph.connections[{c_idx}] deve ser objeto JSON.")
        for req_c in ("sourceNodeId", "sourcePortIndex", "targetNodeId", "targetPortIndex"):
            if req_c not in conn:
                raise ValidationError(
                    f"Campo obrigatório ausente em graph.connections[{c_idx}]: {req_c!r}"
                )
        if "id" in conn:
            if not isinstance(conn["id"], str) or not conn["id"].strip():
                raise ValidationError(
                    f"graph.connections[{c_idx}].id deve ser string não vazia quando presente, recebido {conn['id']!r}."
                )
            cid = conn["id"]
            if cid in seen_conn_ids:
                raise ValidationError(f"ID de conexão duplicado em PVM: {cid!r}")
            seen_conn_ids.add(cid)

        src_id = conn["sourceNodeId"]
        dst_id = conn["targetNodeId"]
        src_port = conn["sourcePortIndex"]
        dst_port = conn["targetPortIndex"]

        if not isinstance(src_id, str) or src_id not in node_map:
            raise ValidationError(
                f"Conexão [{c_idx}] referencia sourceNodeId inexistente: {src_id!r}."
            )
        if not isinstance(dst_id, str) or dst_id not in node_map:
            raise ValidationError(
                f"Conexão [{c_idx}] referencia targetNodeId inexistente: {dst_id!r}."
            )
        if not _is_non_neg_int(src_port) or int(src_port) >= len(node_map[src_id]["outputs"]):
            raise ValidationError(
                f"Conexão [{c_idx}] referencia porta de saída inválida {src_id}:{src_port!r}."
            )
        if not _is_non_neg_int(dst_port) or int(dst_port) >= len(node_map[dst_id]["inputs"]):
            raise ValidationError(
                f"Conexão [{c_idx}] referencia porta de entrada inválida {dst_id}:{dst_port!r}."
            )

        target_key = (dst_id, int(dst_port))
        if target_key in seen_target_ports:
            raise ValidationError(
                message=(
                    f"Fan-in proibido detectado em PVM: porta de entrada {dst_id}[{dst_port}] "
                    "recebe múltiplas conexões (Apêndice D)."
                ),
                parameters={"target_node_id": dst_id, "target_port_index": int(dst_port)},
                next_step="Use um bloco Adder com portas de entrada separadas para somar sinais.",
            )
        seen_target_ports.add(target_key)

    return clean


def _scan_untrusted_param_strings(nodes: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    suspects: list[dict[str, Any]] = []
    for node in nodes:
        nid = str(node["id"])
        params = node.get("params", {})
        for k, v in params.items():
            if k in _NUMERIC_PARAM_KEYS and isinstance(v, str):
                suspects.append({"node_id": nid, "param": k, "value": v})
            elif k in _NUMERIC_PARAM_KEYS and isinstance(v, list):
                for item in v:
                    if isinstance(item, str) or (
                        isinstance(item, list) and any(isinstance(sub, str) for sub in item)
                    ):
                        suspects.append({"node_id": nid, "param": k})
                        break
    return suspects


def import_pvm(
    source: Mapping[str, Any] | str | bytes | Path,
    *,
    max_bytes: int = DEFAULT_MAX_PVM_BYTES,
    raise_on_error: bool = False,
) -> Result:
    """Importação 100% passiva de `.pvm`: valida schema/grafo e JAMAIS executa `codeContext.code`."""
    prov: Provenance = build_provenance("control_lab.io.import_pvm")
    assumptions: dict[str, Any] = {
        "passive_import": True,
        "code_executed": False,
        "external_pathview_verified": False,
    }
    diagnostics: dict[str, Any] = {"code_executed": False}
    warnings_out: list[WarningItem] = []

    try:
        if max_bytes <= 0:
            raise ValidationError("max_bytes deve ser > 0.")

        if isinstance(source, Mapping):
            raw_obj: Any = ensure_json_finite(dict(source), path="$")
        elif isinstance(source, (bytes, bytearray, memoryview)):
            raw_bytes = bytes(source)
            if len(raw_bytes) > max_bytes:
                raise ResourceLimitError(
                    f"Arquivo .pvm excede limite de {max_bytes} bytes ({len(raw_bytes)} bytes)."
                )
            raw_obj = _safe_strict_json_loads(raw_bytes, context=".pvm")
        elif isinstance(source, Path):
            try:
                if not source.exists() or not source.is_file():
                    raise ValidationError(f"Arquivo .pvm não encontrado: {source}")
                size = source.stat().st_size
                if size > max_bytes:
                    raise ResourceLimitError(
                        f"Arquivo .pvm excede limite de {max_bytes} bytes ({size} bytes)."
                    )
                raw_bytes = source.read_bytes()
            except ControlLabError:
                raise
            except (OSError, ValueError) as exc:
                raise ValidationError(f"Falha ao ler arquivo .pvm: {exc}") from exc
            raw_obj = _safe_strict_json_loads(raw_bytes, context=".pvm")
        elif isinstance(source, str):
            if source.lstrip().startswith("{"):
                if len(source.encode("utf-8")) > max_bytes:
                    raise ResourceLimitError(f"Conteúdo JSON .pvm excede {max_bytes} bytes.")
                raw_obj = _safe_strict_json_loads(source, context=".pvm")
            else:
                try:
                    path = Path(source)
                    if not path.exists() or not path.is_file():
                        raise ValidationError(
                            "String fornecida a import_pvm não é JSON válido nem arquivo existente."
                        )
                    size = path.stat().st_size
                    if size > max_bytes:
                        raise ResourceLimitError(
                            f"Arquivo .pvm excede limite de {max_bytes} bytes ({size} bytes)."
                        )
                    raw_bytes = path.read_bytes()
                except ControlLabError:
                    raise
                except (OSError, ValueError) as exc:
                    raise ValidationError(f"Falha ao ler arquivo .pvm: {exc}") from exc
                raw_obj = _safe_strict_json_loads(raw_bytes, context=".pvm")
        else:
            raise ValidationError(
                f"Tipo de entrada inválido para import_pvm: {type(source).__name__}"
            )

        validated = validate_pvm_structure(raw_obj, require_known_blocks=False)
        code_text = validated["codeContext"]["code"]
        has_code = bool(code_text.strip())
        if has_code:
            warnings_out.append(
                WarningItem(
                    code="UNTRUSTED_CODE_CONTEXT_IGNORED",
                    message=(
                        "codeContext.code detectado na importação .pvm e deliberadamente NÃO executado "
                        "(política passiva T-IO-02)."
                    ),
                    details={"code_length": len(code_text), "code_executed": False},
                )
            )

        param_str_suspects = _scan_untrusted_param_strings(validated["graph"]["nodes"])
        if param_str_suspects:
            warnings_out.append(
                WarningItem(
                    code="UNTRUSTED_PARAM_EXPRESSION_IGNORED",
                    message=(
                        "Parâmetros textuais/expressões detectados em nós .pvm e NÃO avaliados "
                        "(sem eval/exec)."
                    ),
                    details={"suspects": param_str_suspects, "code_executed": False},
                )
            )

        block_types = sorted({str(n["type"]) for n in validated["graph"]["nodes"]})
        diagnostics.update(
            {
                "version": validated["version"],
                "n_nodes": len(validated["graph"]["nodes"]),
                "n_connections": len(validated["graph"]["connections"]),
                "has_code_context": has_code,
                "block_types": block_types,
                "untrusted_param_expressions": len(param_str_suspects),
            }
        )
        return Result(
            status="warning" if warnings_out else "success",
            data={
                "pvm": validated,
                "code_executed": False,
                "summary": {
                    "name": validated["metadata"]["name"],
                    "version": validated["version"],
                    "n_nodes": len(validated["graph"]["nodes"]),
                    "n_connections": len(validated["graph"]["connections"]),
                    "block_types": block_types,
                },
            },
            assumptions=assumptions,
            diagnostics=diagnostics,
            provenance=prov,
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


def load_pvm(
    source: Mapping[str, Any] | str | bytes | Path, *, max_bytes: int = DEFAULT_MAX_PVM_BYTES
) -> dict[str, Any]:
    """Carrega e valida passivamente um `.pvm`, retornando o dict validado (ou levantando ControlLabError)."""
    res = import_pvm(source, max_bytes=max_bytes, raise_on_error=True)
    assert res.data is not None
    return res.data["pvm"]
