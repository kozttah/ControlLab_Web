"""Contorno de Nyquist SISO, com o domínio instável à direita."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Callable

import numpy as np

from control_lab.diagnostics import (
    ControlLabError,
    Result,
    ValidationError,
    WarningItem,
    build_provenance,
)

from ._utils import (
    DEFAULT_N_OMEGA,
    compute_poles_zeros_gain,
    extract_siso_tf_channel,
    handle_failure,
    pade_delay_tf,
)

_ROOT_TOL = 1e-9
_PHASE_LIMIT = np.pi / 4
_CRITICAL_TOL = 1e-8
_MIN_RADIUS = 1e-8
_MAX_REFINEMENTS = 4


@dataclass(frozen=True)
class _Piece:
    kind: str
    start: float
    stop: float
    domain: Callable[[np.ndarray], np.ndarray]
    frequency: Callable[[np.ndarray], np.ndarray] | None = None
    pole: complex | None = None
    radius: float | None = None


def _sample_parameters(piece: _Piece, n: int, *, discrete: bool) -> np.ndarray:
    start, stop = piece.start, piece.stop
    if not discrete and piece.frequency is not None and start * stop >= 0:
        # Preserve coverage across decades without neglecting the region near DC.
        scale = max(min(abs(start), abs(stop)), max(abs(start), abs(stop)) * 1e-6)
        if scale > 0:
            return scale * np.sinh(
                np.linspace(np.arcsinh(start / scale), np.arcsinh(stop / scale), n)
            )
    return np.linspace(start, stop, n)


def _wrap_frequency(theta: np.ndarray, dt: float) -> np.ndarray:
    # The normal seam is represented with both endpoints, -π and +π.
    wrapped = np.where(theta > np.pi, theta - 2 * np.pi, theta)
    return wrapped / dt


def _frequency_pieces(
    start: float,
    stop: float,
    period: float | None,
    visible_min: float,
    visible_max: float,
    domain: Callable[[np.ndarray], np.ndarray],
    frequency: Callable[[np.ndarray], np.ndarray],
) -> list[_Piece]:
    limits = (-visible_max, -visible_min, 0.0, visible_min, visible_max)
    cuts = {start, stop}
    shifts = (0.0,) if period is None else (0.0, period)
    for shift in shifts:
        cuts.update(limit + shift for limit in limits if start < limit + shift < stop)
    if period is not None and start < np.pi < stop:
        cuts.add(np.pi)
    pieces = []
    points = sorted(cuts)
    for left, right in zip(points[:-1], points[1:]):
        midpoint = (left + right) / 2
        magnitude = abs(midpoint - period if period is not None and midpoint > np.pi else midpoint)
        kind = "frequency"
        if magnitude < visible_min:
            kind = "low_frequency"
        elif magnitude > visible_max:
            kind = "high_frequency"
        # For the branch just after +π, start its datatip frequency at −π.
        piece_frequency: Callable[[np.ndarray], np.ndarray] = frequency
        if period is not None and midpoint > np.pi:

            def _shifted_frequency(values: np.ndarray) -> np.ndarray:
                return frequency(np.where(values == np.pi, np.nextafter(np.pi, np.inf), values))

            piece_frequency = _shifted_frequency
        pieces.append(_Piece(kind, left, right, domain, piece_frequency))
    return pieces


def _contour(
    dt: float | None,
    outer_radius: float,
    indents: list[tuple[complex, float]],
    w_min: float,
    w_max: float,
) -> list[_Piece]:
    domain: Callable[[np.ndarray], np.ndarray]
    frequency: Callable[[np.ndarray], np.ndarray]
    arcs: list[tuple[float, float, float, float, complex, float]]
    if dt is None:
        cursor, end = -outer_radius, outer_radius

        def _continuous_domain(x: np.ndarray) -> np.ndarray:
            return 1j * x

        def _continuous_frequency(x: np.ndarray) -> np.ndarray:
            return x

        domain = _continuous_domain
        frequency = _continuous_frequency
        visible_min, visible_max = w_min, w_max
        period = None
        arcs = [(p.imag - r, p.imag + r, -np.pi / 2, np.pi / 2, p, r) for p, r in indents]
    else:
        dt_val = dt

        def _discrete_domain(theta: np.ndarray) -> np.ndarray:
            return np.exp(1j * theta)

        def _discrete_frequency(theta: np.ndarray) -> np.ndarray:
            return _wrap_frequency(theta, dt_val)

        domain = _discrete_domain
        frequency = _discrete_frequency
        period = 2 * np.pi
        visible_min, visible_max = min(w_min * dt, np.pi), min(w_max * dt, np.pi)
        # Move the seam into a free interval if a pole obstructs −1.
        cursor = -np.pi
        if any(abs(np.angle(-p)) <= 2 * np.arcsin(r / 2) for p, r in indents):
            angles = sorted(float(np.angle(p)) for p, _ in indents)
            following = angles[1:] + [angles[0] + period]
            left, right = max(zip(angles, following), key=lambda gap: gap[1] - gap[0])
            cursor = (left + right) / 2
            if cursor > np.pi:
                cursor -= period
        end = cursor + period
        arcs = []
        for pole, radius in indents:
            angle = cursor + (float(np.angle(pole)) - cursor) % period
            half_gap = float(2 * np.arcsin(radius / 2))
            arcs.append(
                (
                    angle - half_gap,
                    angle + half_gap,
                    angle - np.pi / 2 - half_gap / 2,
                    angle + np.pi / 2 + half_gap / 2,
                    pole,
                    radius,
                )
            )

    pieces = []
    for left, right, angle_in, angle_out, pole, radius in sorted(arcs):
        pieces.extend(
            _frequency_pieces(cursor, left, period, visible_min, visible_max, domain, frequency)
        )

        def _indent_arc(theta: np.ndarray, p: complex = pole, r: float = radius) -> np.ndarray:
            return p + r * np.exp(1j * theta)

        pieces.append(
            _Piece("indentation", angle_in, angle_out, _indent_arc, pole=pole, radius=radius)
        )
        cursor = right
    pieces.extend(
        _frequency_pieces(cursor, end, period, visible_min, visible_max, domain, frequency)
    )
    if dt is None:

        def _outer_arc(theta: np.ndarray) -> np.ndarray:
            return outer_radius * np.exp(1j * theta)

        pieces.append(_Piece("outer_arc", np.pi / 2, -np.pi / 2, _outer_arc, radius=outer_radius))
    return pieces


def _evaluate_response(num: np.ndarray, den: np.ndarray, points: np.ndarray) -> np.ndarray:
    # For |s| or |z| > 1, normalize both evaluations by the largest power.
    # Horner then stays away from overflow even when the closing radius grows.
    response: np.ndarray = np.empty(points.size, dtype=np.complex128)
    inner = np.abs(points) <= 1
    with np.errstate(over="ignore", divide="ignore", invalid="ignore", under="ignore"):
        response[inner] = np.polyval(num, points[inner]) / np.polyval(den, points[inner])
        inverse = 1 / points[~inner]
        response[~inner] = (
            np.polyval(num[::-1], inverse)
            * inverse ** (den.size - num.size)
            / np.polyval(den[::-1], inverse)
        )
    return response


def _sample(
    pieces: list[_Piece],
    num: np.ndarray,
    den: np.ndarray,
    critical: float,
    n: int,
    anchors: np.ndarray,
    *,
    discrete: bool,
) -> tuple[list[dict[str, Any]], int | None, float | None]:
    return _sample_mapped(
        pieces,
        lambda points: _evaluate_response(num, den, points),
        critical,
        n,
        anchors,
        discrete=discrete,
    )


def _sample_mapped(
    pieces: list[_Piece],
    evaluate: Callable[[np.ndarray], np.ndarray],
    critical: float,
    n: int,
    anchors: np.ndarray,
    *,
    discrete: bool,
) -> tuple[list[dict[str, Any]], int | None, float | None]:
    """Map the original path before measuring winding, for SISO or a return determinant."""
    segments = []
    phase_steps = []
    minimum_clearance = math.inf
    prior_endpoint = first_endpoint = None
    if not pieces:
        return [], None, None
    for piece in pieces:
        t = _sample_parameters(piece, n, discrete=discrete)
        # Keep joins on their exact parameter endpoints in both sampling grids.
        t[0], t[-1] = piece.start, piece.stop
        if piece.frequency is not None:
            local = anchors[(anchors > piece.start) & (anchors < piece.stop)]
            t = np.union1d(t, local)
        domain_points = piece.domain(t)
        actual = evaluate(domain_points)
        if not np.isfinite(actual).all():
            return [], None, None
        relative = actual - critical
        with np.errstate(over="ignore", invalid="ignore"):
            clearance = np.abs(relative) / np.maximum(1, np.abs(actual))
        if not np.isfinite(clearance).all():
            return [], None, None
        minimum_clearance = min(minimum_clearance, float(np.min(clearance)))
        angle = np.angle(relative)
        if prior_endpoint is None:
            first_endpoint = relative[0]
        elif not np.isclose(prior_endpoint, relative[0], rtol=2e-7, atol=2e-8):
            return [], None, None
        prior_endpoint = relative[-1]
        phase_steps.append(np.diff(angle))
        segment: dict[str, Any] = {
            "kind": piece.kind,
            "domain_real": domain_points.real.tolist(),
            "domain_imag": domain_points.imag.tolist(),
            "real": actual.real.tolist(),
            "imag": actual.imag.tolist(),
            "omega": None if piece.frequency is None else piece.frequency(t).tolist(),
        }
        if piece.radius is not None:
            segment["radius"] = piece.radius
        if piece.pole is not None:
            segment["pole_real"] = piece.pole.real
            segment["pole_imag"] = piece.pole.imag
        segments.append(segment)

    if (
        prior_endpoint is None
        or first_endpoint is None
        or not np.isclose(prior_endpoint, first_endpoint, rtol=2e-7, atol=2e-8)
    ):
        return [], None, None
    # The joins above are duplicates of the same domain point. No straight
    # segment from the end to the beginning is used to establish any winding.
    steps = -np.angle(np.exp(1j * np.concatenate(phase_steps)))
    turns = math.fsum(steps) / (2 * np.pi)
    winding = round(turns)
    if (
        minimum_clearance <= _CRITICAL_TOL
        or np.max(np.abs(steps)) > _PHASE_LIMIT
        or abs(turns - winding) > 1e-6
    ):
        return segments, None, minimum_clearance
    return segments, winding, minimum_clearance


def _boundary_metric(roots: np.ndarray, dt: float | None) -> np.ndarray:
    if dt is None:
        return roots.real / np.maximum(1.0, np.abs(roots))
    return np.abs(roots) - 1


def _project_boundary(roots: np.ndarray, dt: float | None) -> np.ndarray:
    return 1j * roots.imag if dt is None else roots / np.abs(roots)


def _backward_error(coefficients: np.ndarray, points: np.ndarray) -> np.ndarray:
    # Normalize the residual by the size of the polynomial terms so that a
    # tiny coefficient alone is insufficient evidence of a boundary root.
    exterior = np.abs(points) > 1
    arguments = points.copy()
    arguments[exterior] = 1 / points[exterior]
    errors = np.empty(points.size)
    for mask, coeff in [(~exterior, coefficients), (exterior, coefficients[::-1])]:
        local = arguments[mask]
        terms = np.polyval(np.abs(coeff), np.abs(local))
        residual = np.abs(np.polyval(coeff, local))
        errors[mask] = np.divide(residual, terms, out=np.zeros_like(terms), where=terms > 0)
    return errors


def _dedup_boundary_poles(
    projected: np.ndarray,
    dt: float | None,
    *,
    tol: float = _ROOT_TOL,
) -> tuple[list[complex], list[complex]]:
    """Agrupa polos projetados na fronteira dentro de `tol` de forma determinística.

    Retorna `(boundary_poles, assigned_centers)`, onde `boundary_poles` contém
    os representantes ordenados na fronteira (eixo imaginário no contínuo ou
    círculo unitário no discreto) e `assigned_centers` mapeia cada polo de
    `projected` ao representante do seu cluster.
    """
    if projected.size == 0:
        return [], []

    order = sorted(
        range(projected.size),
        key=lambda idx: float(projected[idx].imag)
        if dt is None
        else float(np.angle(projected[idx])),
    )
    clusters: list[list[int]] = [[order[0]]]
    for idx in order[1:]:
        anchor = complex(projected[clusters[-1][0]])
        current = complex(projected[idx])
        scale = max(1.0, abs(anchor), abs(current)) if dt is None else 1.0
        if abs(current - anchor) <= tol * scale:
            clusters[-1].append(idx)
        else:
            clusters.append([idx])

    # No círculo unitário, os clusters extremos junto ao corte em −1 podem
    # estar separados por ±π no ângulo, mas dentro de `tol` em distância euclidiana.
    if dt is not None and len(clusters) > 1:
        first_member = complex(projected[clusters[0][-1]])
        last_member = complex(projected[clusters[-1][0]])
        if abs(last_member - first_member) <= tol:
            clusters[0].extend(clusters.pop())

    cluster_items: list[tuple[complex, list[int]]] = []
    for cluster in clusters:
        if dt is None:
            mean_imag = float(np.mean([float(projected[i].imag) for i in cluster]))
            rep = complex(0.0, mean_imag)
        else:
            mean_val = complex(np.mean([complex(projected[i]) for i in cluster]))
            norm = abs(mean_val)
            rep = mean_val / norm if norm > 0.0 else complex(projected[cluster[0]])
        cluster_items.append((rep, cluster))

    cluster_items.sort(key=lambda item: item[0].imag if dt is None else float(np.angle(item[0])))

    boundary_poles: list[complex] = []
    assigned_centers: list[complex] = [0j] * projected.size
    for rep, cluster in cluster_items:
        boundary_poles.append(rep)
        for idx in cluster:
            assigned_centers[idx] = rep
    return boundary_poles, assigned_centers


def _frequency_anchors(roots: np.ndarray, dt: float | None) -> np.ndarray:
    # Resolve narrow features near the projection of a pole or characteristic
    # root, even when the user selected a sparse or much narrower visible grid.
    centers: np.ndarray
    widths: np.ndarray
    if dt is None:
        centers = np.asarray(roots.imag, dtype=np.float64)
        widths = np.asarray(np.abs(roots.real), dtype=np.float64)
    else:
        centers = np.asarray(np.angle(roots), dtype=np.float64)
        widths = np.asarray(np.abs(np.abs(roots) - 1), dtype=np.float64)
    offsets = widths[:, None] * np.array([-8, -2, -0.5, 0, 0.5, 2, 8])
    anchors = (centers[:, None] + offsets).ravel()
    if dt is not None:
        anchors = (anchors + np.pi) % (2 * np.pi) - np.pi
        anchors = np.concatenate((anchors, anchors + 2 * np.pi))
    return anchors


def _indent_radii(
    boundary_poles: list[complex],
    other_roots: np.ndarray,
    dt: float | None,
) -> list[tuple[complex, float]]:
    indents = []
    for pole in boundary_poles:
        scale = max(1.0, abs(pole))
        max_radius = 0.04 * scale if dt is None else 0.04
        neighbours = [abs(pole - other) for other in boundary_poles if other != pole]
        neighbours.extend(abs(other_roots - pole))
        radius = min([max_radius, *(0.2 * gap for gap in neighbours)])
        indents.append((pole, float(radius)))
    return indents


def nyquist_contour_siso(
    plant: Any,
    *,
    w_min: float | None = None,
    w_max: float | None = None,
    n_points: int = DEFAULT_N_OMEGA,
    delay: float = 0.0,
    use_pade: bool = False,
    pade_order: int = 1,
    feedback_sign: str = "negative",
    raise_on_error: bool = False,
) -> Result:
    """Traça e verifica o contorno racional próprio, incluindo desvios na fronteira.

    N é positivo para voltas horárias. O cálculo usa os segmentos retornados
    e só aceita N quando o refinamento confirma os polos de malha fechada
    obtidos pelo polinômio característico. O escopo é a malha racional SISO.
    """
    method = "frequency.siso.nyquist_contour_siso"
    provenance = build_provenance(method, model_revision=getattr(plant, "revision", None))
    warnings: list[WarningItem] = []
    try:
        if feedback_sign not in ("negative", "positive"):
            raise ValidationError("Use feedback_sign='negative' ou 'positive'.")
        if (
            isinstance(delay, bool)
            or not isinstance(delay, (int, float))
            or not math.isfinite(delay)
            or delay < 0
        ):
            raise ValidationError("delay deve ser um número finito >= 0.")
        if isinstance(n_points, bool) or not isinstance(n_points, int) or n_points < 2:
            raise ValidationError("n_points deve ser inteiro >= 2.")
        for name, value in [("w_min", w_min), ("w_max", w_max)]:
            if value is not None and (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(value)
                or value < 0
            ):
                raise ValidationError(f"{name} deve ser um número finito >= 0.")
        if w_min is not None and w_max is not None and w_max < w_min:
            raise ValidationError("w_max deve ser >= w_min.")

        channel = extract_siso_tf_channel(plant)
        dt = channel["dt"]
        num, den = channel["num"], channel["den"]
        warnings.extend(channel["warnings"])
        provenance = build_provenance(
            method, model_revision=channel["revision"], domain=channel["domain"], dt=dt
        )
        critical = -1.0 if feedback_sign == "negative" else 1.0
        assumptions = {
            "domain": channel["domain"],
            "dt": dt,
            "feedback_sign": feedback_sign,
            "winding_convention": "clockwise_positive",
            "stability_scope": "rational_loop",
            "delay_representation": "pade"
            if delay and use_pade
            else ("exact" if delay else "none"),
        }
        data: dict[str, Any] = {
            "segments": [],
            "critical_point": {"real": critical, "imag": 0.0},
            "p": None,
            "n": None,
            "z": None,
            "conclusion": "inconclusive",
            "reason_code": None,
            "reason": None,
            "stability_scope": "rational_loop",
        }
        diagnostics: dict[str, Any] = {}

        def inconclusive(code: str, reason: str) -> Result:
            data.update(reason_code=code, reason=reason)
            return Result(
                status="inconclusive",
                data=data,
                assumptions=assumptions,
                diagnostics=diagnostics,
                provenance=provenance,
                warnings=(*warnings, WarningItem(code="NYQUIST_INCONCLUSIVE", message=reason)),
            )

        if delay > 0:
            if dt is not None or not use_pade:
                return inconclusive(
                    "exact_delay",
                    "A análise do contorno completo para este atraso exato está fora do domínio validado.",
                )
            p_num, p_den = pade_delay_tf(delay, order=pade_order)
            num, den = np.polymul(num, p_num), np.polymul(den, p_den)
            warnings.append(
                WarningItem(
                    code="PADE_APPROXIMATION_APPLIED",
                    message=f"O critério refere-se à aproximação de Padé de ordem {pade_order}.",
                )
            )

        # Common scaling also keeps the characteristic sum finite.
        coefficient_scale: float = max(float(np.max(np.abs(num))), float(np.max(np.abs(den))))
        try:
            pzk = compute_poles_zeros_gain(num / coefficient_scale, den / coefficient_scale)
        except np.linalg.LinAlgError:
            return inconclusive(
                "unresolved_roots",
                "Não foi possível resolver numericamente os polos ou zeros de malha aberta.",
            )
        num, den, open_poles = pzk["num"], pzk["den"], pzk["poles"]
        if num.size > den.size:
            return inconclusive(
                "improper_loop",
                "A análise certificada do contorno exige uma malha racional própria.",
            )
        characteristic = np.polysub(den, num / critical)
        if abs(characteristic[0]) <= _CRITICAL_TOL * abs(den[0]) and den.size == num.size:
            return inconclusive(
                "critical_at_infinity",
                "O ganho no infinito coincide ou está muito próximo do ponto crítico.",
            )
        try:
            closed_roots = np.roots(characteristic)
        except np.linalg.LinAlgError:
            return inconclusive(
                "unresolved_roots",
                "Não foi possível resolver numericamente os polos da malha fechada.",
            )
        if not np.isfinite(open_poles).all() or not np.isfinite(closed_roots).all():
            return inconclusive(
                "unresolved_roots", "Não foi possível resolver numericamente os polos da malha."
            )

        open_metric = _boundary_metric(open_poles, dt)
        closed_metric = _boundary_metric(closed_roots, dt)
        boundary_mask = np.abs(open_metric) <= _ROOT_TOL
        open_near = np.abs(open_metric) <= np.sqrt(_ROOT_TOL)
        near_projection = _project_boundary(open_poles[open_near], dt)
        precision = 64 * np.finfo(float).eps * den.size
        near_residual = _backward_error(den, near_projection)
        if np.any(boundary_mask[open_near] != (near_residual <= precision)):
            return inconclusive(
                "unresolved_indentation",
                "Não foi possível distinguir polos na fronteira de polos muito próximos.",
            )
        projected = _project_boundary(open_poles[boundary_mask], dt)
        boundary_poles, assigned_centers = _dedup_boundary_poles(projected, dt, tol=_ROOT_TOL)
        diagnostics["boundary_pole_count"] = len(boundary_poles)
        closed_near = np.abs(closed_metric) <= np.sqrt(_ROOT_TOL)
        projected_closed = _project_boundary(closed_roots[closed_near], dt)
        closed_residual = _backward_error(characteristic, projected_closed)
        closed_boundary_mask = np.abs(closed_metric) <= _ROOT_TOL
        closed_boundary_mask[closed_near] |= closed_residual <= precision
        boundary_closed = bool(np.any(closed_boundary_mask))
        cancelled = bool(pzk["near_cancellations"]) or (den.size > 1 and not np.any(num))
        if not cancelled:
            data["p"] = int(np.count_nonzero(open_metric > _ROOT_TOL))
        expected_z = int(np.count_nonzero(closed_metric > _ROOT_TOL))

        nearby_roots = closed_roots[~closed_boundary_mask]
        indents = _indent_radii(
            boundary_poles, np.concatenate((open_poles[~boundary_mask], nearby_roots)), dt
        )
        if any(radius <= _MIN_RADIUS * max(1.0, abs(pole)) for pole, radius in indents):
            return inconclusive(
                "unresolved_indentation",
                "Polos muito próximos impedem a validação de desvios separados.",
            )
        # A pole projected too far relative to the available detour could be
        # a nearly marginal pole, rather than a pole on the boundary.
        indent_radius_by_center = dict(indents)
        if any(
            abs(pole - center) > 0.05 * indent_radius_by_center[center]
            for pole, center in zip(open_poles[boundary_mask], assigned_centers)
        ):
            data["p"] = None
            return inconclusive(
                "unresolved_indentation",
                "Não foi possível distinguir polos na fronteira de polos muito próximos.",
            )

        radius = 2 * max(
            1.0,
            float(np.max(np.abs(open_poles), initial=0)),
            float(np.max(np.abs(closed_roots), initial=0)),
        )
        default_max = radius if dt is None else np.pi / dt
        w_max = default_max if w_max is None else w_max
        w_min = min(1e-3, w_max / 10) if w_min is None else w_min
        outer_radius = max(radius, w_max) if dt is None else 0.0
        initial_n = int(np.clip(n_points // 4, 25, 129))
        previous = None
        anchors = _frequency_anchors(np.concatenate((open_poles, closed_roots)), dt)
        for refinement in range(_MAX_REFINEMENTS):
            pieces = _contour(dt, outer_radius, indents, w_min, w_max)
            segments, winding, clearance = _sample(
                pieces,
                num,
                den,
                critical,
                (initial_n - 1) * 2**refinement + 1,
                anchors,
                discrete=dt is not None,
            )
            diagnostics.update(refinements=refinement, minimum_relative_clearance=clearance)
            if segments:
                data["segments"] = segments
            if (boundary_closed or cancelled) and segments:
                break
            if (
                winding is not None
                and winding == previous
                and data["p"] is not None
                and winding + data["p"] == expected_z
            ):
                data.update(
                    n=winding, z=expected_z, conclusion="stable" if expected_z == 0 else "unstable"
                )
                return Result(
                    status="warning" if warnings else "success",
                    data=data,
                    assumptions=assumptions,
                    diagnostics=diagnostics,
                    provenance=provenance,
                    warnings=tuple(warnings),
                )
            previous = winding
            outer_radius *= 2
            indents = [(pole, radius / 2) for pole, radius in indents]
            if any(radius <= _MIN_RADIUS * max(1.0, abs(pole)) for pole, radius in indents):
                return inconclusive(
                    "unresolved_indentation",
                    "O refinamento atingiu o limite numérico para os desvios.",
                )

        if cancelled:
            return inconclusive(
                "near_cancellation",
                "Há cancelamento polo-zero no modelo da malha ou muito próximo. A curva não permite concluir a estabilidade dos modos ocultos.",
            )
        if boundary_closed or clearance is not None and clearance <= _CRITICAL_TOL:
            return inconclusive(
                "closed_loop_boundary",
                "A imagem passa pelo ponto crítico ou está muito próxima dele. Há possível polo de malha fechada na fronteira.",
            )
        return inconclusive(
            "unresolved_winding",
            "A contagem de voltas não convergiu com o refinamento do contorno.",
        )
    except ControlLabError as error:
        return handle_failure(
            error, raise_on_error=raise_on_error, provenance=provenance, warnings_out=warnings
        )
