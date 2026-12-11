"""Construção numérica dos vértices de perturbação: DMVT e gradiente acoplado."""

from __future__ import annotations

import itertools
import math
from typing import Callable, Mapping, Sequence

import numpy as np
from scipy import linalg as scipy_linalg
from scipy.optimize import minimize, minimize_scalar
from scipy.stats import qmc

from control_lab.diagnostics import ValidationError

from ._ts_observer_basis import _finite_interval, _is_zero_expr
from ._ts_observer_validation import _readonly_float64
from .symbolic_qlpv import (
    ParsedExpression,
    evaluate_scalar,
    evaluate_vectorized,
    find_global_extrema,
)


def _generate_sector_vertices(
    j_min: np.ndarray,
    j_max: np.ndarray,
    *,
    name_prefix: str,
    max_sector_vertices: int,
) -> tuple[np.ndarray, ...]:
    if np.any(j_min > j_max):
        bad_idx = np.argwhere(j_min > j_max)[0]
        i, j = int(bad_idx[0]), int(bad_idx[1])
        raise ValidationError(
            message=(
                f"{name_prefix}_min[{i}, {j}] = {j_min[i, j]} excede "
                f"{name_prefix}_max[{i}, {j}] = {j_max[i, j]}."
            ),
            parameters={
                "row": i,
                "col": j,
                "j_min": float(j_min[i, j]),
                "j_max": float(j_max[i, j]),
            },
        )

    varying_mask = j_min != j_max
    varying_coords = np.argwhere(varying_mask)
    n_varying = int(varying_coords.shape[0])

    if n_varying == 0:
        return (_readonly_float64(j_min),)

    n_vertices = 1 << n_varying
    if n_vertices > max_sector_vertices:
        raise ValidationError(
            message=(
                f"Número de vértices setoriais DMVT ({n_vertices}) excede o limite max_sector_vertices={max_sector_vertices}."
            ),
            parameters={
                "n_varying": n_varying,
                "n_vertices": n_vertices,
                "max_sector_vertices": max_sector_vertices,
            },
        )

    base = np.array(j_min, dtype=np.float64, copy=True)
    vertices: list[np.ndarray] = []
    coord_pairs = [(int(r), int(c)) for r, c in varying_coords]
    for bits in itertools.product((0, 1), repeat=n_varying):
        mat = base.copy()
        for bit, (r, c) in zip(bits, coord_pairs):
            if bit == 1:
                mat[r, c] = j_max[r, c]
        mat.setflags(write=False)
        vertices.append(mat)
    return tuple(vertices)


