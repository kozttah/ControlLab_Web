"""Native NumPy/SciPy NT/Mehrotra primal-dual kernel promoted under ADR-010.

Canonical primal/dual signs and certificates are checked by the separate verifier.
The educational API delegates to this same numerical kernel.
The facade owns solver configuration and orchestration; private modules own
instrumentation, factorization, cone steps, certificates and preprocessing.

Algorithmic enhancements incorporated for scalable control LMIs:
- Sparsity-exploiting Nesterov-Todd congruence, vectorized Schur Complement Matrix
  (SCM) assembly, and regularized Cholesky factorization (Fujisawa et al., IEEE IPDPS
  2014, doi:10.1109/IPDPS.2014.121).
- Aggregate-sparsity connected-component & chordal block decomposition with exact dual
  reassembly for decoupled/block-diagonal PSD constraints (Garstka, Cannon & Goulart,
  IFAC 2020, doi:10.1016/j.ifacol.2020.12.1255; Goulart & Chen, 2024, arXiv:2405.12762).
- Multi-sweep clipped Ruiz data equilibration (up to 5 sweeps, factors clipped to
  [1e-4, 1e4]) with exact primal and dual unscaling so the independent verifier audits
  the original unscaled problem (Goulart & Chen, 2024, arXiv:2405.12762, §2.4 & §2.6;
  Yurtsever, Tropp, Fercoq, Udell, Cevher, SIAM J. Matrix Anal. Appl. 2021, §7.1.1).
- Interior-point warm-start support (`warm_start_x`) allowing Phase 1 to be bypassed
  when a strictly feasible interior point is supplied (Ding et al., arXiv:2312.11801,
  SpecBM).
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

import numpy as np
import scipy.linalg
import scipy.sparse
import scipy.sparse.linalg

from control_lab.diagnostics import ValidationError, WarningItem

from ..modeling.canonical import CanonicalSDPProblem
from ._native_certificates import (
    _project_dual_onto_subspace as _project_dual_onto_subspace,
)
from ._native_certificates import (
    _validate_strict_farkas_certificate as _validate_strict_farkas_certificate,
)
from ._native_cones import (
    _F2_CHUNK_SIZE as _F2_CHUNK_SIZE,
)
from ._native_cones import (
    _F3_CHUNK_SIZE as _F3_CHUNK_SIZE,
)
from ._native_cones import (
    _INV_SQRT2 as _INV_SQRT2,
)
from ._native_cones import (
    _SQRT2 as _SQRT2,
)
from ._native_cones import (
    _SVEC_INDEX_CACHE as _SVEC_INDEX_CACHE,
)
from ._native_cones import (
    _count_schur_modes as _count_schur_modes,
)
from ._native_cones import (
    _fill_f3_scaled_cols as _fill_f3_scaled_cols,
)
from ._native_cones import (
    _get_svec_indices as _get_svec_indices,
)
from ._native_cones import (
    _gondzio_psd_delta_M as _gondzio_psd_delta_M,
)
from ._native_cones import (
    _InternalConeBlock as _InternalConeBlock,
)
from ._native_cones import (
    _mat_to_svec as _mat_to_svec,
)
from ._native_cones import (
    _max_step_scaled_identity as _max_step_scaled_identity,
)
from ._native_cones import (
    _nt_scaling_factors as _nt_scaling_factors,
)
from ._native_cones import (
    _svec_to_mat_into as _svec_to_mat_into,
)
from ._native_hsde import (
    _run_hsde_cone_loop as _run_hsde_cone_loop,
)
from ._native_instrumentation import (
    _ACTIVE_CANCEL_CHECK as _ACTIVE_CANCEL_CHECK,
)
from ._native_instrumentation import (
    _ACTIVE_PROGRESS_CALLBACK as _ACTIVE_PROGRESS_CALLBACK,
)
from ._native_instrumentation import (
    IterationRecord as IterationRecord,
)
from ._native_instrumentation import (
    clear_cancel_check as clear_cancel_check,
)
from ._native_instrumentation import (
    clear_progress_callback as clear_progress_callback,
)
from ._native_instrumentation import (
    get_cancel_check as get_cancel_check,
)
from ._native_instrumentation import (
    get_progress_callback as get_progress_callback,
)
from ._native_instrumentation import (
    set_cancel_check as set_cancel_check,
)
from ._native_instrumentation import (
    set_progress_callback as set_progress_callback,
)
from ._native_linalg import (
    _cho_solve_mat as _cho_solve_mat,
)
from ._native_linalg import (
    _factor_symmetric_system as _factor_symmetric_system,
)
from ._native_linalg import (
    _FactoredSymmetricSystem as _FactoredSymmetricSystem,
)
from ._native_linalg import (
    _max_step_to_psd_boundary as _max_step_to_psd_boundary,
)
from ._native_linalg import (
    _min_eig_sym as _min_eig_sym,
)
from ._native_linalg import (
    _safe_cholesky as _safe_cholesky,
)
from ._native_linalg import (
    _safe_cholesky_buf as _safe_cholesky_buf,
)
from ._native_linalg import (
    _solve_factored_symmetric as _solve_factored_symmetric,
)
from ._native_linalg import (
    _solve_symmetric_system as _solve_symmetric_system,
)
from ._native_linalg import (
    _sym as _sym,
)
from ._native_linalg import (
    _sym_into as _sym_into,
)
from ._native_preprocess import (
    _BlockDecompositionPlan as _BlockDecompositionPlan,
)
from ._native_preprocess import (
    _chordal_clique_decompose_psd_blocks as _chordal_clique_decompose_psd_blocks,
)
from ._native_preprocess import (
    _chordal_clique_tree_and_merge as _chordal_clique_tree_and_merge,
)
from ._native_preprocess import (
    _chordal_psd_complete as _chordal_psd_complete,
)
from ._native_preprocess import (
    _ChordalBlockMapping as _ChordalBlockMapping,
)
from ._native_preprocess import (
    _ChordalDecompositionPlan as _ChordalDecompositionPlan,
)
from ._native_preprocess import (
    _decompose_sparse_psd_blocks as _decompose_sparse_psd_blocks,
)
from ._native_preprocess import (
    _min_degree_ordering as _min_degree_ordering,
)
from ._native_preprocess import (
    _preprocess_symbolic_columns as _preprocess_symbolic_columns,
)
from ._native_preprocess import (
    _ruiz_equilibrate_blocks as _ruiz_equilibrate_blocks,
)
from ._native_preprocess import (
    _SymbolicPreprocessPlan as _SymbolicPreprocessPlan,
)
from ._native_primal_dual import (
    _run_primal_dual_cone_loop as _run_primal_dual_cone_loop,
)


@dataclass(frozen=True)
class NativeSolverConfig:
    """Parâmetros numéricos configuráveis do solver primal-dual nativo/educacional."""

    max_iter: int = 80
    phase1_max_iter: int = 60
    tol_gap: float = 1e-12
    tol_feas: float = 1e-11
    tol_psd: float = 1e-9
    strict_margin: float = 1e-3
    step_fraction: float = 0.98
    sigma_min: float = 1e-4
    sigma_max: float = 0.90
    unbounded_norm_threshold: float = 1e7
    record_history: bool = True
    warm_start_x: tuple[float, ...] | None = None
    use_hsde: bool = True
    max_gondzio_correctors: int = 2
    schur_mode: str = "auto"
    sparse_schur_density_threshold: float = 0.30
    sparse_schur_min_dim: int = 48
    schur_factorization_mode: str = "auto"
    use_chordal: bool = True

    @classmethod
    def from_options(cls, options: Mapping[str, Any] | None = None) -> NativeSolverConfig:
        if options is None:
            return cls()
        if not isinstance(options, Mapping):
            raise ValidationError("options deve ser um dicionário Mapping.")
        allowed = {
            "max_iter",
            "phase1_max_iter",
            "tol_gap",
            "tol_feas",
            "tol_psd",
            "strict_margin",
            "step_fraction",
            "sigma_min",
            "sigma_max",
            "unbounded_norm_threshold",
            "record_history",
            "warm_start_x",
            "use_hsde",
            "max_gondzio_correctors",
            "schur_mode",
            "sparse_schur_density_threshold",
            "sparse_schur_min_dim",
            "schur_factorization_mode",
            "use_chordal",
        }
        kwargs: dict[str, Any] = {}
        for k, v in options.items():
            if k in ("progress_callback", "cancel_check"):
                continue
            if k not in allowed:
                raise ValidationError(f"Opção desconhecida para solver SDP educacional: {k!r}.")
            if k == "warm_start_x" and v is not None:
                if isinstance(v, (str, bytes, bool)):
                    raise ValidationError("warm_start_x deve ser um vetor numérico 1D finito.")
                try:
                    ws_arr = np.asarray(v, dtype=np.float64)
                except (TypeError, ValueError) as exc:
                    raise ValidationError(
                        "warm_start_x deve ser um vetor numérico 1D finito."
                    ) from exc
                if ws_arr.ndim != 1 or not np.all(np.isfinite(ws_arr)):
                    raise ValidationError("warm_start_x deve ser um vetor numérico 1D finito.")
                kwargs[k] = tuple(float(val) for val in ws_arr)
            else:
                kwargs[k] = v
        cfg = cls(**kwargs)
        for key in ("max_iter", "phase1_max_iter", "sparse_schur_min_dim"):
            value = getattr(cfg, key)
            if isinstance(value, bool) or not isinstance(value, (int, np.integer)) or value < 1:
                raise ValidationError(f"{key} must be a positive integer.")
        if (
            isinstance(cfg.max_gondzio_correctors, bool)
            or not isinstance(cfg.max_gondzio_correctors, (int, np.integer))
            or cfg.max_gondzio_correctors < 0
            or cfg.max_gondzio_correctors > 10
        ):
            raise ValidationError("max_gondzio_correctors must be an integer in [0, 10].")
        if not isinstance(cfg.use_hsde, bool):
            raise ValidationError("use_hsde must be boolean.")
        if not isinstance(cfg.use_chordal, bool):
            raise ValidationError("use_chordal must be boolean.")
        if cfg.schur_mode not in ("auto", "F3_blas"):
            raise ValidationError("schur_mode must be 'auto' or 'F3_blas'.")
        if cfg.schur_factorization_mode not in ("auto", "dense_cholesky", "sparse_splu"):
            raise ValidationError(
                "schur_factorization_mode must be 'auto', 'dense_cholesky', or 'sparse_splu'."
            )
        for key in (
            "tol_gap",
            "tol_feas",
            "tol_psd",
            "strict_margin",
            "step_fraction",
            "sigma_min",
            "sigma_max",
            "unbounded_norm_threshold",
            "sparse_schur_density_threshold",
        ):
            value = getattr(cfg, key)
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float, np.integer, np.floating))
                or not math.isfinite(value)
                or value <= 0
            ):
                raise ValidationError(f"{key} must be a finite positive scalar.")
        if cfg.sparse_schur_density_threshold > 1.0:
            raise ValidationError("sparse_schur_density_threshold must be in (0, 1].")
        if not 0 < cfg.sigma_min <= cfg.sigma_max < 1:
            raise ValidationError("Require 0 < sigma_min <= sigma_max < 1.")
        if not isinstance(cfg.record_history, bool):
            raise ValidationError("record_history must be boolean.")
        if cfg.max_iter < 1 or cfg.phase1_max_iter < 1:
            raise ValidationError("max_iter e phase1_max_iter devem ser >= 1.")
        if cfg.tol_gap <= 0.0 or cfg.tol_feas <= 0.0 or cfg.tol_psd <= 0.0:
            raise ValidationError("Tolerâncias tol_gap, tol_feas e tol_psd devem ser > 0.")
        if not (0.1 <= cfg.step_fraction < 1.0):
            raise ValidationError("step_fraction deve estar em [0.1, 1.0).")
        return cfg


def solve_native_raw(
    problem: CanonicalSDPProblem,
    options: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Resolve CanonicalSDPProblem pelo método didático de Pontos Interiores Primal-Dual.

    Retorna dicionário compatível com `SDPBackend.solve_raw` e `verify()`, enriquecido
    com o histórico completo do caminho central (`history`, `phase1_summary`, `phase2_summary`,
    `hsde_summary`, `schur_assembly_modes`, `preprocessing_summary`).
    """
    if not isinstance(problem, CanonicalSDPProblem):
        raise ValidationError(
            f"solve_native_raw requer CanonicalSDPProblem, recebido {type(problem).__name__}."
        )
    cfg = NativeSolverConfig.from_options(options)
    t_start = time.perf_counter()
    iteration_log: list[dict[str, Any]] = []
    opt_cb = options.get("progress_callback") if isinstance(options, Mapping) else None
    progress_cb = opt_cb if callable(opt_cb) else get_progress_callback()
    opt_cancel = options.get("cancel_check") if isinstance(options, Mapping) else None
    cancel_cb = opt_cancel if callable(opt_cancel) else get_cancel_check()

    # -----------------------------------------------------------------------
    # Passo 0: Pré-processamento simbólico de colunas redundantes (ADR-015 Ciclo 3)
    # -----------------------------------------------------------------------
    pre_plan = _preprocess_symbolic_columns(problem)
    preprocessing_summary = pre_plan.summary
    has_free_nonzero_cost = len(pre_plan.free_nonzero_cost_vars) > 0
    zero_schur_modes = {"F1": 0, "F2": 0, "F3_blas": 0, "LP_1D": 0}

    n_vars_orig = problem.n_vars
    n_vars = pre_plan.reduced_n_vars
    n_psd = problem.n_blocks
    n_eq = problem.n_eq
    n_ineq = problem.n_ineq
    c_orig = (
        np.zeros((n_vars,), dtype=np.float64)
        if has_free_nonzero_cost
        else (
            problem.c[pre_plan.kept_vars].copy() if n_vars > 0 else np.zeros((0,), dtype=np.float64)
        )
    )
    c0_orig = float(problem.c0)
    E_mat = (
        problem.E[:, pre_plan.kept_vars] if n_eq > 0 else np.zeros((0, n_vars), dtype=np.float64)
    )
    H_mat = (
        problem.H[:, pre_plan.kept_vars] if n_ineq > 0 else np.zeros((0, n_vars), dtype=np.float64)
    )
    red_psd_terms: list[dict[int, np.ndarray]] = [
        {pre_plan.orig_to_red[k]: fk for k, fk in blk.F_terms.items() if k in pre_plan.orig_to_red}
        for blk in problem.blocks
    ]
    warnings_out: list[WarningItem] = []

    def _finalize_feasible_or_unbounded_free(
        x_red_vec: np.ndarray,
        *,
        iterations_count: int,
        factorizations_count: int,
        schur_modes: dict[str, int],
        phase1_sum: dict[str, Any] | None = None,
        phase2_sum: dict[str, Any] | None = None,
        hsde_sum: dict[str, Any] | None = None,
        decomp_sum: dict[str, Any] | None = None,
        all_hist: list[IterationRecord] | None = None,
    ) -> dict[str, Any]:
        """Quando há variáveis livres com custo não-nulo, qualquer ponto factível certifica dual_infeasible."""
        x_feas_full = pre_plan.reconstruct_x(x_red_vec)
        d_free = pre_plan.free_recession_direction()
        out_free: dict[str, Any] = {
            "backend": "native_primal_dual",
            "maturity": "beta",
            "experimental": False,
            "method": "primal_dual_hsde_nt_mehrotra_gondzio",
            "solver_status": "dual_infeasible",
            "raw_status": "symbolic_free_variable_unbounded",
            "hsde_certificate": "dual_infeasible",
            "iterations": int(iterations_count),
            "factorizations": int(factorizations_count),
            "solve_time": float(time.perf_counter() - t_start),
            "objective": None,
            "feasible_x0": x_feas_full,
            "recession_direction": d_free,
            "history": [h.to_dict() for h in (all_hist or [])] if cfg.record_history else [],
            "iteration_log": iteration_log,
            "preprocessing_summary": preprocessing_summary,
            "schur_assembly_modes": schur_modes,
            "warnings": warnings_out,
        }
        if phase1_sum is not None:
            out_free["phase1_summary"] = phase1_sum
        if phase2_sum is not None:
            out_free["phase2_summary"] = phase2_sum
        if hsde_sum is not None:
            out_free["hsde_summary"] = hsde_sum
        if decomp_sum is not None:
            out_free["decomposition_summary"] = decomp_sum
        return out_free

    # -----------------------------------------------------------------------
    # Passo 1: Redução de igualdades lineares E x = d via SVD (sem inv!)
    # -----------------------------------------------------------------------
    if n_eq > 0:
        if n_vars == 0:
            res_eq = -problem.d
            if float(np.linalg.norm(res_eq)) > 1e-8 * (1.0 + float(np.linalg.norm(problem.d))):
                nu_farkas = -res_eq
                if float(np.dot(problem.d, nu_farkas)) > 0.0:
                    nu_farkas = -nu_farkas
                return {
                    "backend": "native_primal_dual",
                    "maturity": "beta",
                    "experimental": False,
                    "method": "primal_dual_nt_mehrotra_interior_point",
                    "solver_status": "primal_infeasible",
                    "raw_status": "algebraic_equality_infeasible",
                    "iterations": 0,
                    "solve_time": float(time.perf_counter() - t_start),
                    "objective": None,
                    "farkas_Z": [
                        np.zeros((b.dim, b.dim), dtype=np.float64) for b in problem.blocks
                    ],
                    "farkas_eq": nu_farkas,
                    "farkas_ineq": np.zeros((n_ineq,), dtype=np.float64) if n_ineq > 0 else None,
                    "history": [],
                    "iteration_log": iteration_log,
                    "preprocessing_summary": preprocessing_summary,
                    "schur_assembly_modes": zero_schur_modes,
                    "warnings": warnings_out,
                }
            U_eq: np.ndarray = np.zeros((n_eq, 0), dtype=np.float64)
            s_eq: np.ndarray = np.zeros((0,), dtype=np.float64)
            Vt_eq: np.ndarray = np.zeros((0, 0), dtype=np.float64)
            rank_eq = 0
            x_eq: np.ndarray = np.zeros((0,), dtype=np.float64)
            N_eq: np.ndarray | None = np.zeros((0, 0), dtype=np.float64)
        else:
            U_eq, s_eq, Vt_eq = scipy.linalg.svd(E_mat, full_matrices=True, check_finite=True)
            s_max_eq = float(s_eq[0]) if s_eq.size > 0 else 0.0
            rank_eq = int(np.sum(s_eq > 1e-12 * max(1.0, s_max_eq)))
            x_eq = np.zeros((n_vars,), dtype=np.float64)
            for i in range(rank_eq):
                coeff = float(np.dot(U_eq[:, i], problem.d)) / float(s_eq[i])
                x_eq = x_eq + coeff * Vt_eq[i, :]
            res_eq = E_mat @ x_eq - problem.d
            if float(np.linalg.norm(res_eq)) > 1e-8 * (1.0 + float(np.linalg.norm(problem.d))):
                nu_farkas = -res_eq
                if float(np.dot(problem.d, nu_farkas)) > 0.0:
                    nu_farkas = -nu_farkas
                return {
                    "backend": "native_primal_dual",
                    "maturity": "beta",
                    "experimental": False,
                    "method": "primal_dual_nt_mehrotra_interior_point",
                    "solver_status": "primal_infeasible",
                    "raw_status": "algebraic_equality_infeasible",
                    "iterations": 0,
                    "solve_time": float(time.perf_counter() - t_start),
                    "objective": None,
                    "farkas_Z": [
                        np.zeros((b.dim, b.dim), dtype=np.float64) for b in problem.blocks
                    ],
                    "farkas_eq": nu_farkas,
                    "farkas_ineq": np.zeros((n_ineq,), dtype=np.float64) if n_ineq > 0 else None,
                    "history": [],
                    "iteration_log": iteration_log,
                    "preprocessing_summary": preprocessing_summary,
                    "schur_assembly_modes": zero_schur_modes,
                    "warnings": warnings_out,
                }
            N_eq = Vt_eq[rank_eq:, :].T  # (n_vars, n_vars - rank_eq)
    else:
        U_eq = np.zeros((0, 0), dtype=np.float64)
        s_eq = np.zeros((0,), dtype=np.float64)
        Vt_eq = np.zeros((0, 0), dtype=np.float64)
        rank_eq = 0
        x_eq = np.zeros((n_vars,), dtype=np.float64)
        N_eq = None

    def _map_y_to_x_delta(y_vec: np.ndarray) -> np.ndarray:
        return y_vec if N_eq is None else (N_eq @ y_vec)

    def _recover_eq_dual(adj_full: np.ndarray, rhs_c: np.ndarray) -> np.ndarray | None:
        """Recupera multiplicador nu de E^T nu = adj_full - rhs_c via SVD de E."""
        if n_eq == 0:
            return None
        diff = adj_full - rhs_c
        nu: np.ndarray = np.zeros((n_eq,), dtype=np.float64)
        for i in range(rank_eq):
            proj = float(np.dot(Vt_eq[i, :], diff)) / float(s_eq[i])
            nu = nu + proj * U_eq[:, i]
        return nu

    # -----------------------------------------------------------------------
    # Passo 2: Construir blocos cônicos internos no subespaço y (x = x_eq + N_eq y)
    # -----------------------------------------------------------------------
    m_y = n_vars if N_eq is None else int(N_eq.shape[1])
    c_y = (
        c_orig.copy()
        if N_eq is None
        else (N_eq.T @ c_orig if m_y > 0 else np.zeros((0,), dtype=np.float64))
    )
    c0_y = c0_orig + (float(np.dot(c_orig, x_eq)) if n_vars > 0 else 0.0)

    y_blocks: list[_InternalConeBlock] = []
    if n_eq == 0:
        for blk, r_terms in zip(problem.blocks, red_psd_terms, strict=True):
            F0_y = blk.F0.copy()
            F_terms_y = {
                j: fk.copy()
                for j, fk in r_terms.items()
                if float(np.linalg.norm(fk, "fro")) > 1e-15
            }
            y_blocks.append(
                _InternalConeBlock(
                    name=blk.name,
                    dim=blk.dim,
                    F0=F0_y,
                    F_terms=F_terms_y,
                    force_schur_mode=cfg.schur_mode,
                    build_schur_index=False,
                )
            )
    else:
        assert N_eq is not None
        for blk, r_terms in zip(problem.blocks, red_psd_terms, strict=True):
            F0_y = blk.F0.copy()
            for k_r, fk in r_terms.items():
                xk = float(x_eq[k_r])
                if xk != 0.0:
                    F0_y = F0_y + xk * fk
            F0_y = _sym(F0_y)
            F_terms_y = {}
            for j in range(m_y):
                col_j = N_eq[:, j]
                mat_j: np.ndarray = np.zeros((blk.dim, blk.dim), dtype=np.float64)
                for k_r, fk in r_terms.items():
                    vj = float(col_j[k_r])
                    if vj != 0.0:
                        mat_j = mat_j + vj * fk
                mat_j = _sym(mat_j)
                if float(np.linalg.norm(mat_j, "fro")) > 1e-15:
                    F_terms_y[j] = mat_j
            y_blocks.append(
                _InternalConeBlock(
                    name=blk.name,
                    dim=blk.dim,
                    F0=F0_y,
                    F_terms=F_terms_y,
                    force_schur_mode=cfg.schur_mode,
                    build_schur_index=False,
                )
            )

    for i_idx in range(n_ineq):
        h_row = H_mat[i_idx, :]
        h_val = (
            float(problem.h[i_idx])
            if (n_eq == 0 or n_vars == 0)
            else float(problem.h[i_idx] - np.dot(h_row, x_eq))
        )
        F0_ineq = np.array([[h_val]], dtype=np.float64)
        h_y = (
            -h_row
            if N_eq is None
            else (-(N_eq.T @ h_row) if m_y > 0 else np.zeros((0,), dtype=np.float64))
        )
        nz_cols = np.flatnonzero(np.abs(h_y) > 1e-15)
        F_terms_ineq: dict[int, np.ndarray] = {
            int(j): np.array([[float(h_y[j])]], dtype=np.float64) for j in nz_cols
        }
        y_blocks.append(
            _InternalConeBlock(
                name=f"ineq_{i_idx}",
                dim=1,
                F0=F0_ineq,
                F_terms=F_terms_ineq,
                is_ineq_slack=True,
                ineq_index=i_idx,
            )
        )

    def _split_duals(Z_all: Sequence[np.ndarray]) -> tuple[list[np.ndarray], np.ndarray | None]:
        dZ = [_sym(Z_all[i]) for i in range(n_psd)]
        d_ineq = (
            np.array([float(Z_all[n_psd + i][0, 0]) for i in range(n_ineq)], dtype=np.float64)
            if n_ineq > 0
            else None
        )
        return dZ, d_ineq

    def _full_adjoint_x(Z_all: Sequence[np.ndarray], d_ineq: np.ndarray | None) -> np.ndarray:
        adj_x: np.ndarray = np.zeros((n_vars,), dtype=np.float64)
        for r_terms, Z_b in zip(red_psd_terms, Z_all[:n_psd], strict=True):
            for k, fk in r_terms.items():
                adj_x[k] += float(np.sum(fk * Z_b))
        if d_ineq is not None and n_ineq > 0 and n_vars > 0:
            adj_x = adj_x - (H_mat.T @ d_ineq)
        return adj_x

    if len(y_blocks) == 0:
        if has_free_nonzero_cost:
            return _finalize_feasible_or_unbounded_free(
                x_eq,
                iterations_count=0,
                factorizations_count=0,
                schur_modes=zero_schur_modes,
            )
        if float(np.linalg.norm(c_y)) <= 1e-12:
            nu_opt = _recover_eq_dual(np.zeros((n_vars,), dtype=np.float64), c_orig)
            x_full_0 = pre_plan.reconstruct_x(x_eq)
            return {
                "backend": "native_primal_dual",
                "maturity": "beta",
                "experimental": False,
                "method": "primal_dual_nt_mehrotra_interior_point",
                "solver_status": "optimal",
                "raw_status": "unconstrained_nullspace_optimal",
                "iterations": 0,
                "solve_time": float(time.perf_counter() - t_start),
                "x": x_full_0,
                "objective": float(problem.evaluate_objective(x_full_0)),
                "dual_Z": [],
                "dual_eq": nu_opt,
                "dual_ineq": None,
                "history": [],
                "iteration_log": iteration_log,
                "preprocessing_summary": preprocessing_summary,
                "schur_assembly_modes": zero_schur_modes,
                "warnings": warnings_out,
            }
        d_ray = pre_plan.reconstruct_x(-_map_y_to_x_delta(c_y / float(np.linalg.norm(c_y))))
        return {
            "backend": "native_primal_dual",
            "maturity": "beta",
            "experimental": False,
            "method": "primal_dual_nt_mehrotra_interior_point",
            "solver_status": "dual_infeasible",
            "raw_status": "unconstrained_nullspace_unbounded",
            "iterations": 0,
            "solve_time": float(time.perf_counter() - t_start),
            "objective": None,
            "feasible_x0": pre_plan.reconstruct_x(x_eq),
            "recession_direction": d_ray,
            "history": [],
            "iteration_log": iteration_log,
            "preprocessing_summary": preprocessing_summary,
            "schur_assembly_modes": zero_schur_modes,
            "warnings": warnings_out,
        }

    if m_y == 0:
        min_eigs = [float(np.min(np.linalg.eigvalsh(b.F0))) for b in y_blocks]
        if min(min_eigs) >= -cfg.tol_psd:
            if has_free_nonzero_cost:
                return _finalize_feasible_or_unbounded_free(
                    x_eq,
                    iterations_count=0,
                    factorizations_count=0,
                    schur_modes=_count_schur_modes(y_blocks),
                )
            Z_zero: list[np.ndarray] = [
                np.zeros((b.dim, b.dim), dtype=np.float64) for b in y_blocks
            ]
            dZ, d_ineq = _split_duals(Z_zero)
            nu_opt = _recover_eq_dual(np.zeros((n_vars,), dtype=np.float64), c_orig)
            x_full_0 = pre_plan.reconstruct_x(x_eq)
            return {
                "backend": "native_primal_dual",
                "maturity": "beta",
                "experimental": False,
                "method": "primal_dual_nt_mehrotra_interior_point",
                "solver_status": "optimal",
                "raw_status": "fixed_by_equalities_optimal",
                "iterations": 0,
                "solve_time": float(time.perf_counter() - t_start),
                "x": x_full_0,
                "objective": float(problem.evaluate_objective(x_full_0)),
                "dual_Z": dZ,
                "dual_eq": nu_opt,
                "dual_ineq": d_ineq,
                "history": [],
                "iteration_log": iteration_log,
                "preprocessing_summary": preprocessing_summary,
                "schur_assembly_modes": _count_schur_modes(y_blocks),
                "warnings": warnings_out,
            }
        b_bad = int(np.argmin(min_eigs))
        evals, evecs = np.linalg.eigh(y_blocks[b_bad].F0)
        v_bad = evecs[:, 0:1]
        Z_farkas_all: list[np.ndarray] = [
            np.zeros((b.dim, b.dim), dtype=np.float64) for b in y_blocks
        ]
        Z_farkas_all[b_bad] = v_bad @ v_bad.T
        fZ, f_ineq = _split_duals(Z_farkas_all)
        adj_f = _full_adjoint_x(Z_farkas_all, f_ineq)
        f_eq = _recover_eq_dual(adj_f, np.zeros((n_vars,), dtype=np.float64))
        return {
            "backend": "native_primal_dual",
            "maturity": "beta",
            "experimental": False,
            "method": "primal_dual_nt_mehrotra_interior_point",
            "solver_status": "primal_infeasible",
            "raw_status": "fixed_by_equalities_infeasible",
            "iterations": 0,
            "solve_time": float(time.perf_counter() - t_start),
            "objective": None,
            "farkas_Z": fZ,
            "farkas_eq": f_eq,
            "farkas_ineq": f_ineq,
            "history": [],
            "iteration_log": iteration_log,
            "preprocessing_summary": preprocessing_summary,
            "schur_assembly_modes": _count_schur_modes(y_blocks),
            "warnings": warnings_out,
        }

    # -----------------------------------------------------------------------
    # Passo 2.4: Decomposição de blocos PSD por esparsidade agregada
    # (Garstka, Cannon & Goulart, IFAC 2020; Goulart & Chen, 2024, arXiv:2405.12762)
    # -----------------------------------------------------------------------
    decomp_plan = _decompose_sparse_psd_blocks(y_blocks)
    y_blocks_dec = decomp_plan.decomposed_blocks
    decomposition_summary = {
        "n_original_blocks": decomp_plan.n_original_blocks,
        "n_decomposed_blocks": decomp_plan.n_decomposed_blocks,
        "decomposed_block_indices": list(decomp_plan.decomposed_block_indices),
    }

    # -----------------------------------------------------------------------
    # Passo 2.4b: Decomposição cordal por cliques maximais em blocos PSD conexos esparsos
    # (Vandenberghe & Andersen 2015, doi:10.1561/2400000006; Garstka et al., IFAC 2020)
    # -----------------------------------------------------------------------
    chordal_plan = _chordal_clique_decompose_psd_blocks(
        y_blocks_dec,
        c_y,
        m_y,
        enabled=(cfg.use_chordal and cfg.warm_start_x is None),
    )
    y_blocks_ch = chordal_plan.decomposed_blocks
    c_y_ch = chordal_plan.c_aug
    m_y_aug = chordal_plan.m_aug
    chordal_summary = chordal_plan.summary

    # -----------------------------------------------------------------------
    # Passo 2.5: Equilibração de Ruiz multi-varredura com recorte [1e-4, 1e4]
    # (Goulart & Chen, 2024, arXiv:2405.12762, Clarabel §2.4 & §2.6)
    # Desescala tanto primal x (via d_ruiz) quanto dual Z_b = e_b * Z'_b e
    # remonta blocos decompostos (completação PSD cordal + componentes conexas)
    # antes da auditoria independente no problema original.
    # -----------------------------------------------------------------------
    y_blocks_eq, c_y_eq, e_ruiz, d_ruiz = _ruiz_equilibrate_blocks(
        y_blocks_ch,
        c_y_ch,
        m_y_aug,
        max_sweeps=5,
        min_scale=1e-4,
        max_scale=1e4,
    )

    def _unscale_and_reassemble_duals(Z_sub_scaled: Sequence[np.ndarray]) -> list[np.ndarray]:
        Z_sub_unscaled = [
            _sym(float(eb) * Z_b) for Z_b, eb in zip(Z_sub_scaled, e_ruiz, strict=True)
        ]
        Z_chordal_completed = chordal_plan.reassemble_duals(Z_sub_unscaled)
        return decomp_plan.reassemble_duals(Z_chordal_completed)

    # -----------------------------------------------------------------------
    # Passo 3: Equilíbrio esparso de colunas (CSC) ou SVD se rank-deficiente
    # -----------------------------------------------------------------------
    total_entries = sum(b.dim * b.dim for b in y_blocks_eq)
    cone_rows_parts: list[np.ndarray] = []
    cone_cols_parts: list[np.ndarray] = []
    cone_vals_parts: list[np.ndarray] = []
    lp_cone_rows: list[int] = []
    lp_cone_cols: list[int] = []
    lp_cone_vals: list[float] = []
    row_ofs = 0
    for b in y_blocks_eq:
        bsz = b.dim * b.dim
        if b.dim == 1:
            for j, fj in b.F_terms.items():
                val = float(fj[0, 0])
                if val != 0.0:
                    lp_cone_rows.append(row_ofs)
                    lp_cone_cols.append(j)
                    lp_cone_vals.append(val)
        else:
            for j, fj in b.F_terms.items():
                flat_fj = fj.ravel()
                nz_idx = np.flatnonzero(flat_fj)
                if nz_idx.size > 0:
                    cone_rows_parts.append(nz_idx + row_ofs)
                    cone_cols_parts.append(np.full(nz_idx.shape, j, dtype=np.int64))
                    cone_vals_parts.append(flat_fj[nz_idx])
        row_ofs += bsz

    if lp_cone_vals:
        cone_rows_parts.append(np.asarray(lp_cone_rows, dtype=np.int64))
        cone_cols_parts.append(np.asarray(lp_cone_cols, dtype=np.int64))
        cone_vals_parts.append(np.asarray(lp_cone_vals, dtype=np.float64))

    if cone_vals_parts:
        A_cone_csc = scipy.sparse.csc_matrix(
            (
                np.concatenate(cone_vals_parts),
                (np.concatenate(cone_rows_parts), np.concatenate(cone_cols_parts)),
            ),
            shape=(total_entries, m_y_aug),
            dtype=np.float64,
        )
    else:
        A_cone_csc = scipy.sparse.csc_matrix((total_entries, m_y_aug), dtype=np.float64)
    del cone_rows_parts, cone_cols_parts, cone_vals_parts, lp_cone_rows, lp_cone_cols, lp_cone_vals

    col_norms = np.sqrt(np.asarray(A_cone_csc.power(2).sum(axis=0)).ravel())
    use_sparse_col_scaling = False
    if m_y_aug > 0 and float(np.min(col_norms)) > 1e-12:
        col_inv_cand = 1.0 / col_norms
        A_col_scaled_csc = A_cone_csc @ scipy.sparse.diags(col_inv_cand, format="csc")
        G_cone_sp = (A_col_scaled_csc.T @ A_col_scaled_csc).tocsc()
        del A_col_scaled_csc

        if m_y_aug >= 48 and (G_cone_sp.nnz / float(m_y_aug * m_y_aug)) < 0.30:
            # 1) Condição suficiente O(nnz) de Gershgorin (dominância diagonal estrita => SPD garantido)
            g_diag = G_cone_sp.diagonal()
            g_abs_row_sum = np.asarray(np.abs(G_cone_sp).sum(axis=1)).ravel()
            if float(np.min(2.0 * g_diag - g_abs_row_sum)) > 1e-6:
                use_sparse_col_scaling = True
            else:
                # 2) Fatoração SuperLU esparsa simétrica sem materializar matriz densa (m, m)
                G_cone_sym_csc = (0.5 * (G_cone_sp + G_cone_sp.T)).tocsc()
                checked_sparse = False
                try:
                    lu_cone = scipy.sparse.linalg.splu(
                        G_cone_sym_csc,
                        permc_spec="MMD_AT_PLUS_A",
                        diag_pivot_thresh=0.01,
                        options={"SymmetricMode": True},
                    )
                    diag_u = np.abs(lu_cone.U.diagonal())
                    if diag_u.size > 0 and np.all(np.isfinite(diag_u)):
                        u_max = float(np.max(diag_u))
                        u_min = float(np.min(diag_u))
                        if u_max > 0.0 and u_min > 1e-10 and (u_max / max(u_min, 1e-15)) < 1e10:
                            use_sparse_col_scaling = True
                        checked_sparse = True
                except (RuntimeError, ValueError) as exc:
                    if "singular" in str(exc).lower():
                        checked_sparse = True
                del G_cone_sym_csc
                if not checked_sparse and not use_sparse_col_scaling:
                    cho_cone = _safe_cholesky(_sym(G_cone_sp.toarray()))
                    if cho_cone is not None:
                        diag_lc = np.abs(np.diag(cho_cone[0]))
                        if (
                            diag_lc.size > 0
                            and float(np.max(diag_lc)) / max(float(np.min(diag_lc)), 1e-15) < 1e5
                        ):
                            use_sparse_col_scaling = True
        else:
            cho_cone = _safe_cholesky(_sym(G_cone_sp.toarray()))
            if cho_cone is not None:
                diag_lc = np.abs(np.diag(cho_cone[0]))
                if (
                    diag_lc.size > 0
                    and float(np.max(diag_lc)) / max(float(np.min(diag_lc)), 1e-15) < 1e5
                ):
                    use_sparse_col_scaling = True
        del G_cone_sp

    if use_sparse_col_scaling:
        col_inv = 1.0 / col_norms
        Q_N: np.ndarray = np.zeros((m_y_aug, 0), dtype=np.float64)
        m_z = m_y_aug
        c_z = col_inv * c_y_eq
        c_null: np.ndarray = np.zeros((0,), dtype=np.float64)
        z_blocks = [
            _InternalConeBlock(
                name=b.name,
                dim=b.dim,
                F0=b.F0,
                F_terms={j: fj * col_inv[j] for j, fj in b.F_terms.items()},
                is_ineq_slack=b.is_ineq_slack,
                ineq_index=b.ineq_index,
                force_schur_mode=cfg.schur_mode,
            )
            for b in y_blocks_eq
        ]

        def _map_z_to_y(z_vec: np.ndarray) -> np.ndarray:
            return col_inv * z_vec

        def _project_y_to_z(y_vec: np.ndarray) -> np.ndarray:
            return col_norms * y_vec
    else:
        A_cone = A_cone_csc.toarray()
        _, s_cone, Vt_cone = scipy.linalg.svd(
            A_cone, full_matrices=(total_entries < m_y_aug), check_finite=True
        )
        del A_cone
        s_cone_max = float(s_cone[0]) if s_cone.size > 0 else 0.0
        rank_cone = int(np.sum(s_cone > 1e-12 * max(1.0, s_cone_max)))
        # Escalar pelas inversas dos valores singulares para que as matrizes base em z sejam ortonormais
        Q_R = Vt_cone[:rank_cone, :].T / s_cone[:rank_cone]  # (m_y_aug, rank_cone)
        Q_N = Vt_cone[rank_cone:, :].T  # (m_y_aug, m_y_aug - rank_cone)

        m_z = rank_cone
        c_z = Q_R.T @ c_y_eq
        c_null = Q_N.T @ c_y_eq

        A_cone_csr = A_cone_csc.tocsr()
        z_blocks = []
        b_ofs = 0
        _SVD_PROJ_CHUNK = 128
        for b in y_blocks_eq:
            dim_b = b.dim
            bsz = dim_b * dim_b
            A_blk_csr = A_cone_csr[b_ofs : b_ofs + bsz, :]
            b_ofs += bsz
            F_terms_z: dict[int, np.ndarray] = {}
            if A_blk_csr.nnz > 0 and m_z > 0:
                for j0 in range(0, m_z, _SVD_PROJ_CHUNK):
                    j1 = min(j0 + _SVD_PROJ_CHUNK, m_z)
                    proj_chunk = np.asarray(A_blk_csr @ Q_R[:, j0:j1], dtype=np.float64)
                    if dim_b == 1:
                        nz_cols = np.flatnonzero(np.abs(proj_chunk[0, :]) > 1e-15)
                        for local_j in nz_cols.tolist():
                            F_terms_z[j0 + local_j] = np.array(
                                [[float(proj_chunk[0, local_j])]], dtype=np.float64
                            )
                    else:
                        col_nrms = np.linalg.norm(proj_chunk, axis=0)
                        for local_j in np.flatnonzero(col_nrms > 1e-15).tolist():
                            mj = proj_chunk[:, local_j].reshape((dim_b, dim_b))
                            F_terms_z[j0 + local_j] = 0.5 * (mj + mj.T)
            z_blocks.append(
                _InternalConeBlock(
                    name=b.name,
                    dim=dim_b,
                    F0=b.F0,
                    F_terms=F_terms_z,
                    is_ineq_slack=b.is_ineq_slack,
                    ineq_index=b.ineq_index,
                    force_schur_mode=cfg.schur_mode,
                )
            )
        del A_cone_csr

        def _map_z_to_y(z_vec: np.ndarray) -> np.ndarray:
            return Q_R @ z_vec

        def _project_y_to_z(y_vec: np.ndarray) -> np.ndarray:
            return s_cone[:rank_cone] * (Vt_cone[:rank_cone, :] @ y_vec)

    del A_cone_csc

    def _map_z_to_x_delta(z_vec: np.ndarray) -> np.ndarray:
        return _map_y_to_x_delta((d_ruiz * _map_z_to_y(z_vec))[:m_y])

    schur_modes_z = _count_schur_modes(z_blocks)

    all_history: list[IterationRecord] = []
    phase1_summary: dict[str, Any] = {
        "executed": False,
        "iterations": 0,
        "status": "skipped",
        "warm_start_used": False,
    }
    phase2_summary: dict[str, Any] = {"executed": False, "iterations": 0, "status": "skipped"}
    hsde_summary: dict[str, Any] = {
        "executed": False,
        "iterations": 0,
        "status": "skipped",
        "hsde_certificate": "none",
        "factorizations": 0,
        "gondzio_correctors_attempted": 0,
        "gondzio_correctors_accepted": 0,
    }

    # -----------------------------------------------------------------------
    # Passo 4: Warm-Start (Ding et al., arXiv:2312.11801), HSDE (ADR-015) ou Fase I
    # -----------------------------------------------------------------------
    z0: np.ndarray = np.zeros((m_z,), dtype=np.float64)
    warm_start_used = False
    if cfg.warm_start_x is not None:
        if len(cfg.warm_start_x) != n_vars_orig:
            raise ValidationError(
                f"warm_start_x deve ter comprimento {n_vars_orig}, recebido {len(cfg.warm_start_x)}."
            )
        x_ws = np.asarray(cfg.warm_start_x, dtype=np.float64)
        eq_err_ws = (
            float(np.linalg.norm(problem.E @ x_ws - problem.d))
            / (1.0 + float(np.linalg.norm(problem.d)))
            if n_eq > 0
            else 0.0
        )
        min_eig_psd_ws = min(
            (_min_eig_sym(blk.evaluate(x_ws)) for blk in problem.blocks),
            default=float("inf"),
        )
        min_slack_ineq_ws = (
            float(np.min(problem.h - problem.H @ x_ws)) if n_ineq > 0 else float("inf")
        )
        if eq_err_ws <= 1e-8 and min(min_eig_psd_ws, min_slack_ineq_ws) > 1e-8:
            x_ws_red = pre_plan.map_warm_start(x_ws)
            y_ws = (x_ws_red - x_eq) if N_eq is None else (N_eq.T @ (x_ws_red - x_eq))
            z_ws = _project_y_to_z(y_ws / d_ruiz)
            min_eig_z_ws = min(_min_eig_sym(b.evaluate(z_ws)) for b in z_blocks)
            if min_eig_z_ws > 1e-8:
                z0 = z_ws
                warm_start_used = True
                phase1_summary = {
                    "executed": False,
                    "iterations": 0,
                    "status": "skipped_warm_start",
                    "warm_start_used": True,
                }

    init_min_eig = min(_min_eig_sym(b.evaluate(z0)) for b in z_blocks)
    is_pure_feasibility = (
        float(np.linalg.norm(c_z)) <= 1e-12 and float(np.linalg.norm(c_null)) <= 1e-12
    )

    # -----------------------------------------------------------------------
    # Passo 4a: Embedding Homogêneo Autodual (HSDE) em passagem única (ADR-015 Ciclo 2)
    # -----------------------------------------------------------------------
    if cfg.use_hsde and not warm_start_used and float(np.linalg.norm(c_null)) <= 1e-12:
        hsde_out = _run_hsde_cone_loop(
            z_blocks,
            c_z,
            c0_y,
            max_iter=cfg.max_iter,
            tol_gap=cfg.tol_gap,
            tol_feas=cfg.tol_feas,
            strict_margin=cfg.strict_margin,
            step_fraction=cfg.step_fraction,
            sigma_min=cfg.sigma_min,
            sigma_max=cfg.sigma_max,
            max_gondzio_correctors=cfg.max_gondzio_correctors,
            sparse_schur_density_threshold=cfg.sparse_schur_density_threshold,
            sparse_schur_min_dim=cfg.sparse_schur_min_dim,
            schur_factorization_mode=cfg.schur_factorization_mode,
            t_start=t_start,
            iteration_log=iteration_log,
            progress_callback=progress_cb,
            cancel_check=cancel_cb,
        )
        hsde_status = str(hsde_out["solver_status"])
        hsde_cert = str(hsde_out.get("hsde_certificate", "none"))
        hsde_modes = dict(hsde_out.get("schur_assembly_modes", schur_modes_z))
        hsde_fac_mode = str(hsde_out.get("schur_factorization_mode", "dense_cholesky"))
        hsde_summary = {
            "executed": True,
            "iterations": len(hsde_out["history"]),
            "status": hsde_status,
            "hsde_certificate": hsde_cert,
            "tau": float(hsde_out["tau"]),
            "kappa": float(hsde_out["kappa"]),
            "factorizations": int(hsde_out["factorizations"]),
            "gondzio_correctors_attempted": int(hsde_out["gondzio_correctors_attempted"]),
            "gondzio_correctors_accepted": int(hsde_out["gondzio_correctors_accepted"]),
        }
        if hsde_out.get("farkas_dual_residual_rel") is not None:
            hsde_summary["farkas_dual_residual_rel"] = float(hsde_out["farkas_dual_residual_rel"])
        if hsde_out.get("farkas_objective") is not None:
            hsde_summary["farkas_objective"] = float(hsde_out["farkas_objective"])

        if hsde_status in ("optimal", "optimal_inaccurate"):
            all_history.extend(hsde_out["history"])
            z_final = hsde_out["z"]
            x_final_red = x_eq + _map_z_to_x_delta(z_final)
            if has_free_nonzero_cost:
                return _finalize_feasible_or_unbounded_free(
                    x_final_red,
                    iterations_count=len(all_history),
                    factorizations_count=int(hsde_out["factorizations"]),
                    schur_modes=hsde_modes,
                    phase1_sum=phase1_summary,
                    phase2_sum=phase2_summary,
                    hsde_sum=hsde_summary,
                    decomp_sum=decomposition_summary,
                    all_hist=all_history,
                )
            x_final = pre_plan.reconstruct_x(x_final_red)
            Z_final_all = _unscale_and_reassemble_duals(hsde_out["Z_list"])
            dZ, d_ineq = _split_duals(Z_final_all)
            adj_x = _full_adjoint_x(Z_final_all, d_ineq)
            d_eq = _recover_eq_dual(adj_x, c_orig)
            obj_final = float(problem.evaluate_objective(x_final))
            if hsde_status == "optimal_inaccurate":
                warnings_out.append(
                    WarningItem(
                        code="EDUCATIONAL_SOLVER_INACCURATE",
                        message="Solver primal-dual (HSDE) convergiu com precisão reduzida (optimal_inaccurate).",
                    )
                )
            return {
                "backend": "native_primal_dual",
                "maturity": "beta",
                "experimental": False,
                "method": "primal_dual_hsde_nt_mehrotra_gondzio",
                "solver_status": hsde_status,
                "raw_status": f"hsde_{hsde_status}",
                "hsde_certificate": hsde_cert,
                "iterations": len(all_history),
                "factorizations": int(hsde_out["factorizations"]),
                "gondzio_correctors_attempted": int(hsde_out["gondzio_correctors_attempted"]),
                "gondzio_correctors_accepted": int(hsde_out["gondzio_correctors_accepted"]),
                "solve_time": float(time.perf_counter() - t_start),
                "x": x_final,
                "objective": obj_final,
                "dual_Z": dZ,
                "dual_eq": d_eq,
                "dual_ineq": d_ineq,
                "history": [h.to_dict() for h in all_history] if cfg.record_history else [],
                "iteration_log": iteration_log,
                "phase1_summary": phase1_summary,
                "phase2_summary": phase2_summary,
                "hsde_summary": hsde_summary,
                "decomposition_summary": decomposition_summary,
                "chordal_summary": chordal_summary,
                "preprocessing_summary": preprocessing_summary,
                "schur_assembly_modes": hsde_modes,
                "schur_factorization_mode": hsde_fac_mode,
                "warnings": warnings_out,
            }

        if hsde_status == "primal_infeasible" and hsde_out.get("farkas_candidate") is not None:
            all_history.extend(hsde_out["history"])
            farkas_Z_unscaled = _unscale_and_reassemble_duals(hsde_out["farkas_candidate"])
            fZ, f_ineq = _split_duals(farkas_Z_unscaled)
            adj_f = _full_adjoint_x(farkas_Z_unscaled, f_ineq)
            f_eq = _recover_eq_dual(adj_f, np.zeros((n_vars,), dtype=np.float64))
            return {
                "backend": "native_primal_dual",
                "maturity": "beta",
                "experimental": False,
                "method": "primal_dual_hsde_nt_mehrotra_gondzio",
                "solver_status": "primal_infeasible",
                "raw_status": "hsde_primal_infeasible_farkas",
                "hsde_certificate": "primal_infeasible",
                "iterations": len(all_history),
                "factorizations": int(hsde_out["factorizations"]),
                "gondzio_correctors_attempted": int(hsde_out["gondzio_correctors_attempted"]),
                "gondzio_correctors_accepted": int(hsde_out["gondzio_correctors_accepted"]),
                "solve_time": float(time.perf_counter() - t_start),
                "objective": None,
                "farkas_Z": fZ,
                "farkas_eq": f_eq,
                "farkas_ineq": f_ineq,
                "history": [h.to_dict() for h in all_history] if cfg.record_history else [],
                "iteration_log": iteration_log,
                "phase1_summary": phase1_summary,
                "phase2_summary": phase2_summary,
                "hsde_summary": hsde_summary,
                "decomposition_summary": decomposition_summary,
                "chordal_summary": chordal_summary,
                "preprocessing_summary": preprocessing_summary,
                "schur_assembly_modes": hsde_modes,
                "schur_factorization_mode": hsde_fac_mode,
                "warnings": warnings_out,
            }

        if hsde_status == "dual_infeasible" and hsde_out.get("recession_candidate") is not None:
            d_z = hsde_out["recession_candidate"]
            z_feas_cand: np.ndarray | None = None
            if init_min_eig >= -1e-9:
                z_feas_cand = z0
            else:
                for t_ray in (1.0, 10.0, 1e2, 1e3, 1e5, 1e7):
                    z_try = t_ray * d_z
                    if min(_min_eig_sym(b.evaluate(z_try)) for b in z_blocks) >= -1e-9:
                        z_feas_cand = z_try
                        break
            if z_feas_cand is not None:
                all_history.extend(hsde_out["history"])
                x_feas_h = pre_plan.reconstruct_x(x_eq + _map_z_to_x_delta(z_feas_cand))
                d_x = pre_plan.reconstruct_x(_map_z_to_x_delta(d_z))
                return {
                    "backend": "native_primal_dual",
                    "maturity": "beta",
                    "experimental": False,
                    "method": "primal_dual_hsde_nt_mehrotra_gondzio",
                    "solver_status": "dual_infeasible",
                    "raw_status": "hsde_dual_infeasible_unbounded",
                    "hsde_certificate": "dual_infeasible",
                    "iterations": len(all_history),
                    "factorizations": int(hsde_out["factorizations"]),
                    "gondzio_correctors_attempted": int(hsde_out["gondzio_correctors_attempted"]),
                    "gondzio_correctors_accepted": int(hsde_out["gondzio_correctors_accepted"]),
                    "solve_time": float(time.perf_counter() - t_start),
                    "objective": None,
                    "feasible_x0": x_feas_h,
                    "recession_direction": d_x,
                    "history": [h.to_dict() for h in all_history] if cfg.record_history else [],
                    "iteration_log": iteration_log,
                    "phase1_summary": phase1_summary,
                    "phase2_summary": phase2_summary,
                    "hsde_summary": hsde_summary,
                    "decomposition_summary": decomposition_summary,
                    "chordal_summary": chordal_summary,
                    "preprocessing_summary": preprocessing_summary,
                    "schur_assembly_modes": hsde_modes,
                    "schur_factorization_mode": hsde_fac_mode,
                    "warnings": warnings_out,
                }

        # Recuo seguro para Fase I/II somente se HSDE estagnou sem certificar
        hsde_summary["fallback_to_phase1_phase2"] = True

    if not warm_start_used and (init_min_eig <= cfg.strict_margin or is_pure_feasibility):
        # Construir problema auxiliar de Fase I:
        #   min_{z, t}  t   s.t.   F_b(z) + t I_{n_b} >= 0,  t_cap + t >= 0
        t_cap = 1.0
        p1_blocks: list[_InternalConeBlock] = []
        for b in z_blocks:
            terms_p1 = dict(b.F_terms)
            terms_p1[m_z] = np.eye(b.dim, dtype=np.float64)
            p1_blocks.append(
                _InternalConeBlock(
                    name=b.name,
                    dim=b.dim,
                    F0=b.F0,
                    F_terms=terms_p1,
                    force_schur_mode=cfg.schur_mode,
                )
            )

        # Bloco de limitante inferior de t: t_cap + t >= 0
        p1_blocks.append(
            _InternalConeBlock(
                name="phase1_t_lower_bound",
                dim=1,
                F0=np.array([[t_cap]], dtype=np.float64),
                F_terms={m_z: np.array([[1.0]], dtype=np.float64)},
            )
        )

        t_init = max(1.0, -init_min_eig + 1.0)
        z_p1_init: np.ndarray = np.zeros((m_z + 1,), dtype=np.float64)
        z_p1_init[m_z] = t_init
        c_p1: np.ndarray = np.zeros((m_z + 1,), dtype=np.float64)
        c_p1[m_z] = 1.0

        stop_margin = None if is_pure_feasibility else cfg.strict_margin
        p1_out = _run_primal_dual_cone_loop(
            p1_blocks,
            c_p1,
            0.0,
            z_p1_init,
            phase_label="phase1",
            max_iter=cfg.phase1_max_iter,
            tol_gap=cfg.tol_gap,
            tol_feas=cfg.tol_feas,
            step_fraction=cfg.step_fraction,
            sigma_min=cfg.sigma_min,
            sigma_max=cfg.sigma_max,
            stop_on_negative_obj_margin=stop_margin,
            check_farkas_on_blocks=len(z_blocks),
            unbounded_norm_threshold=cfg.unbounded_norm_threshold,
            max_gondzio_correctors=cfg.max_gondzio_correctors,
            sparse_schur_density_threshold=cfg.sparse_schur_density_threshold,
            sparse_schur_min_dim=cfg.sparse_schur_min_dim,
            schur_factorization_mode=cfg.schur_factorization_mode,
            t_start=t_start,
            iteration_log=iteration_log,
            progress_callback=progress_cb,
            cancel_check=cancel_cb,
        )
        all_history.extend(p1_out["history"])
        p1_modes = dict(p1_out.get("schur_assembly_modes", schur_modes_z))
        p1_fac_mode = str(p1_out.get("schur_factorization_mode", "dense_cholesky"))
        phase1_summary = {
            "executed": True,
            "iterations": len(p1_out["history"]),
            "status": p1_out["solver_status"],
            "final_t": float(p1_out["z"][m_z]),
            "warm_start_used": False,
            "factorizations": int(p1_out.get("factorizations", 0)),
        }

        z_cand = p1_out["z"][:m_z]
        cand_min_eig = min(_min_eig_sym(b.evaluate(z_cand)) for b in z_blocks)

        if cand_min_eig > 0.0:
            z0 = z_cand
        else:
            farkas_Z_internal = p1_out.get("farkas_candidate")
            if farkas_Z_internal is None:
                orig_Z = p1_out["Z_list"][: len(z_blocks)]
                proj_Z = _project_dual_onto_subspace(
                    z_blocks,
                    m_z,
                    orig_Z,
                    np.zeros((m_z,), dtype=np.float64),
                )
                if proj_Z is not None:
                    Z_strict = _validate_strict_farkas_certificate(z_blocks, m_z, proj_Z)
                    if Z_strict is not None:
                        farkas_Z_internal = Z_strict

            if farkas_Z_internal is not None:
                farkas_Z_unscaled = _unscale_and_reassemble_duals(farkas_Z_internal)
                fZ, f_ineq = _split_duals(farkas_Z_unscaled)
                adj_f = _full_adjoint_x(farkas_Z_unscaled, f_ineq)
                f_eq = _recover_eq_dual(adj_f, np.zeros((n_vars,), dtype=np.float64))
                return {
                    "backend": "native_primal_dual",
                    "maturity": "beta",
                    "experimental": False,
                    "method": "primal_dual_nt_mehrotra_interior_point",
                    "solver_status": "primal_infeasible",
                    "raw_status": "phase1_infeasible_farkas",
                    "iterations": len(all_history),
                    "factorizations": int(phase1_summary.get("factorizations", 0)),
                    "solve_time": float(time.perf_counter() - t_start),
                    "objective": None,
                    "farkas_Z": fZ,
                    "farkas_eq": f_eq,
                    "farkas_ineq": f_ineq,
                    "history": [h.to_dict() for h in all_history] if cfg.record_history else [],
                    "iteration_log": iteration_log,
                    "phase1_summary": phase1_summary,
                    "phase2_summary": phase2_summary,
                    "hsde_summary": hsde_summary,
                    "decomposition_summary": decomposition_summary,
                    "chordal_summary": chordal_summary,
                    "preprocessing_summary": preprocessing_summary,
                    "schur_assembly_modes": p1_modes,
                    "schur_factorization_mode": p1_fac_mode,
                    "warnings": warnings_out,
                }

            x_cand_red = x_eq + _map_z_to_x_delta(z_cand)
            x_cand = pre_plan.reconstruct_x(x_cand_red)
            cand_feasible_bound = (
                cand_min_eig >= -1e-12
                and float(np.linalg.norm(z_cand)) <= cfg.unbounded_norm_threshold
            )
            warnings_out.append(
                WarningItem(
                    code="EDUCATIONAL_PHASE1_INCONCLUSIVE",
                    message=(
                        "Fase I encerrou sem ponto estritamente interior e sem certificado de Farkas validado; "
                        "status reportado honestamente como max_iterations (sem falsa factibilidade)."
                    ),
                )
            )
            out_inc: dict[str, Any] = {
                "backend": "native_primal_dual",
                "maturity": "beta",
                "experimental": False,
                "method": "primal_dual_nt_mehrotra_interior_point",
                "solver_status": "max_iterations",
                "raw_status": "phase1_max_iterations_no_certificate",
                "iterations": len(all_history),
                "solve_time": float(time.perf_counter() - t_start),
                "objective": float(problem.evaluate_objective(x_cand))
                if cand_feasible_bound
                else None,
                "history": [h.to_dict() for h in all_history] if cfg.record_history else [],
                "iteration_log": iteration_log,
                "phase1_summary": phase1_summary,
                "phase2_summary": phase2_summary,
                "preprocessing_summary": preprocessing_summary,
                "schur_assembly_modes": p1_modes,
                "warnings": warnings_out,
            }
            if cand_feasible_bound:
                out_inc["x"] = x_cand
            return out_inc

    # -----------------------------------------------------------------------
    # Passo 5: Checar direções livres no núcleo N_cone (ex.: variável livre no objetivo)
    # -----------------------------------------------------------------------
    x_feas0_red = x_eq + _map_z_to_x_delta(z0)
    if has_free_nonzero_cost:
        return _finalize_feasible_or_unbounded_free(
            x_feas0_red,
            iterations_count=len(all_history),
            factorizations_count=int(phase1_summary.get("factorizations", 0)),
            schur_modes=schur_modes_z,
            phase1_sum=phase1_summary,
            phase2_sum=phase2_summary,
            hsde_sum=hsde_summary,
            decomp_sum=decomposition_summary,
            all_hist=all_history,
        )
    x_feas0 = pre_plan.reconstruct_x(x_feas0_red)
    if float(np.linalg.norm(c_null)) > 1e-12:
        # Variável livre sem restrições com custo não nulo -> problema ilimitado certificado!
        d_y = (d_ruiz * (-(Q_N @ (c_null / float(np.linalg.norm(c_null))))))[:m_y]
        d_x = pre_plan.reconstruct_x(_map_y_to_x_delta(d_y))
        return {
            "backend": "native_primal_dual",
            "maturity": "beta",
            "experimental": False,
            "method": "primal_dual_nt_mehrotra_interior_point",
            "solver_status": "dual_infeasible",
            "raw_status": "nullspace_recession_unbounded",
            "iterations": len(all_history),
            "solve_time": float(time.perf_counter() - t_start),
            "objective": None,
            "feasible_x0": x_feas0,
            "recession_direction": d_x,
            "history": [h.to_dict() for h in all_history] if cfg.record_history else [],
            "iteration_log": iteration_log,
            "phase1_summary": phase1_summary,
            "phase2_summary": phase2_summary,
            "decomposition_summary": decomposition_summary,
            "chordal_summary": chordal_summary,
            "preprocessing_summary": preprocessing_summary,
            "schur_assembly_modes": schur_modes_z,
            "schur_factorization_mode": "dense_cholesky",
            "warnings": warnings_out,
        }

    # Se o problema for de pura factibilidade reduzida (c_z == 0 e c_null == 0), z0 já é estritamente factível!
    if is_pure_feasibility:
        Z_zero = [np.zeros((b.dim, b.dim), dtype=np.float64) for b in y_blocks]
        dZ, d_ineq = _split_duals(Z_zero)
        nu_feas = _recover_eq_dual(np.zeros((n_vars,), dtype=np.float64), c_orig)
        return {
            "backend": "native_primal_dual",
            "maturity": "beta",
            "experimental": False,
            "method": "primal_dual_nt_mehrotra_interior_point",
            "solver_status": "optimal",
            "raw_status": "phase1_strictly_feasible_analytic_center",
            "iterations": len(all_history),
            "factorizations": int(phase1_summary.get("factorizations", 0)),
            "solve_time": float(time.perf_counter() - t_start),
            "x": x_feas0,
            "objective": float(problem.evaluate_objective(x_feas0)),
            "dual_Z": dZ,
            "dual_eq": nu_feas,
            "dual_ineq": d_ineq,
            "history": [h.to_dict() for h in all_history] if cfg.record_history else [],
            "iteration_log": iteration_log,
            "phase1_summary": phase1_summary,
            "phase2_summary": phase2_summary,
            "hsde_summary": hsde_summary,
            "decomposition_summary": decomposition_summary,
            "chordal_summary": chordal_summary,
            "preprocessing_summary": preprocessing_summary,
            "schur_assembly_modes": schur_modes_z,
            "schur_factorization_mode": "dense_cholesky",
            "warnings": warnings_out,
        }

    # -----------------------------------------------------------------------
    # Passo 6: Fase II — Seguimento de Caminho Primal-Dual até a Otimalidade
    # -----------------------------------------------------------------------
    p2_out = _run_primal_dual_cone_loop(
        z_blocks,
        c_z,
        c0_y,
        z0,
        phase_label="phase2",
        max_iter=cfg.max_iter,
        tol_gap=cfg.tol_gap,
        tol_feas=cfg.tol_feas,
        step_fraction=cfg.step_fraction,
        sigma_min=cfg.sigma_min,
        sigma_max=cfg.sigma_max,
        stop_on_negative_obj_margin=None,
        check_farkas_on_blocks=None,
        unbounded_norm_threshold=cfg.unbounded_norm_threshold,
        max_gondzio_correctors=cfg.max_gondzio_correctors,
        sparse_schur_density_threshold=cfg.sparse_schur_density_threshold,
        sparse_schur_min_dim=cfg.sparse_schur_min_dim,
        schur_factorization_mode=cfg.schur_factorization_mode,
        t_start=t_start,
        iteration_log=iteration_log,
        progress_callback=progress_cb,
        cancel_check=cancel_cb,
    )
    all_history.extend(p2_out["history"])
    p2_status = str(p2_out["solver_status"])
    p1_facs = int(phase1_summary.get("factorizations", 0))
    p2_facs = int(p2_out.get("factorizations", 0))
    p2_modes = dict(p2_out.get("schur_assembly_modes", schur_modes_z))
    p2_fac_mode = str(p2_out.get("schur_factorization_mode", "dense_cholesky"))
    phase2_summary = {
        "executed": True,
        "iterations": len(p2_out["history"]),
        "status": p2_status,
        "factorizations": p2_facs,
    }

    if p2_status == "dual_infeasible":
        d_z = p2_out["recession_candidate"]
        d_x_rec = pre_plan.reconstruct_x(_map_z_to_x_delta(d_z)) if d_z is not None else None
        return {
            "backend": "native_primal_dual",
            "maturity": "beta",
            "experimental": False,
            "method": "primal_dual_nt_mehrotra_interior_point",
            "solver_status": "dual_infeasible",
            "raw_status": "phase2_recession_unbounded",
            "iterations": len(all_history),
            "factorizations": p1_facs + p2_facs,
            "gondzio_correctors_attempted": int(p2_out.get("gondzio_correctors_attempted", 0)),
            "gondzio_correctors_accepted": int(p2_out.get("gondzio_correctors_accepted", 0)),
            "solve_time": float(time.perf_counter() - t_start),
            "objective": None,
            "feasible_x0": x_feas0,
            "recession_direction": d_x_rec,
            "history": [h.to_dict() for h in all_history] if cfg.record_history else [],
            "iteration_log": iteration_log,
            "phase1_summary": phase1_summary,
            "phase2_summary": phase2_summary,
            "hsde_summary": hsde_summary,
            "decomposition_summary": decomposition_summary,
            "chordal_summary": chordal_summary,
            "preprocessing_summary": preprocessing_summary,
            "schur_assembly_modes": p2_modes,
            "schur_factorization_mode": p2_fac_mode,
            "warnings": warnings_out,
        }

    z_final = p2_out["z"]
    x_final = pre_plan.reconstruct_x(x_eq + _map_z_to_x_delta(z_final))
    Z_final_all = _unscale_and_reassemble_duals(p2_out["Z_list"])
    dZ, d_ineq = _split_duals(Z_final_all)
    adj_x = _full_adjoint_x(Z_final_all, d_ineq)
    d_eq = _recover_eq_dual(adj_x, c_orig)
    obj_final = float(problem.evaluate_objective(x_final))

    if p2_status == "optimal_inaccurate":
        warnings_out.append(
            WarningItem(
                code="EDUCATIONAL_SOLVER_INACCURATE",
                message="Solver primal-dual educacional convergiu com precisão reduzida (optimal_inaccurate).",
            )
        )

    return {
        "backend": "native_primal_dual",
        "maturity": "beta",
        "experimental": False,
        "method": "primal_dual_nt_mehrotra_interior_point",
        "solver_status": p2_status,
        "raw_status": f"phase2_{p2_status}",
        "iterations": len(all_history),
        "factorizations": p1_facs + p2_facs,
        "gondzio_correctors_attempted": int(p2_out.get("gondzio_correctors_attempted", 0)),
        "gondzio_correctors_accepted": int(p2_out.get("gondzio_correctors_accepted", 0)),
        "solve_time": float(time.perf_counter() - t_start),
        "x": x_final,
        "objective": obj_final,
        "dual_Z": dZ,
        "dual_eq": d_eq,
        "dual_ineq": d_ineq,
        "history": [h.to_dict() for h in all_history] if cfg.record_history else [],
        "iteration_log": iteration_log,
        "phase1_summary": phase1_summary,
        "phase2_summary": phase2_summary,
        "hsde_summary": hsde_summary,
        "decomposition_summary": decomposition_summary,
        "chordal_summary": chordal_summary,
        "preprocessing_summary": preprocessing_summary,
        "schur_assembly_modes": p2_modes,
        "schur_factorization_mode": p2_fac_mode,
        "warnings": warnings_out,
    }
