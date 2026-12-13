"""Continuous-time, full-order H-infinity output feedback at a fixed level.

Scherer, Gahinet & Chilali, IEEE TAC (1997), DOI 10.1109/9.599969.
The SDP is solved in normalized performance coordinates using the native
backend. Recovery and verification never depend on the reported SDP objective.
"""

from __future__ import annotations

import math
from typing import Any, Sequence

import numpy as np

from control_lab.core.models import StateSpace
from control_lab.core.tensors import tensor_to_array
from control_lab.diagnostics import NumericalInconclusiveError, ResourceLimitError, ValidationError
from control_lab.optimization.backends.solve import solve
from control_lab.optimization.modeling.canonical import CanonicalSDPProblem, compile
from control_lab.optimization.modeling.dsl import bmat, sdpvar, trace

from .certified_interconnection import MatrixBound, block, closeloop, hstack, vstack

GP_KEYS = ("A", "B1", "B2", "C1", "C2", "D11", "D12", "D21", "D22")
EXACT = MatrixBound.exact


def _build_sdp(p: dict[str, Any], margin: float) -> CanonicalSDPProblem:
    a, b1, b2, c1, c2, d11, d12, d21, _ = (p[key] for key in GP_KEYS)
    # Performance output has been divided by gamma, so the two diagonal
    # performance blocks are -I. D22 was removed from the measured signal.
    n, nw, nu, nz, ny = (p[key] for key in ("n_states", "n_w", "n_u", "n_z", "n_y"))
    size = 2 * n + nw + nz
    n_vars = n * (2 * n + 1 + ny + nu) + nu * ny
    # The canonical kernel has its own independent resource limits; guard the
    # dense affine compiler before allocating a matrix per scalar variable.
    if n_vars > 1792 or size > 96 or n_vars * size**2 > 3_500_000:
        raise ResourceLimitError(
            "Planta aumentada acima do envelope da síntese H∞ LMI no navegador.",
            parameters={"augmented_states": n, "variables": n_vars, "block_size": size},
        )
    dh = sdpvar((nu, ny), name="Dh")
    dwz = d11 + d12 @ dh @ d21
    if n == 0:
        brl = bmat([[-np.eye(nw), dwz.T], [dwz, -np.eye(nz)]])
        return compile(constraints=[brl <= -margin * np.eye(size)], name="static_hinf_target")

    x = sdpvar((n, n), name="X", symmetric=True)
    y = sdpvar((n, n), name="Y", symmetric=True)
    ah = sdpvar((n, n), name="Ah")
    bh = sdpvar((n, ny), name="Bh")
    ch = sdpvar((nu, n), name="Ch")
    xa = a @ x + b2 @ ch
    ya = y @ a + bh @ c2
    cross = a + b2 @ dh @ c2 + ah.T
    upper_b = b1 + b2 @ dh @ d21
    lower_b = y @ b1 + bh @ d21
    left_c = c1 @ x + d12 @ ch
    right_c = c1 + d12 @ dh @ c2
    brl = bmat(
        [
            [xa + xa.T, cross, upper_b, left_c.T],
            [cross.T, ya + ya.T, lower_b, right_c.T],
            [upper_b.T, lower_b.T, -np.eye(nw), dwz.T],
            [left_c, right_c, dwz, -np.eye(nz)],
        ]
    )
    eye = np.eye(n)
    coupling = bmat([[x, eye], [eye, y]])
    return compile(
        constraints=[coupling >= margin * np.eye(2 * n), brl <= -margin * np.eye(size)],
        objective=trace(x + y),
        name="full_order_hinf_target",
    )


