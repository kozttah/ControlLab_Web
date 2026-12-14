"""Native SDP cone storage, svec workspaces, NT scaling and corrector step primitives."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Sequence

import numpy as np
import scipy.linalg
import scipy.sparse
import scipy.sparse.linalg

from ._native_linalg import (
    _sym,
    _sym_into,
)

_SQRT2 = math.sqrt(2.0)


_INV_SQRT2 = 1.0 / _SQRT2


_F2_CHUNK_SIZE = 32


_F3_CHUNK_SIZE = 64


_SVEC_INDEX_CACHE: dict[int, tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]] = {}


def _get_svec_indices(dim: int) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Retorna (tri_i, tri_j, svec_scale, inv_svec_scale) cacheados para isometria svec (Todd-Toh-Tütüncü 1998)."""
    cached = _SVEC_INDEX_CACHE.get(dim)
    if cached is not None:
        return cached
    tri_i, tri_j = np.triu_indices(dim)
    off_mask = tri_i != tri_j
    svec_scale = np.where(off_mask, _SQRT2, 1.0)
    inv_svec_scale = np.where(off_mask, _INV_SQRT2, 1.0)
    res = (tri_i, tri_j, svec_scale, inv_svec_scale)
    _SVEC_INDEX_CACHE[dim] = res
    return res


def _mat_to_svec(M: np.ndarray) -> np.ndarray:
    """Converte matriz (dim, dim) para vetor svec simetrizado (dim*(dim+1)//2,) com isometria exata de Frobenius."""
    tri_i, tri_j, svec_scale, _ = _get_svec_indices(int(M.shape[0]))
    return (0.5 * (M[tri_i, tri_j] + M[tri_j, tri_i])) * svec_scale


def _svec_to_mat_into(v: np.ndarray, out: np.ndarray) -> None:
    """Reconstrói matriz simétrica (dim, dim) in-place a partir do vetor svec."""
    tri_i, tri_j, _, inv_svec_scale = _get_svec_indices(int(out.shape[0]))
    scaled = v * inv_svec_scale
    out[tri_i, tri_j] = scaled
    out[tri_j, tri_i] = scaled


