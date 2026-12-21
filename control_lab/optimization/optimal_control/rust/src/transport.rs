//! Implicit trapezoidal step (Picard), Kuhn simplex interpolation, uniform
//! transport table assembly, and optional terminal LQR value in Rust
//! (Phase 13 Stage 3 — WP-V2-P13-07-F6-TRANSPORT).

use crate::tape::{Tape, TapeWorkspace};
use crate::vi::in_box;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum StepOutcome {
    Ok,
    DomainExit,
    PicardFailed,
    EvalError,
}

/// Solve `y = x + (dt/2) * (f(x, u) + f(y, u))` via Picard iteration.
/// Returns `StepOutcome::PicardFailed` on stiff dynamics where Picard does not converge,
/// signaling the caller to fall back to the verified Python path.
pub fn trapezoidal_picard(
    dyn_tape: &Tape,
    cost_tape: Option<&Tape>,
    x: &[f64],
    u: &[f64],
    dt: f64,
    x_lo: &[f64],
    x_hi: &[f64],
    max_picard: usize,
    picard_tol: f64,
    ws_dyn: &mut TapeWorkspace,
    ws_cost: &mut TapeWorkspace,
    out_y: &mut [f64],
) -> (StepOutcome, f64) {
    let d = x.len();
    let m = u.len();
    let mut xu = vec![0.0; d + m];
    xu[..d].copy_from_slice(x);
    xu[d..].copy_from_slice(u);

    let mut c0 = [0.0; 1];
    if let Some(ct) = cost_tape {
        if ct.forward_row(&xu, ws_cost, &mut c0).is_err() || c0[0] <= 0.0 {
            return (StepOutcome::EvalError, f64::INFINITY);
        }
    }

    let mut f0 = vec![0.0; d];
    if dyn_tape.forward_row(&xu, ws_dyn, &mut f0).is_err() {
        return (StepOutcome::EvalError, f64::INFINITY);
    }

    let mut y = vec![0.0; d];
    for i in 0..d {
        y[i] = x[i] + dt * f0[i];
    }
    let mut f1 = vec![0.0; d];
    let mut y_next = vec![0.0; d];
    let mut converged = false;

    for _ in 0..max_picard {
        xu[..d].copy_from_slice(&y);
        if dyn_tape.forward_row(&xu, ws_dyn, &mut f1).is_err() {
            // An invalid trial iterate is not proof that the held step is invalid.
            return (StepOutcome::PicardFailed, f64::INFINITY);
        }
        let mut diff = 0.0_f64;
        for i in 0..d {
            y_next[i] = x[i] + 0.5 * dt * (f0[i] + f1[i]);
            if !y_next[i].is_finite() {
                return (StepOutcome::PicardFailed, f64::INFINITY);
            }
            diff = diff.max((y_next[i] - y[i]).abs());
        }
        y.copy_from_slice(&y_next);
        if diff <= picard_tol {
            converged = true;
            break;
        }
    }

    if !converged {
        return (StepOutcome::PicardFailed, f64::INFINITY);
    }
    if !in_box(&y, x_lo, x_hi) {
        return (StepOutcome::DomainExit, f64::INFINITY);
    }

    let stage_cost = if let Some(ct) = cost_tape {
        let mut c1 = [0.0; 1];
        xu[..d].copy_from_slice(&y);
        if ct.forward_row(&xu, ws_cost, &mut c1).is_err() || c1[0] < 0.0 {
            return (StepOutcome::EvalError, f64::INFINITY);
        }
        0.5 * dt * (c0[0] + c1[0])
    } else {
        dt
    };

    out_y.copy_from_slice(&y);
    (StepOutcome::Ok, stage_cost)
}

