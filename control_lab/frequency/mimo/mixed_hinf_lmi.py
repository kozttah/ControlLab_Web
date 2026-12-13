"""Nominal mixed-sensitivity H∞ target design and bounded performance filters."""

from __future__ import annotations

import math
from typing import Any, Sequence

import numpy as np
import scipy.linalg

from control_lab.core.models import StateSpace, TransferFunction
from control_lab.core.tensors import complex_to_pair
from control_lab.diagnostics import (
    ControlLabError,
    DimensionMismatchError,
    NumericalInconclusiveError,
    ResourceLimitError,
    Result,
    UnsupportedModelError,
    ValidationError,
    WarningItem,
    build_provenance,
)
from control_lab.frequency.siso._utils import handle_failure, resolve_omega_grid, sort_complex_roots

from .analysis import _eval_model_matrix_at_omega
from .certified_interconnection import MatrixBound, block, closeloop, hstack, vstack
from .hinf_lmi import solve_hinf_target


def _bounded_block_diag(parts: Sequence[MatrixBound]) -> MatrixBound:
    return MatrixBound(
        scipy.linalg.block_diag(*(part.x for part in parts)),
        scipy.linalg.block_diag(*(part.e for part in parts)),
    )


def _bounded_tf_realization(tf: TransferFunction) -> dict[str, MatrixBound]:
    """Controllable companions with exact zero trimming only (no tf2ss normalize)."""
    if tf.dt is not None:
        raise UnsupportedModelError("A realização para a síntese H∞ LMI exige FT contínua.")
    tf.reject_external_delay()
    exact = MatrixBound.exact
    m, p = tf.n_inputs, tf.n_outputs
    ablocks, bblocks, cblocks = [], [], []
    val_d, err_d = np.zeros((p, m)), np.zeros((p, m))
    total = 0
    for i in range(p):
        for j in range(m):
            num, den = tf._channel_descending_z_or_s(i, j)
            if np.all(num == 0.0):
                continue
            n = den.size - 1
            if num.size > n + 1:
                raise UnsupportedModelError("A síntese H∞ LMI exige planta e filtros próprios.")
            total += n
            if total > 36:
                raise ResourceLimitError(
                    "A realização da FT excede 36 estados antes da ponderação."
                )
            lead = float(den[0])
            nn = exact(np.pad(num, (n + 1 - num.size, 0))[None, :]).divide_exact(lead)
            direct = nn.part(slice(None), slice(0, 1))
            val_d[i, j], err_d[i, j] = direct.x[0, 0], direct.e[0, 0]
            if not n:
                continue
            dd = exact(den[1:][None, :]).divide_exact(lead)
            ablocks.append(vstack(-dd, exact(np.eye(n)[:-1, :])))
            b = np.zeros((n, m))
            b[0, j] = 1.0
            c = nn.part(slice(None), slice(1, None)) - direct @ dd
            cv, ce = np.zeros((p, n)), np.zeros((p, n))
            cv[i], ce[i] = c.x[0], c.e[0]
            bblocks.append(exact(b))
            cblocks.append(MatrixBound(cv, ce))
    return dict(
        A=_bounded_block_diag(ablocks) if ablocks else exact(np.zeros((0, 0))),
        B=vstack(*bblocks) if bblocks else exact(np.zeros((0, m))),
        C=hstack(*cblocks) if cblocks else exact(np.zeros((p, 0))),
        D=MatrixBound(val_d, err_d),
    )


