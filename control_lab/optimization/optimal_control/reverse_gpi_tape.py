"""Reverse-mode VJP of validated expressions; batch dimensions precede symbols."""

from __future__ import annotations

from collections.abc import Callable, Sequence

import numpy as np

from control_lab.diagnostics import ValidationError
from control_lab.fuzzy.symbolic_qlpv import (
    BinaryOpNode,
    CallNode,
    ConstNode,
    ExprNode,
    NumberNode,
    ParsedExpression,
    UnaryOpNode,
    VarNode,
    cos1m_div_u,
    dcos1m_div_u,
    dsinc_rad,
    sinc_rad,
)

_ARRAY_FN: dict[str, Callable] = {
    "sin": np.sin,
    "cos": np.cos,
    "tan": np.tan,
    "asin": np.arcsin,
    "acos": np.arccos,
    "atan": np.arctan,
    "sinh": np.sinh,
    "cosh": np.cosh,
    "tanh": np.tanh,
    "exp": np.exp,
    "log": np.log,
    "sqrt": np.sqrt,
    "abs": np.abs,
    "sign": np.sign,
    "sinc_rad": sinc_rad,
    "cos1m_div_u": cos1m_div_u,
}
_BINARY: dict[str, Callable] = {
    "+": np.add,
    "-": np.subtract,
    "*": np.multiply,
    "/": np.divide,
    "^": np.power,
}


def _slope(op: str, x: np.ndarray, y: np.ndarray) -> np.ndarray:
    # At the abs/sign origin choose zero. Square root and inverse trig at
    # their domain ends have no finite derivative and are rejected if active.
    slopes = {
        "sin": lambda: np.cos(x),
        "cos": lambda: -np.sin(x),
        "tan": lambda: 1 + y * y,
        "asin": lambda: 1 / np.sqrt((1 - x) * (1 + x)),
        "acos": lambda: -1 / np.sqrt((1 - x) * (1 + x)),
        "atan": lambda: 1 / (1 + x * x),
        "sinh": lambda: np.cosh(x),
        "cosh": lambda: np.sinh(x),
        "tanh": lambda: 1 - y * y,
        "exp": lambda: y,
        "log": lambda: 1 / x,
        "sqrt": lambda: 0.5 / y,
        "abs": lambda: np.sign(x),
        "sign": lambda: np.zeros_like(x),
        "sinc_rad": lambda: dsinc_rad(x),
        "cos1m_div_u": lambda: dcos1m_div_u(x),
    }
    return np.asarray(slopes[op]())