/// Kuhn/Freudenthal simplex barycentric interpolation on a uniform tensor grid.
/// Guarantees `weights >= 0` and `sum(weights) == 1.0`.
pub fn simplex_interpolate(
    y: &[f64],
    x_lo: &[f64],
    x_hi: &[f64],
    points: &[usize],
    out_indices: &mut [i32],
    out_weights: &mut [f64],
) {
    let d = y.len();
    let mut strides = vec![1_usize; d];
    for i in (0..d - 1).rev() {
        strides[i] = strides[i + 1] * points[i + 1];
    }

    let mut base_cell = vec![0_usize; d];
    let mut frac = vec![0.0_f64; d];
    for i in 0..d {
        let segs = (points[i] - 1) as f64;
        let scaled = ((y[i] - x_lo[i]) / (x_hi[i] - x_lo[i]) * segs).clamp(0.0, segs);
        let mut cell = scaled.floor() as usize;
        if cell >= points[i] - 1 {
            cell = points[i] - 2;
        }
        base_cell[i] = cell;
        frac[i] = (scaled - (cell as f64)).clamp(0.0, 1.0);
    }

    // Sort dimensions by descending fractional coordinate (Kuhn triangulation).
    let mut order: Vec<usize> = (0..d).collect();
    order.sort_by(|&a, &b| frac[b].total_cmp(&frac[a]));

    let mut vertex = base_cell.clone();
    let mut flat = 0_usize;
    for i in 0..d {
        flat += vertex[i] * strides[i];
    }

    out_indices[0] = flat as i32;
    out_weights[0] = 1.0 - frac[order[0]];
    for step in 0..d {
        let dim = order[step];
        vertex[dim] += 1;
        flat += strides[dim];
        out_indices[step + 1] = flat as i32;
        let w = if step + 1 < d {
            frac[dim] - frac[order[step + 1]]
        } else {
            frac[dim]
        };
        out_weights[step + 1] = w.max(0.0);
    }
}

/// Evaluate optional quadratic LQR terminal ellipsoid `(x - x_eq)^T P (x - x_eq) <= c_max`.
/// Returns `Some(H(quad))` if inside the terminal region, else `None`.
#[inline]
pub fn terminal_lqr_harmonic(
    y: &[f64],
    x_eq: &[f64],
    p_mat: &[f64],
    c_max: f64,
) -> Option<f64> {
    let d = y.len();
    let mut quad = 0.0;
    for i in 0..d {
        let di = y[i] - x_eq[i];
        let mut row_sum = 0.0;
        for j in 0..d {
            row_sum += p_mat[i * d + j] * (y[j] - x_eq[j]);
        }
        quad += di * row_sum;
    }
    if quad.is_finite() && quad >= 0.0 && quad <= c_max {
        Some(quad / (1.0 + quad))
    } else {
        None
    }
}

/// Assemble a complete uniform transport table in Rust for `(n_nodes, n_actions)`.
/// Returns the count of Picard convergence failures (`> 0` signals Python fallback).
pub fn build_uniform_transport(
    dyn_tape: &Tape,
    cost_tape: Option<&Tape>,
    d: usize,
    m: usize,
    points: &[usize],
    x_lo: &[f64],
    x_hi: &[f64],
    nodes_flat: &[f64],
    actions_flat: &[f64],
    dt: f64,
    max_picard: usize,
    picard_tol: f64,
    lqr_opt: Option<(&[f64], &[f64], f64)>,
    out_adm: &mut [i32],
    out_costs: &mut [f64],
    out_indices: &mut [i32],
    out_weights: &mut [f64],
    out_terminal: &mut [f64],
) -> Result<usize, StepOutcome> {
    let n = nodes_flat.len() / d;
    let a = actions_flat.len() / m;
    let k = d + 1;

    let mut ws_dyn = TapeWorkspace::default();
    let mut ws_cost = TapeWorkspace::default();
    let mut y_buf = vec![0.0; d];
    let mut picard_failures = 0_usize;

    for i in 0..n {
        let x = &nodes_flat[i * d..(i + 1) * d];
        for act in 0..a {
            let pa = i * a + act;
            let u = &actions_flat[act * m..(act + 1) * m];
            let (outcome, cost) = trapezoidal_picard(
                dyn_tape,
                cost_tape,
                x,
                u,
                dt,
                x_lo,
                x_hi,
                max_picard,
                picard_tol,
                &mut ws_dyn,
                &mut ws_cost,
                &mut y_buf,
            );
            match outcome {
                StepOutcome::Ok => {
                    out_adm[pa] = 1;
                    out_costs[pa] = cost;
                    simplex_interpolate(
                        &y_buf,
                        x_lo,
                        x_hi,
                        points,
                        &mut out_indices[pa * k..(pa + 1) * k],
                        &mut out_weights[pa * k..(pa + 1) * k],
                    );
                    out_terminal[pa] = lqr_opt
                        .and_then(|(xeq, pmat, cmax)| terminal_lqr_harmonic(&y_buf, xeq, pmat, cmax))
                        .unwrap_or(f64::NAN);
                }
                StepOutcome::PicardFailed => {
                    picard_failures += 1;
                    out_adm[pa] = 0;
                    out_costs[pa] = f64::INFINITY;
                    out_terminal[pa] = f64::NAN;
                    for c in 0..k {
                        out_indices[pa * k + c] = 0;
                        out_weights[pa * k + c] = 0.0;
                    }
                }
                StepOutcome::EvalError => return Err(outcome),
                StepOutcome::DomainExit => {
                    out_adm[pa] = 0;
                    out_costs[pa] = f64::INFINITY;
                    out_terminal[pa] = f64::NAN;
                    for c in 0..k {
                        out_indices[pa * k + c] = 0;
                        out_weights[pa * k + c] = 0.0;
                    }
                }
            }
        }
    }
    Ok(picard_failures)
}

