"""Generalized Nyquist of the loop formed by the selected G and K."""

from __future__ import annotations

import math
from typing import Any, TypedDict

import numpy as np

from control_lab.core.controllers import (
    DynamicController,
    StateFeedbackController,
    _validate_feedback_sign,
)
from control_lab.core.models import StateSpace, TransferFunction
from control_lab.core.tensors import check_dt_compatible, complex_to_pair
from control_lab.diagnostics import (
    ControlLabError,
    DimensionMismatchError,
    NumericalInconclusiveError,
    Result,
    ValidationError,
    WarningItem,
    build_provenance,
)
from control_lab.frequency.siso._utils import handle_failure, resolve_omega_grid, sort_complex_roots

from control_lab.frequency.siso.nyquist import (
    _contour,
    _evaluate_response,
    _frequency_anchors,
    _indent_radii,
    _sample_mapped,
)

from .analysis import _eval_model_matrix_at_omega
from .certified_interconnection import MatrixBound, closeloop

_EPS = np.finfo(float).eps


def _explicit_ss(model: Any) -> StateSpace | None:
    if isinstance(model, StateSpace):
        return model
    if isinstance(model, DynamicController):
        return StateSpace(A=model.Ac, B=model.Bc, C=model.Cc, D=model.Dc, dt=model.dt)
    if isinstance(model, StateFeedbackController):
        model = model.K
    arr = np.asarray(model) if isinstance(model, (np.ndarray, list, tuple)) else None
    if arr is not None and arr.ndim == 2 and np.isrealobj(arr):
        p, m = arr.shape
        return StateSpace(A=np.zeros((0, 0)), B=np.zeros((0, m)), C=np.zeros((p, 0)), D=arr)
    return None


def _feedthrough(model: Any) -> np.ndarray | None:
    ss = _explicit_ss(model)
    if ss is not None:
        return ss.D
    if not isinstance(model, TransferFunction):
        return None
    d = np.zeros((model.n_outputs, model.n_inputs))
    for r in range(model.n_outputs):
        for c in range(model.n_inputs):
            numerator, denominator = model._channel_descending_z_or_s(r, c)
            if numerator.size > denominator.size:
                return None
            if numerator.size == denominator.size:
                d[r, c] = numerator[0] / denominator[0]
    return d


def _pole_count(a: np.ndarray, e: np.ndarray, *, discrete: bool) -> tuple[int, int]:
    """Guard eigenvalue signs using a similarity residual and uncertainty radius.

    Relative to the computed eigenbasis V, the supplied matrix is
    diag(poles)+V^-1(AV-V diag(poles)). Bound the latter in infinity norm,
    with the closure formation envelope plus numerical guard. If the discs
    meet the stability boundary, the numerical count is not accepted.
    """
    n = a.shape[0]
    if n == 0:
        return (0, 0)
    poles, basis = np.linalg.eig(a)
    inv = np.linalg.solve(basis, np.eye(n))
    eye = np.eye(n)
    inv_residual = _row_norm(eye - inv @ basis)
    inv_residual += 32 * n * _EPS * _row_norm(inv) * _row_norm(basis)
    if not math.isfinite(inv_residual) or inv_residual >= 0.5:
        raise NumericalInconclusiveError("Base modal mal condicionada; contagem não confirmada.")
    residual = a @ basis - basis * poles
    scale = _row_norm(a) + float(np.max(np.abs(poles)))
    delta = (
        _row_norm(inv)
        / (1 - inv_residual)
        * (
            _row_norm(residual)
            + _row_norm(e) * _row_norm(basis)
            + 32 * n * _EPS * scale * _row_norm(basis)
        )
    )
    if not math.isfinite(delta):
        raise NumericalInconclusiveError("Erro modal não finito; contagem não confirmada.")
    distance = np.abs(poles) - 1.0 if discrete else poles.real
    boundary = np.abs(distance) <= np.maximum(64 * _EPS * np.maximum(1.0, np.abs(poles)), delta)
    return int(np.sum((distance > 0) & ~boundary)), int(np.sum(boundary))


def _row_norm(a: np.ndarray) -> float:
    return float(np.linalg.norm(a, ord=np.inf)) if a.size else 0.0


def _closed_a(g: StateSpace, k: StateSpace, sign: float) -> MatrixBound:
    # y=Cx+D u, u=-sign(Ck xk+Dk y), independently of the plotted determinant.
    p = dict(
        zip(
            ("A", "B1", "B2", "C1", "C2", "D11", "D12", "D21", "D22"),
            (
                g.A,
                np.zeros((g.n_states, 1)),
                g.B,
                np.zeros((1, g.n_states)),
                g.C,
                np.zeros((1, 1)),
                np.zeros((1, g.n_inputs)),
                np.zeros((g.n_outputs, 1)),
                g.D,
            ),
        )
    )
    ac, *_ = closeloop(
        {name: MatrixBound.exact(mat) for name, mat in p.items()},
        [k.A, k.B, -sign * k.C, -sign * k.D],
    )
    return ac