def performance_weight_bounds(spec: Any, dim: int, kind: str) -> dict[str, MatrixBound]:
    """Proper, stable weights with a per-channel profile and bounded formation.

    New profile: gain >= 0, or (dc_gain, hf_gain >= 0, corner > 0), or one
    such specification per channel in {"channels": [...]}. Legacy presets
    and explicit realizations still work.
    """
    from .synthesis import _expand_weight_to_ss, _to_state_space

    exact = MatrixBound.exact

    def scalar(val: Any, name: str) -> float:
        if not isinstance(val, (int, float)) or isinstance(val, bool) or not math.isfinite(val):
            raise ValidationError(f"Parâmetro {name} do peso deve ser finito e real.")
        if val < 0:
            raise ValidationError(f"Parâmetro {name} do peso não pode ser negativo.")
        return float(val)

    if isinstance(spec, dict) and "channels" in spec:
        channels = spec["channels"]
        if not isinstance(channels, (list, tuple)) or len(channels) != dim:
            raise DimensionMismatchError(f"Peso {kind}: separe exatamente {dim} canais.")
        if any(x is None or (isinstance(x, dict) and "channels" in x) for x in channels):
            raise ValidationError(f"Peso {kind}: forneça ganho ou filtro explícito por canal.")
        filters = [performance_weight_bounds(x, 1, kind) for x in channels]
        return {key: _bounded_block_diag([f[key] for f in filters]) for key in ("A", "B", "C", "D")}

    if isinstance(spec, dict) and "corner" in spec:
        f = scalar(spec["corner"], "corner")
        dc = scalar(spec.get("dc_gain"), "dc_gain")
        hf = scalar(spec.get("hf_gain"), "hf_gain")
        if f <= 0.0:
            raise ValidationError("Frequência de canto do peso deve ser estritamente positiva.")
        if dc == hf:
            return performance_weight_bounds(dc, dim, kind)
        eye = np.eye(dim)
        return dict(
            A=exact(-f * eye),
            B=exact(f * eye),
            C=exact(dc * eye) - exact(hf * eye),
            D=exact(hf * eye),
        )

    if isinstance(spec, dict) and "gain" in spec:
        spec = scalar(spec["gain"], "gain")
    # Route historical scalar filter presets through the same untrimmed
    # companion path; scipy.signal.tf2ss normalizes away tiny leading terms.
    if spec is None:
        defaults = {
            "ws": {"dc_gain": 100.0, "wb": 1.0, "m_s": 2.0},
            "wu": {"gain": 0.1},
            "wt": {"wt": 10.0, "m_t": 2.0, "at": 0.01},
        }
        if kind not in defaults:
            raise ValidationError(f"Tipo de peso desconhecido: {kind}")
        return performance_weight_bounds(defaults[kind], dim, kind)
    if isinstance(spec, dict) and "kind" not in spec:

        def pos(value: Any, name: str) -> float:
            val = scalar(value, name)
            if val <= 0:
                raise ValidationError(f"Parâmetro {name} do peso deve ser estritamente positivo.")
            return val

        if kind == "ws":
            dc = pos(spec.get("dc_gain", 100.0), "dc_gain")
            wb = pos(spec.get("wb", 1.0), "wb")
            ms = pos(spec.get("m_s", 2.0), "m_s")
            spec = TransferFunction(num=[1 / ms, wb], den=[1.0, wb / dc])
        elif kind == "wt":
            wt = pos(spec.get("wt", spec.get("wb", 10.0)), "wt")
            mt = pos(spec.get("m_t", 2.0), "m_t")
            if "at" in spec or "a_t" in spec:
                at = pos(spec.get("at", spec.get("a_t")), "at")
            elif "hf_gain" in spec:
                at = 1.0 / pos(spec["hf_gain"], "hf_gain")
            else:
                at = 0.01
            spec = TransferFunction(num=[1.0, wt / mt], den=[at, wt])
        elif kind == "wu" and ("wb" in spec or "wu" in spec):
            wu = pos(spec.get("wu", spec.get("wb", 10.0)), "wu")
            mu = pos(spec.get("m_u", 2.0), "m_u")
            au = pos(spec.get("a_u", spec.get("dc_gain", 0.05)), "a_u")
            spec = TransferFunction(num=[mu, mu * wu * au], den=[1.0, mu * wu])
        elif kind == "wu":
            spec = scalar(spec.get("dc_gain", 0.1), "gain")

    if isinstance(spec, dict) and spec.get("kind") == "TransferFunction":
        spec = TransferFunction.from_dict(spec)
    if isinstance(spec, TransferFunction):
        bounded = _bounded_tf_realization(spec)
        if bounded["A"].x.size and not np.all(np.linalg.eigvals(bounded["A"].x).real < 0.0):
            raise ValidationError(
                f"Peso {kind} precisa ser estritamente estável (sem polos em jω)."
            )
        if (spec.n_outputs, spec.n_inputs) == (1, 1) and dim > 1:
            return {key: _bounded_block_diag([part] * dim) for key, part in bounded.items()}
        if (spec.n_outputs, spec.n_inputs) != (dim, dim):
            raise DimensionMismatchError(f"Peso {kind} deve ter tamanho 1x1 ou {dim}x{dim}.")
        return bounded
    if isinstance(spec, dict) and spec.get("kind") == "StateSpace":
        spec = _to_state_space(spec, expected_dt=None, has_expected_dt=True, name=kind)
    try:
        w = _expand_weight_to_ss(spec, dim, kind)
        if w.n_states and not np.all(np.linalg.eigvals(w.A).real < 0.0):
            raise ValidationError(
                f"Peso {kind} precisa ser estritamente estável (sem polos em jω)."
            )
        return {key: exact(getattr(w, key)) for key in ("A", "B", "C", "D")}
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValidationError(f"Especificação inválida do peso {kind}.") from exc


