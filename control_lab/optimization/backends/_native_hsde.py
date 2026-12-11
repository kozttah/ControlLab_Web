"""Single-pass homogeneous self-dual NT/Mehrotra/Gondzio iteration."""

from __future__ import annotations

import math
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


def _run_hsde_cone_loop(
    blocks: Sequence[_InternalConeBlock],
    c_vec: np.ndarray,
    c0: float,
    *,
    max_iter: int,
    tol_gap: float,
    tol_feas: float,
    strict_margin: float,
    step_fraction: float,
    sigma_min: float,
    sigma_max: float,
    max_gondzio_correctors: int = 2,
    sparse_schur_density_threshold: float = 0.30,
    sparse_schur_min_dim: int = 48,
    schur_factorization_mode: str = "auto",
    t_start: float | None = None,
    iteration_log: list[dict[str, Any]] | None = None,
    progress_callback: Callable[[dict[str, Any]], Any] | None = None,
    cancel_check: Callable[[], Any] | None = None,
) -> dict[str, Any]:
    """Embedding Homogêneo Autodual (HSDE) em fase única com NT + Mehrotra + Gondzio (ADR-015 Ciclo 2).

    Resolve em passagem única (sem Fase I separada):
        min_{z in R^m}   c_vec^T z + c0
        sujeito a        S_b = F_{b,0} + sum_{j=0}^{m-1} z_j F_{b,j} >= 0

    Formulação homogênea autodual com escalares (tau > 0, kappa > 0):
        r_d = tau * c_vec - A*(Z) = 0
        r_p = S - A(z) - tau * F0 = 0
        r_g = kappa + c_vec^T z + <F0, Z> = 0
        S o Z = 0,  tau * kappa = 0,  (S, Z) in K x K,  (tau, kappa) >= 0.

    Eliminação em bloco de Delta_tau via 2 backsolves sobre o MESMO fator de Cholesky de H
    (Sturm 1999; Goulart & Chen 2024), múltiplos corretores de centralidade de Gondzio (1996),
    cone LP 1D unificado para blocos 1x1 e workspace in-place pré-alocado.
    """
    m = int(c_vec.shape[0])
    n_blocks = len(blocks)
    total_order = sum(b.dim for b in blocks)
    c_norm = float(np.linalg.norm(c_vec))
    c_scale = max(1.0, c_norm)
    is_pure_feas = c_norm <= 1e-12
    f0_scale = max(1.0, sum(float(np.linalg.norm(b.F0, "fro")) for b in blocks))

    # Particionar blocos 1x1 (cone LP 1D unificado) vs blocos PSD (dim >= 2)
    lp_indices: list[int] = [i for i, b in enumerate(blocks) if b.dim == 1]
    psd_indices: list[int] = [i for i, b in enumerate(blocks) if b.dim > 1]
    psd_blocks: list[_InternalConeBlock] = [blocks[i] for i in psd_indices]
    q_lp = len(lp_indices)
    n_psd_blocks = len(psd_blocks)

    # Workspace do cone LP 1D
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

        s_lp = np.ones((q_lp,), dtype=np.float64)
        z_lp = np.ones((q_lp,), dtype=np.float64)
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

    # Workspace de Schur e vetores de direção (tamanho m)
    z: np.ndarray = np.zeros((m,), dtype=np.float64)
    tau = 1.0
    kappa = 1.0

    H: np.ndarray = np.empty((m, m), dtype=np.float64)
    H_scaled_buf: np.ndarray = np.empty((m, m), dtype=np.float64)
    H_work_buf: np.ndarray = np.empty((m, m), dtype=np.float64, order="F")
    inv_d_buf: np.ndarray = np.empty((m,), dtype=np.float64)
    adj: np.ndarray = np.empty((m,), dtype=np.float64)
    r_d: np.ndarray = np.empty((m,), dtype=np.float64)
    g0: np.ndarray = np.empty((m,), dtype=np.float64)
    q_z: np.ndarray = np.empty((m,), dtype=np.float64)
    p_z: np.ndarray = np.empty((m,), dtype=np.float64)
    c_minus_g0: np.ndarray = np.empty((m,), dtype=np.float64)
    rhs_buf: np.ndarray = np.empty((m,), dtype=np.float64)
    dz_aff: np.ndarray = np.empty((m,), dtype=np.float64)
    dz: np.ndarray = np.empty((m,), dtype=np.float64)
    rhs_scaled_buf: np.ndarray = np.empty((m,), dtype=np.float64)
    res_s_buf: np.ndarray = np.empty((m,), dtype=np.float64)
    m_scratch: np.ndarray = np.empty((m,), dtype=np.float64)

    # Workspace por bloco PSD (dim >= 2)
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
    F0_hat_bufs: list[np.ndarray] = []
    cols_bufs: list[np.ndarray | None] = []
    W_psd_bufs: list[np.ndarray] = []
    gram_bufs: list[np.ndarray | None] = []
    dS_tilde_aff_bufs: list[np.ndarray] = []
    dZ_tilde_aff_bufs: list[np.ndarray] = []
    dS_tilde_cor_bufs: list[np.ndarray] = []
    dZ_tilde_cor_bufs: list[np.ndarray] = []
    M_cor_bufs: list[np.ndarray] = []
    dM_gon_bufs: list[np.ndarray] = []
    dS_psd_bufs: list[np.ndarray] = []
    dZ_psd_bufs: list[np.ndarray] = []
    tmp1_bufs: list[np.ndarray] = []
    tmp2_bufs: list[np.ndarray] = []
    tmp3_bufs: list[np.ndarray] = []
    act_vec_bufs: list[np.ndarray | None] = []
    is_full_m: list[bool] = []
    G_psd: list[np.ndarray] = [np.empty((0, 0), dtype=np.float64)] * n_psd_blocks
    G_invT_psd: list[np.ndarray] = [np.empty((0, 0), dtype=np.float64)] * n_psd_blocks
    lam_psd: list[np.ndarray] = [np.empty((0,), dtype=np.float64)] * n_psd_blocks

    for blk in psd_blocks:
        dim = blk.dim
        n_act = int(blk._active_keys.size)
        eye_b = np.eye(dim, dtype=np.float64)
        diag_b: np.ndarray = np.arange(dim, dtype=np.intp)
        eye_psd.append(eye_b)
        diag_psd.append(diag_b)

        S_b = eye_b.copy()
        Z_b = eye_b.copy()
        cho_s_work: np.ndarray = np.empty((dim, dim), dtype=np.float64, order="F")
        cho_s_trial: np.ndarray = np.empty((dim, dim), dtype=np.float64, order="F")
        cho_z_work: np.ndarray = np.empty((dim, dim), dtype=np.float64, order="F")
        cho_z_trial: np.ndarray = np.empty((dim, dim), dtype=np.float64, order="F")
        cho_s = _safe_cholesky_buf(S_b, cho_s_work)
        cho_z = _safe_cholesky_buf(Z_b, cho_z_work)
        assert cho_s is not None and cho_z is not None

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
        F0_hat_bufs.append(np.empty((dim, dim), dtype=np.float64))
        cols_bufs.append(
            None
            if blk.schur_mode in ("F1", "F2")
            else np.empty((dim * (dim + 1) // 2, n_act), dtype=np.float64)
        )
        W_psd_bufs.append(np.empty((dim, dim), dtype=np.float64))
        gram_bufs.append(np.empty((n_act, n_act), dtype=np.float64) if n_act > 0 else None)
        dS_tilde_aff_bufs.append(np.empty((dim, dim), dtype=np.float64))
        dZ_tilde_aff_bufs.append(np.empty((dim, dim), dtype=np.float64))
        dS_tilde_cor_bufs.append(np.empty((dim, dim), dtype=np.float64))
        dZ_tilde_cor_bufs.append(np.empty((dim, dim), dtype=np.float64))
        M_cor_bufs.append(np.empty((dim, dim), dtype=np.float64))
        dM_gon_bufs.append(np.empty((dim, dim), dtype=np.float64))
        dS_psd_bufs.append(np.empty((dim, dim), dtype=np.float64))
        dZ_psd_bufs.append(np.empty((dim, dim), dtype=np.float64))
        tmp1_bufs.append(np.empty((dim, dim), dtype=np.float64))
        tmp2_bufs.append(np.empty((dim, dim), dtype=np.float64))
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

    history: list[IterationRecord] = []
    iter_log: list[dict[str, Any]] = iteration_log if iteration_log is not None else []
    t0 = t_start if t_start is not None else time.perf_counter()
    solver_status = "max_iterations"
    hsde_certificate = "none"
    pure_feas_zero_dual = False
    farkas_candidate: list[np.ndarray] | None = None
    farkas_dual_res_rel: float | None = None
    farkas_objective: float | None = None
    recession_candidate: np.ndarray | None = None
    factorizations = 0
    sparse_factorizations = 0
    dense_factorizations = 0
    gondzio_attempted = 0
    gondzio_accepted = 0
    best_opt_score = float("inf")
    best_opt_state: tuple[np.ndarray, float, list[np.ndarray]] | None = None
    best_opt_rp = float("inf")
    best_opt_rd = float("inf")
    best_opt_stagnant = 0
    cond_H = 1.0

    def _unpack_Z_scaled(scale_factor: float = 1.0) -> list[np.ndarray]:
        out_Z: list[np.ndarray] = [None] * n_blocks  # type: ignore[list-item]
        if q_lp > 0:
            assert z_lp is not None
            for pos, orig_i in enumerate(lp_indices):
                out_Z[orig_i] = np.array([[float(z_lp[pos]) * scale_factor]], dtype=np.float64)
        for pos, orig_i in enumerate(psd_indices):
            out_Z[orig_i] = _sym(Z_psd_list[pos] * scale_factor)
        return out_Z

    try:
        for it in range(max_iter):
            if callable(cancel_check) and cancel_check():
                raise CancelledError(
                    "Resolução SDP (HSDE) cancelada cooperativamente via cancel_check."
                )

            # 1. Resíduos homogêneos r_p = S - A(z) - tau*F0, r_d = tau*c - A*(Z), r_g = kappa + c^T z + <F0, Z>
            rp_norm = 0.0
            gap = 0.0
            adj.fill(0.0)
            dual_scale_z = 0.0
            dual_f0_dot = 0.0
            comp_scale_sz = 0.0
            z_dual_norm = 0.0
            min_eig_p_hom = float("inf")
            min_eig_d_hom = float("inf")

            if q_lp > 0:
                assert s_lp is not None and z_lp is not None and s_lp_eval is not None
                assert rp_lp is not None and F0_lp is not None and f_lp_row_norms is not None
                if use_sparse_lp:
                    assert F_lp_csr is not None and F_lp_csc is not None
                    s_lp_eval[:] = F_lp_csr @ z
                    adj += F_lp_csc.T @ z_lp
                else:
                    assert F_lp_dense is not None
                    np.matmul(F_lp_dense, z, out=s_lp_eval)
                    np.matmul(F_lp_dense.T, z_lp, out=adj)
                s_lp_eval += tau * F0_lp
                np.subtract(s_lp, s_lp_eval, out=rp_lp)
                rp_norm = max(rp_norm, float(np.max(np.abs(rp_lp))))
                gap += float(np.dot(s_lp, z_lp))
                dual_scale_z += float(np.dot(f_lp_row_norms, np.abs(z_lp)))
                dual_f0_dot += float(np.dot(F0_lp, z_lp))
                comp_scale_sz += float(np.dot(np.abs(s_lp), np.abs(z_lp)))
                z_dual_norm += float(np.linalg.norm(z_lp))
                min_eig_p_hom = min(min_eig_p_hom, float(np.min(s_lp_eval)))
                min_eig_d_hom = min(min_eig_d_hom, float(np.min(z_lp)))

            for pos, blk in enumerate(psd_blocks):
                S_b = S_psd_list[pos]
                S_ev = S_eval_bufs[pos]
                Z_b = Z_psd_list[pos]
                tmp1 = tmp1_bufs[pos]
                if blk._active_keys.size > 0:
                    z_act = z if is_full_m[pos] else z[blk._active_keys]
                    blk.forward_active(z_act, tmp1)
                    tmp1 += tau * blk.F0
                    _sym_into(tmp1, S_ev)
                    act_buf = act_vec_bufs[pos]
                    assert act_buf is not None
                    blk.adjoint_active(Z_b, act_buf)
                    if is_full_m[pos]:
                        adj += act_buf
                    else:
                        adj[blk._active_keys] += act_buf
                else:
                    np.multiply(blk.F0, tau, out=tmp1)
                    _sym_into(tmp1, S_ev)
                np.subtract(S_b, S_ev, out=R_p_psd_bufs[pos])
                rp_norm = max(rp_norm, float(np.linalg.norm(R_p_psd_bufs[pos], "fro")))
                gap += float(np.sum(S_b * Z_b))
                z_norm_b = float(np.linalg.norm(Z_b, "fro"))
                z_dual_norm += z_norm_b
                if blk._active_keys.size > 0:
                    dual_scale_z += blk._f_norm_sum * z_norm_b
                dual_f0_dot += float(np.sum(blk.F0 * Z_b))
                comp_scale_sz += float(np.linalg.norm(S_b, "fro")) * z_norm_b
                min_eig_p_hom = min(min_eig_p_hom, float(np.min(np.linalg.eigvalsh(S_ev))))
                min_eig_d_hom = min(min_eig_d_hom, float(np.min(np.linalg.eigvalsh(Z_b))))

            tau_safe = max(tau, 1e-30)
            inv_tau = 1.0 / tau_safe
            mu = (gap + tau * kappa) / max(1, total_order + 1)
            np.multiply(c_vec, tau, out=r_d)
            r_d -= adj
            r_g = kappa + float(np.dot(c_vec, z)) + dual_f0_dot

            dual_scale = tau_safe * (1.0 + c_norm) + dual_scale_z
            r_d_rel = float(np.linalg.norm(r_d) / max(dual_scale, 1e-30))
            rp_unhom = rp_norm * inv_tau
            min_eig_p = min_eig_p_hom * inv_tau
            min_eig_d = min_eig_d_hom * inv_tau
            primal_obj = float(np.dot(c_vec, z) * inv_tau + c0)
            dual_obj = float(c0 - dual_f0_dot * inv_tau)
            rel_gap = abs(primal_obj - dual_obj) / (1.0 + abs(primal_obj) + abs(dual_obj))
            comp_rel = abs(gap) / (tau_safe * tau_safe + comp_scale_sz)

            def _record_hsde_log(
                alpha_step: float, cond_val: float = 1.0, sig_val: float = 0.0, s_norm: float = 0.0
            ) -> None:
                history.append(
                    IterationRecord(
                        iteration=it,
                        phase="hsde",
                        mu=mu,
                        primal_obj=primal_obj if tau > 1e-12 else 0.0,
                        dual_obj=dual_obj if tau > 1e-12 else 0.0,
                        duality_gap=gap * inv_tau * inv_tau if tau > 1e-12 else gap,
                        dual_residual_rel=r_d_rel,
                        eq_residual_rel=0.0,
                        min_eig_primal=min_eig_p if tau > 1e-12 else min_eig_p_hom,
                        min_eig_dual=min_eig_d if tau > 1e-12 else min_eig_d_hom,
                        alpha_primal=alpha_step,
                        alpha_dual=alpha_step,
                        kkt_condition_number=cond_val,
                        sigma=sig_val,
                        step_norm=s_norm,
                    )
                )
                entry = {
                    "iter": int(it + 1),
                    "max_iters": int(max_iter),
                    "gap": float(gap * inv_tau * inv_tau if tau > 1e-12 else gap),
                    "primal_res": float(rp_unhom if tau > 1e-12 else rp_norm),
                    "dual_res": float(r_d_rel),
                    "min_eig": float(min_eig_p if tau > 1e-12 else min_eig_p_hom),
                    "alpha": float(alpha_step),
                    "tau": float(tau),
                    "kappa": float(kappa),
                    "elapsed_ms": float((time.perf_counter() - t0) * 1000.0),
                }
                iter_log.append(entry)
                if callable(progress_callback):
                    try:
                        progress_callback(entry)
                    except Exception:
                        pass

            # 1a. Parada rápida para pura factibilidade (c = 0) com ponto estritamente interior
            if (
                is_pure_feas
                and tau > 1e-12
                and min_eig_p > strict_margin
                and rp_unhom <= 1e-6 * f0_scale
            ):
                _record_hsde_log(0.0)
                solver_status = "optimal"
                hsde_certificate = "optimal"
                pure_feas_zero_dual = True
                break

            # 1b. Critério de otimalidade HSDE (tau domina kappa, resíduos desomogeneizados <= tol)
            if (
                tau > 1e-12
                and kappa <= max(1e-6, 10.0 * tol_gap) * tau
                and min_eig_p >= -1e-9
                and rp_unhom <= tol_feas * f0_scale
                and r_d_rel <= tol_feas
                and max(rel_gap, comp_rel) <= tol_gap
            ):
                _record_hsde_log(0.0)
                solver_status = "optimal"
                hsde_certificate = "optimal"
                break

            # 1b'. Salvaguarda de piso numérico float64 e progresso insuficiente (Clarabel §2.6):
            # se já atingimos <= 1e-9 (ou <= 1e-8 com cond_H >= 1e10) em primal/dual/gap e os
            # resíduos saltam >10x ou estagnam por >= 3 iterações sem melhora >= 10%, restaurar melhor iterado.
            if tau > 1e-12 and kappa <= 1e-6 * tau and min_eig_p >= -1e-8:
                cur_score = max(rel_gap, comp_rel, r_d_rel, rp_unhom / f0_scale)
                in_floor_band = cur_score <= 1e-9 or (cur_score <= 1e-8 and cond_H >= 1e10)
                if in_floor_band:
                    if best_opt_state is None or cur_score <= 0.9 * best_opt_score:
                        best_opt_stagnant = 0
                    else:
                        best_opt_stagnant += 1
                    if cur_score < best_opt_score:
                        best_opt_score = cur_score
                        best_opt_rp = rp_unhom
                        best_opt_rd = r_d_rel
                        best_opt_state = (z * inv_tau, float(tau), _unpack_Z_scaled(inv_tau))
                elif best_opt_state is not None:
                    best_opt_stagnant += 1

                if best_opt_state is not None:
                    jumped_10x = best_opt_score <= 1e-9 and (
                        rp_unhom > 10.0 * max(best_opt_rp, 1e-12)
                        or r_d_rel > 10.0 * max(best_opt_rd, 1e-12)
                    )
                    stagnated_at_floor = best_opt_stagnant >= 3 and (
                        best_opt_score <= 1e-9 or (best_opt_score <= 1e-8 and cond_H >= 1e10)
                    )
                    if jumped_10x or stagnated_at_floor:
                        _record_hsde_log(0.0)
                        solver_status = "optimal"
                        hsde_certificate = "optimal"
                        break

            # 1c. Detecção antecipada de infactibilidade primal (Certificado de Farkas HSDE)
            if it >= 1 and dual_f0_dot < -1e-10 * (1.0 + f0_scale * z_dual_norm):
                adj_norm = float(np.linalg.norm(adj))
                farkas_rel = adj_norm / max(1e-15, abs(dual_f0_dot))
                if (
                    (kappa > 1e2 * tau and farkas_rel < 1e-5)
                    or (kappa > 1e4 * tau and farkas_rel < 1e-3)
                    or farkas_rel < 1e-7
                ):
                    Z_cand_f = _unpack_Z_scaled(1.0)
                    Z_strict = _validate_strict_farkas_certificate(blocks, m, Z_cand_f)
                    if Z_strict is None:
                        Z_proj = _project_dual_onto_subspace(
                            blocks, m, Z_cand_f, np.zeros((m,), dtype=np.float64)
                        )
                        if Z_proj is not None:
                            Z_strict = _validate_strict_farkas_certificate(blocks, m, Z_proj)
                    if Z_strict is not None:
                        farkas_candidate = Z_strict
                        farkas_obj_s = float(
                            sum(
                                float(np.sum(b.F0 * Zb))
                                for b, Zb in zip(blocks, Z_strict, strict=True)
                            )
                        )
                        adj_s: np.ndarray = np.zeros((m,), dtype=np.float64)
                        for b, Zb in zip(blocks, Z_strict, strict=True):
                            if b._active_keys.size > 0:
                                act_s: np.ndarray = np.empty(
                                    (b._active_keys.size,), dtype=np.float64
                                )
                                b.adjoint_active(Zb, act_s)
                                adj_s[b._active_keys] += act_s
                        farkas_dual_res_rel = float(
                            np.linalg.norm(adj_s) / max(1e-15, abs(farkas_obj_s))
                        )
                        farkas_objective = farkas_obj_s
                        _record_hsde_log(0.0)
                        solver_status = "primal_infeasible"
                        hsde_certificate = "primal_infeasible"
                        break

            # 1d. Detecção antecipada de infactibilidade dual / problema ilimitado
            if not is_pure_feas and it >= 1 and kappa > 1e3 * tau:
                z_norm = float(np.linalg.norm(z))
                cz_val = float(np.dot(c_vec, z))
                if z_norm > 1e-12 and cz_val < -1e-7 * c_scale * z_norm:
                    d_cand = z / z_norm
                    min_lin_eig = float("inf")
                    if q_lp > 0:
                        assert lp_vec_buf is not None
                        if use_sparse_lp:
                            assert F_lp_csr is not None
                            lp_vec_buf[:] = F_lp_csr @ d_cand
                        else:
                            assert F_lp_dense is not None
                            np.matmul(F_lp_dense, d_cand, out=lp_vec_buf)
                        min_lin_eig = min(min_lin_eig, float(np.min(lp_vec_buf)))
                    for blk in psd_blocks:
                        min_lin_eig = min(
                            min_lin_eig,
                            float(np.min(np.linalg.eigvalsh(blk.evaluate_linear(d_cand)))),
                        )
                    if min_lin_eig >= -1e-8:
                        recession_candidate = d_cand.copy()
                        _record_hsde_log(0.0)
                        solver_status = "dual_infeasible"
                        hsde_certificate = "dual_infeasible"
                        break

            # 2. Escalonamento NT e montagem in-place de H, g0, h00
            g0.fill(0.0)
            h00 = 0.0
            if q_lp > 0:
                assert (
                    s_lp is not None
                    and z_lp is not None
                    and s_lp_safe is not None
                    and w_lp is not None
                )
                assert F0_lp is not None and lp_vec_buf is not None
                np.maximum(s_lp, 1e-30, out=s_lp_safe)
                np.divide(z_lp, s_lp_safe, out=w_lp)
                np.multiply(w_lp, F0_lp, out=lp_vec_buf)
                h00 += float(np.dot(F0_lp, lp_vec_buf))
                if use_sparse_lp:
                    assert F_lp_csc is not None and F_lp_csr is not None
                    H.fill(0.0)
                    H += (F_lp_csc.T @ F_lp_csr.multiply(w_lp[:, None])).toarray()
                    g0 += F_lp_csc.T @ lp_vec_buf
                else:
                    assert F_lp_dense is not None and F_lp_scaled is not None
                    np.multiply(F_lp_dense, w_lp[:, None], out=F_lp_scaled)
                    np.matmul(F_lp_dense.T, F_lp_scaled, out=H)
                    np.matmul(F_lp_dense.T, lp_vec_buf, out=g0)
            else:
                H.fill(0.0)

            for pos, blk in enumerate(psd_blocks):
                G_b, G_invT_b, lam_b = _nt_scaling_factors(cho_S_psd[pos], cho_Z_psd[pos])
                G_psd[pos] = G_b
                G_invT_psd[pos] = G_invT_b
                lam_psd[pos] = lam_b
                active_keys = blk._active_keys
                n_act = int(active_keys.size)
                cols = cols_bufs[pos]
                tmp1 = tmp1_bufs[pos]
                tmp2 = tmp2_bufs[pos]

                np.matmul(G_invT_b.T, blk.F0, out=tmp1)
                np.matmul(tmp1, G_invT_b, out=tmp2)
                _sym_into(tmp2, F0_hat_bufs[pos])

                np.matmul(G_invT_b.T, R_p_psd_bufs[pos], out=tmp1)
                np.matmul(tmp1, G_invT_b, out=tmp2)
                _sym_into(tmp2, R_p_hat_bufs[pos])

                h00 += float(np.sum(F0_hat_bufs[pos] * F0_hat_bufs[pos]))
                if n_act > 0:
                    gram = gram_bufs[pos]
                    act_buf = act_vec_bufs[pos]
                    assert gram is not None and act_buf is not None
                    if cols is None:
                        W_b = W_psd_bufs[pos]
                        np.matmul(G_invT_b, G_invT_b.T, out=tmp1)
                        _sym_into(tmp1, W_b)
                        blk.assemble_schur_block(W_b, gram)
                        _psd_adjoint_hat(pos, F0_hat_bufs[pos], act_buf)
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
                                        G_invT_b[r_sp, :].T,
                                        v_sp[:, None] * G_invT_b[c_sp, :],
                                        out=tmp1,
                                    )
                                else:
                                    np.matmul(G_invT_b.T, blk.F_terms[j], out=tmp2)
                                    np.matmul(tmp2, G_invT_b, out=tmp1)
                                _sym_into(tmp1, tmp2)
                                cols[:, idx] = _mat_to_svec(tmp2)
                        np.matmul(cols.T, cols, out=gram)
                        np.matmul(cols.T, _mat_to_svec(F0_hat_bufs[pos]), out=act_buf)
                    if is_full_m[pos]:
                        H += gram
                        g0 += act_buf
                    else:
                        H[np.ix_(active_keys, active_keys)] += gram
                        g0[active_keys] += act_buf

            # Fatorar H uma única vez por iteração e resolver u0 = H^{-1} g0, uc = H^{-1} c_vec
            # para calcular d_tau = kappa/tau + ||F0_hat - A_hat(u0)||^2 + c^T uc sem cancelamento catastrófico!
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

            u0_vec = _solve_factored_symmetric(
                fac_H,
                g0,
                rhs_scaled_buf=rhs_scaled_buf,
                res_s_buf=res_s_buf,
                mv_buf=rhs_buf,
            )
            if is_pure_feas:
                uc_vec: np.ndarray = np.zeros((m,), dtype=np.float64)
            else:
                uc_vec = _solve_factored_symmetric(
                    fac_H,
                    c_vec,
                    rhs_scaled_buf=rhs_scaled_buf,
                    res_s_buf=res_s_buf,
                    mv_buf=rhs_buf,
                )
            np.add(u0_vec, uc_vec, out=q_z)

            # Resíduo ortogonal r_F0 = F0_hat - A_hat(u0) -> schur_00 = ||r_F0||^2 >= 0 sem cancelamento
            schur_00 = 0.0
            r_F0_lp: np.ndarray | None = None
            if q_lp > 0:
                assert F0_lp is not None and w_lp is not None
                if use_sparse_lp:
                    assert F_lp_csr is not None
                    r_F0_lp = F0_lp - (F_lp_csr @ u0_vec)
                else:
                    assert F_lp_dense is not None
                    r_F0_lp = F0_lp - (F_lp_dense @ u0_vec)
                assert r_F0_lp is not None
                schur_00 += float(np.dot(r_F0_lp * r_F0_lp, w_lp))

            r_F0_psd: list[np.ndarray] = []
            for pos, blk in enumerate(psd_blocks):
                active_keys = blk._active_keys
                tmp1 = tmp1_bufs[pos]
                if active_keys.size > 0:
                    u0_act = u0_vec if is_full_m[pos] else u0_vec[active_keys]
                    _psd_forward_hat(pos, u0_act, tmp1)
                    r_f0_b = _sym(F0_hat_bufs[pos] - tmp1)
                else:
                    r_f0_b = F0_hat_bufs[pos].copy()
                r_F0_psd.append(r_f0_b)
                schur_00 += float(np.sum(r_f0_b * r_f0_b))

            c_Hinv_c = max(0.0, float(np.dot(c_vec, uc_vec))) if not is_pure_feas else 0.0
            d_tau = (kappa * inv_tau) + schur_00 + c_Hinv_c
            if not math.isfinite(d_tau) or d_tau <= 1e-30:
                d_tau = max(kappa * inv_tau, 1e-30)

            def _compute_unified_alpha_max(
                ds_lp_v: np.ndarray | None,
                dz_lp_v: np.ndarray | None,
                ds_t_list: Sequence[np.ndarray],
                dz_t_list: Sequence[np.ndarray],
                dt_val: float,
                dk_val: float,
            ) -> float:
                a_max = float("inf")
                if not math.isfinite(dt_val) or not math.isfinite(dk_val):
                    return 0.0
                if dt_val < -1e-15 * tau_safe:
                    a_max = min(a_max, -tau / dt_val)
                if dk_val < -1e-15 * max(kappa, 1e-30):
                    a_max = min(a_max, -kappa / dk_val)
                if q_lp > 0:
                    assert s_lp is not None and z_lp is not None and s_lp_safe is not None
                    assert ds_lp_v is not None and dz_lp_v is not None
                    if not np.all(np.isfinite(ds_lp_v)) or not np.all(np.isfinite(dz_lp_v)):
                        return 0.0
                    neg_p = ds_lp_v < -1e-15 * s_lp_safe
                    if np.any(neg_p):
                        a_max = min(a_max, float(np.min(-s_lp[neg_p] / ds_lp_v[neg_p])))
                    neg_d = dz_lp_v < -1e-15 * np.maximum(z_lp, 1e-30)
                    if np.any(neg_d):
                        a_max = min(a_max, float(np.min(-z_lp[neg_d] / dz_lp_v[neg_d])))
                for pos in range(n_psd_blocks):
                    a_max = min(
                        a_max,
                        _max_step_scaled_identity(
                            lam_psd[pos], ds_t_list[pos], work1=tmp1_bufs[pos], work2=tmp2_bufs[pos]
                        ),
                        _max_step_scaled_identity(
                            lam_psd[pos], dz_t_list[pos], work1=tmp1_bufs[pos], work2=tmp2_bufs[pos]
                        ),
                    )
                return a_max

            # 3. Passo Preditor Afim de Mehrotra (sigma = 0, eta = 1)
            np.negative(r_d, out=rhs_buf)
            beta_orth_aff = float(np.dot(u0_vec, r_d))
            if q_lp > 0:
                assert w_lp is not None and rp_lp is not None and z_lp is not None
                assert r_F0_lp is not None and lp_vec_buf is not None
                np.multiply(w_lp, rp_lp, out=lp_vec_buf)
                lp_vec_buf -= z_lp
                beta_orth_aff += float(np.dot(r_F0_lp, lp_vec_buf))
                if use_sparse_lp:
                    assert F_lp_csc is not None
                    rhs_buf += F_lp_csc.T @ lp_vec_buf
                else:
                    assert F_lp_dense is not None
                    np.matmul(F_lp_dense.T, lp_vec_buf, out=m_scratch)
                    rhs_buf += m_scratch

            for pos, blk in enumerate(psd_blocks):
                tmp1 = tmp1_bufs[pos]
                np.copyto(tmp1, R_p_hat_bufs[pos])
                tmp1[diag_psd[pos], diag_psd[pos]] -= lam_psd[pos]
                beta_orth_aff += float(np.sum(r_F0_psd[pos] * tmp1))
                active_keys = blk._active_keys
                if active_keys.size > 0:
                    act_buf = act_vec_bufs[pos]
                    assert act_buf is not None
                    _psd_adjoint_hat(pos, tmp1, act_buf)
                    if is_full_m[pos]:
                        rhs_buf += act_buf
                    else:
                        rhs_buf[active_keys] += act_buf

            _solve_factored_symmetric(
                fac_H,
                rhs_buf,
                out=p_z,
                rhs_scaled_buf=rhs_scaled_buf,
                res_s_buf=res_s_buf,
                mv_buf=m_scratch,
            )
            r_tk_aff = -tau * kappa
            dtau_aff = (
                r_g + r_tk_aff * inv_tau + beta_orth_aff + float(np.dot(c_vec, p_z))
            ) / d_tau
            np.multiply(q_z, dtau_aff, out=m_scratch)
            np.subtract(p_z, m_scratch, out=dz_aff)
            dkappa_aff = (r_tk_aff - kappa * dtau_aff) * inv_tau

            if q_lp > 0:
                assert s_lp is not None and z_lp is not None and w_lp is not None
                assert (
                    rp_lp is not None
                    and F0_lp is not None
                    and ds_lp_aff is not None
                    and dz_lp_aff is not None
                )
                if use_sparse_lp:
                    assert F_lp_csr is not None
                    ds_lp_aff[:] = F_lp_csr @ dz_aff
                else:
                    assert F_lp_dense is not None
                    np.matmul(F_lp_dense, dz_aff, out=ds_lp_aff)
                ds_lp_aff += dtau_aff * F0_lp
                ds_lp_aff -= rp_lp
                np.multiply(w_lp, ds_lp_aff, out=dz_lp_aff)
                dz_lp_aff += z_lp
                np.negative(dz_lp_aff, out=dz_lp_aff)

            for pos, blk in enumerate(psd_blocks):
                active_keys = blk._active_keys
                tmp1 = tmp1_bufs[pos]
                ds_t = dS_tilde_aff_bufs[pos]
                dz_t = dZ_tilde_aff_bufs[pos]
                if active_keys.size > 0:
                    dz_act = dz_aff if is_full_m[pos] else dz_aff[active_keys]
                    _psd_forward_hat(pos, dz_act, tmp1)
                else:
                    tmp1.fill(0.0)
                tmp1 += dtau_aff * F0_hat_bufs[pos]
                tmp1 -= R_p_hat_bufs[pos]
                _sym_into(tmp1, ds_t)
                np.negative(ds_t, out=dz_t)
                dz_t[diag_psd[pos], diag_psd[pos]] -= lam_psd[pos]

            alpha_aff_max = _compute_unified_alpha_max(
                ds_lp_aff, dz_lp_aff, dS_tilde_aff_bufs, dZ_tilde_aff_bufs, dtau_aff, dkappa_aff
            )
            alpha_aff = min(1.0, step_fraction * alpha_aff_max)

            gap_aff = (tau + alpha_aff * dtau_aff) * (kappa + alpha_aff * dkappa_aff)
            if q_lp > 0:
                assert (
                    s_lp is not None
                    and z_lp is not None
                    and ds_lp_aff is not None
                    and dz_lp_aff is not None
                )
                assert lp_vec_buf is not None and lp_vec_buf2 is not None
                np.multiply(ds_lp_aff, alpha_aff, out=lp_vec_buf)
                lp_vec_buf += s_lp
                np.multiply(dz_lp_aff, alpha_aff, out=lp_vec_buf2)
                lp_vec_buf2 += z_lp
                gap_aff += float(np.dot(lp_vec_buf, lp_vec_buf2))
            for pos in range(n_psd_blocks):
                tmp1 = tmp1_bufs[pos]
                tmp2 = tmp2_bufs[pos]
                np.multiply(dS_tilde_aff_bufs[pos], alpha_aff, out=tmp1)
                tmp1[diag_psd[pos], diag_psd[pos]] += lam_psd[pos]
                np.multiply(dZ_tilde_aff_bufs[pos], alpha_aff, out=tmp2)
                tmp2[diag_psd[pos], diag_psd[pos]] += lam_psd[pos]
                gap_aff += float(np.sum(tmp1 * tmp2))

            mu_aff = max(0.0, gap_aff / max(1, total_order + 1))
            sigma = float(np.clip((mu_aff / max(mu, 1e-16)) ** 3, sigma_min, sigma_max))
            if alpha_aff < 1e-3:
                sigma = max(sigma, 0.5)

            # 4. Passo Corretor-Centrador de Mehrotra (eta_res = 1 - sigma)
            eta_res = 1.0 - sigma
            eta_meh = 1.0 if alpha_aff >= 0.05 else 0.0
            np.multiply(r_d, -eta_res, out=rhs_buf)
            beta_orth_cor = eta_res * float(np.dot(u0_vec, r_d))

            if q_lp > 0:
                assert (
                    s_lp is not None
                    and z_lp is not None
                    and s_lp_safe is not None
                    and w_lp is not None
                )
                assert (
                    rp_lp is not None
                    and rc_lp is not None
                    and ds_lp_aff is not None
                    and dz_lp_aff is not None
                )
                assert r_F0_lp is not None and lp_vec_buf is not None and lp_vec_buf2 is not None
                np.multiply(s_lp, z_lp, out=rc_lp)
                np.subtract(sigma * mu, rc_lp, out=rc_lp)
                if eta_meh != 0.0:
                    np.multiply(ds_lp_aff, dz_lp_aff, out=lp_vec_buf)
                    rc_lp -= lp_vec_buf
                np.divide(rc_lp, s_lp_safe, out=lp_vec_buf)
                np.multiply(w_lp, rp_lp, out=lp_vec_buf2)
                lp_vec_buf += eta_res * lp_vec_buf2
                beta_orth_cor += float(np.dot(r_F0_lp, lp_vec_buf))
                if use_sparse_lp:
                    assert F_lp_csc is not None
                    rhs_buf += F_lp_csc.T @ lp_vec_buf
                else:
                    assert F_lp_dense is not None
                    np.matmul(F_lp_dense.T, lp_vec_buf, out=m_scratch)
                    rhs_buf += m_scratch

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

                np.multiply(R_p_hat_bufs[pos], eta_res, out=tmp1)
                tmp1 += M_cor_b
                beta_orth_cor += float(np.sum(r_F0_psd[pos] * tmp1))
                active_keys = blk._active_keys
                if active_keys.size > 0:
                    act_buf = act_vec_bufs[pos]
                    assert act_buf is not None
                    _psd_adjoint_hat(pos, tmp1, act_buf)
                    if is_full_m[pos]:
                        rhs_buf += act_buf
                    else:
                        rhs_buf[active_keys] += act_buf

            _solve_factored_symmetric(
                fac_H,
                rhs_buf,
                out=p_z,
                rhs_scaled_buf=rhs_scaled_buf,
                res_s_buf=res_s_buf,
                mv_buf=m_scratch,
            )
            r_tk_cor = sigma * mu - tau * kappa - eta_meh * dtau_aff * dkappa_aff
            dtau = (
                eta_res * r_g + r_tk_cor * inv_tau + beta_orth_cor + float(np.dot(c_vec, p_z))
            ) / d_tau
            np.multiply(q_z, dtau, out=m_scratch)
            np.subtract(p_z, m_scratch, out=dz)
            dkappa = (r_tk_cor - kappa * dtau) * inv_tau

            if q_lp > 0:
                assert (
                    s_lp is not None
                    and z_lp is not None
                    and s_lp_safe is not None
                    and w_lp is not None
                )
                assert rp_lp is not None and rc_lp is not None and F0_lp is not None
                assert ds_lp is not None and dz_lp is not None and lp_vec_buf is not None
                if use_sparse_lp:
                    assert F_lp_csr is not None
                    ds_lp[:] = F_lp_csr @ dz
                else:
                    assert F_lp_dense is not None
                    np.matmul(F_lp_dense, dz, out=ds_lp)
                ds_lp += dtau * F0_lp
                ds_lp -= eta_res * rp_lp
                np.divide(rc_lp, s_lp_safe, out=dz_lp)
                np.multiply(w_lp, ds_lp, out=lp_vec_buf)
                dz_lp -= lp_vec_buf

            for pos, blk in enumerate(psd_blocks):
                active_keys = blk._active_keys
                tmp1 = tmp1_bufs[pos]
                ds_t = dS_tilde_cor_bufs[pos]
                dz_t = dZ_tilde_cor_bufs[pos]
                if active_keys.size > 0:
                    dz_act = dz if is_full_m[pos] else dz[active_keys]
                    _psd_forward_hat(pos, dz_act, tmp1)
                else:
                    tmp1.fill(0.0)
                tmp1 += dtau * F0_hat_bufs[pos]
                tmp1 -= eta_res * R_p_hat_bufs[pos]
                _sym_into(tmp1, ds_t)
                np.subtract(M_cor_bufs[pos], ds_t, out=tmp1)
                _sym_into(tmp1, dz_t)

            alpha_max = _compute_unified_alpha_max(
                ds_lp, dz_lp, dS_tilde_cor_bufs, dZ_tilde_cor_bufs, dtau, dkappa
            )
            alpha = min(1.0, step_fraction * alpha_max)

            # 5. Múltiplos Corretores de Centralidade de Gondzio (1996, doi:10.1007/BF00249643)
            # Reutiliza a MESMA fatoração `fac_H` e `q_z` (O(m^2)) para tentar aumentar alpha.
            if (
                max_gondzio_correctors > 0
                and 0.05 <= alpha < 0.95
                and mu > 1e-10
                and fac_H.cho is not None
            ):
                mu_target = max(sigma * mu, 1e-16)
                beta_min_g = 0.1
                beta_max_g = 10.0
                lo_g = beta_min_g * mu_target
                hi_g = beta_max_g * mu_target

                for _g_idx in range(max_gondzio_correctors):
                    if alpha >= 0.95:
                        break
                    gondzio_attempted += 1
                    alpha_trial = min(1.0, alpha + max(0.08, 0.1 * (1.0 - alpha)))
                    rhs_buf.fill(0.0)
                    beta_orth_gon = 0.0
                    has_pert = False

                    # Perturbação (tau, kappa)
                    v_tk = (tau + alpha_trial * dtau) * (kappa + alpha_trial * dkappa)
                    t_tk = float(np.clip(v_tk, lo_g, hi_g))
                    dr_tk = float(np.clip(t_tk - v_tk, -hi_g, hi_g))
                    if abs(dr_tk) > 1e-16:
                        has_pert = True

                    # Perturbação cone LP 1D
                    drc_lp_g: np.ndarray | None = None
                    if q_lp > 0:
                        assert (
                            s_lp is not None
                            and z_lp is not None
                            and ds_lp is not None
                            and dz_lp is not None
                        )
                        assert (
                            s_lp_safe is not None and r_F0_lp is not None and lp_vec_buf is not None
                        )
                        v_lp = (s_lp + alpha_trial * ds_lp) * (z_lp + alpha_trial * dz_lp)
                        t_lp = np.clip(v_lp, lo_g, hi_g)
                        drc_lp_g = np.clip(t_lp - v_lp, -hi_g, hi_g)
                        if float(np.max(np.abs(drc_lp_g))) > 1e-16:
                            has_pert = True
                            np.divide(drc_lp_g, s_lp_safe, out=lp_vec_buf)
                            beta_orth_gon += float(np.dot(r_F0_lp, lp_vec_buf))
                            if use_sparse_lp:
                                assert F_lp_csc is not None
                                rhs_buf += F_lp_csc.T @ lp_vec_buf
                            else:
                                assert F_lp_dense is not None
                                np.matmul(F_lp_dense.T, lp_vec_buf, out=m_scratch)
                                rhs_buf += m_scratch

                    # Perturbação blocos PSD
                    for pos, blk in enumerate(psd_blocks):
                        dM_b = dM_gon_bufs[pos]
                        changed = _gondzio_psd_delta_M(
                            lam_psd[pos],
                            dS_tilde_cor_bufs[pos],
                            dZ_tilde_cor_bufs[pos],
                            alpha_trial,
                            mu_target,
                            beta_min_g,
                            beta_max_g,
                            dM_b,
                            tmp1_bufs[pos],
                            tmp2_bufs[pos],
                            diag_psd[pos],
                        )
                        if changed:
                            has_pert = True
                            beta_orth_gon += float(np.sum(r_F0_psd[pos] * dM_b))
                            active_keys = blk._active_keys
                            if active_keys.size > 0:
                                act_buf = act_vec_bufs[pos]
                                assert act_buf is not None
                                _psd_adjoint_hat(pos, dM_b, act_buf)
                                if is_full_m[pos]:
                                    rhs_buf += act_buf
                                else:
                                    rhs_buf[active_keys] += act_buf

                    if not has_pert:
                        break

                    _solve_factored_symmetric(
                        fac_H,
                        rhs_buf,
                        out=p_z,
                        rhs_scaled_buf=rhs_scaled_buf,
                        res_s_buf=res_s_buf,
                        mv_buf=m_scratch,
                    )
                    ddtau_g = (dr_tk * inv_tau + beta_orth_gon + float(np.dot(c_vec, p_z))) / d_tau
                    ddz_g = p_z - q_z * ddtau_g
                    ddkappa_g = (dr_tk - kappa * ddtau_g) * inv_tau

                    if not (
                        math.isfinite(ddtau_g)
                        and math.isfinite(ddkappa_g)
                        and np.all(np.isfinite(ddz_g))
                    ):
                        break

                    dtau_c = dtau + ddtau_g
                    dkappa_c = dkappa + ddkappa_g
                    dz_c = dz + ddz_g

                    ds_lp_c: np.ndarray | None = None
                    dz_lp_c: np.ndarray | None = None
                    if q_lp > 0:
                        assert ds_lp is not None and dz_lp is not None and F0_lp is not None
                        assert s_lp_safe is not None and w_lp is not None and drc_lp_g is not None
                        if use_sparse_lp:
                            assert F_lp_csr is not None
                            dds_lp = F_lp_csr @ ddz_g + ddtau_g * F0_lp
                        else:
                            assert F_lp_dense is not None
                            dds_lp = F_lp_dense @ ddz_g + ddtau_g * F0_lp
                        ddz_lp = drc_lp_g / s_lp_safe - w_lp * dds_lp
                        ds_lp_c = ds_lp + dds_lp
                        dz_lp_c = dz_lp + ddz_lp

                    ds_t_cands: list[np.ndarray] = []
                    dz_t_cands: list[np.ndarray] = []
                    for pos, blk in enumerate(psd_blocks):
                        active_keys = blk._active_keys
                        tmp1 = tmp1_bufs[pos]
                        if active_keys.size > 0:
                            ddz_act = ddz_g if is_full_m[pos] else ddz_g[active_keys]
                            _psd_forward_hat(pos, ddz_act, tmp1)
                        else:
                            tmp1.fill(0.0)
                        tmp1 += ddtau_g * F0_hat_bufs[pos]
                        dds_t = _sym(tmp1)
                        ddz_t = _sym(dM_gon_bufs[pos] - dds_t)
                        ds_t_cands.append(_sym(dS_tilde_cor_bufs[pos] + dds_t))
                        dz_t_cands.append(_sym(dZ_tilde_cor_bufs[pos] + ddz_t))

                    alpha_max_c = _compute_unified_alpha_max(
                        ds_lp_c, dz_lp_c, ds_t_cands, dz_t_cands, dtau_c, dkappa_c
                    )
                    alpha_c = min(1.0, step_fraction * alpha_max_c)

                    if alpha_c >= alpha + 0.05:
                        dtau = dtau_c
                        dkappa = dkappa_c
                        np.copyto(dz, dz_c)
                        if q_lp > 0:
                            assert ds_lp is not None and dz_lp is not None
                            assert ds_lp_c is not None and dz_lp_c is not None
                            np.copyto(ds_lp, ds_lp_c)
                            np.copyto(dz_lp, dz_lp_c)
                        for pos in range(n_psd_blocks):
                            np.copyto(dS_tilde_cor_bufs[pos], ds_t_cands[pos])
                            np.copyto(dZ_tilde_cor_bufs[pos], dz_t_cands[pos])
                        alpha = alpha_c
                        gondzio_accepted += 1
                    else:
                        break

            # 6. Transformar dS_tilde -> dS_psd = G @ dS_tilde @ G.T e dZ_tilde -> dZ_psd = G_invT @ dZ_tilde @ G_invT.T
            for pos in range(n_psd_blocks):
                G_b = G_psd[pos]
                G_invT_b = G_invT_psd[pos]
                tmp1 = tmp1_bufs[pos]
                tmp2 = tmp2_bufs[pos]
                np.matmul(G_b, dS_tilde_cor_bufs[pos], out=tmp1)
                np.matmul(tmp1, G_b.T, out=tmp2)
                _sym_into(tmp2, dS_psd_bufs[pos])
                np.matmul(G_invT_b, dZ_tilde_cor_bufs[pos], out=tmp1)
                np.matmul(tmp1, G_invT_b.T, out=tmp2)
                _sym_into(tmp2, dZ_psd_bufs[pos])

            # Backtracking unificado para garantir estrita positividade de (tau, kappa, S, Z)
            step_accepted = False
            while alpha > 1e-12:
                tau_t = tau + alpha * dtau
                kappa_t = kappa + alpha * dkappa
                if (
                    tau_t <= 0.0
                    or kappa_t <= 0.0
                    or not (math.isfinite(tau_t) and math.isfinite(kappa_t))
                ):
                    alpha *= 0.5
                    continue
                lp_ok = True
                if q_lp > 0:
                    assert (
                        s_lp is not None
                        and z_lp is not None
                        and ds_lp is not None
                        and dz_lp is not None
                    )
                    assert s_lp_trial is not None and z_lp_trial is not None
                    np.multiply(ds_lp, alpha, out=s_lp_trial)
                    s_lp_trial += s_lp
                    np.multiply(dz_lp, alpha, out=z_lp_trial)
                    z_lp_trial += z_lp
                    lp_ok = bool(
                        np.all(np.isfinite(s_lp_trial))
                        and np.all(np.isfinite(z_lp_trial))
                        and np.all(s_lp_trial > 0.0)
                        and np.all(z_lp_trial > 0.0)
                    )
                if not lp_ok:
                    alpha *= 0.5
                    continue
                psd_ok = True
                cho_s_t_list: list[tuple[np.ndarray, bool]] = []
                cho_z_t_list: list[tuple[np.ndarray, bool]] = []
                for pos in range(n_psd_blocks):
                    np.multiply(dS_psd_bufs[pos], alpha, out=tmp1_bufs[pos])
                    tmp1_bufs[pos] += S_psd_list[pos]
                    _sym_into(tmp1_bufs[pos], S_trial_bufs[pos])
                    c_s = _safe_cholesky_buf(S_trial_bufs[pos], cho_S_trial_bufs[pos])
                    if c_s is None:
                        psd_ok = False
                        break
                    np.multiply(dZ_psd_bufs[pos], alpha, out=tmp1_bufs[pos])
                    tmp1_bufs[pos] += Z_psd_list[pos]
                    _sym_into(tmp1_bufs[pos], Z_trial_bufs[pos])
                    c_z = _safe_cholesky_buf(Z_trial_bufs[pos], cho_Z_trial_bufs[pos])
                    if c_z is None:
                        psd_ok = False
                        break
                    cho_s_t_list.append(c_s)
                    cho_z_t_list.append(c_z)
                if psd_ok:
                    tau = tau_t
                    kappa = kappa_t
                    np.multiply(dz, alpha, out=m_scratch)
                    z += m_scratch
                    if q_lp > 0:
                        assert s_lp is not None and z_lp is not None
                        assert s_lp_trial is not None and z_lp_trial is not None
                        np.copyto(s_lp, s_lp_trial)
                        np.copyto(z_lp, z_lp_trial)
                    for pos in range(n_psd_blocks):
                        np.copyto(S_psd_list[pos], S_trial_bufs[pos])
                        np.copyto(Z_psd_list[pos], Z_trial_bufs[pos])
                        if cho_s_t_list[pos][0] is cho_S_trial_bufs[pos]:
                            cho_S_bufs[pos], cho_S_trial_bufs[pos] = (
                                cho_S_trial_bufs[pos],
                                cho_S_bufs[pos],
                            )
                        if cho_z_t_list[pos][0] is cho_Z_trial_bufs[pos]:
                            cho_Z_bufs[pos], cho_Z_trial_bufs[pos] = (
                                cho_Z_trial_bufs[pos],
                                cho_Z_bufs[pos],
                            )
                        cho_S_psd[pos] = cho_s_t_list[pos]
                        cho_Z_psd[pos] = cho_z_t_list[pos]
                    step_accepted = True
                    break
                alpha *= 0.5

            step_norm = (
                float(alpha * np.linalg.norm(dz) * inv_tau)
                if tau > 1e-12
                else float(alpha * np.linalg.norm(dz))
            )
            _record_hsde_log(alpha, cond_val=cond_H, sig_val=sigma, s_norm=step_norm)

            if not step_accepted:
                break

            # Reescalonamento homogêneo para evitar overflow/underflow mantendo invariância exata
            tk_max = max(tau, kappa)
            if tk_max > 1e6 or tk_max < 1e-6:
                h_scale = 1.0 / max(tk_max, 1e-30)
                sqrt_h = math.sqrt(h_scale)
                z *= h_scale
                tau *= h_scale
                kappa *= h_scale
                if q_lp > 0:
                    assert s_lp is not None and z_lp is not None
                    s_lp *= h_scale
                    z_lp *= h_scale
                for pos in range(n_psd_blocks):
                    S_psd_list[pos] *= h_scale
                    Z_psd_list[pos] *= h_scale
                    cho_S_psd[pos][0][:] *= sqrt_h
                    cho_Z_psd[pos][0][:] *= sqrt_h

        # Pós-processamento: desomogeneização e polimento dual
        z_out = z / max(tau, 1e-30)
        if solver_status == "optimal" and pure_feas_zero_dual:
            Z_list: list[np.ndarray] = [np.zeros((b.dim, b.dim), dtype=np.float64) for b in blocks]
            S_eval_final = [b.evaluate(z_out) for b in blocks]
        elif (
            best_opt_state is not None
            and best_opt_score <= 1e-8
            and solver_status in ("optimal", "optimal_inaccurate", "max_iterations")
            and (
                tau <= 1e-12
                or max(rel_gap, comp_rel, r_d_rel, rp_unhom / f0_scale) >= best_opt_score
            )
        ):
            z_out = best_opt_state[0].copy()
            Z_list = [Zb.copy() for Zb in best_opt_state[2]]
            Z_pol = _project_dual_onto_subspace(blocks, m, Z_list, c_vec)
            if Z_pol is not None:
                Z_list = Z_pol
            S_eval_final = [b.evaluate(z_out) for b in blocks]
            solver_status = "optimal"
            hsde_certificate = "optimal"
        elif solver_status in ("optimal", "optimal_inaccurate", "max_iterations") and tau > 1e-12:
            Z_list = _unpack_Z_scaled(1.0 / tau)
            if is_pure_feas:
                S_eval_final = [b.evaluate(z_out) for b in blocks]
                min_eig_f = min(_min_eig_sym(S_ev) for S_ev in S_eval_final)
                if min_eig_f >= -1e-7:
                    Z_list = [np.zeros((b.dim, b.dim), dtype=np.float64) for b in blocks]
                    solver_status = "optimal"
                    hsde_certificate = "optimal"
            else:
                W_final: list[np.ndarray] = [None] * n_blocks  # type: ignore[list-item]
                if q_lp > 0:
                    assert s_lp is not None
                    for pos, orig_i in enumerate(lp_indices):
                        W_final[orig_i] = np.array(
                            [[tau / max(float(s_lp[pos]), 1e-30)]], dtype=np.float64
                        )
                for pos, orig_i in enumerate(psd_indices):
                    W_final[orig_i] = _cho_solve_mat(cho_S_psd[pos], tau * eye_psd[pos])

                Z_pol = _project_dual_onto_subspace(blocks, m, Z_list, c_vec, weight_mats=W_final)
                if Z_pol is None:
                    W_damped = [
                        _sym(Z_b + 1e-4 * np.eye(b.dim, dtype=np.float64))
                        for b, Z_b in zip(blocks, Z_list, strict=True)
                    ]
                    Z_pol = _project_dual_onto_subspace(
                        blocks, m, Z_list, c_vec, weight_mats=W_damped
                    )
                if Z_pol is not None:
                    Z_list = Z_pol

                S_eval_final = [b.evaluate(z_out) for b in blocks]
                min_eig_p_f = min(_min_eig_sym(S_ev) for S_ev in S_eval_final)
                primal_obj_f = float(np.dot(c_vec, z_out) + c0)
                dual_obj_f = float(
                    c0
                    - sum(
                        float(np.sum(blk.F0 * Z_b)) for blk, Z_b in zip(blocks, Z_list, strict=True)
                    )
                )
                rel_gap_f = abs(primal_obj_f - dual_obj_f) / (
                    1.0 + abs(primal_obj_f) + abs(dual_obj_f)
                )
                adj.fill(0.0)
                dual_scale_f = 1.0 + c_norm
                for blk, Z_b in zip(blocks, Z_list, strict=True):
                    if blk._active_keys.size > 0:
                        act_f: np.ndarray = np.empty((blk._active_keys.size,), dtype=np.float64)
                        blk.adjoint_active(Z_b, act_f)
                        adj[blk._active_keys] += act_f
                        dual_scale_f += blk._f_norm_sum * float(np.linalg.norm(Z_b, "fro"))
                r_d_rel_f = float(np.linalg.norm(c_vec - adj) / dual_scale_f)
                if min_eig_p_f >= -1e-7 and r_d_rel_f <= 1e-6 and rel_gap_f <= 1e-6:
                    solver_status = "optimal"
                    hsde_certificate = "optimal"
                elif min_eig_p_f >= -1e-5 and r_d_rel_f <= 1e-4 and rel_gap_f <= 1e-4:
                    solver_status = "optimal_inaccurate"
                    hsde_certificate = "optimal"
        else:
            Z_list = _unpack_Z_scaled(1.0)
            S_eval_final = [b.evaluate(z_out) for b in blocks]

        return {
            "solver_status": solver_status,
            "hsde_certificate": hsde_certificate,
            "z": z_out,
            "tau": float(tau),
            "kappa": float(kappa),
            "Z_list": Z_list,
            "S_list": S_eval_final,
            "farkas_candidate": farkas_candidate,
            "farkas_dual_residual_rel": farkas_dual_res_rel,
            "farkas_objective": farkas_objective,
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
    finally:
        del (
            H,
            H_scaled_buf,
            H_work_buf,
            inv_d_buf,
            adj,
            r_d,
            g0,
            q_z,
            p_z,
            c_minus_g0,
            rhs_buf,
            dz_aff,
            dz,
            rhs_scaled_buf,
            res_s_buf,
            m_scratch,
            F_lp_dense,
            F_lp_scaled,
            F_lp_csr,
            F_lp_csc,
            F0_lp,
            f_lp_row_norms,
            s_lp_eval,
            s_lp_trial,
            z_lp_trial,
            rp_lp,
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
            F0_hat_bufs,
            dS_tilde_aff_bufs,
            dZ_tilde_aff_bufs,
            dS_tilde_cor_bufs,
            dZ_tilde_cor_bufs,
            M_cor_bufs,
            dM_gon_bufs,
            dS_psd_bufs,
            dZ_psd_bufs,
            act_vec_bufs,
            G_psd,
            eye_psd,
            diag_psd,
        )
        s_lp = None
        z_lp = None
        s_lp_safe = None
        cols_bufs.clear()
        Z_psd_list.clear()
        tmp1_bufs.clear()
        tmp2_bufs.clear()
        tmp3_bufs.clear()
        G_invT_psd.clear()
        lam_psd.clear()