def _recover(
    p: dict[str, Any],
    v: dict[str, np.ndarray],
) -> tuple[StateSpace, np.ndarray, float]:
    a, _, b2, _, c2, _, _, _, d22 = (p[key] for key in GP_KEYS)
    n = a.shape[0]
    dc0 = v.get("Dh", np.zeros((b2.shape[1], c2.shape[0])))
    if n:
        x, y = v["X"], v["Y"]
        # I-YX = N M^T; balance both factors rather than using an identity.
        u, sv, vh = np.linalg.svd(np.eye(n) - y @ x, full_matrices=False)
        if sv[-1] <= 1e-12 * max(1.0, float(sv[0])):
            raise np.linalg.LinAlgError("ill-conditioned recovery map")
        nmat = u * np.sqrt(sv)[None, :]
        m_t = np.sqrt(sv)[:, None] * vh

        bc0 = np.linalg.solve(nmat, v.get("Bh", np.zeros((n, c2.shape[0]))) - y @ b2 @ dc0)
        cc0 = np.linalg.solve(m_t.T, (v.get("Ch", np.zeros((b2.shape[1], n))) - dc0 @ c2 @ x).T).T
        ac_num = v["Ah"] - y @ (a + b2 @ dc0 @ c2) @ x
        ac_num -= nmat @ bc0 @ c2 @ x + y @ b2 @ cc0 @ m_t
        ac0 = np.linalg.solve(m_t.T, np.linalg.solve(nmat, ac_num).T).T

        pi1 = np.block([[x, np.eye(n)], [m_t, np.zeros((n, n))]])
        pi2 = np.block([[np.eye(n), y], [np.zeros((n, n)), nmat.T]])
        storage = np.linalg.solve(pi1.T, pi2.T).T
        storage = 0.5 * (storage + storage.T)
        cond_map = float(sv[0] / sv[-1])
    else:
        ac0, storage = np.zeros((0, 0)), np.zeros((0, 0))
        bc0 = np.zeros((0, dc0.shape[1]))
        cc0 = np.zeros((dc0.shape[0], 0))
        cond_map = 1.0

    # Original measurement y = y0 + D22 u. Substitute y0 = y - D22 u
    # inside K0 and solve the algebraic equation for u. This does not change
    # the controller state coordinates, so the storage witness is unchanged.
    s = np.eye(dc0.shape[0]) + dc0 @ d22
    scale = np.linalg.svd(s, compute_uv=False)
    if scale[-1] <= 1e-12 * max(1.0, float(scale[0])):
        raise np.linalg.LinAlgError("ill-conditioned loop-shift inversion")
    cc = np.linalg.solve(s, cc0)
    dc = np.linalg.solve(s, dc0)
    ac = ac0 - bc0 @ d22 @ cc
    bc = bc0 - bc0 @ d22 @ dc
    return StateSpace(A=ac, B=bc, C=cc, D=dc), storage, cond_map


def _augment_integrators(
    p: dict[str, Any],
    outputs: Sequence[int],
) -> tuple[dict[str, Any], np.ndarray]:
    # Use the physical selected measured errors, not errors from the filters.
    n, nw, nu, nz, ny = (p[key] for key in ("n_states", "n_w", "n_u", "n_z", "n_y"))
    if (
        not isinstance(outputs, (tuple, list))
        or not all(type(index) is int and 0 <= index < ny for index in outputs)
        or len(set(outputs)) != len(outputs)
    ):
        raise ValidationError("Saídas integrais devem ser índices distintos entre 0 e p−1.")
    r = len(outputs)
    if r > nu:
        raise ValidationError("Não há uma direção de atuação DC por erro integral selecionado.")
    E = np.eye(ny)[list(outputs), :]
    source = p.get("_bounds") or {k: EXACT(p[k]) for k in GP_KEYS}
    a, b1, b2, c1, c2, d11, d12, d21, d22 = (source[key] for key in GP_KEYS)
    c_e, d_e1, d_e2 = (
        MatrixBound(mat.x[list(outputs), :], mat.e[list(outputs), :]) for mat in (c2, d21, d22)
    )
    dc = np.block([[a.x, b2.x], [c_e.x, d_e2.x]])
    sv = np.linalg.svd(dc, compute_uv=False)
    if sv.size != n + r or sv[-1] <= 1e-10 * max(float(sv[0]), 1.0):
        raise ValidationError(
            "Não foi possível confirmar posto DC para os erros selecionados.",
            parameters={"integral_outputs": list(outputs)},
            next_step="Selecione menos erros independentes ou reveja a parametrização dos canais DC.",
        )

    def zero(rows: int, cols: int) -> MatrixBound:
        return EXACT(np.zeros((rows, cols)))

    aug = dict(
        A=block([[a, zero(n, r)], [c_e, zero(r, r)]]),
        B1=vstack(b1, d_e1),
        B2=vstack(b2, d_e2),
        C1=hstack(c1, zero(nz, r)),
        C2=block([[c2, zero(ny, r)], [zero(r, n), EXACT(np.eye(r))]]),
        D11=d11,
        D12=d12,
        D21=vstack(d21, zero(r, nw)),
        D22=vstack(d22, zero(r, nu)),
    )
    return dict(
        **{key: mat.x for key, mat in aug.items()},
        _bounds=aug,
        n_states=n + r,
        n_w=nw,
        n_u=nu,
        n_z=nz,
        n_y=ny + r,
    ), E


def _condition_plant(
    p: dict[str, Any],
    time_scale: float,
) -> tuple[dict[str, Any], np.ndarray]:
    """Balance state coordinates only; an aggregate I/O node sets their scale."""
    from scipy.linalg import matrix_balance

    n = p["n_states"]
    if not n:
        return p, np.empty(0)
    a, b1, b2, c1, c2 = (p[key] for key in ("A", "B1", "B2", "C1", "C2"))
    b = np.max(np.abs(np.hstack((b1, b2))), axis=1, keepdims=True)
    c = np.max(np.abs(np.vstack((c1, c2))), axis=0, keepdims=True)
    proxy = np.block([[a, b / time_scale], [c, np.zeros((1, 1))]])
    _, (diag, _) = matrix_balance(proxy, separate=True, permute=False)
    d = np.clip(diag[:n] / diag[n], 2.0**-20, 2.0**20)
    return {
        **p,
        "A": a / (time_scale * d[:, None]) * d[None, :],
        "B1": b1 / (time_scale * d[:, None]),
        "B2": b2 / (time_scale * d[:, None]),
        "C1": c1 * d[None, :],
        "C2": c2 * d[None, :],
    }, d