def _safe_derivative_extrema(
    func_expr: ParsedExpression,
    deriv_expr: ParsedExpression,
    var_name: str,
    domain_bounds: Mapping[str, tuple[float, float]],
    *,
    n_sample_points: int,
) -> tuple[float, float, bool]:
    """Return interval evidence when available, otherwise numerical evidence only."""
    if not deriv_expr.active_variables:
        cval = evaluate_scalar(deriv_expr, {})
        return cval, cval, True
    interval = _finite_interval(deriv_expr, domain_bounds)
    if interval is not None:
        return interval[0], interval[1], True

    bounds_seq = {k: [v[0], v[1]] for k, v in domain_bounds.items()}
    sobol_n = max(2048, n_sample_points * 8)
    try:
        ext = find_global_extrema(deriv_expr, bounds_seq, sobol_samples=sobol_n)
        return (float(ext["computed_min"]), float(ext["computed_max"]), False)
    except ValidationError:
        # Fallback interior caso a derivada tenha singularidade exatamente na fronteira (ex.: sqrt(x) em x=0)
        shrunk_bounds: dict[str, list[float]] = {}
        for k, (lo, hi) in domain_bounds.items():
            eps_b = 1e-7 * max(1.0, hi - lo) if hi > lo else 0.0
            shrunk_bounds[k] = [lo + eps_b, hi - eps_b] if hi - lo > 4.0 * eps_b else [lo, hi]
        try:
            ext2 = find_global_extrema(deriv_expr, shrunk_bounds, sobol_samples=sobol_n)
            return (float(ext2["computed_min"]), float(ext2["computed_max"]), False)
        except ValidationError:
            # Diferenças finitas centrais vetorizadas no interior
            act = [v for v in func_expr.active_variables if v in domain_bounds]
            if var_name not in act:
                return (0.0, 0.0, False)
            d = len(act)
            lo_a = np.array([domain_bounds[v][0] for v in act], dtype=np.float64)
            hi_a = np.array([domain_bounds[v][1] for v in act], dtype=np.float64)
            v_idx = act.index(var_name)
            span_v = float(hi_a[v_idx] - lo_a[v_idx])
            if span_v <= 1e-14:
                return (0.0, 0.0, False)
            h_fd = max(1e-7, 1e-6 * span_v)
            sampler = qmc.Sobol(d=d, scramble=True, seed=42)
            pts = lo_a + (0.001 + 0.998 * sampler.random_base2(m=10)) * (hi_a - lo_a)
            pts_p = pts.copy()
            pts_m = pts.copy()
            pts_p[:, v_idx] = np.minimum(hi_a[v_idx], pts[:, v_idx] + h_fd)
            pts_m[:, v_idx] = np.maximum(lo_a[v_idx], pts[:, v_idx] - h_fd)
            denom = np.maximum(1e-14, pts_p[:, v_idx] - pts_m[:, v_idx])
            fp = evaluate_vectorized(func_expr, {act[i]: pts_p[:, i] for i in range(d)})
            fm = evaluate_vectorized(func_expr, {act[i]: pts_m[:, i] for i in range(d)})
            df_vals = (fp - fm) / denom
            return (float(np.min(df_vals)), float(np.max(df_vals)), False)


def _canonicalize_svd_modes(vt_rows: np.ndarray) -> np.ndarray:
    """Fixa determinismo de sinal em cada linha de `Vt` (maior entrada em módulo torna-se positiva)."""
    modes = np.array(vt_rows, dtype=np.float64, copy=True)
    for q in range(modes.shape[0]):
        row = modes[q]
        idx_max = int(np.argmax(np.abs(row)))
        if row[idx_max] < 0.0:
            modes[q] = -row
    return modes


def _svd_coupled_vertices_from_samples(
    G_samples: np.ndarray,
    *,
    n_states: int,
    n_outputs: int,
    zero_cols: Sequence[int],
    max_sector_vertices: int,
    polish_fn: Callable[[np.ndarray, np.ndarray, np.ndarray], tuple[np.ndarray, np.ndarray]]
    | None = None,
) -> tuple[tuple[np.ndarray, ...], tuple[np.ndarray, ...]]:
    """Extrai acoplamento direcional via SVD centrada sobre amostras `G_samples` de shape `(N, n+p, n)`."""
    n_rows = n_states + n_outputs
    n_pts = G_samples.shape[0]
    G_flat = G_samples.reshape(n_pts, n_rows * n_states)

    if zero_cols:
        G_masked = G_samples.copy()
        for zc in zero_cols:
            G_masked[:, :, zc] = 0.0
        G_flat = G_masked.reshape(n_pts, n_rows * n_states)

    G0_flat = np.mean(G_flat, axis=0)
    Dev = G_flat - G0_flat[None, :]

    max_dev = float(np.max(np.abs(Dev)))
    if max_dev <= 1e-13:
        G0 = G0_flat.reshape(n_rows, n_states)
        G0[np.abs(G0) <= 1e-15] = 0.0
        return (
            (_readonly_float64(G0[:n_states, :]),),
            (_readonly_float64(G0[n_states:, :]),),
        )

    _, s_vals, vt = scipy_linalg.svd(Dev, full_matrices=False)
    s_arr = np.asarray(s_vals, dtype=np.float64)
    thresh = 1e-9 * max(1.0, float(s_arr[0]))
    d_eff = int(np.sum(s_arr > thresh))

    if d_eff == 0:
        G0 = G0_flat.reshape(n_rows, n_states)
        G0[np.abs(G0) <= 1e-15] = 0.0
        return (
            (_readonly_float64(G0[:n_states, :]),),
            (_readonly_float64(G0[n_states:, :]),),
        )

    n_vertices = 1 << d_eff
    if n_vertices > max_sector_vertices:
        raise ValidationError(
            message=(
                f"Número de vértices acoplados da fatoração de gradiente ({n_vertices}, d_eff={d_eff}) "
                f"excede max_sector_vertices={max_sector_vertices}."
            ),
            parameters={
                "d_eff": d_eff,
                "n_vertices": n_vertices,
                "max_sector_vertices": max_sector_vertices,
            },
        )

    modes = _canonicalize_svd_modes(np.asarray(vt[:d_eff], dtype=np.float64))
    Z_samples = Dev @ modes.T  # (n_pts, d_eff)
    z_min = np.min(Z_samples, axis=0)
    z_max = np.max(Z_samples, axis=0)

    if polish_fn is not None:
        z_min_pol, z_max_pol = polish_fn(G0_flat, modes, Z_samples)
        z_min = np.minimum(z_min, z_min_pol)
        z_max = np.maximum(z_max, z_max_pol)

    da_verts: list[np.ndarray] = []
    dc_verts: list[np.ndarray] = []
    for bits in itertools.product((0, 1), repeat=d_eff):
        z_corner = np.array(
            [z_min[q] if bits[q] == 0 else z_max[q] for q in range(d_eff)], dtype=np.float64
        )
        G_vert = (G0_flat + z_corner @ modes).reshape(n_rows, n_states)
        for zc in zero_cols:
            G_vert[:, zc] = 0.0
        G_vert[np.abs(G_vert) <= 1e-15] = 0.0
        da_verts.append(_readonly_float64(G_vert[:n_states, :]))
        dc_verts.append(_readonly_float64(G_vert[n_states:, :]))

    return tuple(da_verts), tuple(dc_verts)