class ReverseTape:
    """Append-only topological tape; shared subexpressions accumulate cotangents."""

    def __init__(self, expressions: Sequence[ParsedExpression], symbols: Sequence[str]) -> None:
        self.symbols = tuple(symbols)
        if not expressions or len(set(symbols)) != len(symbols):
            raise ValidationError("Fita reversa exige expressões e símbolos sem repetição.")
        self.ops: list[tuple[str, int, int, float, bool]] = []
        memo: dict[ExprNode, int] = {}

        def emit(node: ExprNode, field: str) -> int:
            if node in memo:
                return memo[node]
            a = b = -1
            c = 0.0
            active = False
            if isinstance(node, (NumberNode, ConstNode)):
                op, c = "const", node.value
            elif isinstance(node, VarNode) and node.name in self.symbols:
                op, a, active = "symbol", self.symbols.index(node.name), True
            elif isinstance(node, UnaryOpNode) and node.op in ("+", "-"):
                op, a = ("neg" if node.op == "-" else "pos"), emit(node.operand, field)
                active = self.ops[a][-1]
            elif isinstance(node, BinaryOpNode) and node.op in _BINARY:
                op, a, b = node.op, emit(node.left, field), emit(node.right, field)
                active = self.ops[a][-1] or self.ops[b][-1]
            elif isinstance(node, CallNode) and node.func in _ARRAY_FN:
                op, a = node.func, emit(node.arg, field)
                active = self.ops[a][-1]
            else:
                name = getattr(node, "func", getattr(node, "op", repr(node)))
                raise ValidationError(
                    f"{field}: operação ou símbolo sem derivada suportada: {name}."
                )
            idx = len(self.ops)
            self.ops.append((op, a, b, c, active))
            memo[node] = idx
            return idx

        self.outputs = tuple(emit(e.ast, f"expressions[{i}]") for i, e in enumerate(expressions))

    def forward(
        self, xy: np.ndarray, *, _scalar_sin: bool = False
    ) -> tuple[np.ndarray, list[np.ndarray]]:
        x = np.asarray(xy, dtype=float)
        if x.ndim < 1 or x.shape[-1] != len(self.symbols) or not np.isfinite(x).all():
            raise ValidationError("Entrada inválida na fita reversa.")
        vals: list[np.ndarray] = []
        with np.errstate(all="ignore"):
            for op, a, b, c, _ in self.ops:
                if op == "const":
                    v = np.full(x.shape[:-1], c)
                elif op == "symbol":
                    v = x[..., a]
                elif op == "neg":
                    v = -vals[a]
                elif op == "pos":
                    v = vals[a]
                elif op in _BINARY:
                    v = _BINARY[op](vals[a], vals[b])
                elif _scalar_sin and op == "sin" and vals[a].ndim == 1:
                    # MP17: retain the scalar (0-D) ufunc evaluation; do not use
                    # a potentially different vector transcendental kernel.
                    v = np.asarray([np.sin(np.asarray(q)) for q in vals[a]])
                else:
                    v = _ARRAY_FN[op](vals[a])
                v = np.asarray(v)
                if not np.isfinite(v).all():
                    raise ValidationError(f"Fita reversa: operação {op!r} fora do domínio finito.")
                vals.append(v)
        return np.stack([vals[i] for i in self.outputs], axis=-1), vals

    def backward(
        self, vals: list[np.ndarray], cotangent: np.ndarray, *, _scalar_sin: bool = False
    ) -> np.ndarray:
        c = np.asarray(cotangent, dtype=float)
        batch_shape = vals[0].shape
        if c.shape != (*batch_shape, len(self.outputs)) or not np.isfinite(c).all():
            raise ValidationError("Cotangente incompatível com as saídas da fita.")
        adj = [np.zeros(batch_shape) for _ in vals]
        dx = np.zeros((*batch_shape, len(self.symbols)))

        def push(i: int, weight: np.ndarray, slope: np.ndarray | float) -> None:
            if not self.ops[i][-1]:
                return
            # A dead branch must not turn 0*inf into NaN.
            contribution = np.zeros_like(weight)
            np.multiply(weight, slope, out=contribution, where=weight != 0)
            adj[i] += contribution

        for j, i in enumerate(self.outputs):
            adj[i] += c[..., j]
        with np.errstate(all="ignore"):
            for i in reversed(range(len(vals))):
                op, a, b, _, active = self.ops[i]
                q = adj[i]
                if not active or not np.any(q):
                    continue
                if op == "symbol":
                    dx[..., a] += q
                elif op in ("+", "-", "neg", "pos"):
                    push(a, q, -1 if op == "neg" else 1)
                    if b >= 0:
                        push(b, q, -1 if op == "-" else 1)
                elif op == "*":
                    push(a, q, vals[b])
                    push(b, q, vals[a])
                elif op == "/":
                    push(a, q, 1 / vals[b])
                    push(b, q, -vals[i] / vals[b])
                elif op == "^":
                    x, y = vals[a], vals[b]
                    push(a, q, np.where(y == 0, 0.0, y * np.power(x, y - 1)))
                    if self.ops[b][-1]:
                        push(b, q, vals[i] * np.log(x))
                elif _scalar_sin and op == "sin" and vals[a].ndim == 1:
                    push(a, q, np.asarray([np.cos(np.asarray(v)) for v in vals[a]]))
                else:
                    push(a, q, _slope(op, vals[a], vals[i]))
        if not np.isfinite(dx).all():
            raise ValidationError("Fita reversa: derivada ativa indefinida ou não finita.")
        return dx

    def value_and_vjp(self, xy: np.ndarray, cotangent: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        y, saved = self.forward(xy)
        return y, self.backward(saved, cotangent)
