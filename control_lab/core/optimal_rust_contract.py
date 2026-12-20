"""Versioned expression-graph IR and engine capability contract for Phase 13 Rust/WASM."""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Mapping, Sequence
from typing import Any

from control_lab.diagnostics import ResourceLimitError, ValidationError
from control_lab.fuzzy.symbolic_qlpv import (
    BinaryOpNode,
    CallNode,
    ConstNode,
    ExprNode,
    NumberNode,
    ParsedExpression,
    UnaryOpNode,
    VarNode,
)

CONTRACT_VERSION = "optimal-rust-ir/1.0"
ENGINE_ABI_VERSION = "optimal-rust-abi/1.0"

MAX_NODES = 4096
MAX_SYMBOLS = 64
MAX_OUTPUTS = 64

OPCODE_TO_ID: dict[str, int] = {
    "const": 0,
    "symbol": 1,
    "pos": 2,
    "neg": 3,
    "+": 4,
    "-": 5,
    "*": 6,
    "/": 7,
    "^": 8,
    "sin": 9,
    "cos": 10,
    "tan": 11,
    "asin": 12,
    "acos": 13,
    "atan": 14,
    "sinh": 15,
    "cosh": 16,
    "tanh": 17,
    "exp": 18,
    "log": 19,
    "sqrt": 20,
    "abs": 21,
    "sign": 22,
    "sinc_rad": 23,
    "cos1m_div_u": 24,
}
ID_TO_OPCODE: dict[int, str] = {v: k for k, v in OPCODE_TO_ID.items()}

_UNARY_FUNCS = frozenset(
    {
        "sin",
        "cos",
        "tan",
        "asin",
        "acos",
        "atan",
        "sinh",
        "cosh",
        "tanh",
        "exp",
        "log",
        "sqrt",
        "abs",
        "sign",
        "sinc_rad",
        "cos1m_div_u",
    }
)
_BINARY_OPS = frozenset({"+", "-", "*", "/", "^"})


def _canonical_digest(payload: Mapping[str, Any]) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False).encode(
        "utf-8"
    )
    return hashlib.sha256(encoded).hexdigest()


def compile_expression_graph(
    expressions: Sequence[ParsedExpression],
    symbols: Sequence[str],
) -> dict[str, Any]:
    """Compile validated ParsedExpressions into a flat topological IR for Rust/WASM."""
    sym_tuple = tuple(symbols)
    if not expressions:
        raise ValidationError("O grafo de expressões exige ao menos uma saída.")
    if len(expressions) > MAX_OUTPUTS:
        raise ResourceLimitError(
            "Número de saídas excede o limite do contrato Rust/WASM.",
            parameters={"outputs": len(expressions), "max_outputs": MAX_OUTPUTS},
        )
    if not sym_tuple or len(set(sym_tuple)) != len(sym_tuple):
        raise ValidationError("Símbolos do grafo devem ser não vazios e únicos.")
    if len(sym_tuple) > MAX_SYMBOLS:
        raise ResourceLimitError(
            "Número de símbolos excede o limite do contrato Rust/WASM.",
            parameters={"symbols": len(sym_tuple), "max_symbols": MAX_SYMBOLS},
        )

    nodes: list[dict[str, Any]] = []
    memo: dict[ExprNode, int] = {}

    def emit(node: ExprNode, field: str) -> int:
        if node in memo:
            return memo[node]
        a = -1
        b = -1
        c = 0.0
        active = False
        if isinstance(node, (NumberNode, ConstNode)):
            op = "const"
            c = float(node.value)
            if not math.isfinite(c):
                raise ValidationError(f"{field}: constante não finita no grafo.")
        elif isinstance(node, VarNode) and node.name in sym_tuple:
            op = "symbol"
            a = sym_tuple.index(node.name)
            active = True
        elif isinstance(node, UnaryOpNode) and node.op in ("+", "-"):
            op = "neg" if node.op == "-" else "pos"
            a = emit(node.operand, field)
            active = bool(nodes[a]["active"])
        elif isinstance(node, BinaryOpNode) and node.op in _BINARY_OPS:
            op = node.op
            a = emit(node.left, field)
            b = emit(node.right, field)
            active = bool(nodes[a]["active"] or nodes[b]["active"])
        elif isinstance(node, CallNode) and node.func in _UNARY_FUNCS:
            op = node.func
            a = emit(node.arg, field)
            active = bool(nodes[a]["active"])
        else:
            name = getattr(node, "func", getattr(node, "op", repr(node)))
            raise ValidationError(f"{field}: operação ou símbolo sem suporte no IR: {name}.")

        if len(nodes) >= MAX_NODES:
            raise ResourceLimitError(
                "Número de nós excede o limite do contrato Rust/WASM.",
                parameters={"max_nodes": MAX_NODES},
            )
        idx = len(nodes)
        nodes.append(
            {
                "op": op,
                "opcode": OPCODE_TO_ID[op],
                "a": a,
                "b": b,
                "c": c,
                "active": active,
            }
        )
        memo[node] = idx
        return idx

    outputs = [emit(expr.ast, f"expressions[{i}]") for i, expr in enumerate(expressions)]
    body = {
        "version": CONTRACT_VERSION,
        "symbols": list(sym_tuple),
        "nodes": nodes,
        "outputs": outputs,
    }
    return {**body, "ir_sha256": _canonical_digest(body)}