/// Mesh-agnostic implicit trapezoidal Picard step for arbitrary `(n_nodes, n_actions)`.
/// Returns the count of Picard convergence failures (`> 0` signals Python fallback).
#[allow(clippy::too_many_arguments)]
pub fn advance_nodes_actions(
    dyn_tape: &Tape,
    cost_tape: Option<&Tape>,
    d: usize,
    m: usize,
    x_lo: &[f64],
    x_hi: &[f64],
    nodes_flat: &[f64],
    actions_flat: &[f64],
    dt: f64,
    max_picard: usize,
    picard_tol: f64,
    out_adm: &mut [i32],
    out_costs: &mut [f64],
    out_next_flat: &mut [f64],
) -> Result<usize, StepOutcome> {
    let n = nodes_flat.len() / d;
    let a = actions_flat.len() / m;
    let mut ws_dyn = TapeWorkspace::default();
    let mut ws_cost = TapeWorkspace::default();
    let mut y_buf = vec![0.0; d];
    let mut picard_failures = 0_usize;

    for i in 0..n {
        let x = &nodes_flat[i * d..(i + 1) * d];
        for act in 0..a {
            let pa = i * a + act;
            let u = &actions_flat[act * m..(act + 1) * m];
            let (outcome, cost) = trapezoidal_picard(
                dyn_tape,
                cost_tape,
                x,
                u,
                dt,
                x_lo,
                x_hi,
                max_picard,
                picard_tol,
                &mut ws_dyn,
                &mut ws_cost,
                &mut y_buf,
            );
            match outcome {
                StepOutcome::Ok => {
                    out_adm[pa] = 1;
                    out_costs[pa] = cost;
                    out_next_flat[pa * d..(pa + 1) * d].copy_from_slice(&y_buf);
                }
                StepOutcome::PicardFailed => {
                    picard_failures += 1;
                    out_adm[pa] = 0;
                    out_costs[pa] = f64::INFINITY;
                    out_next_flat[pa * d..(pa + 1) * d].copy_from_slice(x);
                }
                StepOutcome::EvalError => return Err(outcome),
                StepOutcome::DomainExit => {
                    out_adm[pa] = 0;
                    out_costs[pa] = f64::INFINITY;
                    out_next_flat[pa * d..(pa + 1) * d].copy_from_slice(x);
                }
            }
        }
    }
    Ok(picard_failures)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn simplex_weights_are_nonnegative_and_sum_to_one() {
        let mut inds = [0_i32; 3];
        let mut wts = [0.0_f64; 3];
        simplex_interpolate(
            &[0.25, -0.35],
            &[-1.0, -1.0],
            &[1.0, 1.0],
            &[11, 11],
            &mut inds,
            &mut wts,
        );
        assert!(wts.iter().all(|&w| w >= 0.0));
        assert!((wts.iter().sum::<f64>() - 1.0).abs() < 1e-14);
    }

    #[test]
    fn stiff_dynamics_triggers_picard_failure_signal() {
        // x' = -100 * x with dt = 0.1 -> Picard Lipschitz = 5 > 1 (diverges)
        let dyn_tape = Tape::from_parts(
            2,
            &[1, 0, 6],
            &[0, -1, 0],
            &[-1, -1, 1],
            &[0.0, -100.0, 0.0],
            &[1, 0, 1],
            &[2],
        )
        .unwrap();
        let mut ws_d = TapeWorkspace::default();
        let mut ws_c = TapeWorkspace::default();
        let mut y = [0.0];
        let (outcome, _) = trapezoidal_picard(
            &dyn_tape,
            None,
            &[0.5],
            &[0.0],
            0.1,
            &[-2.0],
            &[2.0],
            20,
            1e-12,
            &mut ws_d,
            &mut ws_c,
            &mut y,
        );
        assert_eq!(outcome, StepOutcome::PicardFailed);
    }
}