def solve_hinf_target(
    p: dict[str, Any],
    gamma: float,
    *,
    integral_outputs: Sequence[int] | None = None,
) -> dict[str, Any] | None:
    """Return a strictly recertified full-order candidate, or None (inconclusive).

    P maps [w;u] to [z;y], with positive LFT closure (u=Ky). The sign
    of error feedback is built into P. When supplied, P["_bounds"]
    preserves enclosures of the physical augmented plant.
    """
    from .robustness import _verified_brl

    if (
        isinstance(gamma, bool)
        or not isinstance(gamma, (int, float))
        or not math.isfinite(gamma)
        or gamma <= 0.0
    ):
        raise ValidationError("γ alvo deve ser positivo e finito.")
    gamma = float(gamma)
    bounds = p.get("_bounds") or {k: EXACT(p[k]) for k in GP_KEYS}
    if integral_outputs:
        augmented, e_select = _augment_integrators(p, integral_outputs)
        solution = solve_hinf_target(augmented, gamma)
        if solution is None:
            return None
        k0 = solution["controller"]
        r, ny = e_select.shape
        # Fold η and K0 in the same order as verified storage [x;η;xK0].
        k = StateSpace(
            A=np.block([[np.zeros((r, r)), np.zeros((r, k0.n_states))], [k0.B[:, ny:], k0.A]]),
            B=np.vstack((e_select, k0.B[:, :ny])),
            C=np.hstack((k0.D[:, ny:], k0.C)),
            D=k0.D[:, :ny],
        )
        normalized = {
            key: mat.divide_exact(gamma) if key in ("C1", "D11", "D12") else mat
            for key, mat in bounds.items()
        }
        try:
            cl = closeloop(normalized, (k.A, k.B, k.C, k.D))
            if _verified_brl(cl, 1.0, solution["storage"]):
                return {**solution, "controller": k, "integral_outputs": list(integral_outputs)}
        except NumericalInconclusiveError:
            pass
        return None
    normalized = dict(bounds)
    for key in ("C1", "D11", "D12"):
        normalized[key] = bounds[key].divide_exact(gamma)
    shifted = {**p, **{k: a.x for k, a in normalized.items()}}
    if p["n_states"] == 0:
        candidate, storage, cond = _recover(p, {})
        if _verified_brl(
            closeloop(normalized, (candidate.A, candidate.B, candidate.C, candidate.D)),
            1.0,
            storage,
        ):
            return {
                "controller": candidate,
                "storage": storage,
                "gamma": gamma,
                "strict_brl_verified": True,
                "recovery_factor_condition": cond,
                "lmi_margin_requested": None,
                "solver_iterations": 0,
            }
        if not np.any(p["D12"]) or not np.any(p["D21"]):
            return None

    a_size = float(np.max(np.abs(p["A"]), initial=0.0))
    equilibrated_time = max(1.0, min(1e4, math.sqrt(a_size)))
    trials = [(1e-4, 1.0, True)]
    if equilibrated_time > 1.0:
        trials.append((1e-4, equilibrated_time, True))
    trials.append((3e-6, 1.0, False))
    for margin, time_scale, balance in trials:
        try:
            candidate_gp, dscale = (
                _condition_plant(shifted, time_scale)
                if balance
                else (shifted, np.ones(p["n_states"]))
            )
            problem = _build_sdp(candidate_gp, margin)
            answer = solve(problem, backend="native_primal_dual", raise_on_error=False)
            v = (answer.data or {}).get("variables")
            if not isinstance(v, dict):
                continue
            k, storage, cond = _recover(
                candidate_gp, {key: tensor_to_array(val) for key, val in v.items()}
            )
            packed = np.r_[1.0 / dscale, np.ones(k.n_states)]
            physical_storage = storage * packed[:, None] * packed[None, :] / time_scale
            if time_scale != 1.0:
                k = StateSpace(A=k.A * time_scale, B=k.B * time_scale, C=k.C, D=k.D)
            cl = closeloop(normalized, (k.A, k.B, k.C, k.D))
            if _verified_brl(cl, 1.0, physical_storage):
                return {
                    "controller": k,
                    "storage": physical_storage,
                    "gamma": gamma,
                    "strict_brl_verified": True,
                    "recovery_factor_condition": cond,
                    "lmi_margin_requested": margin,
                    "solver_iterations": (answer.data or {}).get("iterations"),
                }
        except (NumericalInconclusiveError, np.linalg.LinAlgError, FloatingPointError):
            continue
    return None