class _Point(TypedDict):
    omega: float | None
    real: float
    imag: float


def _point(frequency: float | None, value: complex) -> _Point:
    return {"omega": frequency, "real": float(value.real), "imag": float(value.imag)}


def _segments(
    omega: np.ndarray, d: np.ndarray, is_valid: np.ndarray, contour_breaks: np.ndarray
) -> list[list[_Point]]:
    positive: list[list[_Point]] = []
    chunk: list[_Point] = []
    for i, (w, val, valid) in enumerate(zip(omega, d, is_valid)):
        gap = i > 0 and bool(np.any((omega[i - 1] < contour_breaks) & (contour_breaks < w)))
        if gap or not valid:
            if chunk:
                positive.append(chunk)
            chunk = []
        if valid:
            chunk.append(_point(float(w), val))
    if chunk:
        positive.append(chunk)
    negative = [
        [
            _point(-float(point["omega"]), complex(point["real"], -float(point["imag"])))
            for point in reversed(part)
            if point["omega"] is not None
        ]
        for part in reversed(positive)
    ]
    return [part for part in [*negative, *positive] if part]


def _matrix_on_path(model: Any, x: np.ndarray) -> np.ndarray:
    """Evaluate G(x) off the frequency axis as well as on it."""
    if isinstance(model, TransferFunction):
        out = np.empty((len(x), model.n_outputs, model.n_inputs), dtype=complex)
        for i in range(model.n_outputs):
            for j in range(model.n_inputs):
                num, den = model._channel_descending_z_or_s(i, j)
                out[:, i, j] = _evaluate_response(num, den, x)
        return out
    ss = _explicit_ss(model)
    if ss is None:
        raise ValueError("No analytic continuation for sampled data")
    n = len(ss.A)
    if not n:
        return np.broadcast_to(ss.D, (len(x), *ss.D.shape))
    out = np.empty((len(x), *ss.D.shape), dtype=complex)
    # Bound temporary storage for the batched resolvent in Pyodide.
    block = max(1, 262144 // (n * n))
    for i in range(0, len(x), block):
        points = x[i : i + block]
        mat = points[:, None, None] * np.eye(n) - ss.A
        rhs = np.broadcast_to(ss.B, (len(points), *ss.B.shape))
        out[i : i + block] = ss.C @ np.linalg.solve(mat, rhs) + ss.D
    return out


def _mapped_loop(
    plant: Any,
    controller: Any,
    sign: float,
    dt: float | None,
    poles: np.ndarray,
    boundary: np.ndarray,
    closed: np.ndarray,
    w: np.ndarray,
    n: int,
) -> tuple[list[dict[str, Any]], int | None]:
    centers: list[complex] = []
    for pole in poles[boundary]:
        center = complex(1j * pole.imag if dt is None else pole / abs(pole))
        if center not in centers:
            centers.append(center)
    roots = np.r_[poles, closed]
    nearby = np.r_[poles[~boundary], closed]
    # A coincident closed pole makes the verdict inconclusive but must not
    # collapse the drawing radius to zero.
    nearby = np.asarray([r for r in nearby if r not in centers], dtype=complex)
    indents = _indent_radii(centers, nearby, dt)
    radius = max(float(w[-1]), 100 * max(np.abs(roots), default=1.0), 1.0)
    pieces = _contour(dt, radius, indents, float(w[1]) if len(w) > 1 else 0.0, float(w[-1]))
    anchors = _frequency_anchors(roots, dt)
    grid = w if dt is None else w * dt
    anchors = np.unique(np.r_[anchors, grid, -grid])

    def determinant(x: np.ndarray) -> np.ndarray:
        loop = _matrix_on_path(plant, x) @ _matrix_on_path(controller, x)
        return np.linalg.det(np.eye(loop.shape[-1]) + sign * loop)

    for density in (max(128, n), max(512, 2 * n)):
        segments, winding, _ = _sample_mapped(
            pieces, determinant, 0.0, density, anchors, discrete=dt is not None
        )
        if winding is not None:
            break
    return segments, winding


def _nyquist_generalized(
    plant: Any,
    controller: Any,
    omega: Any,
    feedback_sign: str,
    n_points: int,
    omega_min: float | None,
    omega_max: float | None,
    raise_on_error: bool,
) -> Result:
    prov = build_provenance(
        "frequency.mimo.nyquist_generalized",
        model_revision=getattr(plant, "revision", None),
        maturity="beta",
    )
    assumptions: dict[str, Any] = {}
    diagnostics: dict[str, Any] = {}
    warnings_out: list[WarningItem] = []
    try:
        sign = 1.0 if _validate_feedback_sign(feedback_sign) == "negative" else -1.0
        dt_p = getattr(plant, "dt", None)
        if controller is not None and not isinstance(controller, (np.ndarray, list, tuple)):
            check_dt_compatible(dt_p, getattr(controller, "dt", None))
        discrete = dt_p is not None
        edge = math.pi / dt_p if dt_p is not None else None
        if edge is not None and not math.isfinite(edge):
            raise ValidationError("Frequência de Nyquist não finita neste passo de amostragem.")
        scales = None
        if omega is None and omega_min is None and omega_max is None:
            roots = [np.empty(0, dtype=complex)]
            for model in (plant, controller):
                ss = _explicit_ss(model)
                if ss is not None and len(ss.A):
                    roots.append(np.linalg.eigvals(ss.A))
                elif isinstance(model, TransferFunction):
                    for r in range(model.n_outputs):
                        for c in range(model.n_inputs):
                            roots.append(np.roots(model._channel_descending_z_or_s(r, c)[1]))
            scales = np.concatenate(roots)
        w, warnings = resolve_omega_grid(
            omega,
            poles=scales,
            dt=dt_p,
            n_points=max(200, int(n_points)),
            omega_min=omega_min,
            omega_max=omega_max,
        )
        warnings_out.extend(warnings)
        if edge is not None:
            # No periodic aliases: traverse the unit contour once, with both exact endpoints.
            w = np.unique(np.r_[0.0, w[(w > 0) & (w < edge)], edge])
        elif w[0] != 0.0:
            w = np.r_[0.0, w]
        g_pre = _eval_model_matrix_at_omega(plant, w[1:] if len(w) > 1 else w)
        p, m = g_pre["p"], g_pre["m"]
        if controller is None:
            if p != m:
                raise DimensionMismatchError("Ganhos unitários K = I exigem G quadrada.")
            controller = np.eye(m)
        k_pre = _eval_model_matrix_at_omega(controller, w[1:] if len(w) > 1 else w)
        if (k_pre["p"], k_pre["m"]) != (m, p):
            raise DimensionMismatchError(
                f"Dimensões incompatíveis: G é {p}×{m} e K é {k_pre['p']}×{k_pre['m']}."
            )
        for info in (g_pre, k_pre):
            warnings_out.extend(info["warnings"])
        poles = np.concatenate([g_pre["poles"], k_pre["poles"]])
        distance = np.abs(poles) - 1.0 if discrete else poles.real
        close_axis = np.abs(distance) <= 64 * _EPS * np.maximum(1.0, np.abs(poles))
        break_frequencies = (
            np.abs(np.angle(poles[close_axis])) / dt_p
            if dt_p is not None
            else np.abs(poles[close_axis].imag)
        )
        bad = set(g_pre["singular_frequencies"]) | set(k_pre["singular_frequencies"])
        gss, kss = _explicit_ss(plant), _explicit_ss(controller)
        gdc, kdc = _feedthrough(plant), _feedthrough(controller)
        dlimit: complex | None = None
        well_posed = False
        if gdc is not None and kdc is not None:
            fd = np.eye(p) + sign * gdc @ kdc
            vals = np.linalg.svd(fd, compute_uv=False)
            if vals.size and vals[-1] > 1e-12 * max(1.0, vals[0]):
                endpoint = complex(np.linalg.det(fd))
                if np.isfinite(endpoint) and abs(endpoint) > 1e-12:
                    dlimit, well_posed = endpoint, True

        ds: np.ndarray = np.zeros(len(w), dtype=np.complex128)
        eigs: list[np.ndarray] = []
        mask: np.ndarray = np.ones(len(w), dtype=bool)
        for i, omega_i in enumerate(w):
            if float(omega_i) in bad or np.any(
                np.abs(break_frequencies - omega_i) <= 1e-9 * max(1.0, omega_i)
            ):
                mask[i] = False
                continue
            try:
                if i == 0:
                    g0 = _eval_model_matrix_at_omega(plant, w[:1])
                    k0 = _eval_model_matrix_at_omega(controller, w[:1])
                    if g0["singular_frequencies"] or k0["singular_frequencies"]:
                        mask[i] = False
                        continue
                    loop = sign * g0["G"][0] @ k0["G"][0]
                else:
                    loop = sign * g_pre["G"][i - 1] @ k_pre["G"][i - 1]
                dval = complex(np.linalg.det(np.eye(p) + loop))
                if not np.isfinite(dval):
                    mask[i] = False
                    continue
                ds[i] = dval
                eigs.append(sort_complex_roots(np.linalg.eigvals(loop)))
            except (np.linalg.LinAlgError, FloatingPointError, ValueError):
                mask[i] = False

        n_open = n_closed = n_enc = None
        reliable = False
        reason = "inconclusive_realization"
        ac = None
        closed = np.empty(0, dtype=complex)
        if well_posed and gss is not None and kss is not None:
            try:
                ac = _closed_a(gss, kss, sign)
                closed = np.linalg.eigvals(ac.x)
            except (ControlLabError, np.linalg.LinAlgError, FloatingPointError, ValueError):
                ac = None
                reason = "inconclusive_conditioning"
        contour_segments: list[dict[str, Any]] = []
        observed = None
        try:
            with np.errstate(over="raise", invalid="raise", divide="raise"):
                contour_segments, observed = _mapped_loop(
                    plant,
                    controller,
                    sign,
                    dt_p,
                    poles,
                    close_axis,
                    closed,
                    w,
                    min(2000, int(n_points)),
                )
        except (ControlLabError, np.linalg.LinAlgError, FloatingPointError, ValueError):
            reason = "inconclusive_conditioning"
        boundary_count = int(np.sum(close_axis))
        if boundary_count:
            warnings_out.append(
                WarningItem(
                    code="NYQUIST_POLES_ON_UNIT_CIRCLE"
                    if discrete
                    else "NYQUIST_POLES_ON_IMAGINARY_AXIS",
                    message=(
                        "Desvios calculados no domínio original."
                        if contour_segments
                        else "Não foi possível resolver os desvios no domínio original."
                    ),
                    details={"n_boundary_poles": boundary_count},
                )
            )
        if not well_posed:
            reason = "inconclusive_feedthrough"
        elif ac is not None and gss is not None and kss is not None:
            try:
                pg, bg = _pole_count(gss.A, np.zeros_like(gss.A), discrete=discrete)
                pk, bk = _pole_count(kss.A, np.zeros_like(kss.A), discrete=discrete)
                z, bz = _pole_count(ac.x, ac.e, discrete=discrete)
                if bz or bg + bk != boundary_count or np.any(np.abs(ds[mask]) <= 1e-10):
                    reason = "inconclusive_boundary_poles"
                else:
                    n_open, n_closed = pg + pk, z
                    grid_ok = not bad or bool(boundary_count)
                    # The raw vector omits indentation arcs, so only compare
                    # its winding on regular contours.
                    if omega is not None and not boundary_count:
                        angles = np.unwrap(np.angle(ds if discrete else np.r_[ds, dlimit]))
                        grid_ok = (
                            grid_ok
                            and int(round(float(angles[0] - angles[-1]) / math.pi)) == observed
                        )
                    if grid_ok and observed == n_closed - n_open:
                        n_enc = observed
                        reliable = True
                        reason = (
                            "stable_under_nyquist_criterion"
                            if n_closed == 0
                            else "unstable_under_nyquist_criterion"
                        )
                    else:
                        reason = "inconclusive_grid"
            except (ControlLabError, np.linalg.LinAlgError, FloatingPointError, ValueError):
                reason = "inconclusive_conditioning"

        assumptions = {
            "feedback_sign": feedback_sign,
            "domain": "discrete" if discrete else "continuous",
            "dt": dt_p,
            "maturity": "beta",
            "nominal_only": True,
            "open_loop_unstable_poles_counted": reliable,
        }
        diagnostics = {
            "maturity": "beta",
            "orientation": "clockwise_positive",
            "n_open_loop_unstable_poles": n_open,
            "n_open_loop_boundary_poles": int(np.sum(close_axis)),
            "cw_encirclements_of_origin": n_enc,
            "estimated_closed_loop_unstable_poles": n_closed if reliable else None,
            "min_abs_det_I_plus_L": float(np.min(np.abs(ds[mask]))) if np.any(mask) else None,
            "stability_verdict": reason,
            "well_posed_at_infinity": well_posed,
        }
        used = ds[mask]
        return Result(
            status=("warning" if warnings_out else "success") if reliable else "inconclusive",
            data={
                **diagnostics,
                "omega": w[mask],
                "det_I_plus_L_positive": complex_to_pair(used),
                "det_I_plus_L_negative": complex_to_pair(np.conj(used[::-1])),
                "characteristic_loci": [complex_to_pair(row) for row in eigs],
                "contour_segments": contour_segments,
                "segments": _segments(w, ds, mask, break_frequencies),
                "limit_infinity": _point(None, dlimit)
                if not discrete and dlimit is not None
                else None,
                "nyquist_frequency": edge,
                "series_semantics": "approximate",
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
    except (np.linalg.LinAlgError, FloatingPointError, ValueError) as exc:
        return handle_failure(
            NumericalInconclusiveError(f"Não foi possível avaliar o contorno: {exc}"),
            raise_on_error=raise_on_error,
            provenance=prov,
            assumptions=assumptions,
            diagnostics=diagnostics,
            warnings_out=warnings_out,
        )
