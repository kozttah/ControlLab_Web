"""Native SDP symmetric factors, regularized Schur solves and matrix workspaces."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np
import scipy.linalg
import scipy.sparse
import scipy.sparse.linalg


def _sym(M: np.ndarray) -> np.ndarray:
    return 0.5 * (M + M.T)


def _sym_into(src: np.ndarray, out: np.ndarray) -> np.ndarray:
    """Simetriza `src` no buffer distinto `out` (`src is not out`) sem alocar temporários."""
    np.add(src, src.T, out=out)
    out *= 0.5
    return out


def _min_eig_sym(M: np.ndarray) -> float:
    """Menor autovalor de matriz simétrica (caminho escalar O(1) para blocos 1x1)."""
    if M.shape[0] == 1:
        return float(M[0, 0])
    return float(np.min(np.linalg.eigvalsh(M)))


def _safe_cholesky(M: np.ndarray) -> tuple[np.ndarray, bool] | None:
    """Retorna fatoração de Cholesky (L, True) se M for estritamente SPD, ou None."""
    Ms = _sym(M)
    if not np.all(np.isfinite(Ms)):
        return None
    try:
        return scipy.linalg.cho_factor(Ms, lower=True, check_finite=True)
    except np.linalg.LinAlgError:
        return None


def _safe_cholesky_buf(M_sym: np.ndarray, work: np.ndarray) -> tuple[np.ndarray, bool] | None:
    """Fatoração de Cholesky in-place sobre buffer Fortran pré-alocado `work`."""
    if not np.all(np.isfinite(M_sym)):
        return None
    np.copyto(work, M_sym)
    try:
        return scipy.linalg.cho_factor(work, lower=True, overwrite_a=True, check_finite=False)
    except np.linalg.LinAlgError:
        return None


def _cho_solve_mat(cho_fac: tuple[np.ndarray, bool], B: np.ndarray) -> np.ndarray:
    """Resolve M X = B usando fatoração de Cholesky pré-calculada (sem linalg.inv)."""
    return scipy.linalg.cho_solve(cho_fac, B, check_finite=True)


def _max_step_to_psd_boundary(cho_M: tuple[np.ndarray, bool], dM: np.ndarray) -> float:
    """Calcula o maior passo alpha_max > 0 tal que M + alpha * dM >= 0.

    Usa a transformação congruente L^{-1} dM L^{-T} via `scipy.linalg.solve_triangular`
    (sem jamais inverter L explicitamente) e autovalores simétricos `eigvalsh`.
    """
    L, lower = cho_M
    dM_sym = _sym(dM)
    if not np.all(np.isfinite(dM_sym)):
        return 0.0
    if float(np.linalg.norm(dM_sym, "fro")) <= 1e-16:
        return float("inf")

    W = scipy.linalg.solve_triangular(L, dM_sym, lower=lower, check_finite=True)
    Y = scipy.linalg.solve_triangular(L, W.T, lower=lower, check_finite=True)
    congruent = _sym(Y)
    min_eig = float(np.min(np.linalg.eigvalsh(congruent)))
    if min_eig >= -1e-15:
        return float("inf")
    return float(-1.0 / min_eig)


@dataclass(frozen=True)
class _FactoredSymmetricSystem:
    """Fatoração em cache do sistema de Schur simétrico pré-condicionado por Jacobi.

    Suporta dois modos adaptativos:
    - `"dense_cholesky"`: Cholesky regularizado (`scipy.linalg.cho_factor`).
    - `"sparse_splu"`: SuperLU esparso (`scipy.sparse.linalg.splu`, permc_spec="MMD_AT_PLUS_A",
      Demmel, Eisenstat, Gilbert, Li & Liu, SIAM J. Matrix Anal. Appl. 1999,
      doi:10.1137/S0895479895291765) com refino iterativo em $O(\\mathrm{nnz})$.
    """

    n: int
    H_scaled: np.ndarray
    inv_d: np.ndarray
    cho: tuple[np.ndarray, bool] | None
    cond: float
    regularized: bool
    splu: Any | None = None
    H_scaled_csc: scipy.sparse.csc_matrix | None = None
    mode: str = "dense_cholesky"


def _factor_symmetric_system(
    H: np.ndarray,
    *,
    H_scaled_buf: np.ndarray | None = None,
    H_work_buf: np.ndarray | None = None,
    inv_d_buf: np.ndarray | None = None,
    sparse_density_threshold: float = 0.30,
    sparse_min_dim: int = 48,
    factorization_mode: str = "auto",
) -> _FactoredSymmetricSystem:
    """Fatora H uma única vez por iteração com Jacobi + SuperLU esparso ou Cholesky regularizado.

    Referências:
    - Fujisawa et al., IEEE IPDPS 2014 (doi:10.1109/IPDPS.2014.121)
    - Demmel, Eisenstat, Gilbert, Li & Liu, SIAM J. Matrix Anal. Appl. 1999
      (SuperLU, doi:10.1137/S0895479895291765)
    """
    n = int(H.shape[0])
    if n == 0:
        return _FactoredSymmetricSystem(
            n=0,
            H_scaled=np.zeros((0, 0), dtype=np.float64),
            inv_d=np.zeros((0,), dtype=np.float64),
            cho=None,
            cond=1.0,
            regularized=False,
            mode="dense_cholesky",
        )

    H_scaled = H_scaled_buf if H_scaled_buf is not None else np.empty((n, n), dtype=np.float64)
    H_work = H_work_buf if H_work_buf is not None else np.empty((n, n), dtype=np.float64, order="F")
    inv_d = inv_d_buf if inv_d_buf is not None else np.empty((n,), dtype=np.float64)

    # Escalonamento simétrico de Jacobi D^{-1} H D^{-1} in-place sobre H_scaled
    _sym_into(H, H_scaled)
    np.abs(np.diag(H_scaled), out=inv_d)
    np.maximum(inv_d, 1e-30, out=inv_d)
    np.sqrt(inv_d, out=inv_d)
    np.reciprocal(inv_d, out=inv_d)
    H_scaled *= inv_d[:, None]
    H_scaled *= inv_d[None, :]
    _sym_into(H_scaled, H_work)
    np.copyto(H_scaled, H_work)

    def _cond_from_cho(cho_fac: tuple[np.ndarray, bool]) -> float:
        diag_l = np.abs(np.diag(cho_fac[0]))
        if diag_l.size == 0:
            return 1.0
        l_max = float(np.max(diag_l))
        l_min = float(np.min(diag_l))
        if l_max <= 0.0:
            return 1e16
        ratio = l_max / max(l_min, 1e-15)
        return float(min(1e16, ratio * ratio))

    def _cond_from_splu(lu_fac: Any) -> tuple[float, float, float]:
        diag_u = np.abs(lu_fac.U.diagonal())
        if diag_u.size == 0:
            return 1.0, 1.0, 1.0
        u_max = float(np.max(diag_u))
        u_min = float(np.min(diag_u))
        if u_max <= 0.0 or not math.isfinite(u_max) or not math.isfinite(u_min):
            return 1e16, 0.0, 0.0
        return float(min(1e16, u_max / max(u_min, 1e-15))), u_min, u_max

    finite_ok = bool(np.all(np.isfinite(H_scaled)))
    if finite_ok:
        # Seleção adaptativa de SuperLU esparso (scipy.sparse.linalg.splu)
        try_sparse = False
        if factorization_mode == "sparse_splu":
            try_sparse = True
        elif factorization_mode == "auto" and n >= sparse_min_dim:
            nnz_h = int(np.count_nonzero(H_scaled))
            if (nnz_h / float(n * n)) < sparse_density_threshold:
                try_sparse = True

        if try_sparse:
            H_csc = scipy.sparse.csc_matrix(H_scaled)
            cond_limit = 1e11 if factorization_mode == "auto" else 1e15
            try:
                lu = scipy.sparse.linalg.splu(
                    H_csc,
                    permc_spec="MMD_AT_PLUS_A",
                    diag_pivot_thresh=0.01,
                    options={"SymmetricMode": True},
                )
                cond_lu, u_min, u_max = _cond_from_splu(lu)
                if u_max > 0.0 and u_min > 1e-14 * max(1.0, u_max) and cond_lu < cond_limit:
                    return _FactoredSymmetricSystem(
                        n=n,
                        H_scaled=H_scaled,
                        inv_d=inv_d,
                        cho=None,
                        cond=cond_lu,
                        regularized=False,
                        splu=lu,
                        H_scaled_csc=H_csc,
                        mode="sparse_splu",
                    )
            except (RuntimeError, ValueError):
                pass

            # Se modo forçado "sparse_splu", tenta regularização diagonal antes de recuar para Cholesky
            if factorization_mode == "sparse_splu":
                h_scale_sp = max(1.0, float(np.max(np.abs(H_scaled))))
                for reg_exp in (1e-13, 1e-11, 1e-9):
                    H_csc_reg = (
                        H_csc + scipy.sparse.diags(np.full(n, reg_exp * h_scale_sp), format="csc")
                    ).tocsc()
                    try:
                        lu_reg = scipy.sparse.linalg.splu(
                            H_csc_reg,
                            permc_spec="MMD_AT_PLUS_A",
                            diag_pivot_thresh=0.01,
                            options={"SymmetricMode": True},
                        )
                        cond_reg, u_min_r, u_max_r = _cond_from_splu(lu_reg)
                        if (
                            u_max_r > 0.0
                            and u_min_r > 1e-14 * max(1.0, u_max_r)
                            and cond_reg < 1e15
                        ):
                            return _FactoredSymmetricSystem(
                                n=n,
                                H_scaled=H_scaled,
                                inv_d=inv_d,
                                cho=None,
                                cond=cond_reg,
                                regularized=True,
                                splu=lu_reg,
                                H_scaled_csc=H_csc,
                                mode="sparse_splu",
                            )
                    except (RuntimeError, ValueError):
                        continue

        try:
            cho: tuple[np.ndarray, bool] | None = scipy.linalg.cho_factor(
                H_work, lower=True, overwrite_a=True, check_finite=False
            )
        except np.linalg.LinAlgError:
            cho = None
        if cho is not None:
            return _FactoredSymmetricSystem(
                n=n,
                H_scaled=H_scaled,
                inv_d=inv_d,
                cho=cho,
                cond=_cond_from_cho(cho),
                regularized=False,
                mode="dense_cholesky",
            )

        # Regularização diagonal adaptativa no espaço escalonado sem alocar eye(n)
        h_scale = max(1.0, float(np.max(np.abs(H_scaled))))
        diag_idx: np.ndarray = np.arange(n, dtype=np.intp)
        for reg_exp in (1e-13, 1e-11, 1e-9, 1e-7):
            np.copyto(H_work, H_scaled)
            H_work[diag_idx, diag_idx] += reg_exp * h_scale
            try:
                cho_reg = scipy.linalg.cho_factor(
                    H_work, lower=True, overwrite_a=True, check_finite=False
                )
            except np.linalg.LinAlgError:
                cho_reg = None
            if cho_reg is not None:
                return _FactoredSymmetricSystem(
                    n=n,
                    H_scaled=H_scaled,
                    inv_d=inv_d,
                    cho=cho_reg,
                    cond=_cond_from_cho(cho_reg),
                    regularized=True,
                    mode="dense_cholesky",
                )

    return _FactoredSymmetricSystem(
        n=n,
        H_scaled=H_scaled,
        inv_d=inv_d,
        cho=None,
        cond=1e16,
        regularized=True,
        mode="dense_cholesky",
    )


def _solve_factored_symmetric(
    fac: _FactoredSymmetricSystem,
    rhs: np.ndarray,
    *,
    out: np.ndarray | None = None,
    rhs_scaled_buf: np.ndarray | None = None,
    res_s_buf: np.ndarray | None = None,
    mv_buf: np.ndarray | None = None,
) -> np.ndarray:
    """Resolve H dx = rhs usando a fatoração em cache (SuperLU ou Cholesky) + até 2 passos de refino iterativo."""
    if fac.n == 0:
        if out is not None:
            return out
        return np.zeros((0,), dtype=np.float64)

    rhs_scaled = (
        np.multiply(fac.inv_d, rhs, out=rhs_scaled_buf)
        if rhs_scaled_buf is not None
        else fac.inv_d * rhs
    )
    if fac.splu is not None:
        sol_s = np.asarray(fac.splu.solve(rhs_scaled), dtype=np.float64)
        if fac.H_scaled_csc is not None:
            res_s = rhs_scaled - (fac.H_scaled_csc @ sol_s)
        else:
            res_s = rhs_scaled - fac.H_scaled @ sol_s
        res_norm = float(np.linalg.norm(res_s))
        rhs_norm = float(np.linalg.norm(rhs_scaled))
        for _ in range(2):
            if res_norm <= 1e-15 * (1.0 + rhs_norm):
                break
            corr_s = np.asarray(fac.splu.solve(res_s), dtype=np.float64)
            if not np.all(np.isfinite(corr_s)):
                break
            cand_s = sol_s + corr_s
            if fac.H_scaled_csc is not None:
                new_res_s = rhs_scaled - (fac.H_scaled_csc @ cand_s)
            else:
                new_res_s = rhs_scaled - fac.H_scaled @ cand_s
            new_res_norm = float(np.linalg.norm(new_res_s))
            if new_res_norm < res_norm:
                sol_s = cand_s
                res_s = new_res_s
                res_norm = new_res_norm
            else:
                break
        if out is not None:
            return np.multiply(fac.inv_d, sol_s, out=out)
        return np.asarray(fac.inv_d * sol_s, dtype=np.float64)

    if fac.cho is not None:
        sol_s = scipy.linalg.cho_solve(fac.cho, rhs_scaled, check_finite=True)
        if mv_buf is not None and res_s_buf is not None:
            np.matmul(fac.H_scaled, sol_s, out=mv_buf)
            np.subtract(rhs_scaled, mv_buf, out=res_s_buf)
            res_s = res_s_buf
        else:
            res_s = rhs_scaled - fac.H_scaled @ sol_s
        res_norm = float(np.linalg.norm(res_s))
        rhs_norm = float(np.linalg.norm(rhs_scaled))
        for _ in range(2):
            if res_norm <= 1e-15 * (1.0 + rhs_norm):
                break
            corr_s = scipy.linalg.cho_solve(fac.cho, res_s, check_finite=True)
            if not np.all(np.isfinite(corr_s)):
                break
            cand_s = sol_s + corr_s
            if mv_buf is not None:
                np.matmul(fac.H_scaled, cand_s, out=mv_buf)
                new_res_s = rhs_scaled - mv_buf
            else:
                new_res_s = rhs_scaled - fac.H_scaled @ cand_s
            new_res_norm = float(np.linalg.norm(new_res_s))
            if new_res_norm < res_norm:
                sol_s = cand_s
                if res_s_buf is not None:
                    np.copyto(res_s_buf, new_res_s)
                    res_s = res_s_buf
                else:
                    res_s = new_res_s
                res_norm = new_res_norm
            else:
                break
        if out is not None:
            return np.multiply(fac.inv_d, sol_s, out=out)
        return np.asarray(fac.inv_d * sol_s, dtype=np.float64)

    sol_s, _, _, _ = scipy.linalg.lstsq(fac.H_scaled, rhs_scaled, cond=1e-13, check_finite=True)
    if out is not None:
        return np.multiply(fac.inv_d, sol_s, out=out)
    return np.asarray(fac.inv_d * sol_s, dtype=np.float64)


def _solve_symmetric_system(H: np.ndarray, rhs: np.ndarray) -> tuple[np.ndarray, float]:
    """Resolve H dx = rhs com precondicionamento diagonal de Jacobi + Cholesky + refino iterativo."""
    fac = _factor_symmetric_system(H)
    return _solve_factored_symmetric(fac, rhs), fac.cond
