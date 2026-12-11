"""Native SDP sparsity decomposition, exact reconstruction and data equilibration."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Sequence

import numpy as np
import scipy.linalg
import scipy.sparse
import scipy.sparse.linalg

from ..modeling.canonical import CanonicalSDPProblem
from ._native_cones import (
    _InternalConeBlock,
)
from ._native_linalg import (
    _sym,
)


@dataclass(frozen=True)
class _BlockDecompositionPlan:
    """Plano de decomposição exata por componentes conexas de esparsidade agregada.

    Referências:
    - Garstka, Cannon & Goulart, IFAC 2020 (doi:10.1016/j.ifacol.2020.12.1255)
    - Goulart & Chen, 2024 (arXiv:2405.12762, Clarabel)
    """

    decomposed_blocks: list[_InternalConeBlock]
    reconstruction: list[tuple[int, list[tuple[int, np.ndarray]]]]
    n_original_blocks: int
    n_decomposed_blocks: int
    decomposed_block_indices: tuple[int, ...]

    def reassemble_duals(self, sub_duals: Sequence[np.ndarray]) -> list[np.ndarray]:
        """Reconstrói matrizes duais Z_b na dimensão original a partir dos sub-blocos."""
        assembled: list[np.ndarray] = []
        for orig_dim, mapping in self.reconstruction:
            if (
                len(mapping) == 1
                and mapping[0][1].size == orig_dim
                and np.array_equal(mapping[0][1], np.arange(orig_dim, dtype=np.intp))
            ):
                assembled.append(_sym(sub_duals[mapping[0][0]]))
            else:
                Z_full: np.ndarray = np.zeros((orig_dim, orig_dim), dtype=np.float64)
                for sub_idx, verts in mapping:
                    Z_full[np.ix_(verts, verts)] = _sym(sub_duals[sub_idx])
                assembled.append(_sym(Z_full))
        return assembled


def _decompose_sparse_psd_blocks(
    blocks: Sequence[_InternalConeBlock],
) -> _BlockDecompositionPlan:
    """Decompõe blocos PSD com dim >= 4 em componentes conexas de esparsidade agregada.

    Constrói o grafo não-direcionado de esparsidade agregada sobre {0..dim-1} a partir da
    união das entradas não-nulas fora da diagonal de F0 e de todos os F_k. Se houver C > 1
    componentes conexas V_1, ..., V_C, divide o bloco em C blocos PSD independentes sem
    introduzir variáveis extras (equivalência exata), registrando o mapa de reconstrução
    para remontar Z_b[np.ix_(V_c, V_c)] = Z_sub_c após a solução.

    Referências:
    - Garstka, Cannon & Goulart, IFAC 2020 (10.1016/j.ifacol.2020.12.1255)
    - Goulart & Chen, 2024 (arXiv:2405.12762)
    """
    decomposed_blocks: list[_InternalConeBlock] = []
    reconstruction: list[tuple[int, list[tuple[int, np.ndarray]]]] = []
    decomposed_indices: list[int] = []

    for orig_idx, blk in enumerate(blocks):
        if blk.is_ineq_slack or blk.dim < 4:
            sub_idx = len(decomposed_blocks)
            decomposed_blocks.append(blk)
            reconstruction.append((blk.dim, [(sub_idx, np.arange(blk.dim, dtype=np.intp))]))
            continue

        dim = blk.dim
        adj = np.abs(blk.F0) > 0.0
        for fk in blk.F_terms.values():
            adj |= np.abs(fk) > 0.0
        adj |= adj.T

        visited = [False] * dim
        components: list[np.ndarray] = []
        for start in range(dim):
            if visited[start]:
                continue
            comp: list[int] = []
            stack = [start]
            visited[start] = True
            while stack:
                node = stack.pop()
                comp.append(node)
                neighbors = np.flatnonzero(adj[node])
                for nb in neighbors:
                    nb_i = int(nb)
                    if not visited[nb_i]:
                        visited[nb_i] = True
                        stack.append(nb_i)
            comp.sort()
            components.append(np.asarray(comp, dtype=np.intp))

        components.sort(key=lambda arr: int(arr[0]))
        if len(components) <= 1:
            sub_idx = len(decomposed_blocks)
            decomposed_blocks.append(blk)
            reconstruction.append((dim, [(sub_idx, np.arange(dim, dtype=np.intp))]))
            continue

        decomposed_indices.append(orig_idx)
        mapping: list[tuple[int, np.ndarray]] = []
        for c_idx, verts in enumerate(components):
            sub_F0 = _sym(blk.F0[np.ix_(verts, verts)])
            sub_F_terms: dict[int, np.ndarray] = {}
            for j, fj in blk.F_terms.items():
                sub_fj = _sym(fj[np.ix_(verts, verts)])
                if np.any(sub_fj != 0.0):
                    sub_F_terms[j] = sub_fj
            sub_idx = len(decomposed_blocks)
            decomposed_blocks.append(
                _InternalConeBlock(
                    name=f"{blk.name}__cc{c_idx}",
                    dim=int(verts.size),
                    F0=sub_F0,
                    F_terms=sub_F_terms,
                    is_ineq_slack=blk.is_ineq_slack,
                    ineq_index=blk.ineq_index,
                    build_schur_index=False,
                )
            )
            mapping.append((sub_idx, verts))
        reconstruction.append((dim, mapping))

    return _BlockDecompositionPlan(
        decomposed_blocks=decomposed_blocks,
        reconstruction=reconstruction,
        n_original_blocks=len(blocks),
        n_decomposed_blocks=len(decomposed_blocks),
        decomposed_block_indices=tuple(decomposed_indices),
    )


def _min_degree_ordering(adj_bool: np.ndarray) -> tuple[list[int], list[frozenset[int]]]:
    """Calcula ordenação de eliminação Minimum Degree e cliques de eliminação cordal.

    Referência: Vandenberghe & Andersen (2015, Found. Trends Optim., doi:10.1561/2400000006).
    """
    dim = int(adj_bool.shape[0])
    adj_sets: list[set[int]] = [
        {int(j) for j in np.flatnonzero(adj_bool[i]) if int(j) != i} for i in range(dim)
    ]
    remaining = set(range(dim))
    ordering: list[int] = []
    elim_cliques: list[frozenset[int]] = []

    for _ in range(dim):
        v = min(remaining, key=lambda u: (len(adj_sets[u]), u))
        nbrs = adj_sets[v]
        ordering.append(v)
        elim_cliques.append(frozenset(nbrs | {v}))
        for u in nbrs:
            adj_u = adj_sets[u]
            adj_u.discard(v)
            adj_u.update(nbrs)
            adj_u.discard(u)
        adj_sets[v].clear()
        remaining.remove(v)

    return ordering, elim_cliques


def _chordal_clique_tree_and_merge(
    elim_cliques: Sequence[frozenset[int]],
) -> tuple[list[tuple[int, ...]], list[int]]:
    """Extrai cliques maximais, constrói árvore de cliques (MWST) e aplica clique-merging.

    Referências:
    - Vandenberghe & Andersen (2015, doi:10.1561/2400000006, Theorem 4.2)
    - Garstka, Cannon & Goulart (IFAC 2020, doi:10.1016/j.ifacol.2020.12.1255)
    """
    unique_cliques = sorted(set(elim_cliques), key=lambda c: (-len(c), sorted(c)))
    maximal: list[frozenset[int]] = []
    for c in unique_cliques:
        if not any(c <= m for m in maximal):
            maximal.append(c)

    if len(maximal) <= 1:
        return [tuple(sorted(maximal[0]))] if maximal else [], [-1] if maximal else []

    L = len(maximal)
    in_tree = [False] * L
    in_tree[0] = True
    parent_raw = [-1] * L
    topo_order = [0]

    for _ in range(L - 1):
        best_w = -1
        best_u = -1
        best_p = -1
        for u in range(L):
            if in_tree[u]:
                continue
            cu = maximal[u]
            for p in topo_order:
                w = len(cu & maximal[p])
                if w > best_w or (w == best_w and (u < best_u or (u == best_u and p < best_p))):
                    best_w = w
                    best_u = u
                    best_p = p
        in_tree[best_u] = True
        parent_raw[best_u] = best_p
        topo_order.append(best_u)

    old_to_new = {old: new for new, old in enumerate(topo_order)}
    cliques: list[set[int]] = [set(maximal[old]) for old in topo_order]
    parents: list[int] = [
        -1 if parent_raw[old] == -1 else old_to_new[parent_raw[old]] for old in topo_order
    ]
    alive = [True] * L

    # Clique-tree merging guloso (Garstka, Cannon & Goulart 2020):
    # funde (c, p) quando |C_c U C_p|^3 <= |C_c|^3 + |C_p|^3 ou sobreposição quase total.
    while True:
        best_gain: int | None = None
        best_c = -1
        for c_idx in range(1, L):
            if not alive[c_idx]:
                continue
            p = parents[c_idx]
            if p < 0 or not alive[p]:
                continue
            sz_c = len(cliques[c_idx])
            sz_p = len(cliques[p])
            union_sz = len(cliques[c_idx] | cliques[p])
            delta_cube = union_sz**3 - (sz_c**3 + sz_p**3)
            if delta_cube <= 0 or (union_sz - sz_p) <= 1 or (union_sz - sz_c) <= 1:
                if best_gain is None or delta_cube < best_gain:
                    best_gain = delta_cube
                    best_c = c_idx
        if best_c < 0:
            break
        p = parents[best_c]
        cliques[p] |= cliques[best_c]
        for k in range(L):
            if alive[k] and parents[k] == best_c:
                parents[k] = p
        alive[best_c] = False

    alive_indices = [k for k in range(L) if alive[k]]
    remap = {old: new for new, old in enumerate(alive_indices)}
    merged_cliques = [tuple(sorted(cliques[k])) for k in alive_indices]
    merged_parents = [-1 if parents[k] < 0 else remap[parents[k]] for k in alive_indices]
    return merged_cliques, merged_parents


def _chordal_psd_complete(
    dim: int,
    cliques: Sequence[tuple[int, ...]],
    parents: Sequence[int],
    clique_duals: Sequence[np.ndarray],
) -> np.ndarray:
    """Completação PSD exata de máxima entropia ao longo da árvore de cliques (sem linalg.inv).

    Dado Z_l >= 0 consistente nos separadores S_l = C_l cap C_{parent[l]}, reconstrói Z >= 0
    na dimensão original satisfazendo Z[C_l, C_l] = Z_l para todo l = 0..L-1 via complemento
    de Schur sequencial (Vandenberghe & Andersen 2015, Section 10.2 / Algorithm 10.1).
    """
    Z: np.ndarray = np.zeros((dim, dim), dtype=np.float64)
    if not cliques:
        return Z

    verts0 = np.asarray(cliques[0], dtype=np.intp)
    Z[np.ix_(verts0, verts0)] = _sym(clique_duals[0])
    included = set(cliques[0])

    for c in range(1, len(cliques)):
        C_c = cliques[c]
        Z_c = _sym(clique_duals[c])
        loc = {v: i for i, v in enumerate(C_c)}
        B = [v for v in C_c if v in included]
        C_new = [v for v in C_c if v not in included]
        if not C_new:
            continue
        A = sorted(included - set(B))

        C_arr = np.asarray(C_new, dtype=np.intp)
        C_loc = np.asarray([loc[v] for v in C_new], dtype=np.intp)
        Z[np.ix_(C_arr, C_arr)] = Z_c[np.ix_(C_loc, C_loc)]

        if B:
            B_arr = np.asarray(B, dtype=np.intp)
            B_loc = np.asarray([loc[v] for v in B], dtype=np.intp)
            Z_BC = Z_c[np.ix_(B_loc, C_loc)]
            Z[np.ix_(B_arr, C_arr)] = Z_BC
            Z[np.ix_(C_arr, B_arr)] = Z_BC.T

            if A:
                A_arr = np.asarray(A, dtype=np.intp)
                Z_AB = Z[np.ix_(A_arr, B_arr)]
                Z_BB = _sym(Z[np.ix_(B_arr, B_arr)])
                evals_b, evecs_b = scipy.linalg.eigh(Z_BB)
                lam_max_b = float(np.max(evals_b)) if evals_b.size > 0 else 0.0
                if lam_max_b > 1e-14:
                    tol_b = max(1e-12 * max(1.0, lam_max_b), 1e-14)
                    mask_b = evals_b > tol_b
                    if np.any(mask_b):
                        Q_b = evecs_b[:, mask_b]
                        inv_l = 1.0 / evals_b[mask_b]
                        Z_AC = (Z_AB @ Q_b) @ (inv_l[:, None] * (Q_b.T @ Z_BC))
                        Z[np.ix_(A_arr, C_arr)] = Z_AC
                        Z[np.ix_(C_arr, A_arr)] = Z_AC.T

        included.update(C_new)

    return _sym(Z)


@dataclass(frozen=True)
class _ChordalBlockMapping:
    """Mapa de reconstrução de um bloco PSD (decomposto em cliques cordais ou intacto)."""

    orig_dim: int
    is_chordal: bool
    sub_indices: tuple[int, ...]
    cliques: tuple[tuple[int, ...], ...]
    parents: tuple[int, ...]


@dataclass(frozen=True)
class _ChordalDecompositionPlan:
    """Plano de decomposição cordal exata por cliques maximais (Teorema de Agler/Grone)."""

    decomposed_blocks: list[_InternalConeBlock]
    c_aug: np.ndarray
    m_orig: int
    m_aug: int
    mappings: tuple[_ChordalBlockMapping, ...]
    decomposed_blocks_count: int
    original_max_dim: int
    clique_max_dim: int
    num_cliques: int
    aux_vars_added: int

    @property
    def summary(self) -> dict[str, int]:
        return {
            "decomposed_blocks": int(self.decomposed_blocks_count),
            "original_max_dim": int(self.original_max_dim),
            "clique_max_dim": int(self.clique_max_dim),
            "num_cliques": int(self.num_cliques),
            "aux_vars_added": int(self.aux_vars_added),
        }

    def reassemble_duals(self, sub_duals: Sequence[np.ndarray]) -> list[np.ndarray]:
        """Reconstrói matrizes duais Z_b na dimensão de entrada via completação PSD cordal."""
        assembled: list[np.ndarray] = []
        for mp in self.mappings:
            if not mp.is_chordal:
                assembled.append(_sym(sub_duals[mp.sub_indices[0]]))
            else:
                clique_zs = [sub_duals[idx] for idx in mp.sub_indices]
                assembled.append(
                    _chordal_psd_complete(mp.orig_dim, mp.cliques, mp.parents, clique_zs)
                )
        return assembled


def _chordal_clique_decompose_psd_blocks(
    blocks: Sequence[_InternalConeBlock],
    c_y: np.ndarray,
    m_y: int,
    *,
    enabled: bool = True,
    min_dim: int = 8,
    max_density: float = 0.55,
) -> _ChordalDecompositionPlan:
    """Decompõe blocos PSD conexos esparsos em cliques maximais cordais (equivalência exata).

    Formulação dual exata via Teorema de Agler/Grone:
    Para um bloco conexo S(y) = F_0 + sum_k y_k F_k >= 0 com grafo de esparsidade cordal
    C_0, ..., C_{L-1} em árvore de cliques, atribui cada entrada (p, q) à raiz l_root(p, q)
    e introduz variáveis escalares auxiliares de sobreposição v_{c, p, q} (com custo zero)
    somando +v no clique c e -v no clique pai parent[c], de modo que:
        sum_{l=0}^{L-1} E_{C_l}^T S_l(y, v) E_{C_l} == S(y)   identicamente.
    No dual, a estacionariedade em v impõe (Z_c)_{p,q} = (Z_{parent[c]})_{p,q} em todos os
    separadores, garantindo completação PSD exata Z >= 0 no bloco original.

    Referências:
    - Vandenberghe & Andersen (2015, doi:10.1561/2400000006)
    - Garstka, Cannon & Goulart (IFAC 2020, doi:10.1016/j.ifacol.2020.12.1255)
    """
    psd_dims = [b.dim for b in blocks if not b.is_ineq_slack]
    max_psd_dim = max(psd_dims) if psd_dims else 0

    if not enabled:
        mappings_noop = tuple(
            _ChordalBlockMapping(
                orig_dim=blk.dim,
                is_chordal=False,
                sub_indices=(idx,),
                cliques=(tuple(range(blk.dim)),),
                parents=(-1,),
            )
            for idx, blk in enumerate(blocks)
        )
        return _ChordalDecompositionPlan(
            decomposed_blocks=list(blocks),
            c_aug=c_y.copy(),
            m_orig=m_y,
            m_aug=m_y,
            mappings=mappings_noop,
            decomposed_blocks_count=0,
            original_max_dim=max_psd_dim,
            clique_max_dim=max_psd_dim,
            num_cliques=0,
            aux_vars_added=0,
        )

    out_blocks: list[_InternalConeBlock] = []
    mappings: list[_ChordalBlockMapping] = []
    next_var_idx = m_y
    decomposed_count = 0
    decomp_orig_max = 0
    decomp_clique_max = 0
    total_cliques = 0

    for blk in blocks:
        if blk.is_ineq_slack or blk.dim < min_dim:
            sub_idx = len(out_blocks)
            out_blocks.append(blk)
            mappings.append(
                _ChordalBlockMapping(
                    orig_dim=blk.dim,
                    is_chordal=False,
                    sub_indices=(sub_idx,),
                    cliques=(tuple(range(blk.dim)),),
                    parents=(-1,),
                )
            )
            continue

        dim = blk.dim
        adj = np.abs(blk.F0) > 0.0
        for fk in blk.F_terms.values():
            adj |= np.abs(fk) > 0.0
        adj |= adj.T
        np.fill_diagonal(adj, False)

        nnz_off = int(np.count_nonzero(adj))
        density = (nnz_off + dim) / float(dim * dim)
        if density >= max_density:
            sub_idx = len(out_blocks)
            out_blocks.append(blk)
            mappings.append(
                _ChordalBlockMapping(
                    orig_dim=dim,
                    is_chordal=False,
                    sub_indices=(sub_idx,),
                    cliques=(tuple(range(dim)),),
                    parents=(-1,),
                )
            )
            continue

        _, elim_cliques = _min_degree_ordering(adj)
        cliques, parents = _chordal_clique_tree_and_merge(elim_cliques)
        if len(cliques) < 2:
            sub_idx = len(out_blocks)
            out_blocks.append(blk)
            mappings.append(
                _ChordalBlockMapping(
                    orig_dim=dim,
                    is_chordal=False,
                    sub_indices=(sub_idx,),
                    cliques=(tuple(range(dim)),),
                    parents=(-1,),
                )
            )
            continue

        max_c_sz = max(len(c) for c in cliques)
        separators: list[tuple[int, ...]] = [()]
        num_aux_block = 0
        for c_idx in range(1, len(cliques)):
            p_idx = parents[c_idx]
            sep = tuple(sorted(set(cliques[c_idx]) & set(cliques[p_idx])))
            separators.append(sep)
            s_len = len(sep)
            num_aux_block += (s_len * (s_len + 1)) // 2

        if max_c_sz >= dim or num_aux_block > max(64, dim * 3):
            sub_idx = len(out_blocks)
            out_blocks.append(blk)
            mappings.append(
                _ChordalBlockMapping(
                    orig_dim=dim,
                    is_chordal=False,
                    sub_indices=(sub_idx,),
                    cliques=(tuple(range(dim)),),
                    parents=(-1,),
                )
            )
            continue

        # Decomposição cordal aprovada! Construir sub-blocos de clique e variáveis auxiliares
        L = len(cliques)
        clique_locs: list[dict[int, int]] = [{v: i for i, v in enumerate(c)} for c in cliques]

        # Para cada par (u, v) com u <= v presente no grafo cordal, encontrar a raiz l_root(u, v)
        # (menor índice de clique contendo ambos u e v, válido pela ordem topológica da árvore)
        pair_owner: dict[tuple[int, int], int] = {}
        for l_idx, c_verts in enumerate(cliques):
            n_c = len(c_verts)
            for a_i in range(n_c):
                u = c_verts[a_i]
                for b_i in range(a_i, n_c):
                    v = c_verts[b_i]
                    key = (u, v)
                    if key not in pair_owner:
                        pair_owner[key] = l_idx

        clique_F0: list[np.ndarray] = [
            np.zeros((len(c), len(c)), dtype=np.float64) for c in cliques
        ]
        clique_F_terms: list[dict[int, np.ndarray]] = [{} for _ in range(L)]

        # Atribuir entradas não-nulas de F0 à raiz l_root(u, v)
        nz_r0, nz_c0 = np.nonzero(blk.F0)
        for r_raw, c_raw in zip(nz_r0, nz_c0, strict=True):
            u, v = int(r_raw), int(c_raw)
            if u > v:
                continue
            val = float(blk.F0[u, v])
            if val == 0.0:
                continue
            owner = pair_owner[(u, v)]
            lu = clique_locs[owner][u]
            lv = clique_locs[owner][v]
            clique_F0[owner][lu, lv] = val
            if lu != lv:
                clique_F0[owner][lv, lu] = val

        # Atribuir entradas não-nulas de cada F_k à raiz l_root(u, v)
        for k_var, fk in blk.F_terms.items():
            nz_rk, nz_ck = np.nonzero(fk)
            for r_raw, c_raw in zip(nz_rk, nz_ck, strict=True):
                u, v = int(r_raw), int(c_raw)
                if u > v:
                    continue
                val = float(fk[u, v])
                if val == 0.0:
                    continue
                owner = pair_owner[(u, v)]
                terms_l = clique_F_terms[owner]
                mat_l = terms_l.get(k_var)
                if mat_l is None:
                    dim_l = len(cliques[owner])
                    mat_l = np.zeros((dim_l, dim_l), dtype=np.float64)
                    terms_l[k_var] = mat_l
                lu = clique_locs[owner][u]
                lv = clique_locs[owner][v]
                mat_l[lu, lv] = val
                if lu != lv:
                    mat_l[lv, lu] = val

        # Introduzir variáveis auxiliares de sobreposição ao longo das arestas (c_idx, p_idx)
        for c_idx in range(1, L):
            p_idx = parents[c_idx]
            sep = separators[c_idx]
            loc_c = clique_locs[c_idx]
            loc_p = clique_locs[p_idx]
            dim_c = len(cliques[c_idx])
            dim_p = len(cliques[p_idx])
            s_len = len(sep)
            for a_i in range(s_len):
                u = sep[a_i]
                for b_i in range(a_i, s_len):
                    v = sep[b_i]
                    aux_j = next_var_idx
                    next_var_idx += 1

                    mat_c: np.ndarray = np.zeros((dim_c, dim_c), dtype=np.float64)
                    lcu, lcv = loc_c[u], loc_c[v]
                    mat_c[lcu, lcv] = 1.0
                    if lcu != lcv:
                        mat_c[lcv, lcu] = 1.0
                    clique_F_terms[c_idx][aux_j] = mat_c

                    mat_p: np.ndarray = np.zeros((dim_p, dim_p), dtype=np.float64)
                    lpu, lpv = loc_p[u], loc_p[v]
                    mat_p[lpu, lpv] = -1.0
                    if lpu != lpv:
                        mat_p[lpv, lpu] = -1.0
                    clique_F_terms[p_idx][aux_j] = mat_p

        sub_indices: list[int] = []
        for l_idx, c_verts in enumerate(cliques):
            sub_idx = len(out_blocks)
            out_blocks.append(
                _InternalConeBlock(
                    name=f"{blk.name}__ch{l_idx}",
                    dim=len(c_verts),
                    F0=_sym(clique_F0[l_idx]),
                    F_terms=clique_F_terms[l_idx],
                    is_ineq_slack=blk.is_ineq_slack,
                    ineq_index=blk.ineq_index,
                    build_schur_index=False,
                )
            )
            sub_indices.append(sub_idx)

        mappings.append(
            _ChordalBlockMapping(
                orig_dim=dim,
                is_chordal=True,
                sub_indices=tuple(sub_indices),
                cliques=tuple(cliques),
                parents=tuple(parents),
            )
        )
        decomposed_count += 1
        decomp_orig_max = max(decomp_orig_max, dim)
        decomp_clique_max = max(decomp_clique_max, max_c_sz)
        total_cliques += L

    aux_added = next_var_idx - m_y
    if aux_added > 0:
        c_aug = np.concatenate([c_y, np.zeros((aux_added,), dtype=np.float64)])
    else:
        c_aug = c_y.copy()

    return _ChordalDecompositionPlan(
        decomposed_blocks=out_blocks,
        c_aug=c_aug,
        m_orig=m_y,
        m_aug=next_var_idx,
        mappings=tuple(mappings),
        decomposed_blocks_count=decomposed_count,
        original_max_dim=decomp_orig_max if decomposed_count > 0 else max_psd_dim,
        clique_max_dim=decomp_clique_max if decomposed_count > 0 else max_psd_dim,
        num_cliques=total_cliques,
        aux_vars_added=aux_added,
    )


def _ruiz_equilibrate_blocks(
    blocks: Sequence[_InternalConeBlock],
    c_y: np.ndarray,
    m_y: int,
    *,
    max_sweeps: int = 5,
    min_scale: float = 1e-4,
    max_scale: float = 1e4,
) -> tuple[list[_InternalConeBlock], np.ndarray, np.ndarray, np.ndarray]:
    """Equilibração de Ruiz multi-varredura com recorte (Clarabel §2.4 & §2.6).

    Executa até `max_sweeps` (padrão 5) varreduras equilibrando simultaneamente as normas
    de Frobenius dos blocos (`e_b`) e das colunas das variáveis de decisão (`d_j`), com
    fatores cumulativos recortados em `[min_scale, max_scale]` = `[1e-4, 1e4]`.

    Transformação exata:
        y = diag(d) y_tilde,   c_tilde = diag(d) c_y
        F_tilde_b(y_tilde) = e_b F_b(diag(d) y_tilde) >= 0
        Z_b = e_b Z_tilde_b    (preserva estacionariedade dual, gap e certificados de Farkas)

    Referências:
    - Goulart & Chen, 2024 (arXiv:2405.12762, Clarabel §2.4 & §2.6)
    - Garstka, Cannon & Goulart, IFAC 2020 (10.1016/j.ifacol.2020.12.1255)
    """
    n_blk = len(blocks)
    e: np.ndarray = np.ones((n_blk,), dtype=np.float64)
    d: np.ndarray = np.ones((m_y,), dtype=np.float64)

    if n_blk == 0:
        return list(blocks), c_y.copy(), e, d

    f0_norms = np.array([float(np.linalg.norm(b.F0, "fro")) for b in blocks], dtype=np.float64)
    M: np.ndarray = np.zeros((n_blk, m_y), dtype=np.float64)
    for b_idx, b in enumerate(blocks):
        for j, fj in b.F_terms.items():
            M[b_idx, j] = float(np.linalg.norm(fj, "fro"))

    for _ in range(max_sweeps):
        M_cur = (e[:, None] * M) * d[None, :]
        f0_cur = e * f0_norms

        if m_y > 0:
            row_norms = np.maximum(f0_cur, np.max(M_cur, axis=1))
            col_norms = np.max(M_cur, axis=0)
        else:
            row_norms = f0_cur
            col_norms = np.zeros((0,), dtype=np.float64)

        delta_e = np.where(row_norms > 1e-12, 1.0 / np.sqrt(np.maximum(row_norms, 1e-30)), 1.0)
        delta_d = np.where(col_norms > 1e-12, 1.0 / np.sqrt(np.maximum(col_norms, 1e-30)), 1.0)

        e_new = np.clip(e * delta_e, min_scale, max_scale)
        d_new = np.clip(d * delta_d, min_scale, max_scale)

        rel_e = float(np.max(np.abs(e_new / e - 1.0))) if n_blk > 0 else 0.0
        rel_d = float(np.max(np.abs(d_new / d - 1.0))) if m_y > 0 else 0.0
        e, d = e_new, d_new
        if max(rel_e, rel_d) < 1e-3:
            break

    scaled_blocks: list[_InternalConeBlock] = []
    for b_idx, b in enumerate(blocks):
        eb = float(e[b_idx])
        scaled_blocks.append(
            _InternalConeBlock(
                name=b.name,
                dim=b.dim,
                F0=b.F0 * eb,
                F_terms={j: fj * (eb * float(d[j])) for j, fj in b.F_terms.items()},
                is_ineq_slack=b.is_ineq_slack,
                ineq_index=b.ineq_index,
                build_schur_index=False,
            )
        )
    c_y_eq = d * c_y
    return scaled_blocks, c_y_eq, e, d


@dataclass(frozen=True)
class _SymbolicPreprocessPlan:
    """Plano de pré-processamento simbólico de colunas (eliminação de zeros e fusão de duplicatas)."""

    original_n_vars: int
    kept_vars: np.ndarray
    orig_to_red: dict[int, int]
    eliminated_zero_vars: tuple[int, ...]
    merged_duplicate_vars: tuple[tuple[int, int, float], ...]
    free_nonzero_cost_vars: tuple[tuple[int, float], ...]

    @property
    def reduced_n_vars(self) -> int:
        return int(self.kept_vars.size)

    @property
    def summary(self) -> dict[str, int]:
        return {
            "original_n_vars": int(self.original_n_vars),
            "reduced_n_vars": int(self.kept_vars.size),
            "eliminated_zero_vars": int(len(self.eliminated_zero_vars)),
            "merged_duplicate_vars": int(len(self.merged_duplicate_vars)),
            "free_nonzero_cost_vars": int(len(self.free_nonzero_cost_vars)),
        }

    def reconstruct_x(self, x_red: np.ndarray) -> np.ndarray:
        """Reconstrói vetor primal completo x na dimensão original (zeros em colunas eliminadas/fundidas)."""
        if self.kept_vars.size == self.original_n_vars and not self.merged_duplicate_vars:
            return np.asarray(x_red, dtype=np.float64).copy()
        x_full: np.ndarray = np.zeros((self.original_n_vars,), dtype=np.float64)
        if self.kept_vars.size > 0:
            x_full[self.kept_vars] = x_red
        return x_full

    def map_warm_start(self, x_ws_orig: np.ndarray) -> np.ndarray:
        """Projeta warm_start_x original para variáveis reduzidas preservando x_k1 + alpha * x_k2."""
        if self.kept_vars.size == 0:
            return np.zeros((0,), dtype=np.float64)
        x_ws_red = np.asarray(x_ws_orig[self.kept_vars], dtype=np.float64).copy()
        for orig_k, rep_red_idx, alpha in self.merged_duplicate_vars:
            x_ws_red[rep_red_idx] += alpha * float(x_ws_orig[orig_k])
        return x_ws_red

    def free_recession_direction(self) -> np.ndarray:
        """Constrói direção recessiva unitária a partir de variáveis livres com custo não-nulo."""
        d_free: np.ndarray = np.zeros((self.original_n_vars,), dtype=np.float64)
        for orig_k, ck in self.free_nonzero_cost_vars:
            d_free[orig_k] = -ck
        nrm = float(np.linalg.norm(d_free))
        if nrm > 0.0:
            d_free /= nrm
        return d_free


def _preprocess_symbolic_columns(problem: CanonicalSDPProblem) -> _SymbolicPreprocessPlan:
    """Detecta e elimina colunas nulas e colunas colineares/duplicadas em O(nnz_total) via hash esparso.

    - Coluna nula (`F_{b,k} == 0`, `H[:,k] == 0`, `E[:,k] == 0`):
      - Se `c_k == 0`: eliminada (`x_k = 0.0` na reconstrução).
      - Se `c_k != 0`: registrada em `free_nonzero_cost_vars` para certificação exata de
        ilimitabilidade (caso primal factível) ou infactibilidade primal (Farkas).
    - Colunas colineares (`F_{b,k2} == alpha * F_{b,k1}`, `H[:,k2] == alpha * H[:,k1]`,
      `E[:,k2] == alpha * E[:,k1]`, `c[k2] == alpha * c[k1]` com `alpha != 0`):
      fundidas em `x_{k1}_tilde = x_{k1} + alpha * x_{k2}` (reconstrução `x_{k1} = x_{k1}_tilde`,
      `x_{k2} = 0`), preservando primalidade e dualidade exatas sem comparações densas O(m^2).
    """
    n_vars = problem.n_vars
    c_vec = problem.c
    col_keys: list[list[int]] = [[] for _ in range(n_vars)]
    col_vals: list[list[float]] = [[] for _ in range(n_vars)]

    # 1. Coletar entradas não-nulas dos blocos PSD em ordem canônica (section=0)
    for b_idx, blk in enumerate(problem.blocks):
        dim = blk.dim
        b_shift = int(b_idx) << 32
        for k, fk in blk.F_terms.items():
            fk_sym = 0.5 * (fk + fk.T)
            nz_r, nz_c = np.nonzero(np.abs(fk_sym) > 1e-15)
            if nz_r.size == 0:
                continue
            flat_idx = nz_r.astype(np.int64) * dim + nz_c.astype(np.int64)
            vals = fk_sym[nz_r, nz_c]
            ck_list = col_keys[k]
            cv_list = col_vals[k]
            for f_i, v_i in zip(flat_idx.tolist(), vals.tolist()):
                ck_list.append(b_shift | int(f_i))
                cv_list.append(float(v_i))

    # 2. Coletar entradas não-nulas de H (desigualdades lineares, section=1)
    if problem.n_ineq > 0:
        sec_h = 1 << 48
        nz_r, nz_c = np.nonzero(np.abs(problem.H) > 1e-15)
        if nz_r.size > 0:
            vals_h = problem.H[nz_r, nz_c]
            for r_i, c_i, v_i in zip(nz_r.tolist(), nz_c.tolist(), vals_h.tolist()):
                col_keys[c_i].append(sec_h | int(r_i))
                col_vals[c_i].append(float(v_i))

    # 3. Coletar entradas não-nulas de E (igualdades lineares, section=2)
    if problem.n_eq > 0:
        sec_e = 2 << 48
        nz_r, nz_c = np.nonzero(np.abs(problem.E) > 1e-15)
        if nz_r.size > 0:
            vals_e = problem.E[nz_r, nz_c]
            for r_i, c_i, v_i in zip(nz_r.tolist(), nz_c.tolist(), vals_e.tolist()):
                col_keys[c_i].append(sec_e | int(r_i))
                col_vals[c_i].append(float(v_i))

    kept_vars: list[int] = []
    eliminated_zero_vars: list[int] = []
    merged_duplicate_vars: list[tuple[int, int, float]] = []
    free_nonzero_cost_vars: list[tuple[int, float]] = []

    # Buckets de hash esparso: hash_key -> lista de (rep_red_idx, rep_orig_k, rep_keys, rep_vals, rep_pivot)
    buckets: dict[
        tuple[int, bytes, bytes], list[tuple[int, int, np.ndarray, np.ndarray, float]]
    ] = {}

    for k in range(n_vars):
        ck_list = col_keys[k]
        if not ck_list:
            ck_val = float(c_vec[k])
            if abs(ck_val) <= 1e-15:
                eliminated_zero_vars.append(k)
            else:
                free_nonzero_cost_vars.append((k, ck_val))
            continue

        keys_arr = np.asarray(ck_list, dtype=np.int64)
        vals_arr = np.asarray(col_vals[k], dtype=np.float64)
        pivot_pos = int(np.argmax(np.abs(vals_arr)))
        pivot = float(vals_arr[pivot_pos])
        norm_vals = vals_arr / pivot
        h_key = (int(keys_arr.size), keys_arr.tobytes(), np.round(norm_vals, 9).tobytes())

        matched = False
        cand_list = buckets.get(h_key)
        if cand_list is not None:
            ck_val = float(c_vec[k])
            v_scale = max(1.0, float(np.max(np.abs(vals_arr))))
            for rep_red_idx, rep_orig_k, rep_keys, rep_vals, rep_pivot in cand_list:
                if not np.array_equal(keys_arr, rep_keys):
                    continue
                alpha = pivot / rep_pivot
                if not math.isfinite(alpha) or alpha == 0.0:
                    continue
                if float(np.max(np.abs(vals_arr - alpha * rep_vals))) > 1e-12 * v_scale:
                    continue
                c_rep = float(c_vec[rep_orig_k])
                c_scale_pair = max(1.0, abs(ck_val), abs(alpha * c_rep))
                if abs(ck_val - alpha * c_rep) > 1e-12 * c_scale_pair:
                    continue
                merged_duplicate_vars.append((k, rep_red_idx, float(alpha)))
                matched = True
                break

        if not matched:
            rep_red_idx = len(kept_vars)
            kept_vars.append(k)
            entry = (rep_red_idx, k, keys_arr, vals_arr, pivot)
            if cand_list is None:
                buckets[h_key] = [entry]
            else:
                cand_list.append(entry)

    kept_arr = np.asarray(kept_vars, dtype=np.intp)
    orig_to_red = {orig_k: red_i for red_i, orig_k in enumerate(kept_vars)}
    return _SymbolicPreprocessPlan(
        original_n_vars=n_vars,
        kept_vars=kept_arr,
        orig_to_red=orig_to_red,
        eliminated_zero_vars=tuple(eliminated_zero_vars),
        merged_duplicate_vars=tuple(merged_duplicate_vars),
        free_nonzero_cost_vars=tuple(free_nonzero_cost_vars),
    )
