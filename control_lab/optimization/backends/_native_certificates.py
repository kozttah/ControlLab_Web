"""Native SDP dual projection and strict Farkas candidate validation."""

from __future__ import annotations

import math
from typing import Sequence

import numpy as np

from ._native_cones import (
    _InternalConeBlock,
)
from ._native_linalg import (
    _min_eig_sym,
    _solve_symmetric_system,
    _sym,
)


def _project_dual_onto_subspace(
    blocks: Sequence[_InternalConeBlock],
    m_vars: int,
    Z_list: Sequence[np.ndarray],
    target_c: np.ndarray,
    weight_mats: Sequence[np.ndarray] | None = None,
) -> list[np.ndarray] | None:
    """Projeta (Z_b) no subespaço afim sum_b <F_{b,j}, Z_b> = target_c[j] mantendo Z_b >= 0 se possível.

    Usa correção ponderada vetorizada dZ_b = W_b (sum_j y_j F_{b,j}) W_b resolvida via Schur/Cholesky.
    """
    if m_vars == 0:
        return [_sym(Z) for Z in Z_list]

    adj: np.ndarray = np.zeros((m_vars,), dtype=np.float64)
    for blk, Z_b in zip(blocks, Z_list, strict=True):
        ak = blk._active_keys
        if ak.size > 0:
            act_buf: np.ndarray = np.empty((ak.size,), dtype=np.float64)
            blk.adjoint_active(Z_b, act_buf)
            adj[ak] += act_buf
    res = target_c - adj
    if float(np.linalg.norm(res)) <= 1e-14 * (1.0 + float(np.linalg.norm(target_c))):
        return [_sym(Z) for Z in Z_list]

    W_list: list[np.ndarray] = []
    if weight_mats is not None:
        W_list = [_sym(W) for W in weight_mats]
    else:
        for Z_b in Z_list:
            W_list.append(_sym(Z_b) + 1e-6 * np.eye(Z_b.shape[0], dtype=np.float64))

    # Montar matriz de Gram G_{i,j} = sum_b tr(F_{b,i} W_b F_{b,j} W_b) reutilizando assemble_schur_block
    G: np.ndarray = np.zeros((m_vars, m_vars), dtype=np.float64)
    for blk, W_b in zip(blocks, W_list, strict=True):
        ak = blk._active_keys
        n_act = int(ak.size)
        if n_act == 0:
            continue
        if blk.dim == 1:
            w_val = float(W_b[0, 0])
            f_row = (
                blk._F_cols[0, :]
                if blk._F_cols is not None
                else np.fromiter(
                    (float(blk.F_terms[int(j)][0, 0]) for j in ak), dtype=np.float64, count=n_act
                )
            )
            gram = (w_val * w_val) * np.outer(f_row, f_row)
        else:
            gram = np.empty((n_act, n_act), dtype=np.float64)
            blk.assemble_schur_block(W_b, gram)
        if n_act == m_vars and int(ak[0]) == 0 and int(ak[-1]) == m_vars - 1:
            G += gram
        else:
            G[np.ix_(ak, ak)] += gram

    y_corr, _ = _solve_symmetric_system(G, res)
    Z_new: list[np.ndarray] = []
    for blk, Z_b, W_b in zip(blocks, Z_list, W_list, strict=True):
        ak = blk._active_keys
        n_act = int(ak.size)
        if n_act == 0:
            Z_cand = _sym(Z_b)
        elif blk.dim == 1:
            w_val = float(W_b[0, 0])
            f_row = (
                blk._F_cols[0, :]
                if blk._F_cols is not None
                else np.fromiter(
                    (float(blk.F_terms[int(j)][0, 0]) for j in ak), dtype=np.float64, count=n_act
                )
            )
            dz_val = (w_val * w_val) * float(np.dot(f_row, y_corr[ak]))
            Z_cand = np.array([[float(Z_b[0, 0]) + dz_val]], dtype=np.float64)
        else:
            lin_b: np.ndarray = np.empty((blk.dim, blk.dim), dtype=np.float64)
            blk.forward_active(y_corr[ak], lin_b)
            dZ = _sym(W_b @ lin_b @ W_b)
            Z_cand = _sym(Z_b + dZ)
        min_e = _min_eig_sym(Z_cand)
        z_norm = 1.0 + float(np.linalg.norm(Z_cand, "fro"))
        if min_e < -1e-9 * z_norm:
            return None
        Z_new.append(Z_cand)

    # Verificar que a projeção satisfaz estritamente a equação de subespaço
    adj_new: np.ndarray = np.zeros((m_vars,), dtype=np.float64)
    adj_scale = 1.0 + float(np.linalg.norm(target_c))
    for blk, Z_b in zip(blocks, Z_new, strict=True):
        ak = blk._active_keys
        if ak.size > 0:
            act_buf = np.empty((ak.size,), dtype=np.float64)
            blk.adjoint_active(Z_b, act_buf)
            adj_new[ak] += act_buf
            adj_scale += blk._f_norm_sum * float(np.linalg.norm(Z_b, "fro"))
    if float(np.linalg.norm(target_c - adj_new)) / adj_scale > 1e-8:
        return None

    return Z_new