def _ss_from_bounds(bits: dict[str, MatrixBound]) -> StateSpace:
    return StateSpace(A=bits["A"].x, B=bits["B"].x, C=bits["C"].x, D=bits["D"].x)


def expand_performance_weight(spec: Any, dim: int, kind: str) -> StateSpace:
    """Realized performance filter; use performance_weight_bounds to certify assembly."""
    return _ss_from_bounds(performance_weight_bounds(spec, dim, kind))


def _mixed_sensitivity_bounded_plant(
    g: StateSpace,
    filters: Sequence[dict[str, MatrixBound]],
    gb: dict[str, MatrixBound] | None = None,
) -> dict[str, Any]:
    exact = MatrixBound.exact

    def zero(rows: int, cols: int) -> MatrixBound:
        return exact(np.zeros((rows, cols)))

    n, m, p = g.n_states, g.n_inputs, g.n_outputs
    a, b, c, d = (
        gb[key] if gb is not None else exact(getattr(g, key)) for key in ("A", "B", "C", "D")
    )
    aw, bw, cw, dw = (_bounded_block_diag([f[k] for f in filters]) for k in ("A", "B", "C", "D"))
    # z0=[e;u;yg], y_meas=e, e=w-G u.
    q = 2 * p + m
    nw_states = aw.x.shape[0]
    zc, zd1, zd2 = (
        vstack(-c, zero(m, n), c),
        vstack(exact(np.eye(p)), zero(m + p, p)),
        vstack(-d, exact(np.eye(m)), d),
    )
    bounds = dict(
        A=block([[a, zero(n, nw_states)], [bw @ zc, aw]]),
        B1=vstack(zero(n, p), bw @ zd1),
        B2=vstack(b, bw @ zd2),
        C1=hstack(dw @ zc, cw),
        C2=hstack(-c, zero(p, nw_states)),
        D11=dw @ zd1,
        D12=dw @ zd2,
        D21=exact(np.eye(p)),
        D22=-d,
    )
    return dict(
        **{key: val.x for key, val in bounds.items()},
        _bounds=bounds,
        n_states=n + nw_states,
        n_w=p,
        n_u=m,
        n_z=q,
        n_y=p,
    )


def _mixed_lmi_plot(
    g: StateSpace,
    k: StateSpace,
    weights: Sequence[StateSpace],
    omega: np.ndarray,
    gamma: float,
) -> dict[str, Any]:
    p = g.n_outputs
    eye = np.eye(p, dtype=np.complex128)
    g_eval = _eval_model_matrix_at_omega(g, omega)["G"]
    k_eval = _eval_model_matrix_at_omega(k, omega)["G"]
    bounds = []
    for w in (weights[0], weights[2]):
        svmin = np.linalg.svd(_eval_model_matrix_at_omega(w, omega)["G"], compute_uv=False)[:, -1]
        bounds.append([float(gamma / sv) if sv > 1e-12 else None for sv in svmin])
    s_val: list[float | None] = []
    t_val: list[float | None] = []
    for i in range(omega.size):
        try:
            s = np.linalg.solve(eye + g_eval[i] @ k_eval[i], eye)
            t = eye - s
            s_val.append(float(np.linalg.norm(s, 2)))
            t_val.append(float(np.linalg.norm(t, 2)))
        except np.linalg.LinAlgError:
            # Open-loop singular evaluation is not a failed internal-stability test.
            s_val.append(None)
            t_val.append(None)

    def canonical_if_finite(points: list[float | None]) -> np.ndarray | list[float | None]:
        # Preserve the TensorDTO used by existing callers when there are no gaps.
        return np.asarray(points, dtype=float) if all(x is not None for x in points) else points

    return dict(
        omega=omega,
        sigma_S=canonical_if_finite(s_val),
        sigma_T=canonical_if_finite(t_val),
        inv_ws_bound=canonical_if_finite(bounds[0]),
        inv_wt_bound=canonical_if_finite(bounds[1]),
    )