def _compute_symbolic_gradient_factorization_vertices(
    *,
    phi_expr: Sequence[ParsedExpression],
    psi_expr: Sequence[ParsedExpression],
    dphi_table: dict[tuple[int, int], ParsedExpression],
    dpsi_table: dict[tuple[int, int], ParsedExpression],
    state_var_names: Sequence[str],
    state_bounds: Mapping[str, tuple[float, float]],
    external_bounds: Mapping[str, tuple[float, float]],
    diff_cols: Sequence[int],
    zero_cols: Sequence[int],
    max_sector_vertices: int,
    n_sample_points: int,
) -> tuple[tuple[np.ndarray, ...], tuple[np.ndarray, ...]]:
    """Constrói G(x, x_tilde) telescópico coordenada a coordenada e extrai 2^{d_eff} vértices acoplados."""
    n_states = len(phi_expr)
    n_outputs = len(psi_expr)
    n_rows = n_states + n_outputs
    all_F = list(phi_expr) + list(psi_expr)

    # Atalho rápido se phi e psi forem identicamente nulos nas colunas diff_cols
    all_derivs_zero = all(
        _is_zero_expr(dphi_table[(a, b)]) for a in range(n_states) for b in diff_cols
    ) and all(_is_zero_expr(dpsi_table[(g, b)]) for g in range(n_outputs) for b in diff_cols)
    if all_derivs_zero:
        return (
            (_readonly_float64(np.zeros((n_states, n_states), dtype=np.float64)),),
            (_readonly_float64(np.zeros((n_outputs, n_states), dtype=np.float64)),),
        )

    ext_names = list(external_bounds.keys())
    n_ext = len(ext_names)
    lo_x = np.array([state_bounds[v][0] for v in state_var_names], dtype=np.float64)
    hi_x = np.array([state_bounds[v][1] for v in state_var_names], dtype=np.float64)
    lo_e = (
        np.array([external_bounds[v][0] for v in ext_names], dtype=np.float64)
        if n_ext > 0
        else np.zeros(0)
    )
    hi_e = (
        np.array([external_bounds[v][1] for v in ext_names], dtype=np.float64)
        if n_ext > 0
        else np.zeros(0)
    )

    def _eval_F_batch(x_mat: np.ndarray, e_mat: np.ndarray) -> np.ndarray:
        n_p = x_mat.shape[0]
        env_v: dict[str, np.ndarray] = {state_var_names[i]: x_mat[:, i] for i in range(n_states)}
        for k_e in range(n_ext):
            env_v[ext_names[k_e]] = e_mat[:, k_e]
        out = np.empty((n_p, n_rows), dtype=np.float64)
        for r_i, pe in enumerate(all_F):
            if _is_zero_expr(pe):
                out[:, r_i] = 0.0
            else:
                out[:, r_i] = np.broadcast_to(evaluate_vectorized(pe, env_v), (n_p,))
        return out

    def _eval_dF_col_batch(beta: int, x_mat: np.ndarray, e_mat: np.ndarray) -> np.ndarray:
        n_p = x_mat.shape[0]
        if n_p == 0:
            return np.empty((0, n_rows), dtype=np.float64)
        env_v: dict[str, np.ndarray] = {state_var_names[i]: x_mat[:, i] for i in range(n_states)}
        for k_e in range(n_ext):
            env_v[ext_names[k_e]] = e_mat[:, k_e]
        out = np.empty((n_p, n_rows), dtype=np.float64)
        for a in range(n_states):
            pe = dphi_table[(a, beta)]
            if _is_zero_expr(pe):
                out[:, a] = 0.0
            else:
                out[:, a] = np.broadcast_to(evaluate_vectorized(pe, env_v), (n_p,))
        for g in range(n_outputs):
            pe = dpsi_table[(g, beta)]
            if _is_zero_expr(pe):
                out[:, n_states + g] = 0.0
            else:
                out[:, n_states + g] = np.broadcast_to(evaluate_vectorized(pe, env_v), (n_p,))
        return out

    def _eval_G_batch(x_mat: np.ndarray, xt_mat: np.ndarray, e_mat: np.ndarray) -> np.ndarray:
        n_p = x_mat.shape[0]
        G = np.zeros((n_p, n_rows, n_states), dtype=np.float64)
        v_prev = x_mat.copy()
        for b_col in diff_cols:
            v_prev[:, b_col] = xt_mat[:, b_col]
        F_prev = _eval_F_batch(v_prev, e_mat)

        for b_col in diff_cols:
            v_next = v_prev.copy()
            v_next[:, b_col] = x_mat[:, b_col]
            F_next = _eval_F_batch(v_next, e_mat)
            delta = x_mat[:, b_col] - v_prev[:, b_col]
            far = np.abs(delta) > 1e-6
            if np.any(far):
                G[far, :, b_col] = (F_next[far] - F_prev[far]) / delta[far, None]
            near = ~far
            if np.any(near):
                v_mid = 0.5 * (v_prev[near] + v_next[near])
                e_sub = e_mat[near]
                d_lo = _eval_dF_col_batch(b_col, v_prev[near], e_sub)
                d_mid = _eval_dF_col_batch(b_col, v_mid, e_sub)
                d_hi = _eval_dF_col_batch(b_col, v_next[near], e_sub)
                G[near, :, b_col] = (d_lo + 4.0 * d_mid + d_hi) / 6.0
            v_prev = v_next
            F_prev = F_next
        return G

    # 1. Amostras diagonais (x = x_tilde, onde residem os extremos jacobianos pelo TVM)
    d_diag = n_states + n_ext
    lo_diag = np.concatenate([lo_x, lo_e])
    hi_diag = np.concatenate([hi_x, hi_e])
    diag_blocks: list[np.ndarray] = []
    if d_diag <= 8:
        diag_blocks.append(
            np.array(
                list(itertools.product(*zip(lo_diag.tolist(), hi_diag.tolist()))), dtype=np.float64
            )
        )
    diag_blocks.append((0.5 * (lo_diag + hi_diag))[None, :])
    diag_blocks.append(np.clip(np.zeros(d_diag, dtype=np.float64), lo_diag, hi_diag)[None, :])
    m_pow = max(6, int(math.ceil(math.log2(max(64, n_sample_points)))))
    sampler_diag = qmc.Sobol(d=max(1, d_diag), scramble=True, seed=20260412)
    u_diag = sampler_diag.random_base2(m=m_pow)[:n_sample_points]
    diag_blocks.append(lo_diag + u_diag * (hi_diag - lo_diag))
    W_diag = np.vstack(diag_blocks)
    n_diag = W_diag.shape[0]

    # 2. Amostras fora da diagonal (pares independentes nas coordenadas diff_cols)
    k_u = len(diff_cols)
    d_pair = n_states + n_ext + k_u
    lo_u = lo_x[list(diff_cols)]
    hi_u = hi_x[list(diff_cols)]
    lo_pair = np.concatenate([lo_x, lo_e, lo_u])
    hi_pair = np.concatenate([hi_x, hi_e, hi_u])
    pair_blocks: list[np.ndarray] = []
    if d_pair <= 8:
        pair_blocks.append(
            np.array(
                list(itertools.product(*zip(lo_pair.tolist(), hi_pair.tolist()))), dtype=np.float64
            )
        )
    sampler_pair = qmc.Sobol(d=max(1, d_pair), scramble=True, seed=20260413)
    u_pair = sampler_pair.random_base2(m=m_pow)[:n_sample_points]
    pair_blocks.append(lo_pair + u_pair * (hi_pair - lo_pair))
    W_pair = np.vstack(pair_blocks)

    # Monta lote unificado (x_all, xt_all, e_all)
    x_diag = W_diag[:, :n_states]
    e_diag = W_diag[:, n_states : n_states + n_ext]
    xt_diag = x_diag.copy()

    x_off = W_pair[:, :n_states]
    e_off = W_pair[:, n_states : n_states + n_ext]
    xt_off = x_off.copy()
    for idx_u, b_col in enumerate(diff_cols):
        xt_off[:, b_col] = W_pair[:, n_states + n_ext + idx_u]

    x_all = np.vstack([x_diag, x_off])
    xt_all = np.vstack([xt_diag, xt_off])
    e_all = np.vstack([e_diag, e_off])

    G_samples = _eval_G_batch(x_all, xt_all, e_all)

    def _polish_zeta_bounds(
        G0_flat: np.ndarray,
        modes: np.ndarray,
        Z_samples: np.ndarray,
    ) -> tuple[np.ndarray, np.ndarray]:
        d_eff_loc = modes.shape[0]
        z_lo_out = np.min(Z_samples, axis=0).copy()
        z_hi_out = np.max(Z_samples, axis=0).copy()

        # Identifica variáveis realmente ativas nas derivadas para polimento rápido e exato
        active_var_set: set[str] = set()
        for b_col in diff_cols:
            for a in range(n_states):
                active_var_set.update(dphi_table[(a, b_col)].active_variables)
            for g in range(n_outputs):
                active_var_set.update(dpsi_table[(g, b_col)].active_variables)

        diag_var_names = list(state_var_names) + ext_names
        act_diag_idx = [
            i
            for i, nm in enumerate(diag_var_names)
            if nm in active_var_set and hi_diag[i] > lo_diag[i]
        ]
        if not act_diag_idx:
            return z_lo_out, z_hi_out

        mid_diag = 0.5 * (lo_diag + hi_diag)
        Z_diag = Z_samples[:n_diag]
        Z_off = Z_samples[n_diag:]

        for q in range(d_eff_loc):
            m_q = modes[q]

            if len(act_diag_idx) == 1:
                idx_1d = act_diag_idx[0]
                b0, b1 = float(lo_diag[idx_1d]), float(hi_diag[idx_1d])

                def _eval_1d(val_s: float, sign: float) -> float:
                    w_v = mid_diag.copy()
                    w_v[idx_1d] = float(np.clip(val_s, b0, b1))
                    xv = w_v[:n_states][None, :]
                    ev = w_v[n_states:][None, :]
                    gv = _eval_G_batch(xv, xv, ev).reshape(-1)
                    return sign * float(np.dot(gv - G0_flat, m_q))

                grid_1d = np.linspace(b0, b1, 65)
                for sgn, best_ref in ((1.0, z_lo_out), (-1.0, z_hi_out)):
                    vals_1d = np.array([_eval_1d(float(gv), sgn) for gv in grid_1d])
                    top_k = np.argsort(vals_1d)[:4]
                    win = (b1 - b0) / 32.0
                    for tk in top_k:
                        c0 = float(grid_1d[tk])
                        res_1d = minimize_scalar(
                            _eval_1d,
                            bounds=(max(b0, c0 - win), min(b1, c0 + win)),
                            args=(sgn,),
                            method="bounded",
                            options={"xatol": 1e-13},
                        )
                        val_pol = _eval_1d(float(res_1d.x), 1.0)
                        if sgn > 0.0 and val_pol < best_ref[q]:
                            best_ref[q] = val_pol
                        elif sgn < 0.0 and val_pol > best_ref[q]:
                            best_ref[q] = val_pol
            else:
                sub_bounds = [(float(lo_diag[i]), float(hi_diag[i])) for i in act_diag_idx]

                def _obj_diag(sub_v: np.ndarray, sign: float) -> float:
                    w_v = mid_diag.copy()
                    for k_sub, full_i in enumerate(act_diag_idx):
                        w_v[full_i] = float(np.clip(sub_v[k_sub], lo_diag[full_i], hi_diag[full_i]))
                    xv = w_v[:n_states][None, :]
                    ev = w_v[n_states:][None, :]
                    gv = _eval_G_batch(xv, xv, ev).reshape(-1)
                    return sign * float(np.dot(gv - G0_flat, m_q))

                min_idx_d = np.argsort(Z_diag[:, q])[:4]
                max_idx_d = np.argsort(-Z_diag[:, q])[:4]
                for sgn, cand_indices in ((1.0, min_idx_d), (-1.0, max_idx_d)):
                    for ci in cand_indices:
                        x0_sub = W_diag[int(ci), act_diag_idx]
                        res_d = minimize(
                            _obj_diag,
                            x0=x0_sub,
                            args=(sgn,),
                            method="L-BFGS-B",
                            bounds=sub_bounds,
                            options={"ftol": 1e-14, "gtol": 1e-11, "maxiter": 80},
                        )
                        f_pol = _obj_diag(np.asarray(res_d.x, dtype=np.float64), 1.0)
                        if sgn > 0.0 and f_pol < z_lo_out[q]:
                            z_lo_out[q] = f_pol
                        elif sgn < 0.0 and f_pol > z_hi_out[q]:
                            z_hi_out[q] = f_pol

            # Polimento adicional sobre o espaço de pares (x, x_tilde) se houver > 1 coluna não medida
            if k_u > 1 and Z_off.shape[0] > 0:
                pair_bounds = [(float(lo_pair[i]), float(hi_pair[i])) for i in range(d_pair)]

                def _obj_pair(w_p: np.ndarray, sign: float) -> float:
                    wc = np.clip(w_p, lo_pair, hi_pair)
                    xv = wc[:n_states][None, :]
                    ev = wc[n_states : n_states + n_ext][None, :]
                    xtv = xv.copy()
                    for idx_u, b_col in enumerate(diff_cols):
                        xtv[0, b_col] = wc[n_states + n_ext + idx_u]
                    gv = _eval_G_batch(xv, xtv, ev).reshape(-1)
                    return sign * float(np.dot(gv - G0_flat, m_q))

                for sgn, cand_p in (
                    (1.0, np.argsort(Z_off[:, q])[:3]),
                    (-1.0, np.argsort(-Z_off[:, q])[:3]),
                ):
                    for ci in cand_p:
                        res_p = minimize(
                            _obj_pair,
                            x0=W_pair[int(ci)],
                            args=(sgn,),
                            method="L-BFGS-B",
                            bounds=pair_bounds,
                            options={"ftol": 1e-14, "gtol": 1e-11, "maxiter": 60},
                        )
                        f_pol = _obj_pair(np.asarray(res_p.x, dtype=np.float64), 1.0)
                        if sgn > 0.0 and f_pol < z_lo_out[q]:
                            z_lo_out[q] = f_pol
                        elif sgn < 0.0 and f_pol > z_hi_out[q]:
                            z_hi_out[q] = f_pol

        return z_lo_out, z_hi_out

    return _svd_coupled_vertices_from_samples(
        G_samples,
        n_states=n_states,
        n_outputs=n_outputs,
        zero_cols=zero_cols,
        max_sector_vertices=max_sector_vertices,
        polish_fn=_polish_zeta_bounds,
    )