def _validate_strict_farkas_certificate(
    blocks: Sequence[_InternalConeBlock],
    m_vars: int,
    Z_cand: Sequence[np.ndarray],
) -> list[np.ndarray] | None:
    """Garante que o candidato de Farkas seja estritamente PSD após zerar autovalores negativos.

    Previne falsos certificados em casos de *weak infeasibility* (ex.: [[x, 1], [1, 0]] >= 0),
    nos quais um pequeno autovalor negativo -1e-10 permite satisfazer <F_k, Z> = 0 e <F_0, Z> < 0
    espúrios apesar de não existir nenhum Z >= 0 exato separando o cone: pela desigualdade de
    Cauchy-Schwarz no cone PSD, qualquer artefato espúrio satisfaz |f_rel| <= O(sqrt(adj_rel)).
    """
    Z_psd: list[np.ndarray] = []
    z_norm_sum = 0.0
    neg_pert_sum = 0.0
    for Z_b in Z_cand:
        evals, evecs = np.linalg.eigh(_sym(Z_b))
        max_e = float(np.max(evals)) if evals.size > 0 else 0.0
        min_e = float(np.min(evals)) if evals.size > 0 else 0.0
        # Permite apenas ruído residual O(mu) ou arredondamento numérico minúsculo (<= 1e-10)
        if min_e < -1e-10 * max(1.0, max_e):
            return None
        neg_pert_sum += float(np.sum(np.maximum(0.0, -evals)))
        evals_pos = np.maximum(evals, 0.0)
        Zp = _sym((evecs * evals_pos[None, :]) @ evecs.T)
        Z_psd.append(Zp)
        z_norm_sum += float(np.linalg.norm(Zp, "fro"))

    if z_norm_sum <= 1e-10:
        return None
    max_neg_ratio = neg_pert_sum / z_norm_sum

    # Normalizar e checar novamente a equação adjunta e a contradição estrita após o clamping PSD
    Z_unit = [Zp / z_norm_sum for Zp in Z_psd]
    adj: np.ndarray = np.zeros((m_vars,), dtype=np.float64)
    adj_scale = 1e-12
    f_val = 0.0
    f_scale = 0.0
    for blk, Zu in zip(blocks, Z_unit, strict=True):
        zn = float(np.linalg.norm(Zu, "fro"))
        f_val += float(np.sum(blk.F0 * Zu))
        f_scale += float(np.linalg.norm(blk.F0, "fro")) * zn
        for j, fj in blk.F_terms.items():
            adj[j] += float(np.sum(fj * Zu))
            adj_scale += float(np.linalg.norm(fj, "fro")) * zn

    adj_rel = float(np.linalg.norm(adj)) / max(1e-12, adj_scale)
    if adj_rel > 1e-10:
        return None
    f_rel_abs_floor = f_val / max(1.0, f_scale)
    f_rel_scale_inv = f_val / max(1e-12, f_scale)
    cs_floor = max(1e-8, 100.0 * math.sqrt(max(adj_rel, max_neg_ratio, 1e-16)))
    if f_val >= -1e-8 or f_rel_abs_floor >= -1e-8 or f_rel_scale_inv >= -cs_floor:
        return None
    return Z_unit
