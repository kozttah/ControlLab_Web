"""Preparação da planta simbólica compartilhada por Setor, TPMT e FEMT."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping, Sequence

import numpy as np

from control_lab.diagnostics import DimensionMismatchError, ValidationError, WarningItem

from .symbolic_qlpv import ParsedExpression, evaluate_vectorized, parse_expression

ALLOWED_GENERALIZED_CHANNELS: frozenset[str] = frozenset({"Bw", "Dyw", "Cz", "Dzu", "Dzw"})
SymbolicMatrix = list[list[ParsedExpression]]
MatrixInput = Sequence[Sequence[str | float | int]]


@dataclass(frozen=True)
class ParsedPlant:
    A: SymbolicMatrix
    B: SymbolicMatrix
    C: SymbolicMatrix
    D: SymbolicMatrix
    generalized: dict[str, SymbolicMatrix]
    nw: int
    nz: int

    @property
    def n(self) -> int:
        return len(self.A)

    @property
    def m(self) -> int:
        return len(self.B[0])

    @property
    def p(self) -> int:
        return len(self.C)


def _parse_symbolic_matrix(
    raw_mat: Sequence[Sequence[str | float | int | ParsedExpression]],
    *,
    name: str,
) -> list[list[ParsedExpression]]:
    if not isinstance(raw_mat, Sequence) or isinstance(raw_mat, (str, bytes)) or len(raw_mat) == 0:
        raise ValidationError(f"Matriz simbólica {name!r} deve ser uma lista 2D não vazia.")
    parsed_rows: list[list[ParsedExpression]] = []
    n_cols: int | None = None
    for i, row in enumerate(raw_mat):
        if not isinstance(row, Sequence) or isinstance(row, (str, bytes)) or len(row) == 0:
            raise ValidationError(f"Linha {i} de {name!r} deve ser sequência não vazia.")
        if n_cols is None:
            n_cols = len(row)
        elif len(row) != n_cols:
            raise DimensionMismatchError(
                f"Linhas de {name!r} têm comprimentos inconsistentes ({n_cols} vs {len(row)})."
            )
        parsed_rows.append([parse_expression(cell) for cell in row])
    return parsed_rows


def evaluate_symbolic_matrix_batch(
    parsed_mat: list[list[ParsedExpression]],
    env_vec: Mapping[str, np.ndarray],
    n_pts: int,
) -> np.ndarray:
    """Retorna array (n_pts, n_r, n_c) com avaliação vetorizada da matriz simbólica."""
    n_r = len(parsed_mat)
    n_c = len(parsed_mat[0])
    out: np.ndarray = np.empty((n_pts, n_r, n_c), dtype=np.float64)
    for i in range(n_r):
        for j in range(n_c):
            vals = evaluate_vectorized(parsed_mat[i][j], env_vec)
            out[:, i, j] = np.broadcast_to(vals, (n_pts,))
    return out


def parse_symbolic_plant(
    A_expr: MatrixInput,
    B_expr: MatrixInput,
    C_expr: MatrixInput | None,
    D_expr: MatrixInput | None,
    generalized_channels: Mapping[str, MatrixInput] | None,
) -> ParsedPlant:
    """Valida as dimensões e aplica C=I, D=0 quando omitidas."""
    parsed_A = _parse_symbolic_matrix(A_expr, name="A")
    n = len(parsed_A)
    if len(parsed_A[0]) != n:
        raise DimensionMismatchError(
            f"Matriz simbólica A deve ser quadrada (n x n), recebido ({n}, {len(parsed_A[0])})."
        )
    parsed_B = _parse_symbolic_matrix(B_expr, name="B")
    if len(parsed_B) != n:
        raise DimensionMismatchError(
            f"Matriz simbólica B deve ter {n} linhas para coincidir com A, recebido {len(parsed_B)}."
        )
    m = len(parsed_B[0])

    if C_expr is None:
        C_raw: list[list[str | float | int]] = [
            [1.0 if i == j else 0.0 for j in range(n)] for i in range(n)
        ]
    else:
        C_raw = [list(r) for r in C_expr]
    parsed_C = _parse_symbolic_matrix(C_raw, name="C")
    p_out = len(parsed_C)
    if len(parsed_C[0]) != n:
        raise DimensionMismatchError(
            f"Matriz simbólica C deve ter {n} colunas para coincidir com A, recebido {len(parsed_C[0])}."
        )

    if D_expr is None:
        D_raw: list[list[str | float | int]] = [[0.0 for _ in range(m)] for _ in range(p_out)]
    else:
        D_raw = [list(r) for r in D_expr]
    parsed_D = _parse_symbolic_matrix(D_raw, name="D")
    if len(parsed_D) != p_out or len(parsed_D[0]) != m:
        raise DimensionMismatchError(
            f"Matriz simbólica D deve ter shape ({p_out}, {m}), recebido ({len(parsed_D)}, {len(parsed_D[0])})."
        )

    parsed_gen: dict[str, list[list[ParsedExpression]]] = {}
    nw: int | None = None
    nz: int | None = None
    if generalized_channels is not None:
        if not isinstance(generalized_channels, Mapping):
            raise ValidationError(
                "generalized_channels deve ser um mapeamento de matrizes simbólicas."
            )
        unknown_ch = set(generalized_channels.keys()) - ALLOWED_GENERALIZED_CHANNELS
        if unknown_ch:
            raise ValidationError(
                f"Canais generalizados desconhecidos: {sorted(unknown_ch)}. "
                f"Permitidos: {sorted(ALLOWED_GENERALIZED_CHANNELS)}."
            )
        for ch_name, ch_raw in generalized_channels.items():
            pm = _parse_symbolic_matrix(ch_raw, name=ch_name)
            cr, cc = len(pm), len(pm[0])
            if ch_name == "Bw":
                if cr != n:
                    raise DimensionMismatchError(f"Bw deve ter {n} linhas, recebido {cr}.")
                nw = cc if nw is None else nw
                if cc != nw:
                    raise DimensionMismatchError(f"Dimensão nw inconsistente em Bw ({cc} vs {nw}).")
            elif ch_name == "Dyw":
                if cr != p_out:
                    raise DimensionMismatchError(f"Dyw deve ter {p_out} linhas, recebido {cr}.")
                nw = cc if nw is None else nw
                if cc != nw:
                    raise DimensionMismatchError(
                        f"Dimensão nw inconsistente em Dyw ({cc} vs {nw})."
                    )
            elif ch_name == "Cz":
                if cc != n:
                    raise DimensionMismatchError(f"Cz deve ter {n} colunas, recebido {cc}.")
                nz = cr if nz is None else nz
                if cr != nz:
                    raise DimensionMismatchError(f"Dimensão nz inconsistente em Cz ({cr} vs {nz}).")
            elif ch_name == "Dzu":
                if cc != m:
                    raise DimensionMismatchError(f"Dzu deve ter {m} colunas, recebido {cc}.")
                nz = cr if nz is None else nz
                if cr != nz:
                    raise DimensionMismatchError(
                        f"Dimensão nz inconsistente em Dzu ({cr} vs {nz})."
                    )
            elif ch_name == "Dzw":
                nz = cr if nz is None else nz
                nw = cc if nw is None else nw
                if cr != nz or cc != nw:
                    raise DimensionMismatchError(
                        f"Dzw deve ter shape ({nz}, {nw}), recebido ({cr}, {cc})."
                    )
            parsed_gen[ch_name] = pm

    return ParsedPlant(parsed_A, parsed_B, parsed_C, parsed_D, parsed_gen, nw or 0, nz or 0)


def active_premises(
    plant: ParsedPlant, all_domain_bounds: Mapping[str, Sequence[float]]
) -> tuple[list[str], list[WarningItem]]:
    """Premissas na ordem declarada dos limites e avisos na ordem das matrizes."""
    # Extração automática das variáveis não-lineares ativas p = [p_1, ..., p_D]
    warnings_list: list[WarningItem] = []
    active_set: set[str] = set()
    for pm in (plant.A, plant.B, plant.C, plant.D, *plant.generalized.values()):
        for row in pm:
            for pe in row:
                warnings_list.extend(pe.rewrites)
                for v in pe.active_variables:
                    active_set.add(v)

    unknown_vars = sorted(v for v in active_set if v not in all_domain_bounds)
    if unknown_vars:
        raise ValidationError(
            message=(
                f"Expressões matriciais referenciam variáveis sem limites em "
                f"state_bounds/external_bounds: {unknown_vars}."
            ),
            parameters={"unknown_variables": unknown_vars},
        )

    # Ordem determinística seguindo a declaração em state_bounds seguido de external_bounds
    return [v for v in all_domain_bounds if v in active_set], warnings_list


def assemble_block_batch(
    plant: ParsedPlant,
    env_vec: Mapping[str, np.ndarray],
    n_pts: int,
) -> np.ndarray:
    """Avalia de forma vetorizada a matriz empacotada `[A B (Bw); C D (Dyw); (Cz Dzu Dzw)]`."""
    n, m, p_out = plant.n, plant.m, plant.p
    nw, nz = plant.nw, plant.nz
    A_b = evaluate_symbolic_matrix_batch(plant.A, env_vec, n_pts)
    B_b = evaluate_symbolic_matrix_batch(plant.B, env_vec, n_pts)
    C_b = evaluate_symbolic_matrix_batch(plant.C, env_vec, n_pts)
    D_b = evaluate_symbolic_matrix_batch(plant.D, env_vec, n_pts)

    top_blocks = [A_b, B_b]
    mid_blocks = [C_b, D_b]
    if nw > 0:
        Bw_b = (
            evaluate_symbolic_matrix_batch(plant.generalized["Bw"], env_vec, n_pts)
            if "Bw" in plant.generalized
            else np.zeros((n_pts, n, nw), dtype=np.float64)
        )
        Dyw_b = (
            evaluate_symbolic_matrix_batch(plant.generalized["Dyw"], env_vec, n_pts)
            if "Dyw" in plant.generalized
            else np.zeros((n_pts, p_out, nw), dtype=np.float64)
        )
        top_blocks.append(Bw_b)
        mid_blocks.append(Dyw_b)

    row_blocks = [
        np.concatenate(top_blocks, axis=2),
        np.concatenate(mid_blocks, axis=2),
    ]
    if nz > 0:
        Cz_b = (
            evaluate_symbolic_matrix_batch(plant.generalized["Cz"], env_vec, n_pts)
            if "Cz" in plant.generalized
            else np.zeros((n_pts, nz, n), dtype=np.float64)
        )
        Dzu_b = (
            evaluate_symbolic_matrix_batch(plant.generalized["Dzu"], env_vec, n_pts)
            if "Dzu" in plant.generalized
            else np.zeros((n_pts, nz, m), dtype=np.float64)
        )
        bot_blocks = [Cz_b, Dzu_b]
        if nw > 0:
            Dzw_b = (
                evaluate_symbolic_matrix_batch(plant.generalized["Dzw"], env_vec, n_pts)
                if "Dzw" in plant.generalized
                else np.zeros((n_pts, nz, nw), dtype=np.float64)
            )
            bot_blocks.append(Dzw_b)
        row_blocks.append(np.concatenate(bot_blocks, axis=2))

    return np.concatenate(row_blocks, axis=1)


def build_ast_varying_mask(
    plant: ParsedPlant,
) -> np.ndarray:
    """Constrói máscara booleana `(M1, M2)` indicando entradas com variáveis ativas na AST."""
    n, m, p_out = plant.n, plant.m, plant.p
    nw, nz = plant.nw, plant.nz
    m1 = n + p_out + nz
    m2 = n + m + nw
    mask: np.ndarray = np.zeros((m1, m2), dtype=bool)

    def _fill(block: list[list[ParsedExpression]], r0: int, c0: int) -> None:
        for i, row in enumerate(block):
            for j, pe in enumerate(row):
                if len(pe.active_variables) > 0:
                    mask[r0 + i, c0 + j] = True

    _fill(plant.A, 0, 0)
    _fill(plant.B, 0, n)
    _fill(plant.C, n, 0)
    _fill(plant.D, n, n)
    if nw > 0:
        if "Bw" in plant.generalized:
            _fill(plant.generalized["Bw"], 0, n + m)
        if "Dyw" in plant.generalized:
            _fill(plant.generalized["Dyw"], n, n + m)
    if nz > 0:
        if "Cz" in plant.generalized:
            _fill(plant.generalized["Cz"], n + p_out, 0)
        if "Dzu" in plant.generalized:
            _fill(plant.generalized["Dzu"], n + p_out, n)
        if nw > 0 and "Dzw" in plant.generalized:
            _fill(plant.generalized["Dzw"], n + p_out, n + m)
    return mask