@dataclass(frozen=True)
class _InternalConeBlock:
    """Bloco simétrico interno (bloco PSD original ou desigualdade escalar 1x1).

    Implementa seleção automática das fórmulas de montagem de Schur esparsa F1/F2/F3
    (Fujisawa, Kojima & Nakata, Math. Program. 79(1-3):235-253, 1997,
    doi:10.1007/BF02614319) com vetorização simétrica isométrica `svec`
    (Todd, Toh & Tütüncü 1998; Goulart & Chen, Clarabel 2024, §2.2/§3.1):
    - `LP_1D`: bloco escalar `1x1` agrupado no cone LP 1D unificado.
    - `F1`: bloco PSD ultra-esparso (`nnz_k <= max(4, n_b // 2)` e `nnz_upper_k <= 4`),
      avalia $H_{ij} = \\sum v_1 v_2 W_{qr} W_{sp}$ diretamente dos tripletos triangulares
      superiores sem alocar matrizes `(n_b, n_b)` intermediárias nem `cols` denso.
    - `F2`: bloco PSD moderadamente esparso (`avg_nnz < 0.25 * n_b^2`),
      avalia $B_j = F_j W$ e $H_{:, j} = \\mathcal{F}_{\\text{svec}} \\operatorname{svec}(W B_j)$ em lotes
      esparsos C/BLAS sem alocar `cols` denso.
    - `F3_blas`: fallback denso vetorizado em `svec` `cols_svec.T @ cols_svec` (`dsyrk`/`dgemm`).
    """

    name: str
    dim: int
    F0: np.ndarray
    F_terms: dict[int, np.ndarray]
    is_ineq_slack: bool = False
    ineq_index: int | None = None
    force_schur_mode: str = "auto"
    build_schur_index: bool = True
    _active_keys: np.ndarray = field(init=False, repr=False, compare=False)
    _F_cols: np.ndarray | None = field(init=False, repr=False, compare=False)
    _f_norm_sum: float = field(init=False, repr=False, compare=False)
    _sparse_terms: dict[int, tuple[np.ndarray, np.ndarray, np.ndarray]] = field(
        init=False, repr=False, compare=False
    )
    schur_mode: str = field(init=False, repr=False, compare=False)
    _f1_P: np.ndarray | None = field(init=False, repr=False, compare=False)
    _f1_Q: np.ndarray | None = field(init=False, repr=False, compare=False)
    _f1_V: np.ndarray | None = field(init=False, repr=False, compare=False)
    _F_flat_csr: scipy.sparse.csr_matrix | None = field(init=False, repr=False, compare=False)
    _F_svec_csr: scipy.sparse.csr_matrix | None = field(init=False, repr=False, compare=False)
    _F_vert_chunks: tuple[
        tuple[int, int, scipy.sparse.csr_matrix, scipy.sparse.csr_matrix], ...
    ] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        keys = sorted(self.F_terms.keys())
        active_keys = np.asarray(keys, dtype=np.intp)
        n_act = len(keys)
        dim = self.dim
        n2 = dim * dim

        f_norm_sum = 0.0
        sparse_terms: dict[int, tuple[np.ndarray, np.ndarray, np.ndarray]] = {}
        f1_P: np.ndarray | None = None
        f1_Q: np.ndarray | None = None
        f1_V: np.ndarray | None = None
        F_flat_csr: scipy.sparse.csr_matrix | None = None
        F_svec_csr: scipy.sparse.csr_matrix | None = None
        F_vert_chunks: tuple[
            tuple[int, int, scipy.sparse.csr_matrix, scipy.sparse.csr_matrix], ...
        ] = ()
        f_cols: np.ndarray | None = None

        if dim == 1:
            schur_mode = "LP_1D"
            f_cols = np.empty((1, n_act), dtype=np.float64)
            for idx, j in enumerate(keys):
                val = float(self.F_terms[j][0, 0])
                f_cols[0, idx] = val
                f_norm_sum += abs(val)
        elif n_act == 0:
            schur_mode = "F3_blas"
            f_cols = np.zeros((n2, 0), dtype=np.float64)
        elif not self.build_schur_index:
            schur_mode = "F3_blas"
        else:
            # Coletar estatísticas de esparsidade sobre termos simetrizados
            nnz_full_list: list[int] = []
            nnz_up_list: list[int] = []
            triplets_full: list[tuple[np.ndarray, np.ndarray, np.ndarray]] = []
            triplets_up: list[tuple[np.ndarray, np.ndarray, np.ndarray]] = []
            nnz_limit = min(int(0.25 * n2), dim) if dim >= 4 else 0
            total_nnz = 0
            for j in keys:
                fj = self.F_terms[j]
                fj_sym = 0.5 * (fj + fj.T)
                r_all, c_all = np.nonzero(np.abs(fj_sym) > 0.0)
                v_all = fj_sym[r_all, c_all]
                nnz_j = int(r_all.size)
                total_nnz += nnz_j
                nnz_full_list.append(nnz_j)
                triplets_full.append((r_all, c_all, v_all))
                f_norm_sum += float(np.linalg.norm(v_all))
                if nnz_limit > 0 and 0 < nnz_j <= nnz_limit:
                    sparse_terms[j] = (r_all, c_all, v_all)
                up_mask = r_all <= c_all
                r_up = r_all[up_mask]
                c_up = c_all[up_mask]
                v_up = v_all[up_mask]
                nnz_up_list.append(int(r_up.size))
                triplets_up.append((r_up, c_up, v_up))

            max_nnz_full = max(nnz_full_list)
            max_nnz_up = max(nnz_up_list)

            if self.force_schur_mode == "F3_blas" or dim < 4:
                schur_mode = "F3_blas"
            elif max_nnz_full <= max(4, dim // 2) and max_nnz_up <= 4:
                schur_mode = "F1"
            elif total_nnz < int(0.25 * n2 * n_act):
                schur_mode = "F2"
            else:
                schur_mode = "F3_blas"

            if schur_mode in ("F1", "F2") and self.build_schur_index:
                # Construir CSR achatado (n_act, n2) para operações forward/adjoint/F2 sem alocar _F_cols denso
                flat_rows_parts: list[np.ndarray] = []
                flat_cols_parts: list[np.ndarray] = []
                flat_vals_parts: list[np.ndarray] = []
                for idx, (r_all, c_all, v_all) in enumerate(triplets_full):
                    if r_all.size > 0:
                        flat_rows_parts.append(np.full((r_all.size,), idx, dtype=np.int32))
                        flat_cols_parts.append((r_all * dim + c_all).astype(np.int32, copy=False))
                        flat_vals_parts.append(v_all)
                if flat_rows_parts:
                    F_flat_csr = scipy.sparse.csr_matrix(
                        (
                            np.concatenate(flat_vals_parts),
                            (np.concatenate(flat_rows_parts), np.concatenate(flat_cols_parts)),
                        ),
                        shape=(n_act, n2),
                        dtype=np.float64,
                    )
                else:
                    F_flat_csr = scipy.sparse.csr_matrix((n_act, n2), dtype=np.float64)

                if schur_mode == "F1":
                    k_up = max(1, max_nnz_up)
                    f1_P = np.zeros((n_act, k_up), dtype=np.intp)
                    f1_Q = np.zeros((n_act, k_up), dtype=np.intp)
                    f1_V = np.zeros((n_act, k_up), dtype=np.float64)
                    for idx, (r_up, c_up, v_up) in enumerate(triplets_up):
                        cnt = r_up.size
                        if cnt > 0:
                            f1_P[idx, :cnt] = r_up
                            f1_Q[idx, :cnt] = c_up
                            scales = np.where(r_up == c_up, _INV_SQRT2, _SQRT2)
                            f1_V[idx, :cnt] = v_up * scales
                else:
                    # schur_mode == "F2": construir F_svec_csr (n_act, dim*(dim+1)//2) com isometria
                    # exata <A, B>_F = svec(A)^T svec(B) e pré-fatiar visões zero-copy F_svec_tail[start:]
                    n_svec = dim * (dim + 1) // 2
                    svec_rows_parts: list[np.ndarray] = []
                    svec_cols_parts: list[np.ndarray] = []
                    svec_vals_parts: list[np.ndarray] = []
                    for idx, (r_up, c_up, v_up) in enumerate(triplets_up):
                        if r_up.size > 0:
                            svec_rows_parts.append(np.full((r_up.size,), idx, dtype=np.int32))
                            svec_c = (r_up * dim - (r_up * (r_up - 1)) // 2 + (c_up - r_up)).astype(
                                np.int32, copy=False
                            )
                            svec_cols_parts.append(svec_c)
                            svec_vals_parts.append(np.where(r_up == c_up, v_up, v_up * _SQRT2))
                    if svec_rows_parts:
                        F_svec_csr = scipy.sparse.csr_matrix(
                            (
                                np.concatenate(svec_vals_parts),
                                (np.concatenate(svec_rows_parts), np.concatenate(svec_cols_parts)),
                            ),
                            shape=(n_act, n_svec),
                            dtype=np.float64,
                        )
                    else:
                        F_svec_csr = scipy.sparse.csr_matrix((n_act, n_svec), dtype=np.float64)

                    chunks: list[
                        tuple[int, int, scipy.sparse.csr_matrix, scipy.sparse.csr_matrix]
                    ] = []
                    for start in range(0, n_act, _F2_CHUNK_SIZE):
                        end = min(start + _F2_CHUNK_SIZE, n_act)
                        c_len = end - start
                        vr_parts: list[np.ndarray] = []
                        vc_parts: list[np.ndarray] = []
                        vv_parts: list[np.ndarray] = []
                        for local_i, idx in enumerate(range(start, end)):
                            r_all, c_all, v_all = triplets_full[idx]
                            if r_all.size > 0:
                                vr_parts.append(
                                    (r_all + local_i * dim).astype(np.int32, copy=False)
                                )
                                vc_parts.append(c_all.astype(np.int32, copy=False))
                                vv_parts.append(v_all)
                        if vr_parts:
                            f_vert = scipy.sparse.csr_matrix(
                                (
                                    np.concatenate(vv_parts),
                                    (np.concatenate(vr_parts), np.concatenate(vc_parts)),
                                ),
                                shape=(c_len * dim, dim),
                                dtype=np.float64,
                            )
                        else:
                            f_vert = scipy.sparse.csr_matrix((c_len * dim, dim), dtype=np.float64)
                        if start == 0:
                            f_svec_tail = F_svec_csr
                        else:
                            p0 = int(F_svec_csr.indptr[start])
                            f_svec_tail = scipy.sparse.csr_matrix(
                                (
                                    F_svec_csr.data[p0:],
                                    F_svec_csr.indices[p0:],
                                    F_svec_csr.indptr[start:] - p0,
                                ),
                                shape=(n_act - start, n_svec),
                                copy=False,
                            )
                        chunks.append((start, end, f_vert, f_svec_tail))
                    F_vert_chunks = tuple(chunks)
            else:
                # F3_blas: manter caminho denso vetorizado + congruência esparsa opcional
                f_cols = np.empty((n2, n_act), dtype=np.float64)
                for idx, j in enumerate(keys):
                    fj = self.F_terms[j]
                    f_cols[:, idx] = fj.ravel()

        object.__setattr__(self, "_active_keys", active_keys)
        object.__setattr__(self, "_F_cols", f_cols)
        object.__setattr__(self, "_f_norm_sum", f_norm_sum)
        object.__setattr__(self, "_sparse_terms", sparse_terms)
        object.__setattr__(self, "schur_mode", schur_mode)
        object.__setattr__(self, "_f1_P", f1_P)
        object.__setattr__(self, "_f1_Q", f1_Q)
        object.__setattr__(self, "_f1_V", f1_V)
        object.__setattr__(self, "_F_flat_csr", F_flat_csr)
        object.__setattr__(self, "_F_svec_csr", F_svec_csr)
        object.__setattr__(self, "_F_vert_chunks", F_vert_chunks)

    def dense_F_cols(self) -> np.ndarray:
        """Retorna representação densa `(dim^2, n_act)` sob demanda."""
        if self._F_cols is not None:
            return self._F_cols
        if self._F_flat_csr is not None:
            return np.asarray(self._F_flat_csr.T.toarray(), dtype=np.float64)
        out_cols: np.ndarray = np.empty(
            (self.dim * self.dim, self._active_keys.size), dtype=np.float64
        )
        for idx, j in enumerate(self._active_keys.tolist()):
            out_cols[:, idx] = self.F_terms[j].ravel()
        return out_cols

    def forward_active(self, v_act: np.ndarray, out: np.ndarray) -> None:
        """Calcula out = sum_i v_act[i] * F_{k_i} sem alocar temporários densos."""
        if self._F_cols is not None:
            np.matmul(self._F_cols, v_act, out=out.ravel())
        elif self._F_flat_csr is not None:
            out.ravel()[:] = self._F_flat_csr.T @ v_act
        else:
            out.fill(0.0)
            for idx, j in enumerate(self._active_keys.tolist()):
                vj = float(v_act[idx])
                if vj != 0.0:
                    out += vj * self.F_terms[j]

    def adjoint_active(self, U: np.ndarray, out: np.ndarray) -> None:
        """Calcula out[i] = <F_{k_i}, U> para todas as variáveis ativas do bloco."""
        if self._F_cols is not None:
            np.matmul(self._F_cols.T, U.ravel(), out=out)
        elif self._F_flat_csr is not None:
            out[:] = self._F_flat_csr @ U.ravel()
        else:
            for idx, j in enumerate(self._active_keys.tolist()):
                out[idx] = float(np.sum(self.F_terms[j] * U))

    def assemble_schur_block(self, W: np.ndarray, out_gram: np.ndarray) -> np.ndarray:
        """Monta a contribuição de Schur H_block[i, j] = tr(F_{k_i} W F_{k_j} W) via F1, F2(svec) ou F3_blas(svec).

        Requer `W` simétrica positiva definida `(dim, dim)` e `out_gram` de forma `(n_act, n_act)`.
        """
        n_act = int(self._active_keys.size)
        if n_act == 0:
            return out_gram
        if self.schur_mode == "F1":
            assert self._f1_P is not None and self._f1_Q is not None and self._f1_V is not None
            P = self._f1_P
            Q = self._f1_Q
            V = self._f1_V
            k_up = P.shape[1]
            out_gram.fill(0.0)
            for a in range(k_up):
                pa = P[:, a]
                qa = Q[:, a]
                va = V[:, a]
                for b in range(a, k_up):
                    pb = P[:, b]
                    qb = Q[:, b]
                    vb = V[:, b]
                    w_term = (
                        W[np.ix_(qa, pb)] * W[np.ix_(pa, qb)]
                        + W[np.ix_(pa, pb)] * W[np.ix_(qa, qb)]
                    )
                    term = (va[:, None] * vb[None, :]) * w_term
                    out_gram += term
                    if b != a:
                        out_gram += term.T
            return out_gram
        if self.schur_mode == "F2":
            assert self._F_svec_csr is not None
            dim = self.dim
            tri_i, tri_j, svec_scale, _ = _get_svec_indices(dim)
            for start, end, F_vert_chunk, F_svec_tail in self._F_vert_chunks:
                c_len = end - start
                B_chunk = (F_vert_chunk @ W).reshape((c_len, dim, dim))
                M_chunk = np.matmul(W, B_chunk)
                M_svec = (0.5 * (M_chunk[:, tri_i, tri_j] + M_chunk[:, tri_j, tri_i])) * svec_scale
                lower_blk = F_svec_tail @ M_svec.T
                diag_blk = lower_blk[:c_len, :]
                out_gram[start:end, start:end] = 0.5 * (diag_blk + diag_blk.T)
                if end < n_act:
                    off_blk = lower_blk[c_len:, :]
                    out_gram[end:, start:end] = off_blk
                    out_gram[start:end, end:] = off_blk.T
            return out_gram
        # Caminho F3_blas em lotes 3D limitados por _F3_CHUNK_SIZE em coordenadas svec
        dim = self.dim
        tri_i, tri_j, svec_scale, _ = _get_svec_indices(dim)
        F_dense = self.dense_F_cols()
        F_3d_all = F_dense.T.reshape((n_act, dim, dim))
        F_svec_all = (0.5 * (F_3d_all[:, tri_i, tri_j] + F_3d_all[:, tri_j, tri_i])) * svec_scale
        for start in range(0, n_act, _F3_CHUNK_SIZE):
            end = min(start + _F3_CHUNK_SIZE, n_act)
            c_len = end - start
            F_2d = np.ascontiguousarray(F_dense[:, start:end].T).reshape((c_len * dim, dim))
            B_chunk = (F_2d @ W).reshape((c_len, dim, dim))
            M_chunk = np.matmul(W, B_chunk)
            M_svec = (0.5 * (M_chunk[:, tri_i, tri_j] + M_chunk[:, tri_j, tri_i])) * svec_scale
            out_gram[:, start:end] = F_svec_all @ M_svec.T
        out_gram += out_gram.T
        out_gram *= 0.5
        return out_gram

    def evaluate(self, z: np.ndarray) -> np.ndarray:
        if self._active_keys.size == 0:
            return 0.5 * (self.F0 + self.F0.T)
        if self._F_cols is not None:
            lin = (self._F_cols @ z[self._active_keys]).reshape((self.dim, self.dim))
        elif self._F_flat_csr is not None:
            lin = (self._F_flat_csr.T @ z[self._active_keys]).reshape((self.dim, self.dim))
        else:
            lin = np.zeros((self.dim, self.dim), dtype=np.float64)
            for j in self._active_keys.tolist():
                zj = float(z[j])
                if zj != 0.0:
                    lin += zj * self.F_terms[j]
        res = self.F0 + lin
        return 0.5 * (res + res.T)

    def evaluate_linear(self, dz: np.ndarray) -> np.ndarray:
        if self._active_keys.size == 0:
            return np.zeros((self.dim, self.dim), dtype=np.float64)
        if self._F_cols is not None:
            res = (self._F_cols @ dz[self._active_keys]).reshape((self.dim, self.dim))
        elif self._F_flat_csr is not None:
            res = (self._F_flat_csr.T @ dz[self._active_keys]).reshape((self.dim, self.dim))
        else:
            res = np.zeros((self.dim, self.dim), dtype=np.float64)
            for j in self._active_keys.tolist():
                dzj = float(dz[j])
                if dzj != 0.0:
                    res += dzj * self.F_terms[j]
        return 0.5 * (res + res.T)

    def evaluate_into(self, z: np.ndarray, out: np.ndarray, tmp: np.ndarray) -> np.ndarray:
        """Avalia F0 + sum_k z_k F_k simetrizada em `out` reutilizando buffer `tmp` (out is not tmp)."""
        if self._active_keys.size == 0:
            return _sym_into(self.F0, out)
        n_act = self._active_keys.size
        if (
            n_act == z.shape[0]
            and int(self._active_keys[0]) == 0
            and int(self._active_keys[-1]) == n_act - 1
        ):
            z_act = z
        else:
            z_act = z[self._active_keys]
        self.forward_active(z_act, tmp)
        tmp += self.F0
        return _sym_into(tmp, out)


@dataclass(frozen=True)
class _ScalarConeStorage:
    offset: np.ndarray
    row_norms: np.ndarray
    dense: np.ndarray | None
    scaled: np.ndarray | None
    csr: scipy.sparse.csr_matrix | None
    csc: scipy.sparse.csc_matrix | None


def _assemble_scalar_cone(
    blocks: Sequence[_InternalConeBlock], lp_indices: Sequence[int], m: int
) -> _ScalarConeStorage:
    """Empacota os blocos 1×1 na mesma ordem, para ambos os métodos nativos."""
    q_lp = len(lp_indices)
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
        return _ScalarConeStorage(F0_lp, f_lp_row_norms, None, None, F_lp_csr, F_lp_csr.tocsc())
    F_lp_dense = np.zeros((q_lp, m), dtype=np.float64)
    for pos, orig_i in enumerate(lp_indices):
        blk = blocks[orig_i]
        if blk._active_keys.size > 0:
            assert blk._F_cols is not None
            F_lp_dense[pos, blk._active_keys] = blk._F_cols[0, :]
    F_lp_scaled = np.empty((q_lp, m), dtype=np.float64)
    return _ScalarConeStorage(F0_lp, f_lp_row_norms, F_lp_dense, F_lp_scaled, None, None)


def _fill_f3_scaled_cols(
    F_cols: np.ndarray,
    G_invT_b: np.ndarray,
    dim_b: int,
    cols_svec_out: np.ndarray,
) -> None:
    """Preenche cols_svec_out[:, i] = svec(sym(G_invT_b.T @ F_i @ G_invT_b)) sem aliasing in-place."""
    tri_i, tri_j, svec_scale, _ = _get_svec_indices(dim_b)
    n_act = int(F_cols.shape[1])
    for start in range(0, n_act, _F3_CHUNK_SIZE):
        end = min(start + _F3_CHUNK_SIZE, n_act)
        c_len = end - start
        F_2d = np.ascontiguousarray(F_cols[:, start:end].T).reshape((c_len * dim_b, dim_b))
        B_3d = (F_2d @ G_invT_b).reshape((c_len, dim_b, dim_b))
        C_3d = np.matmul(G_invT_b.T, B_3d)
        C_svec = (0.5 * (C_3d[:, tri_i, tri_j] + C_3d[:, tri_j, tri_i])) * svec_scale
        cols_svec_out[:, start:end] = C_svec.T


def _nt_scaling_factors(
    cho_S: tuple[np.ndarray, bool],
    cho_Z: tuple[np.ndarray, bool],
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Calcula fatores de escalonamento de Nesterov-Todd (G, G_invT, lam) sem inv().

    Satisfaz:
        G_invT.T @ S @ G_invT == diag(lam)
        G.T @ Z @ G == diag(lam)
        G.T @ G_invT == I
    """
    LS_raw, lower_s = cho_S
    LZ_raw, lower_z = cho_Z
    LS = np.tril(LS_raw) if lower_s else np.triu(LS_raw).T
    LZ = np.tril(LZ_raw) if lower_z else np.triu(LZ_raw).T

    U, lam, Vt = scipy.linalg.svd(LZ.T @ LS, full_matrices=True, check_finite=True)
    lam_safe = np.maximum(lam, 1e-30)
    inv_sqrt = 1.0 / np.sqrt(lam_safe)
    G = (LS @ Vt.T) * inv_sqrt[None, :]
    G_invT = (LZ @ U) * inv_sqrt[None, :]
    return G, G_invT, lam_safe


def _max_step_scaled_identity(
    lam: np.ndarray,
    dM_tilde: np.ndarray,
    *,
    work1: np.ndarray | None = None,
    work2: np.ndarray | None = None,
) -> float:
    """Maior alpha > 0 tal que diag(lam) + alpha * dM_tilde >= 0 sem inversão."""
    if not np.all(np.isfinite(dM_tilde)):
        return 0.0
    if float(np.linalg.norm(dM_tilde, "fro")) <= 1e-16:
        return float("inf")
    inv_sqrt = 1.0 / np.sqrt(np.maximum(lam, 1e-30))
    if work1 is not None and work2 is not None:
        _sym_into(dM_tilde, work1)
        work1 *= inv_sqrt[:, None]
        work1 *= inv_sqrt[None, :]
        _sym_into(work1, work2)
        min_eig = float(np.min(np.linalg.eigvalsh(work2)))
    else:
        dM_sym = _sym(dM_tilde)
        scaled = _sym((inv_sqrt[:, None] * dM_sym) * inv_sqrt[None, :])
        min_eig = float(np.min(np.linalg.eigvalsh(scaled)))
    if min_eig >= -1e-15:
        return float("inf")
    return float(-1.0 / min_eig)


def _gondzio_psd_delta_M(
    lam_b: np.ndarray,
    ds_t: np.ndarray,
    dz_t: np.ndarray,
    alpha_trial: float,
    mu_target: float,
    beta_min: float,
    beta_max: float,
    out_dM: np.ndarray,
    tmp1: np.ndarray,
    tmp2: np.ndarray,
    diag_idx: np.ndarray,
) -> bool:
    """Calcula perturbação NT simetrizada delta_M_b do corretor de centralidade de Gondzio (1996).

    Retorna True se houve perturbação não-nula, False se o produto de complementaridade já
    estiver inteiramente dentro da caixa de centralidade [beta_min * mu_target, beta_max * mu_target].
    """
    np.multiply(ds_t, alpha_trial, out=tmp1)
    tmp1[diag_idx, diag_idx] += lam_b
    np.multiply(dz_t, alpha_trial, out=tmp2)
    tmp2[diag_idx, diag_idx] += lam_b
    V_prod = tmp1 @ tmp2
    _sym_into(V_prod, tmp1)
    evals, evecs = np.linalg.eigh(tmp1)
    lo = beta_min * mu_target
    hi = beta_max * mu_target
    clipped = np.clip(evals, lo, hi)
    diff = np.clip(clipped - evals, -hi, hi)
    if float(np.max(np.abs(diff))) <= 1e-16:
        out_dM.fill(0.0)
        return False
    np.multiply(evecs, diff[None, :], out=tmp2)
    np.matmul(tmp2, evecs.T, out=tmp1)
    np.add.outer(lam_b, lam_b, out=tmp2)
    np.maximum(tmp2, 1e-30, out=tmp2)
    tmp1 *= 2.0
    np.divide(tmp1, tmp2, out=tmp1)
    _sym_into(tmp1, out_dM)
    return True


def _count_schur_modes(blocks: Sequence[_InternalConeBlock]) -> dict[str, int]:
    """Conta quantos blocos usam cada fórmula de montagem de Schur (F1, F2, F3_blas, LP_1D)."""
    counts = {"F1": 0, "F2": 0, "F3_blas": 0, "LP_1D": 0}
    for blk in blocks:
        mode = blk.schur_mode
        if mode in counts:
            counts[mode] += 1
        else:
            counts["F3_blas"] += 1
    return counts