def design_hinf_mixed_sensitivity_lmi(
    plant: Any,
    *,
    w_s: Any = None,
    w_u: Any = None,
    w_t: Any = None,
    omega: Any = None,
    gamma_target: float = 1.0,
    gamma_tol: float = 1e-2,
    integral_outputs: Sequence[int] | None = None,
    raise_on_error: bool = True,
) -> Result:
    """Nominal mixed sensitivity at a fixed target; rectangular continuous LTI."""
    from .synthesis import _to_state_space

    method = "continuous_fixed_target_full_order_lmi"
    prov = build_provenance(
        "frequency.mimo.design_hinf_mixed_sensitivity_lmi",
        model_revision=getattr(plant, "revision", None),
        backend="native_primal_dual",
    )
    assumptions = {"domain": "continuous", "dt": None, "stable_subclass": method}
    diagnostics: dict[str, Any] = {}
    warnings_out: list[WarningItem] = []
    try:
        # Legacy option is accepted for wire compatibility, but no bisection
        # takes place; the sole design level is gamma_target.
        if (
            isinstance(gamma_tol, bool)
            or not isinstance(gamma_tol, (int, float))
            or not math.isfinite(gamma_tol)
            or gamma_tol <= 0
        ):
            raise ValidationError("gamma_tol deve ser positivo e finito.")
        if isinstance(plant, dict) and plant.get("kind") == "TransferFunction":
            plant = TransferFunction.from_dict(plant)
        gb = _bounded_tf_realization(plant) if isinstance(plant, TransferFunction) else None
        g = _ss_from_bounds(gb) if gb else _to_state_space(plant, name="plant")
        if g.dt is not None:
            raise UnsupportedModelError("Síntese H∞ por LMI suporta modelos contínuos (dt=None).")
        p, m = g.n_outputs, g.n_inputs
        filters = [
            performance_weight_bounds(spec, dim, kind)
            for spec, dim, kind in (
                (w_s, p, "ws"),
                (w_u, m, "wu"),
                (w_t, p, "wt"),
            )
        ]
        gp = _mixed_sensitivity_bounded_plant(g, filters, gb)
        answer = solve_hinf_target(gp, gamma_target, integral_outputs=integral_outputs)
        if answer is None:
            raise NumericalInconclusiveError(
                "A síntese LMI não encontrou controlador com certificado estrito para a meta.",
                next_step="Revise os pesos ou relaxe γ alvo; a falta de certificado não prova inviabilidade.",
                parameters={"gamma_target": gamma_target},
            )
        k: StateSpace = answer["controller"]
        w_grid, w_warns = resolve_omega_grid(omega, dt=None, n_points=300)
        warnings_out.extend(w_warns)
        cl = closeloop(gp["_bounds"], (k.A, k.B, k.C, k.D))
        a, b, c, d = (bound.x for bound in cl)
        closed_poles = sort_complex_roots(np.linalg.eigvals(a)) if a.size else np.array([], complex)
        grid_peak = max(
            (
                float(
                    np.linalg.norm(c @ np.linalg.solve(1j * w * np.eye(a.shape[0]) - a, b) + d, 2)
                )
                for w in w_grid
            ),
            default=0.0,
        )
        weights = [_ss_from_bounds(f) for f in filters]
        diagnostics = dict(
            gamma_target=float(gamma_target),
            gamma_achieved=float(gamma_target),
            strict_brl_verified=True,
            hinf_norm_grid=grid_peak,
            hinf_norm_exact=None,
            is_stable=True,
            controller_states=k.n_states,
            stable_subclass=method,
            integral_outputs=list(integral_outputs or ()),
            recovery_factor_condition=answer["recovery_factor_condition"],
            solver_iterations=answer["solver_iterations"],
            maturity="beta",
            generalized_plant_summary={
                key: gp[key] for key in ("n_states", "n_w", "n_u", "n_z", "n_y")
            },
        )
        return Result(
            status="warning" if warnings_out else "success",
            data={
                **diagnostics,
                **_mixed_lmi_plot(g, k, weights, w_grid, float(gamma_target)),
                "controller": k.to_dict(),
                "closed_loop_poles": complex_to_pair(closed_poles),
                "units": {"frequency": "rad/s"},
                "series_semantics": "numeric_verified",
            },
            assumptions=assumptions,
            diagnostics=diagnostics,
            provenance=prov,
            warnings=tuple(warnings_out),
            error=None,
        )
    except ControlLabError as exc:
        return handle_failure(
            exc,
            raise_on_error=raise_on_error,
            provenance=prov,
            assumptions=assumptions,
            diagnostics=diagnostics,
            warnings_out=warnings_out,
        )
