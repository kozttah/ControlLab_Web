"""Primal-dual NT/Mehrotra cone iteration for the native SDP solver."""

from __future__ import annotations

import time
from typing import Any, Callable, Sequence

import numpy as np
import scipy.linalg
import scipy.sparse
import scipy.sparse.linalg

from control_lab.diagnostics import CancelledError

from ._native_certificates import (
    _project_dual_onto_subspace,
    _validate_strict_farkas_certificate,
)
from ._native_cones import (
    _count_schur_modes,
    _fill_f3_scaled_cols,
    _gondzio_psd_delta_M,
    _InternalConeBlock,
    _mat_to_svec,
    _max_step_scaled_identity,
    _nt_scaling_factors,
    _svec_to_mat_into,
)
from ._native_instrumentation import (
    IterationRecord,
)
from ._native_linalg import (
    _cho_solve_mat,
    _factor_symmetric_system,
    _min_eig_sym,
    _safe_cholesky_buf,
    _solve_factored_symmetric,
    _sym,
    _sym_into,
)


def _run_primal_dual_cone_loop(
    blocks: Sequence[_InternalConeBlock],
    c_vec: np.ndarray,
    c0: float,
    z_init: np.ndarray,
    *,
    phase_label: str,
    max_iter: int,
    tol_gap: float,
    tol_feas: float,
    step_fraction: float,
    sigma_min: float,
    sigma_max: float,
    stop_on_negative_obj_margin: float | None = None,
    check_farkas_on_blocks: int | None = None,
    unbounded_norm_threshold: float = 1e7,
    max_gondzio_correctors: int = 2,
    sparse_schur_density_threshold: float = 0.30,
    sparse_schur_min_dim: int = 48,
    schur_factorization_mode: str = "auto",
    t_start: float | None = None,
    iteration_log: list[dict[str, Any]] | None = None,
    progress_callback: Callable[[dict[str, Any]], Any] | None = None,
    cancel_check: Callable[[], Any] | None = None,
) -> dict[str, Any]:
    """Executa Pontos Interiores Primal-Dual (Nesterov-Todd + Mehrotra Preditor-Corretor).

    Resolve:
        min_{z in R^m}   c_vec^T z + c0
        sujeito a        S_b(z) = F_{b,0} + sum_{j=0}^{m-1} z_j F_{b,j} >= 0   (b = 0..B_int-1)

    Otimizações ADR-015 (Ciclo 1):
    - Agrupa todos os blocos PSD escalares `1x1` em um único cone LP vetorial 1D
      (`s_lp`, `z_lp`, `F0_lp`, `F_lp`), eliminando chamadas matriciais `eigh`/`cholesky`/`svd`.
    - Pré-aloca buffers de trabalho in-place (`H`, `H_scaled_buf`, `H_work_buf`, vetores RHS/direção
      e matrizes temporárias por bloco PSD) para conter fragmentação de heap em `wasm32`,
      liberando explicitamente as referências antes do retorno.
    """
    m = int(c_vec.shape[0])
    n_blocks = len(blocks)
    total_order = sum(b.dim for b in blocks)
    z = np.array(z_init, dtype=np.float64, copy=True)
    z0_initial = z.copy()
    c_scale = max(1.0, float(np.linalg.norm(c_vec)))
    c_norm = float(np.linalg.norm(c_vec))

    # -----------------------------------------------------------------------
    # Particionar blocos 1x1 (cone LP 1D unificado) vs blocos PSD (dim >= 2)
    # -----------------------------------------------------------------------
    lp_indices: list[int] = [i for i, b in enumerate(blocks) if b.dim == 1]
    psd_indices: list[int] = [i for i, b in enumerate(blocks) if b.dim > 1]
    psd_blocks: list[_InternalConeBlock] = [blocks[i] for i in psd_indices]
    q_lp = len(lp_indices)
    n_psd_blocks = len(psd_blocks)

    # -----------------------------------------------------------------------
    # Pré-alocar workspace do cone LP 1D (quando q_lp > 0)
    # -----------------------------------------------------------------------
    F0_lp: np.ndarray | None = None
    f_lp_row_norms: np.ndarray | None = None
    F_lp_dense: np.ndarray | None = None
    F_lp_scaled: np.ndarray | None = None
    F_lp_csr: scipy.sparse.csr_matrix | None = None
    F_lp_csc: scipy.sparse.csc_matrix | None = None
    use_sparse_lp = False

    s_lp: np.ndarray | None = None
    z_lp: np.ndarray | None = None
    s_lp_eval: np.ndarray | None = None
    s_lp_trial: np.ndarray | None = None
    z_lp_trial: np.ndarray | None = None
    rp_lp: np.ndarray | None = None
    s_lp_safe: np.ndarray | None = None
    w_lp: np.ndarray | None = None
    ds_lp_aff: np.ndarray | None = None
    dz_lp_aff: np.ndarray | None = None
    rc_lp: np.ndarray | None = None
    ds_lp: np.ndarray | None = None
    dz_lp: np.ndarray | None = None
    lp_vec_buf: np.ndarray | None = None
    lp_vec_buf2: np.ndarray | None = None

    if q_lp > 0:
        F0_lp = np.empty((q_lp,), dtype=np.float64)
        f_lp_row_norms = np.empty((q_lp,), dtype=np.float64)
        nnz_lp = 0
        for pos, orig_i in enumerate(lp_indices):
            blk = blocks[orig_i]
            F0_lp[pos] = float(blk.F0[0, 0])
            f_lp_row_norms[pos] = blk._f_norm_sum
            nnz_lp += int(blk._active_keys.size)

        use_sparse_lp = (q_lp * m > 16384) and (nnz_lp < int(0.15 * q_lp * m))
        if use_sparse_lp:
            lp_rows_parts: list[np.ndarray] = []
            lp_cols_parts: list[np.ndarray] = []
            lp_vals_parts: list[np.ndarray] = []
            for pos, orig_i in enumerate(lp_indices):
                blk = blocks[orig_i]
                ak = blk._active_keys
                if ak.size > 0:
                    assert blk._F_cols is not None
                    lp_rows_parts.append(np.full((ak.size,), pos, dtype=np.int32))
                    lp_cols_parts.append(ak.astype(np.int32, copy=False))
                    lp_vals_parts.append(blk._F_cols[0, :])
            if lp_rows_parts:
                F_lp_csr = scipy.sparse.csr_matrix(
                    (
                        np.concatenate(lp_vals_parts),
                        (np.concatenate(lp_rows_parts), np.concatenate(lp_cols_parts)),
                    ),
                    shape=(q_lp, m),
                    dtype=np.float64,
                )
            else:
                F_lp_csr = scipy.sparse.csr_matrix((q_lp, m), dtype=np.float64)
            F_lp_csc = F_lp_csr.tocsc()
        else:
            F_lp_dense = np.zeros((q_lp, m), dtype=np.float64)
            for pos, orig_i in enumerate(lp_indices):
                blk = blocks[orig_i]
                if blk._active_keys.size > 0:
                    assert blk._F_cols is not None
                    F_lp_dense[pos, blk._active_keys] = blk._F_cols[0, :]
            F_lp_scaled = np.empty((q_lp, m), dtype=np.float64)

        s_lp = np.empty((q_lp,), dtype=np.float64)
        s_lp_eval = np.empty((q_lp,), dtype=np.float64)
        s_lp_trial = np.empty((q_lp,), dtype=np.float64)
        z_lp_trial = np.empty((q_lp,), dtype=np.float64)
        rp_lp = np.empty((q_lp,), dtype=np.float64)
        s_lp_safe = np.empty((q_lp,), dtype=np.float64)
        w_lp = np.empty((q_lp,), dtype=np.float64)
        ds_lp_aff = np.empty((q_lp,), dtype=np.float64)
        dz_lp_aff = np.empty((q_lp,), dtype=np.float64)
        rc_lp = np.empty((q_lp,), dtype=np.float64)
        ds_lp = np.empty((q_lp,), dtype=np.float64)
        dz_lp = np.empty((q_lp,), dtype=np.float64)
        lp_vec_buf = np.empty((q_lp,), dtype=np.float64)
        lp_vec_buf2 = np.empty((q_lp,), dtype=np.float64)

        if use_sparse_lp:
            assert F_lp_csr is not None
            s_lp[:] = F_lp_csr @ z
        else:
            assert F_lp_dense is not None
            np.matmul(F_lp_dense, z, out=s_lp)
        s_lp += F0_lp
        bad_lp = s_lp <= 0.0
        if np.any(bad_lp):
            s_lp[bad_lp] = s_lp[bad_lp] + np.maximum(1e-3, -s_lp[bad_lp] + 1e-2)
        z_lp = np.full((q_lp,), c_scale, dtype=np.float64)

    # -----------------------------------------------------------------------
    # Pré-alocar workspace de Schur e vetores de direção (tamanho m)
    # -----------------------------------------------------------------------
    H: np.ndarray = np.empty((m, m), dtype=np.float64)
    H_scaled_buf: np.ndarray = np.empty((m, m), dtype=np.float64)
    H_work_buf: np.ndarray = np.empty((m, m), dtype=np.float64, order="F")
    inv_d_buf: np.ndarray = np.empty((m,), dtype=np.float64)
    adj: np.ndarray = np.empty((m,), dtype=np.float64)
    r_d: np.ndarray = np.empty((m,), dtype=np.float64)
    rhs_aff: np.ndarray = np.empty((m,), dtype=np.float64)
    rhs_cor: np.ndarray = np.empty((m,), dtype=np.float64)
    dz_aff: np.ndarray = np.empty((m,), dtype=np.float64)
    dz: np.ndarray = np.empty((m,), dtype=np.float64)
    z_trial: np.ndarray = np.empty((m,), dtype=np.float64)
    rhs_scaled_buf: np.ndarray = np.empty((m,), dtype=np.float64)
    res_s_buf: np.ndarray = np.empty((m,), dtype=np.float64)
    m_scratch: np.ndarray = np.empty((m,), dtype=np.float64)

    # -----------------------------------------------------------------------
    # Pré-alocar workspace por bloco PSD (dim >= 2)
    # -----------------------------------------------------------------------
    eye_psd: list[np.ndarray] = []
    diag_psd: list[np.ndarray] = []
    S_psd_list: list[np.ndarray] = []
    Z_psd_list: list[np.ndarray] = []
    S_eval_bufs: list[np.ndarray] = []
    S_trial_bufs: list[np.ndarray] = []
    Z_trial_bufs: list[np.ndarray] = []
    cho_S_bufs: list[np.ndarray] = []
    cho_S_trial_bufs: list[np.ndarray] = []
    cho_Z_bufs: list[np.ndarray] = []
    cho_Z_trial_bufs: list[np.ndarray] = []
    cho_S_psd: list[tuple[np.ndarray, bool]] = []
    cho_Z_psd: list[tuple[np.ndarray, bool]] = []
    R_p_psd_bufs: list[np.ndarray] = []
    R_p_hat_bufs: list[np.ndarray] = []
    cols_bufs: list[np.ndarray | None] = []
    W_psd_bufs: list[np.ndarray] = []
    gram_bufs: list[np.ndarray | None] = []
    dS_tilde_aff_bufs: list[np.ndarray] = []
    dZ_tilde_aff_bufs: list[np.ndarray] = []
    M_cor_bufs: list[np.ndarray] = []
    dZ_psd_bufs: list[np.ndarray] = []
    tmp1_bufs: list[np.ndarray] = []
    tmp2_bufs: list[np.ndarray] = []
    tmp3_bufs: list[np.ndarray] = []
    act_vec_bufs: list[np.ndarray | None] = []
    is_full_m: list[bool] = []
    G_invT_psd: list[np.ndarray] = [np.empty((0, 0), dtype=np.float64)] * n_psd_blocks
    lam_psd: list[np.ndarray] = [np.empty((0,), dtype=np.float64)] * n_psd_blocks

    for blk in psd_blocks:
        dim = blk.dim
        n_act = int(blk._active_keys.size)
        eye_b = np.eye(dim, dtype=np.float64)
        diag_b: np.ndarray = np.arange(dim, dtype=np.intp)
        eye_psd.append(eye_b)
        diag_psd.append(diag_b)

        S_b: np.ndarray = np.empty((dim, dim), dtype=np.float64)
        tmp1_b: np.ndarray = np.empty((dim, dim), dtype=np.float64)
        tmp2_b: np.ndarray = np.empty((dim, dim), dtype=np.float64)
        cho_s_work: np.ndarray = np.empty((dim, dim), dtype=np.float64, order="F")
        cho_s_trial: np.ndarray = np.empty((dim, dim), dtype=np.float64, order="F")
        cho_z_work: np.ndarray = np.empty((dim, dim), dtype=np.float64, order="F")
        cho_z_trial: np.ndarray = np.empty((dim, dim), dtype=np.float64, order="F")

        blk.evaluate_into(z, S_b, tmp1_b)
        cho_s = _safe_cholesky_buf(S_b, cho_s_work)
        if cho_s is None:
            eigs = np.linalg.eigvalsh(S_b)
            shift = max(1e-3, -float(np.min(eigs)) + 1e-2)
            S_b[diag_b, diag_b] += shift
            _sym_into(S_b, tmp1_b)
            np.copyto(S_b, tmp1_b)
            cho_s = _safe_cholesky_buf(S_b, cho_s_work)
            assert cho_s is not None

        Z_b = c_scale * eye_b.copy()
        cho_z = _safe_cholesky_buf(Z_b, cho_z_work)
        assert cho_z is not None

        S_psd_list.append(S_b)
        Z_psd_list.append(Z_b)
        S_eval_bufs.append(np.empty((dim, dim), dtype=np.float64))
        S_trial_bufs.append(np.empty((dim, dim), dtype=np.float64))
        Z_trial_bufs.append(np.empty((dim, dim), dtype=np.float64))
        cho_S_bufs.append(cho_s_work)
        cho_S_trial_bufs.append(cho_s_trial)
        cho_Z_bufs.append(cho_z_work)
        cho_Z_trial_bufs.append(cho_z_trial)
        cho_S_psd.append(cho_s)
        cho_Z_psd.append(cho_z)
        R_p_psd_bufs.append(np.empty((dim, dim), dtype=np.float64))
        R_p_hat_bufs.append(np.empty((dim, dim), dtype=np.float64))
        cols_bufs.append(
            None
            if blk.schur_mode in ("F1", "F2")
            else np.empty((dim * (dim + 1) // 2, n_act), dtype=np.float64)
        )
        W_psd_bufs.append(np.empty((dim, dim), dtype=np.float64))
        gram_bufs.append(np.empty((n_act, n_act), dtype=np.float64) if n_act > 0 else None)
        dS_tilde_aff_bufs.append(np.empty((dim, dim), dtype=np.float64))
        dZ_tilde_aff_bufs.append(np.empty((dim, dim), dtype=np.float64))
        M_cor_bufs.append(np.empty((dim, dim), dtype=np.float64))
        dZ_psd_bufs.append(np.empty((dim, dim), dtype=np.float64))
        tmp1_bufs.append(tmp1_b)
        tmp2_bufs.append(tmp2_b)
        tmp3_bufs.append(np.empty((dim, dim), dtype=np.float64))
        act_vec_bufs.append(np.empty((n_act,), dtype=np.float64) if n_act > 0 else None)
        is_full_m.append(
            n_act == m
            and n_act > 0
            and int(blk._active_keys[0]) == 0
            and int(blk._active_keys[-1]) == m - 1
        )

    def _psd_adjoint_hat(pos: int, T_mat: np.ndarray, act_buf: np.ndarray) -> None:
        cols_b = cols_bufs[pos]
        if cols_b is not None:
            np.matmul(cols_b.T, _mat_to_svec(T_mat), out=act_buf)
        else:
            G_invT_b = G_invT_psd[pos]
            t2 = tmp2_bufs[pos]
            t3 = tmp3_bufs[pos]
            np.matmul(G_invT_b, T_mat, out=t2)
            np.matmul(t2, G_invT_b.T, out=t3)
            psd_blocks[pos].adjoint_active(t3, act_buf)

    def _psd_forward_hat(pos: int, v_act: np.ndarray, out_mat: np.ndarray) -> None:
        cols_b = cols_bufs[pos]
        if cols_b is not None:
            _svec_to_mat_into(cols_b @ v_act, out_mat)
        else:
            G_invT_b = G_invT_psd[pos]
            t2 = tmp2_bufs[pos]
            t3 = tmp3_bufs[pos]
            psd_blocks[pos].forward_active(v_act, t2)
            np.matmul(G_invT_b.T, t2, out=t3)
            np.matmul(t3, G_invT_b, out=out_mat)

    # Pré-computar metadados de Fase I (sub-blocos de Farkas e índices originais) fora do laço
    n_check_p1 = check_farkas_on_blocks if check_farkas_on_blocks is not None else n_blocks
    lp_check_pos = np.asarray(
        [pos for pos, orig_i in enumerate(lp_indices) if orig_i < n_check_p1], dtype=np.intp
    )
    psd_check_pos = [pos for pos, orig_i in enumerate(psd_indices) if orig_i < n_check_p1]
    sub_blocks_farkas: list[_InternalConeBlock] | None = None
    if check_farkas_on_blocks is not None:
        m_orig_f = m - 1
        sub_blocks_farkas = [
            _InternalConeBlock(
                name=b.name,
                dim=b.dim,
                F0=b.F0,
                F_terms={j: fj for j, fj in b.F_terms.items() if j < m_orig_f},
            )
            for b in blocks[:check_farkas_on_blocks]
        ]

    history: list[IterationRecord] = []
    iter_log: list[dict[str, Any]] = iteration_log if iteration_log is not None else []
    t0 = t_start if t_start is not None else time.perf_counter()
    solver_status = "max_iterations"
    farkas_candidate: list[np.ndarray] | None = None
    recession_candidate: np.ndarray | None = None
    factorizations = 0
    sparse_factorizations = 0
    dense_factorizations = 0
    gondzio_attempted = 0
    gondzio_accepted = 0
    best_opt_score = float("inf")
    best_opt_rp = float("inf")
    best_opt_rd = float("inf")
    best_opt_stagnant = 0
    cond_H = 1.0
    best_opt_state: (
        tuple[
            np.ndarray,
            np.ndarray | None,
            np.ndarray | None,
            list[np.ndarray],
            list[tuple[np.ndarray, bool]],
        ]
        | None
    ) = None

    for it in range(max_iter):
        if callable(cancel_check) and cancel_check():
            raise CancelledError("Resolução SDP cancelada cooperativamente via cancel_check.")
        # 1. Avaliar folgas primais exatas, gap de complementaridade e resíduo dual
        lp_eval_pos = True
        if q_lp > 0:
            assert (
                s_lp_eval is not None
                and F0_lp is not None
                and s_lp is not None
                and z_lp is not None
            )
            assert rp_lp is not None and f_lp_row_norms is not None
            if use_sparse_lp:
                assert F_lp_csr is not None
                s_lp_eval[:] = F_lp_csr @ z
            else:
                assert F_lp_dense is not None
                np.matmul(F_lp_dense, z, out=s_lp_eval)
            s_lp_eval += F0_lp
            lp_eval_pos = bool(np.all(np.isfinite(s_lp_eval)) and np.all(s_lp_eval > 0.0))

        psd_eval_pos = True
        cho_eval_psd: list[tuple[np.ndarray, bool]] = []
        for pos, blk in enumerate(psd_blocks):
            blk.evaluate_into(z, S_eval_bufs[pos], tmp1_bufs[pos])
            if psd_eval_pos and lp_eval_pos:
                c_ev = _safe_cholesky_buf(S_eval_bufs[pos], cho_S_trial_bufs[pos])
                if c_ev is None:
                    psd_eval_pos = False
                else:
                    cho_eval_psd.append(c_ev)

        if lp_eval_pos and psd_eval_pos:
            if q_lp > 0:
                assert s_lp is not None and s_lp_eval is not None
                np.copyto(s_lp, s_lp_eval)
            for pos in range(n_psd_blocks):
                np.copyto(S_psd_list[pos], S_eval_bufs[pos])
                if cho_eval_psd[pos][0] is cho_S_trial_bufs[pos]:
                    cho_S_bufs[pos], cho_S_trial_bufs[pos] = cho_S_trial_bufs[pos], cho_S_bufs[pos]
                cho_S_psd[pos] = cho_eval_psd[pos]

        rp_norm = 0.0
        gap = 0.0
        adj.fill(0.0)
        dual_scale = 1.0 + c_norm
        dual_f0_dot = 0.0
        comp_scale = 1.0
        min_eig_p = float("inf")
        min_eig_d = float("inf")

        if q_lp > 0:
            assert s_lp is not None and s_lp_eval is not None and z_lp is not None
            assert rp_lp is not None and F0_lp is not None and f_lp_row_norms is not None
            np.subtract(s_lp, s_lp_eval, out=rp_lp)
            rp_norm = max(rp_norm, float(np.max(np.abs(rp_lp))))
            gap += float(np.dot(s_lp, z_lp))
            if use_sparse_lp:
                assert F_lp_csc is not None
                adj += F_lp_csc.T @ z_lp
            else:
                assert F_lp_dense is not None
                np.matmul(F_lp_dense.T, z_lp, out=adj)
            dual_scale += float(np.dot(f_lp_row_norms, np.abs(z_lp)))
            dual_f0_dot += float(np.dot(F0_lp, z_lp))
            comp_scale += float(np.dot(np.abs(s_lp), np.abs(z_lp)))
            min_eig_p = min(min_eig_p, float(np.min(s_lp_eval)))
            min_eig_d = min(min_eig_d, float(np.min(z_lp)))

        for pos, blk in enumerate(psd_blocks):
            S_b = S_psd_list[pos]
            S_ev = S_eval_bufs[pos]
            Z_b = Z_psd_list[pos]
            np.subtract(S_b, S_ev, out=R_p_psd_bufs[pos])
            rp_norm = max(rp_norm, float(np.linalg.norm(R_p_psd_bufs[pos], "fro")))
            gap += float(np.sum(S_b * Z_b))
            z_norm_b = float(np.linalg.norm(Z_b, "fro"))
            if blk._active_keys.size > 0:
                act_buf = act_vec_bufs[pos]
                assert act_buf is not None
                blk.adjoint_active(Z_b, act_buf)
                if is_full_m[pos]:
                    adj += act_buf
                else:
                    adj[blk._active_keys] += act_buf
                dual_scale += blk._f_norm_sum * z_norm_b
            dual_f0_dot += float(np.sum(blk.F0 * Z_b))
            comp_scale += float(np.linalg.norm(S_b, "fro")) * z_norm_b
            min_eig_p = min(min_eig_p, float(np.min(np.linalg.eigvalsh(S_ev))))
            min_eig_d = min(min_eig_d, float(np.min(np.linalg.eigvalsh(Z_b))))

        mu = gap / max(1, total_order)
        np.subtract(c_vec, adj, out=r_d)
        r_d_rel = float(np.linalg.norm(r_d) / dual_scale)

        primal_obj = float(np.dot(c_vec, z) + c0)
        dual_obj = float(c0 - dual_f0_dot)
        rel_gap = abs(primal_obj - dual_obj) / (1.0 + abs(primal_obj) + abs(dual_obj))
        comp_rel = abs(gap) / comp_scale

        def _record_iter_log(alpha_step: float) -> None:
            entry = {
                "iter": int(it + 1),
                "max_iters": int(max_iter),
                "gap": float(gap),
                "primal_res": float(rp_norm),
                "dual_res": float(r_d_rel),
                "min_eig": float(min_eig_p),
                "alpha": float(alpha_step),
                "elapsed_ms": float((time.perf_counter() - t0) * 1000.0),
            }
            iter_log.append(entry)
            if callable(progress_callback):
                try:
                    progress_callback(entry)
                except Exception:
                    pass

        # Parada antecipada de Fase I assim que atingirmos ponto estritamente interior
        if stop_on_negative_obj_margin is not None and primal_obj < -stop_on_negative_obj_margin:
            np.copyto(m_scratch, z)
            m_scratch[m - 1] = 0.0
            orig_min_eig = float("inf")
            if lp_check_pos.size > 0:
                assert F0_lp is not None and lp_vec_buf is not None
                if use_sparse_lp:
                    assert F_lp_csr is not None
                    lp_vec_buf[:] = F_lp_csr @ m_scratch
                else:
                    assert F_lp_dense is not None
                    np.matmul(F_lp_dense, m_scratch, out=lp_vec_buf)
                lp_vec_buf += F0_lp
                orig_min_eig = min(orig_min_eig, float(np.min(lp_vec_buf[lp_check_pos])))
            for pos in psd_check_pos:
                psd_blocks[pos].evaluate_into(m_scratch, tmp2_bufs[pos], tmp1_bufs[pos])
                orig_min_eig = min(orig_min_eig, float(np.min(np.linalg.eigvalsh(tmp2_bufs[pos]))))
            if orig_min_eig > 0.5 * stop_on_negative_obj_margin:
                history.append(
                    IterationRecord(
                        iteration=it,
                        phase=phase_label,
                        mu=mu,
                        primal_obj=primal_obj,
                        dual_obj=dual_obj,
                        duality_gap=gap,
                        dual_residual_rel=r_d_rel,
                        eq_residual_rel=0.0,
                        min_eig_primal=min_eig_p,
                        min_eig_dual=min_eig_d,
                        alpha_primal=0.0,
                        alpha_dual=0.0,
                        kkt_condition_number=1.0,
                        sigma=0.0,
                        step_norm=0.0,
                    )
                )
                _record_iter_log(0.0)
                solver_status = "optimal"
                break

        # Em Fase I, checar se o dual atual já projeta para um certificado de Farkas estrito
        if check_farkas_on_blocks is not None and primal_obj > 0.0:
            assert sub_blocks_farkas is not None
            orig_Z: list[np.ndarray] = [None] * check_farkas_on_blocks  # type: ignore[list-item]
            orig_W: list[np.ndarray] = [None] * check_farkas_on_blocks  # type: ignore[list-item]
            if q_lp > 0:
                assert s_lp is not None and z_lp is not None
                for pos, orig_i in enumerate(lp_indices):
                    if orig_i < check_farkas_on_blocks:
                        orig_Z[orig_i] = np.array([[float(z_lp[pos])]], dtype=np.float64)
                        orig_W[orig_i] = np.array(
                            [[1.0 / max(float(s_lp[pos]), 1e-30)]], dtype=np.float64
                        )
            for pos, orig_i in enumerate(psd_indices):
                if orig_i < check_farkas_on_blocks:
                    orig_Z[orig_i] = Z_psd_list[pos]
                    orig_W[orig_i] = _cho_solve_mat(cho_S_psd[pos], eye_psd[pos])
            m_orig = m - 1
            Z_proj = _project_dual_onto_subspace(
                sub_blocks_farkas,
                m_orig,
                orig_Z,
                np.zeros((m_orig,), dtype=np.float64),
                weight_mats=orig_W,
            )
            if Z_proj is not None:
                Z_strict = _validate_strict_farkas_certificate(sub_blocks_farkas, m_orig, Z_proj)
                if Z_strict is not None:
                    farkas_candidate = Z_strict
                    if it >= 3 or (comp_rel <= 1e-3 and r_d_rel <= 1e-4):
                        history.append(
                            IterationRecord(
                                iteration=it,
                                phase=phase_label,
                                mu=mu,
                                primal_obj=primal_obj,
                                dual_obj=dual_obj,
                                duality_gap=gap,
                                dual_residual_rel=r_d_rel,
                                eq_residual_rel=0.0,
                                min_eig_primal=min_eig_p,
                                min_eig_dual=min_eig_d,
                                alpha_primal=0.0,
                                alpha_dual=0.0,
                                kkt_condition_number=1.0,
                                sigma=0.0,
                                step_norm=0.0,
                            )
                        )
                        _record_iter_log(0.0)
                        solver_status = "primal_infeasible"
                        break

        # Critério de convergência primal-dual (alinhado ao verificador independente)
        primal_slack_err = rp_norm
        if (
            min_eig_p >= -1e-9
            and r_d_rel <= tol_feas
            and max(rel_gap, comp_rel) <= tol_gap
            and primal_slack_err <= tol_feas
        ):
            history.append(
                IterationRecord(
                    iteration=it,
                    phase=phase_label,
                    mu=mu,
                    primal_obj=primal_obj,
                    dual_obj=dual_obj,
                    duality_gap=gap,
                    dual_residual_rel=r_d_rel,
                    eq_residual_rel=0.0,
                    min_eig_primal=min_eig_p,
                    min_eig_dual=min_eig_d,
                    alpha_primal=0.0,
                    alpha_dual=0.0,
                    kkt_condition_number=1.0,
                    sigma=0.0,
                    step_norm=0.0,
                )
            )
            _record_iter_log(0.0)
            solver_status = "optimal"
            break

        # Salvaguarda de piso numérico float64 e progresso insuficiente em Fase II (paridade com HSDE 1b'):
        # se já atingimos <= 1e-9 (ou <= 1e-8 com cond_H >= 1e10) em primal/dual/gap e os resíduos
        # saltam >10x ou estagnam por >= 3 iterações sem melhora >= 10%, restaurar melhor iterado.
        if check_farkas_on_blocks is None and min_eig_p >= -1e-8:
            cur_score_p2 = max(rel_gap, comp_rel, r_d_rel, primal_slack_err)
            in_floor_band_p2 = cur_score_p2 <= 1e-9 or (cur_score_p2 <= 1e-8 and cond_H >= 1e10)
            if in_floor_band_p2:
                if best_opt_state is None or cur_score_p2 <= 0.9 * best_opt_score:
                    best_opt_stagnant = 0
                else:
                    best_opt_stagnant += 1
                if cur_score_p2 < best_opt_score:
                    best_opt_score = cur_score_p2
                    best_opt_rp = primal_slack_err
                    best_opt_rd = r_d_rel
                    best_opt_state = (
                        z.copy(),
                        z_lp.copy() if z_lp is not None else None,
                        s_lp.copy() if s_lp is not None else None,
                        [Zb.copy() for Zb in Z_psd_list],
                        [
                            (cho_S_psd[pos][0].copy(), cho_S_psd[pos][1])
                            for pos in range(n_psd_blocks)
                        ],
                    )
            elif best_opt_state is not None:
                best_opt_stagnant += 1

            if best_opt_state is not None:
                jumped_10x_p2 = best_opt_score <= 1e-9 and (
                    primal_slack_err > 10.0 * max(best_opt_rp, 1e-12)
                    or r_d_rel > 10.0 * max(best_opt_rd, 1e-12)
                )
                stagnated_p2 = best_opt_stagnant >= 3 and (
                    best_opt_score <= 1e-9 or (best_opt_score <= 1e-8 and cond_H >= 1e10)
                )
                if jumped_10x_p2 or stagnated_p2:
                    np.copyto(z, best_opt_state[0])
                    if q_lp > 0 and best_opt_state[1] is not None and best_opt_state[2] is not None:
                        assert z_lp is not None and s_lp is not None
                        np.copyto(z_lp, best_opt_state[1])
                        np.copyto(s_lp, best_opt_state[2])
                    for pos in range(n_psd_blocks):
                        np.copyto(Z_psd_list[pos], best_opt_state[3][pos])
                        cho_S_psd[pos] = best_opt_state[4][pos]
                    history.append(
                        IterationRecord(
                            iteration=it,
                            phase=phase_label,
                            mu=mu,
                            primal_obj=primal_obj,
                            dual_obj=dual_obj,
                            duality_gap=gap,
                            dual_residual_rel=r_d_rel,
                            eq_residual_rel=0.0,
                            min_eig_primal=min_eig_p,
                            min_eig_dual=min_eig_d,
                            alpha_primal=0.0,
                            alpha_dual=0.0,
                            kkt_condition_number=1.0,
                            sigma=0.0,
                            step_norm=0.0,
                        )
                    )
                    _record_iter_log(0.0)
                    solver_status = "optimal"
                    break

        # 2. Escalonamento de Nesterov-Todd (NT) e montagem in-place da matriz de Schur H
        # 2a. Cone LP 1D unificado (blocos 1x1): w_lp = z_lp / s_lp, H = F_lp.T @ (w_lp[:, None] * F_lp)
        if q_lp > 0:
            assert (
                s_lp is not None and z_lp is not None and s_lp_safe is not None and w_lp is not None
            )
            np.maximum(s_lp, 1e-30, out=s_lp_safe)
            np.divide(z_lp, s_lp_safe, out=w_lp)
            if use_sparse_lp:
                assert F_lp_csc is not None and F_lp_csr is not None
                H.fill(0.0)
                H += (F_lp_csc.T @ F_lp_csr.multiply(w_lp[:, None])).toarray()
            else:
                assert F_lp_dense is not None and F_lp_scaled is not None
                np.multiply(F_lp_dense, w_lp[:, None], out=F_lp_scaled)
                np.matmul(F_lp_dense.T, F_lp_scaled, out=H)
        else:
            H.fill(0.0)

        # 2b. Blocos PSD (dim >= 2): montagem de Schur F1/F2 esparsa ou F3 BLAS denso in-place em H
        for pos, blk in enumerate(psd_blocks):
            _, G_invT_b, lam_b = _nt_scaling_factors(cho_S_psd[pos], cho_Z_psd[pos])
            G_invT_psd[pos] = G_invT_b
            lam_psd[pos] = lam_b
            active_keys = blk._active_keys
            n_act = int(active_keys.size)
            cols = cols_bufs[pos]
            tmp1 = tmp1_bufs[pos]
            tmp2 = tmp2_bufs[pos]

            np.matmul(G_invT_b.T, R_p_psd_bufs[pos], out=tmp1)
            np.matmul(tmp1, G_invT_b, out=tmp2)
            _sym_into(tmp2, R_p_hat_bufs[pos])

            if n_act > 0:
                gram = gram_bufs[pos]
                assert gram is not None
                if cols is None:
                    # Fórmulas F1 / F2 (Fujisawa-Kojima-Nakata 1997): W = G_invT @ G_invT.T
                    W_b = W_psd_bufs[pos]
                    np.matmul(G_invT_b, G_invT_b.T, out=tmp1)
                    _sym_into(tmp1, W_b)
                    blk.assemble_schur_block(W_b, gram)
                else:
                    if blk._F_cols is not None and n_act >= 4:
                        _fill_f3_scaled_cols(blk._F_cols, G_invT_b, blk.dim, cols)
                    else:
                        sparse_terms = blk._sparse_terms
                        for idx, j_raw in enumerate(active_keys):
                            j = int(j_raw)
                            sp = sparse_terms.get(j)
                            if sp is not None:
                                r_sp, c_sp, v_sp = sp
                                np.matmul(
                                    G_invT_b[r_sp, :].T, v_sp[:, None] * G_invT_b[c_sp, :], out=tmp1
                                )
                            else:
                                np.matmul(G_invT_b.T, blk.F_terms[j], out=tmp2)
                                np.matmul(tmp2, G_invT_b, out=tmp1)
                            _sym_into(tmp1, tmp2)
                            cols[:, idx] = _mat_to_svec(tmp2)
                    np.matmul(cols.T, cols, out=gram)
                if is_full_m[pos]:
                    H += gram
                else:
                    H[np.ix_(active_keys, active_keys)] += gram

        # Fatorar o sistema de Schur uma única vez por iteração usando buffers pré-alocados
        fac_H = _factor_symmetric_system(
            H,
            H_scaled_buf=H_scaled_buf,
            H_work_buf=H_work_buf,
            inv_d_buf=inv_d_buf,
            sparse_density_threshold=sparse_schur_density_threshold,
            sparse_min_dim=sparse_schur_min_dim,
            factorization_mode=schur_factorization_mode,
        )
        factorizations += 1
        if fac_H.mode == "sparse_splu":
            sparse_factorizations += 1
        else:
            dense_factorizations += 1
        cond_H = fac_H.cond

        # 3. Passo Preditor Afim de Mehrotra (sigma = 0)
        np.negative(r_d, out=rhs_aff)
        if q_lp > 0:
            assert (
                w_lp is not None
                and rp_lp is not None
                and z_lp is not None
                and lp_vec_buf is not None
            )
            np.multiply(w_lp, rp_lp, out=lp_vec_buf)
            lp_vec_buf -= z_lp
            if use_sparse_lp:
                assert F_lp_csc is not None
                rhs_aff += F_lp_csc.T @ lp_vec_buf
            else:
                assert F_lp_dense is not None
                np.matmul(F_lp_dense.T, lp_vec_buf, out=m_scratch)
                rhs_aff += m_scratch

        for pos, blk in enumerate(psd_blocks):
            active_keys = blk._active_keys
            if active_keys.size > 0:
                tmp1 = tmp1_bufs[pos]
                np.copyto(tmp1, R_p_hat_bufs[pos])
                tmp1[diag_psd[pos], diag_psd[pos]] -= lam_psd[pos]
                act_buf = act_vec_bufs[pos]
                assert act_buf is not None
                _psd_adjoint_hat(pos, tmp1, act_buf)
                if is_full_m[pos]:
                    rhs_aff += act_buf
                else:
                    rhs_aff[active_keys] += act_buf

        _solve_factored_symmetric(
            fac_H,
            rhs_aff,
            out=dz_aff,
            rhs_scaled_buf=rhs_scaled_buf,
            res_s_buf=res_s_buf,
            mv_buf=m_scratch,
        )

        # Checar se dz_aff revela direção recessiva ilimitada (c^T dz_aff < 0 e F_lin >= 0)
        dz_aff_norm = float(np.linalg.norm(dz_aff))
        if (
            check_farkas_on_blocks is None
            and float(np.dot(c_vec, dz_aff)) < -1e-7 * c_scale * dz_aff_norm
        ):
            min_lin_eig = float("inf")
            if q_lp > 0:
                assert lp_vec_buf is not None
                if use_sparse_lp:
                    assert F_lp_csr is not None
                    lp_vec_buf[:] = F_lp_csr @ dz_aff
                else:
                    assert F_lp_dense is not None
                    np.matmul(F_lp_dense, dz_aff, out=lp_vec_buf)
                min_lin_eig = min(min_lin_eig, float(np.min(lp_vec_buf)))
            for blk in psd_blocks:
                min_lin_eig = min(
                    min_lin_eig, float(np.min(np.linalg.eigvalsh(blk.evaluate_linear(dz_aff))))
                )
            if dz_aff_norm > 1e-12 and min_lin_eig >= -1e-10 * dz_aff_norm:
                recession_candidate = dz_aff / dz_aff_norm
                history.append(
                    IterationRecord(
                        iteration=it,
                        phase=phase_label,
                        mu=mu,
                        primal_obj=primal_obj,
                        dual_obj=dual_obj,
                        duality_gap=gap,
                        dual_residual_rel=r_d_rel,
                        eq_residual_rel=0.0,
                        min_eig_primal=min_eig_p,
                        min_eig_dual=min_eig_d,
                        alpha_primal=1.0,
                        alpha_dual=0.0,
                        kkt_condition_number=cond_H,
                        sigma=0.0,
                        step_norm=dz_aff_norm,
                    )
                )
                _record_iter_log(1.0)
                solver_status = "dual_infeasible"
                break

        alpha_p_aff = 1.0
        alpha_d_aff = 1.0

        if q_lp > 0:
            assert s_lp is not None and z_lp is not None and s_lp_safe is not None
            assert (
                rp_lp is not None
                and w_lp is not None
                and ds_lp_aff is not None
                and dz_lp_aff is not None
            )
            if use_sparse_lp:
                assert F_lp_csr is not None
                ds_lp_aff[:] = F_lp_csr @ dz_aff
            else:
                assert F_lp_dense is not None
                np.matmul(F_lp_dense, dz_aff, out=ds_lp_aff)
            ds_lp_aff -= rp_lp
            np.multiply(w_lp, ds_lp_aff, out=dz_lp_aff)
            dz_lp_aff += z_lp
            np.negative(dz_lp_aff, out=dz_lp_aff)

            if not np.all(np.isfinite(ds_lp_aff)):
                alpha_p_aff = 0.0
            else:
                neg_p = ds_lp_aff < -1e-15 * s_lp_safe
                if np.any(neg_p):
                    alpha_p_aff = min(
                        alpha_p_aff, step_fraction * float(np.min(-s_lp[neg_p] / ds_lp_aff[neg_p]))
                    )
            if not np.all(np.isfinite(dz_lp_aff)):
                alpha_d_aff = 0.0
            else:
                neg_d = dz_lp_aff < -1e-15 * np.maximum(z_lp, 1e-30)
                if np.any(neg_d):
                    alpha_d_aff = min(
                        alpha_d_aff, step_fraction * float(np.min(-z_lp[neg_d] / dz_lp_aff[neg_d]))
                    )

        for pos, blk in enumerate(psd_blocks):
            active_keys = blk._active_keys
            tmp1 = tmp1_bufs[pos]
            tmp2 = tmp2_bufs[pos]
            ds_t = dS_tilde_aff_bufs[pos]
            dz_t = dZ_tilde_aff_bufs[pos]
            if active_keys.size > 0:
                dz_act = dz_aff if is_full_m[pos] else dz_aff[active_keys]
                _psd_forward_hat(pos, dz_act, tmp1)
                tmp1 -= R_p_hat_bufs[pos]
                _sym_into(tmp1, ds_t)
            else:
                np.negative(R_p_hat_bufs[pos], out=tmp1)
                _sym_into(tmp1, ds_t)
            np.negative(ds_t, out=dz_t)
            dz_t[diag_psd[pos], diag_psd[pos]] -= lam_psd[pos]
            alpha_p_aff = min(
                alpha_p_aff,
                step_fraction
                * _max_step_scaled_identity(lam_psd[pos], ds_t, work1=tmp1, work2=tmp2),
            )
            alpha_d_aff = min(
                alpha_d_aff,
                step_fraction
                * _max_step_scaled_identity(lam_psd[pos], dz_t, work1=tmp1, work2=tmp2),
            )

        gap_aff = 0.0
        if q_lp > 0:
            assert (
                s_lp is not None
                and z_lp is not None
                and ds_lp_aff is not None
                and dz_lp_aff is not None
            )
            assert lp_vec_buf is not None and lp_vec_buf2 is not None
            np.multiply(ds_lp_aff, alpha_p_aff, out=lp_vec_buf)
            lp_vec_buf += s_lp
            np.multiply(dz_lp_aff, alpha_d_aff, out=lp_vec_buf2)
            lp_vec_buf2 += z_lp
            gap_aff += float(np.dot(lp_vec_buf, lp_vec_buf2))

        for pos in range(n_psd_blocks):
            tmp1 = tmp1_bufs[pos]
            tmp2 = tmp2_bufs[pos]
            np.multiply(dS_tilde_aff_bufs[pos], alpha_p_aff, out=tmp1)
            tmp1[diag_psd[pos], diag_psd[pos]] += lam_psd[pos]
            np.multiply(dZ_tilde_aff_bufs[pos], alpha_d_aff, out=tmp2)
            tmp2[diag_psd[pos], diag_psd[pos]] += lam_psd[pos]
            gap_aff += float(np.sum(tmp1 * tmp2))

        mu_aff = max(0.0, gap_aff / max(1, total_order))
        if r_d_rel > 1e-6:
            sigma_dyn_min = max(sigma_min, 0.12)
        elif r_d_rel > 1e-8:
            sigma_dyn_min = max(sigma_min, 0.05)
        else:
            sigma_dyn_min = sigma_min
        sigma = float(np.clip((mu_aff / max(mu, 1e-16)) ** 3, sigma_dyn_min, sigma_max))

        # 4. Passo Corretor-Centrador de Mehrotra (com termo de segunda ordem simetrizado no espaço NT)
        eta_meh = 1.0 if min(alpha_p_aff, alpha_d_aff) >= 0.05 else 0.0
        np.negative(r_d, out=rhs_cor)

        if q_lp > 0:
            assert (
                s_lp is not None and z_lp is not None and s_lp_safe is not None and w_lp is not None
            )
            assert (
                rp_lp is not None
                and rc_lp is not None
                and ds_lp_aff is not None
                and dz_lp_aff is not None
            )
            assert lp_vec_buf is not None and lp_vec_buf2 is not None
            np.multiply(s_lp, z_lp, out=rc_lp)
            np.subtract(sigma * mu, rc_lp, out=rc_lp)
            if eta_meh != 0.0:
                np.multiply(ds_lp_aff, dz_lp_aff, out=lp_vec_buf)
                rc_lp -= lp_vec_buf
            np.divide(rc_lp, s_lp_safe, out=lp_vec_buf)
            np.multiply(w_lp, rp_lp, out=lp_vec_buf2)
            lp_vec_buf += lp_vec_buf2
            if use_sparse_lp:
                assert F_lp_csc is not None
                rhs_cor += F_lp_csc.T @ lp_vec_buf
            else:
                assert F_lp_dense is not None
                np.matmul(F_lp_dense.T, lp_vec_buf, out=m_scratch)
                rhs_cor += m_scratch

        for pos, blk in enumerate(psd_blocks):
            lam_b = lam_psd[pos]
            tmp1 = tmp1_bufs[pos]
            tmp2 = tmp2_bufs[pos]
            M_cor_b = M_cor_bufs[pos]
            if eta_meh != 0.0:
                np.matmul(dS_tilde_aff_bufs[pos], dZ_tilde_aff_bufs[pos], out=tmp1)
                _sym_into(tmp1, tmp2)
                np.negative(tmp2, out=tmp1)
                tmp1[diag_psd[pos], diag_psd[pos]] += sigma * mu - lam_b * lam_b
            else:
                tmp1.fill(0.0)
                tmp1[diag_psd[pos], diag_psd[pos]] = sigma * mu - lam_b * lam_b
            np.add.outer(lam_b, lam_b, out=tmp2)
            np.maximum(tmp2, 1e-30, out=tmp2)
            tmp1 *= 2.0
            np.divide(tmp1, tmp2, out=tmp1)
            _sym_into(tmp1, M_cor_b)
            active_keys = blk._active_keys
            if active_keys.size > 0:
                np.add(M_cor_b, R_p_hat_bufs[pos], out=tmp1)
                act_buf = act_vec_bufs[pos]
                assert act_buf is not None
                _psd_adjoint_hat(pos, tmp1, act_buf)
                if is_full_m[pos]:
                    rhs_cor += act_buf
                else:
                    rhs_cor[active_keys] += act_buf

        _solve_factored_symmetric(
            fac_H,
            rhs_cor,
            out=dz,
            rhs_scaled_buf=rhs_scaled_buf,
            res_s_buf=res_s_buf,
            mv_buf=m_scratch,
        )

        alpha_p_max = float("inf")
        alpha_d_max = float("inf")

        if q_lp > 0:
            assert (
                s_lp is not None and z_lp is not None and s_lp_safe is not None and w_lp is not None
            )
            assert (
                rp_lp is not None and rc_lp is not None and ds_lp is not None and dz_lp is not None
            )
            assert lp_vec_buf is not None
            if use_sparse_lp:
                assert F_lp_csr is not None
                ds_lp[:] = F_lp_csr @ dz
            else:
                assert F_lp_dense is not None
                np.matmul(F_lp_dense, dz, out=ds_lp)
            ds_lp -= rp_lp
            np.divide(rc_lp, s_lp_safe, out=dz_lp)
            np.multiply(w_lp, ds_lp, out=lp_vec_buf)
            dz_lp -= lp_vec_buf

            if not np.all(np.isfinite(ds_lp)):
                alpha_p_max = 0.0
            else:
                neg_p = ds_lp < -1e-15 * s_lp_safe
                if np.any(neg_p):
                    alpha_p_max = min(alpha_p_max, float(np.min(-s_lp[neg_p] / ds_lp[neg_p])))
            if not np.all(np.isfinite(dz_lp)):
                alpha_d_max = 0.0
            else:
                neg_d = dz_lp < -1e-15 * np.maximum(z_lp, 1e-30)
                if np.any(neg_d):
                    alpha_d_max = min(alpha_d_max, float(np.min(-z_lp[neg_d] / dz_lp[neg_d])))

        for pos, blk in enumerate(psd_blocks):
            active_keys = blk._active_keys
            tmp1 = tmp1_bufs[pos]
            tmp2 = tmp2_bufs[pos]
            ds_t = dS_tilde_aff_bufs[pos]
            dz_t = dZ_tilde_aff_bufs[pos]
            if active_keys.size > 0:
                dz_act = dz if is_full_m[pos] else dz[active_keys]
                _psd_forward_hat(pos, dz_act, tmp1)
                tmp1 -= R_p_hat_bufs[pos]
                _sym_into(tmp1, ds_t)
            else:
                np.negative(R_p_hat_bufs[pos], out=tmp1)
                _sym_into(tmp1, ds_t)
            np.subtract(M_cor_bufs[pos], ds_t, out=tmp1)
            _sym_into(tmp1, dz_t)
            G_invT_b = G_invT_psd[pos]
            np.matmul(G_invT_b, dz_t, out=tmp1)
            np.matmul(tmp1, G_invT_b.T, out=tmp2)
            _sym_into(tmp2, dZ_psd_bufs[pos])

            alpha_p_max = min(
                alpha_p_max, _max_step_scaled_identity(lam_psd[pos], ds_t, work1=tmp1, work2=tmp2)
            )
            alpha_d_max = min(
                alpha_d_max, _max_step_scaled_identity(lam_psd[pos], dz_t, work1=tmp1, work2=tmp2)
            )

        alpha_p = min(1.0, step_fraction * alpha_p_max)
        alpha_d = min(1.0, step_fraction * alpha_d_max)

        # 4b. Múltiplos Corretores de Centralidade de Gondzio (1996, doi:10.1007/BF00249643)
        # Reutiliza a MESMA fatoração de Cholesky `fac_H` (O(m^2)) quando 0.05 <= min(alpha_p, alpha_d) < 0.95.
        alpha_min = min(alpha_p, alpha_d)
        if (
            max_gondzio_correctors > 0
            and 0.05 <= alpha_min < 0.95
            and mu > 1e-10
            and fac_H.cho is not None
        ):
            mu_target = max(sigma * mu, 1e-16)
            beta_min_g = 0.1
            beta_max_g = 10.0
            for _g_idx in range(max_gondzio_correctors):
                if alpha_min >= 0.95:
                    break
                gondzio_attempted += 1
                alpha_trial_p = min(1.0, alpha_p + max(0.08, 0.1 * (1.0 - alpha_p)))
                alpha_trial_d = min(1.0, alpha_d + max(0.08, 0.1 * (1.0 - alpha_d)))
                rhs_gon: np.ndarray = np.zeros((m,), dtype=np.float64)
                has_pert = False

                drc_lp_g: np.ndarray | None = None
                if q_lp > 0:
                    assert (
                        s_lp is not None
                        and z_lp is not None
                        and ds_lp is not None
                        and dz_lp is not None
                    )
                    assert s_lp_safe is not None and w_lp is not None
                    v_lp = (s_lp + alpha_trial_p * ds_lp) * (z_lp + alpha_trial_d * dz_lp)
                    lo_g = beta_min_g * mu_target
                    hi_g = beta_max_g * mu_target
                    t_lp = np.clip(v_lp, lo_g, hi_g)
                    drc_lp_g = np.clip(t_lp - v_lp, -hi_g, hi_g)
                    if float(np.max(np.abs(drc_lp_g))) > 1e-16:
                        has_pert = True
                        b_lp_g = drc_lp_g / s_lp_safe
                        if use_sparse_lp:
                            assert F_lp_csc is not None
                            rhs_gon += F_lp_csc.T @ b_lp_g
                        else:
                            assert F_lp_dense is not None
                            np.matmul(F_lp_dense.T, b_lp_g, out=m_scratch)
                            rhs_gon += m_scratch

                dM_psd_g: list[np.ndarray] = []
                alpha_trial_psd = min(alpha_trial_p, alpha_trial_d)
                for pos, blk in enumerate(psd_blocks):
                    dM_b: np.ndarray = np.empty((blk.dim, blk.dim), dtype=np.float64)
                    changed = _gondzio_psd_delta_M(
                        lam_psd[pos],
                        dS_tilde_aff_bufs[pos],
                        dZ_tilde_aff_bufs[pos],
                        alpha_trial_psd,
                        mu_target,
                        beta_min_g,
                        beta_max_g,
                        dM_b,
                        tmp1_bufs[pos],
                        tmp2_bufs[pos],
                        diag_psd[pos],
                    )
                    dM_psd_g.append(dM_b)
                    if changed:
                        has_pert = True
                        active_keys = blk._active_keys
                        if active_keys.size > 0:
                            act_buf = act_vec_bufs[pos]
                            assert act_buf is not None
                            _psd_adjoint_hat(pos, dM_b, act_buf)
                            if is_full_m[pos]:
                                rhs_gon += act_buf
                            else:
                                rhs_gon[active_keys] += act_buf

                if not has_pert:
                    break

                ddz_g = _solve_factored_symmetric(
                    fac_H,
                    rhs_gon,
                    rhs_scaled_buf=rhs_scaled_buf,
                    res_s_buf=res_s_buf,
                    mv_buf=m_scratch,
                )
                if not np.all(np.isfinite(ddz_g)):
                    break

                dz_cand = dz + ddz_g
                alpha_p_max_c = float("inf")
                alpha_d_max_c = float("inf")
                ds_lp_cand: np.ndarray | None = None
                dz_lp_cand: np.ndarray | None = None
                if q_lp > 0:
                    assert (
                        s_lp is not None
                        and z_lp is not None
                        and s_lp_safe is not None
                        and w_lp is not None
                    )
                    assert ds_lp is not None and dz_lp is not None and drc_lp_g is not None
                    if use_sparse_lp:
                        assert F_lp_csr is not None
                        dds_lp = F_lp_csr @ ddz_g
                    else:
                        assert F_lp_dense is not None
                        dds_lp = F_lp_dense @ ddz_g
                    ddz_lp = drc_lp_g / s_lp_safe - w_lp * dds_lp
                    ds_lp_c: np.ndarray = ds_lp + dds_lp
                    dz_lp_c: np.ndarray = dz_lp + ddz_lp
                    ds_lp_cand = ds_lp_c
                    dz_lp_cand = dz_lp_c
                    if not np.all(np.isfinite(ds_lp_c)):
                        alpha_p_max_c = 0.0
                    else:
                        neg_p_c = ds_lp_c < -1e-15 * s_lp_safe
                        if np.any(neg_p_c):
                            alpha_p_max_c = min(
                                alpha_p_max_c, float(np.min(-s_lp[neg_p_c] / ds_lp_c[neg_p_c]))
                            )
                    if not np.all(np.isfinite(dz_lp_c)):
                        alpha_d_max_c = 0.0
                    else:
                        neg_d_c = dz_lp_c < -1e-15 * np.maximum(z_lp, 1e-30)
                        if np.any(neg_d_c):
                            alpha_d_max_c = min(
                                alpha_d_max_c, float(np.min(-z_lp[neg_d_c] / dz_lp_c[neg_d_c]))
                            )

                ds_t_cands: list[np.ndarray] = []
                dz_t_cands: list[np.ndarray] = []
                for pos, blk in enumerate(psd_blocks):
                    active_keys = blk._active_keys
                    tmp1 = tmp1_bufs[pos]
                    tmp2 = tmp2_bufs[pos]
                    if active_keys.size > 0:
                        ddz_act = ddz_g if is_full_m[pos] else ddz_g[active_keys]
                        _psd_forward_hat(pos, ddz_act, tmp1)
                        dds_t = _sym(tmp1)
                    else:
                        dds_t = np.zeros((blk.dim, blk.dim), dtype=np.float64)
                    ddz_t = _sym(dM_psd_g[pos] - dds_t)
                    ds_tc = _sym(dS_tilde_aff_bufs[pos] + dds_t)
                    dz_tc = _sym(dZ_tilde_aff_bufs[pos] + ddz_t)
                    ds_t_cands.append(ds_tc)
                    dz_t_cands.append(dz_tc)
                    alpha_p_max_c = min(
                        alpha_p_max_c,
                        _max_step_scaled_identity(lam_psd[pos], ds_tc, work1=tmp1, work2=tmp2),
                    )
                    alpha_d_max_c = min(
                        alpha_d_max_c,
                        _max_step_scaled_identity(lam_psd[pos], dz_tc, work1=tmp1, work2=tmp2),
                    )

                alpha_p_c = min(1.0, step_fraction * alpha_p_max_c)
                alpha_d_c = min(1.0, step_fraction * alpha_d_max_c)
                alpha_min_c = min(alpha_p_c, alpha_d_c)

                if alpha_min_c >= alpha_min + 0.05:
                    np.copyto(dz, dz_cand)
                    if q_lp > 0:
                        assert ds_lp is not None and dz_lp is not None
                        assert ds_lp_cand is not None and dz_lp_cand is not None
                        np.copyto(ds_lp, ds_lp_cand)
                        np.copyto(dz_lp, dz_lp_cand)
                    for pos in range(n_psd_blocks):
                        np.copyto(dS_tilde_aff_bufs[pos], ds_t_cands[pos])
                        np.copyto(dZ_tilde_aff_bufs[pos], dz_t_cands[pos])
                        G_invT_b = G_invT_psd[pos]
                        np.matmul(G_invT_b, dz_t_cands[pos], out=tmp1_bufs[pos])
                        np.matmul(tmp1_bufs[pos], G_invT_b.T, out=tmp2_bufs[pos])
                        _sym_into(tmp2_bufs[pos], dZ_psd_bufs[pos])
                    alpha_p = alpha_p_c
                    alpha_d = alpha_d_c
                    alpha_min = alpha_min_c
                    gondzio_accepted += 1
                else:
                    break

        # Backtracking para garantir estrita positividade via vetor 1D (LP) e Cholesky exata (PSD)
        while alpha_p > 1e-12:
            np.multiply(dz, alpha_p, out=z_trial)
            z_trial += z
            lp_ok = True
            if q_lp > 0:
                assert s_lp_trial is not None and F0_lp is not None
                if use_sparse_lp:
                    assert F_lp_csr is not None
                    s_lp_trial[:] = F_lp_csr @ z_trial
                else:
                    assert F_lp_dense is not None
                    np.matmul(F_lp_dense, z_trial, out=s_lp_trial)
                s_lp_trial += F0_lp
                lp_ok = bool(np.all(np.isfinite(s_lp_trial)) and np.all(s_lp_trial > 0.0))
            if lp_ok:
                psd_ok = True
                cho_p_trial: list[tuple[np.ndarray, bool]] = []
                for pos, blk in enumerate(psd_blocks):
                    blk.evaluate_into(z_trial, S_trial_bufs[pos], tmp1_bufs[pos])
                    c_p = _safe_cholesky_buf(S_trial_bufs[pos], cho_S_trial_bufs[pos])
                    if c_p is None:
                        psd_ok = False
                        break
                    cho_p_trial.append(c_p)
                if psd_ok:
                    if q_lp > 0:
                        assert s_lp is not None and s_lp_trial is not None
                        np.copyto(s_lp, s_lp_trial)
                    for pos in range(n_psd_blocks):
                        np.copyto(S_psd_list[pos], S_trial_bufs[pos])
                        if cho_p_trial[pos][0] is cho_S_trial_bufs[pos]:
                            cho_S_bufs[pos], cho_S_trial_bufs[pos] = (
                                cho_S_trial_bufs[pos],
                                cho_S_bufs[pos],
                            )
                        cho_S_psd[pos] = cho_p_trial[pos]
                    np.copyto(z, z_trial)
                    break
            alpha_p *= 0.5
        else:
            np.multiply(dz, alpha_p, out=m_scratch)
            z += m_scratch
            if q_lp > 0:
                assert s_lp is not None and ds_lp is not None and lp_vec_buf is not None
                np.multiply(ds_lp, alpha_p, out=lp_vec_buf)
                s_lp += lp_vec_buf
                np.maximum(s_lp, 1e-30, out=s_lp)
            for pos, blk in enumerate(psd_blocks):
                dS_b = -R_p_psd_bufs[pos] + blk.evaluate_linear(dz)
                np.multiply(dS_b, alpha_p, out=tmp1_bufs[pos])
                tmp1_bufs[pos] += S_psd_list[pos]
                _sym_into(tmp1_bufs[pos], S_psd_list[pos])
                c_fb = _safe_cholesky_buf(S_psd_list[pos], cho_S_trial_bufs[pos])
                if c_fb is not None:
                    if c_fb[0] is cho_S_trial_bufs[pos]:
                        cho_S_bufs[pos], cho_S_trial_bufs[pos] = (
                            cho_S_trial_bufs[pos],
                            cho_S_bufs[pos],
                        )
                    cho_S_psd[pos] = c_fb

        while alpha_d > 1e-12:
            lp_d_ok = True
            if q_lp > 0:
                assert z_lp is not None and dz_lp is not None and z_lp_trial is not None
                np.multiply(dz_lp, alpha_d, out=z_lp_trial)
                z_lp_trial += z_lp
                lp_d_ok = bool(np.all(np.isfinite(z_lp_trial)) and np.all(z_lp_trial > 0.0))
            if lp_d_ok:
                psd_d_ok = True
                cho_d_trial: list[tuple[np.ndarray, bool]] = []
                for pos in range(n_psd_blocks):
                    np.multiply(dZ_psd_bufs[pos], alpha_d, out=tmp1_bufs[pos])
                    tmp1_bufs[pos] += Z_psd_list[pos]
                    _sym_into(tmp1_bufs[pos], Z_trial_bufs[pos])
                    c_d = _safe_cholesky_buf(Z_trial_bufs[pos], cho_Z_trial_bufs[pos])
                    if c_d is None:
                        psd_d_ok = False
                        break
                    cho_d_trial.append(c_d)
                if psd_d_ok:
                    if q_lp > 0:
                        assert z_lp is not None and z_lp_trial is not None
                        np.copyto(z_lp, z_lp_trial)
                    for pos in range(n_psd_blocks):
                        np.copyto(Z_psd_list[pos], Z_trial_bufs[pos])
                        if cho_d_trial[pos][0] is cho_Z_trial_bufs[pos]:
                            cho_Z_bufs[pos], cho_Z_trial_bufs[pos] = (
                                cho_Z_trial_bufs[pos],
                                cho_Z_bufs[pos],
                            )
                        cho_Z_psd[pos] = cho_d_trial[pos]
                    break
            alpha_d *= 0.5

        step_norm = float(alpha_p * np.linalg.norm(dz))
        history.append(
            IterationRecord(
                iteration=it,
                phase=phase_label,
                mu=mu,
                primal_obj=primal_obj,
                dual_obj=dual_obj,
                duality_gap=gap,
                dual_residual_rel=r_d_rel,
                eq_residual_rel=0.0,
                min_eig_primal=min_eig_p,
                min_eig_dual=min_eig_d,
                alpha_primal=alpha_p,
                alpha_dual=alpha_d,
                kkt_condition_number=cond_H,
                sigma=sigma,
                step_norm=step_norm,
            )
        )
        _record_iter_log(alpha_p)

        # Detecção de divergência ilimitada ao longo de raio factível
        if check_farkas_on_blocks is None:
            np.subtract(z, z0_initial, out=m_scratch)
            disp_norm = float(np.linalg.norm(m_scratch))
            if (
                disp_norm > unbounded_norm_threshold
                and float(np.dot(c_vec, m_scratch)) < -1e-6 * c_scale * disp_norm
            ):
                d_cand = m_scratch / disp_norm
                min_lin = float("inf")
                if q_lp > 0:
                    assert lp_vec_buf is not None
                    if use_sparse_lp:
                        assert F_lp_csr is not None
                        lp_vec_buf[:] = F_lp_csr @ d_cand
                    else:
                        assert F_lp_dense is not None
                        np.matmul(F_lp_dense, d_cand, out=lp_vec_buf)
                    min_lin = min(min_lin, float(np.min(lp_vec_buf)))
                for blk in psd_blocks:
                    min_lin = min(
                        min_lin, float(np.min(np.linalg.eigvalsh(blk.evaluate_linear(d_cand))))
                    )
                if min_lin >= -1e-8:
                    recession_candidate = d_cand.copy()
                    solver_status = "dual_infeasible"
                    break

        # Em Fase I, interromper se ||z|| divergir sem encontrar interior (típico de weak infeasibility)
        if check_farkas_on_blocks is not None and m > 1:
            if float(np.linalg.norm(z[: m - 1])) > max(1e9, 100.0 * unbounded_norm_threshold):
                np.copyto(m_scratch, z)
                m_scratch[m - 1] = 0.0
                orig_min_now = float("inf")
                if lp_check_pos.size > 0:
                    assert F0_lp is not None and lp_vec_buf is not None
                    if use_sparse_lp:
                        assert F_lp_csr is not None
                        lp_vec_buf[:] = F_lp_csr @ m_scratch
                    else:
                        assert F_lp_dense is not None
                        np.matmul(F_lp_dense, m_scratch, out=lp_vec_buf)
                    lp_vec_buf += F0_lp
                    orig_min_now = min(orig_min_now, float(np.min(lp_vec_buf[lp_check_pos])))
                for pos in psd_check_pos:
                    psd_blocks[pos].evaluate_into(m_scratch, tmp2_bufs[pos], tmp1_bufs[pos])
                    orig_min_now = min(
                        orig_min_now, float(np.min(np.linalg.eigvalsh(tmp2_bufs[pos])))
                    )
                if orig_min_now <= 0.0:
                    solver_status = "max_iterations"
                    break

        if (
            step_norm <= 1e-14 * (1.0 + float(np.linalg.norm(z)))
            and max(rel_gap, comp_rel) <= 10.0 * tol_gap
        ):
            solver_status = "optimal" if r_d_rel <= 10.0 * tol_feas else "optimal_inaccurate"
            break

    # Desempacotar multiplicadores duais escalares 1D de volta para matrizes 1x1 na ordem original
    Z_list: list[np.ndarray] = [None] * n_blocks  # type: ignore[list-item]
    if q_lp > 0:
        assert z_lp is not None
        for pos, orig_i in enumerate(lp_indices):
            Z_list[orig_i] = np.array([[float(z_lp[pos])]], dtype=np.float64)
    for pos, orig_i in enumerate(psd_indices):
        Z_list[orig_i] = Z_psd_list[pos].copy()

    # Polimento final do certificado dual no subespaço estacionário sum_b <F_{b,j}, Z_b> = c_j
    if solver_status in ("optimal", "optimal_inaccurate", "max_iterations"):
        W_final: list[np.ndarray] = [None] * n_blocks  # type: ignore[list-item]
        if q_lp > 0:
            assert s_lp is not None
            for pos, orig_i in enumerate(lp_indices):
                W_final[orig_i] = np.array([[1.0 / max(float(s_lp[pos]), 1e-30)]], dtype=np.float64)
        for pos, orig_i in enumerate(psd_indices):
            W_final[orig_i] = _cho_solve_mat(cho_S_psd[pos], eye_psd[pos])

        Z_pol = _project_dual_onto_subspace(blocks, m, Z_list, c_vec, weight_mats=W_final)
        if Z_pol is None:
            W_damped = [
                _sym(Z_b + 1e-4 * np.eye(b.dim, dtype=np.float64))
                for b, Z_b in zip(blocks, Z_list, strict=True)
            ]
            Z_pol = _project_dual_onto_subspace(blocks, m, Z_list, c_vec, weight_mats=W_damped)
        if Z_pol is not None:
            Z_list = Z_pol

        S_eval_final = [b.evaluate(z) for b in blocks]
        min_eig_p = min(_min_eig_sym(S_ev) for S_ev in S_eval_final)
        primal_obj = float(np.dot(c_vec, z) + c0)
        dual_obj = float(
            c0 - sum(float(np.sum(blk.F0 * Z_b)) for blk, Z_b in zip(blocks, Z_list, strict=True))
        )
        rel_gap = abs(primal_obj - dual_obj) / (1.0 + abs(primal_obj) + abs(dual_obj))
        adj.fill(0.0)
        dual_scale = 1.0 + c_norm
        for blk, Z_b in zip(blocks, Z_list, strict=True):
            if blk._active_keys.size > 0:
                act_f: np.ndarray = np.empty((blk._active_keys.size,), dtype=np.float64)
                blk.adjoint_active(Z_b, act_f)
                adj[blk._active_keys] += act_f
                dual_scale += blk._f_norm_sum * float(np.linalg.norm(Z_b, "fro"))
        r_d_rel = float(np.linalg.norm(c_vec - adj) / dual_scale)
        if min_eig_p >= -1e-7 and r_d_rel <= 1e-6 and rel_gap <= 1e-6:
            solver_status = "optimal"
        elif min_eig_p >= -1e-5 and r_d_rel <= 1e-4 and rel_gap <= 1e-4:
            solver_status = "optimal_inaccurate"
    else:
        S_eval_final = [b.evaluate(z) for b in blocks]

    # Liberar explicitamente buffers temporários do workspace para coleta imediata no heap wasm32
    del (
        H,
        H_scaled_buf,
        H_work_buf,
        inv_d_buf,
        adj,
        r_d,
        rhs_aff,
        rhs_cor,
        dz_aff,
        dz,
        z_trial,
        rhs_scaled_buf,
        res_s_buf,
        m_scratch,
        F_lp_dense,
        F_lp_scaled,
        F_lp_csr,
        F_lp_csc,
        F0_lp,
        f_lp_row_norms,
        s_lp,
        z_lp,
        s_lp_eval,
        s_lp_trial,
        z_lp_trial,
        rp_lp,
        s_lp_safe,
        w_lp,
        ds_lp_aff,
        dz_lp_aff,
        rc_lp,
        ds_lp,
        dz_lp,
        lp_vec_buf,
        lp_vec_buf2,
        W_psd_bufs,
        gram_bufs,
        S_psd_list,
        Z_psd_list,
        S_eval_bufs,
        S_trial_bufs,
        Z_trial_bufs,
        cho_S_bufs,
        cho_S_trial_bufs,
        cho_Z_bufs,
        cho_Z_trial_bufs,
        cho_S_psd,
        cho_Z_psd,
        R_p_psd_bufs,
        R_p_hat_bufs,
        dS_tilde_aff_bufs,
        dZ_tilde_aff_bufs,
        M_cor_bufs,
        dZ_psd_bufs,
        tmp1_bufs,
        act_vec_bufs,
        lam_psd,
        eye_psd,
        diag_psd,
    )
    cols_bufs.clear()
    tmp2_bufs.clear()
    tmp3_bufs.clear()
    G_invT_psd.clear()

    return {
        "solver_status": solver_status,
        "z": z,
        "Z_list": Z_list,
        "S_list": S_eval_final,
        "farkas_candidate": farkas_candidate,
        "recession_candidate": recession_candidate,
        "history": history,
        "iteration_log": iter_log,
        "factorizations": factorizations,
        "gondzio_correctors_attempted": gondzio_attempted,
        "gondzio_correctors_accepted": gondzio_accepted,
        "schur_assembly_modes": _count_schur_modes(blocks),
        "schur_factorization_mode": (
            "sparse_splu"
            if sparse_factorizations > 0 and sparse_factorizations >= dense_factorizations
            else "dense_cholesky"
        ),
    }