def validate_expression_graph(ir: Any) -> dict[str, Any]:
    """Validate an untrusted IR dict before allocating buffers in Rust/WASM."""
    if not isinstance(ir, Mapping):
        raise ValidationError("IR do motor deve ser um objeto JSON.")
    if ir.get("version") != CONTRACT_VERSION:
        raise ValidationError(
            f"Versão de contrato IR não suportada: {ir.get('version')!r}.",
        )
    symbols = ir.get("symbols")
    nodes = ir.get("nodes")
    outputs = ir.get("outputs")
    if not isinstance(symbols, list) or not symbols or not all(isinstance(s, str) for s in symbols):
        raise ValidationError("IR inválido: symbols deve ser lista não vazia de strings.")
    if len(set(symbols)) != len(symbols):
        raise ValidationError("IR inválido: símbolos duplicados.")
    if len(symbols) > MAX_SYMBOLS:
        raise ResourceLimitError(
            "IR excede o limite de símbolos.",
            parameters={"symbols": len(symbols), "max_symbols": MAX_SYMBOLS},
        )
    if not isinstance(nodes, list) or not nodes:
        raise ValidationError("IR inválido: nodes deve ser lista não vazia.")
    if len(nodes) > MAX_NODES:
        raise ResourceLimitError(
            "IR excede o limite de nós.",
            parameters={"nodes": len(nodes), "max_nodes": MAX_NODES},
        )
    if not isinstance(outputs, list) or not outputs:
        raise ValidationError("IR inválido: outputs deve ser lista não vazia.")
    if len(outputs) > MAX_OUTPUTS:
        raise ResourceLimitError(
            "IR excede o limite de saídas.",
            parameters={"outputs": len(outputs), "max_outputs": MAX_OUTPUTS},
        )

    validated_nodes: list[dict[str, Any]] = []
    for i, raw in enumerate(nodes):
        if not isinstance(raw, Mapping):
            raise ValidationError(f"IR inválido: nodes[{i}] deve ser objeto.")
        op = raw.get("op")
        opcode = raw.get("opcode")
        if not isinstance(op, str) or op not in OPCODE_TO_ID:
            raise ValidationError(f"IR inválido: opcode desconhecido em nodes[{i}]: {op!r}.")
        if isinstance(opcode, bool) or opcode != OPCODE_TO_ID[op]:
            raise ValidationError(f"IR inválido: código numérico incompatível em nodes[{i}].")
        a = raw.get("a")
        b = raw.get("b")
        c = raw.get("c")
        active = raw.get("active")
        if isinstance(a, bool) or not isinstance(a, int):
            raise ValidationError(f"IR inválido: índice a inválido em nodes[{i}].")
        if isinstance(b, bool) or not isinstance(b, int):
            raise ValidationError(f"IR inválido: índice b inválido em nodes[{i}].")
        if isinstance(c, bool) or not isinstance(c, (int, float)) or not math.isfinite(float(c)):
            raise ValidationError(f"IR inválido: constante não finita em nodes[{i}].")
        if not isinstance(active, bool):
            raise ValidationError(f"IR inválido: active deve ser booleano em nodes[{i}].")

        if op == "const":
            if a != -1 or b != -1:
                raise ValidationError(f"IR inválido: const em nodes[{i}] não aceita operandos.")
        elif op == "symbol":
            if not (0 <= a < len(symbols)) or b != -1:
                raise ValidationError(
                    f"IR inválido: índice de símbolo fora da faixa em nodes[{i}]."
                )
        elif op in _BINARY_OPS:
            # Strict topological order: operands must precede current node (forbids cycles).
            if not (0 <= a < i) or not (0 <= b < i):
                raise ValidationError(
                    f"IR inválido: violação de ordem topológica ou ciclo em nodes[{i}]."
                )
        else:
            if not (0 <= a < i) or b != -1:
                raise ValidationError(
                    f"IR inválido: violação de ordem topológica ou ciclo em nodes[{i}]."
                )
        validated_nodes.append(
            {
                "op": op,
                "opcode": opcode,
                "a": a,
                "b": b,
                "c": float(c),
                "active": active,
            }
        )

    validated_outputs: list[int] = []
    for j, out_idx in enumerate(outputs):
        if isinstance(out_idx, bool) or not isinstance(out_idx, int):
            raise ValidationError(f"IR inválido: outputs[{j}] deve ser inteiro.")
        if not (0 <= out_idx < len(validated_nodes)):
            raise ValidationError(f"IR inválido: outputs[{j}] fora da faixa.")
        validated_outputs.append(out_idx)

    body = {
        "version": CONTRACT_VERSION,
        "symbols": list(symbols),
        "nodes": validated_nodes,
        "outputs": validated_outputs,
    }
    digest = _canonical_digest(body)
    if "ir_sha256" in ir and ir["ir_sha256"] != digest:
        raise ValidationError("IR inválido: assinatura ir_sha256 não confere.")
    return {**body, "ir_sha256": digest}


def engine_capabilities(
    *,
    requested: str = "python",
    wasm_available: bool = False,
    fallback_reason: str | None = None,
    supported_stages: Sequence[str] = ("tape", "vi", "actor", "howard", "transport"),
) -> dict[str, Any]:
    """Build structured capability and engine-selection report separating problem from binary."""
    if requested not in ("python", "rust_wasm", "auto"):
        raise ValidationError(f"Motor solicitado inválido: {requested!r}.")
    effective = "rust_wasm" if (requested in ("rust_wasm", "auto") and wasm_available) else "python"
    reason = None
    if requested == "rust_wasm" and not wasm_available:
        reason = fallback_reason or "wasm_unavailable"
    return {
        "contract_version": CONTRACT_VERSION,
        "engine_abi_version": ENGINE_ABI_VERSION,
        "engine_requested": requested,
        "engine_effective": effective,
        "wasm_available": bool(wasm_available),
        "fallback_reason": reason,
        "supported_stages": list(supported_stages),
    }
