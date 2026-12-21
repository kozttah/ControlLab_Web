//! Batch RK4 integration, trapezoidal stage cost, harmonic composition, and
//! frozen-critic greedy VI search in f64 (Phase 13 Stage 2).

use crate::tape::{Tape, TapeWorkspace};

#[inline]
pub fn harmonic_compose(stage_cost: f64, next_z: f64) -> f64 {
    let one_minus_z = 1.0 - next_z;
    let num = next_z + stage_cost * one_minus_z;
    let den = 1.0 + stage_cost * one_minus_z;
    (num / den).clamp(0.0, 1.0)
}

#[inline]
pub fn in_box(x: &[f64], lo: &[f64], hi: &[f64]) -> bool {
    for i in 0..x.len() {
        let v = x[i];
        if !v.is_finite() || v < lo[i] || v > hi[i] {
            return false;
        }
    }
    true
}

#[derive(Clone, Debug)]
pub struct Rk4StepResult {
    pub x_next: Vec<f64>,
    pub cost: f64,
    pub admissible: bool,
    pub terminal: bool,
}

/// Integrate one control step `[0, dt]` with `substeps` RK4 substeps,
/// trapezoidal stage cost (time-optimal when `cost_tape` is `None`),
/// domain bounds check, and first-contact absorbing target check.
pub fn rk4_step_and_cost(
    dyn_tape: &Tape,
    cost_tape: Option<&Tape>,
    x0: &[f64],
    u: &[f64],
    dt: f64,
    substeps: usize,
    x_lo: &[f64],
    x_hi: &[f64],
    t_lo: &[f64],
    t_hi: &[f64],
    ws_dyn: &mut TapeWorkspace,
    ws_cost: &mut TapeWorkspace,
) -> Rk4StepResult {
    rk4_step_retained(dyn_tape, cost_tape, x0, u, dt, substeps, x_lo, x_hi,
        t_lo, t_hi, ws_dyn, ws_cost, None)
}

pub(crate) fn rk4_step_retained(
    dyn_tape: &Tape,
    cost_tape: Option<&Tape>,
    x0: &[f64],
    u: &[f64],
    dt: f64,
    substeps: usize,
    x_lo: &[f64],
    x_hi: &[f64],
    t_lo: &[f64],
    t_hi: &[f64],
    ws_dyn: &mut TapeWorkspace,
    ws_cost: &mut TapeWorkspace,
    mut retained: Option<&mut [f64]>,
) -> Rk4StepResult {
    let d = x0.len();
    let m = u.len();
    let h = dt / (substeps as f64);

    let mut x = x0.to_vec();
    if !in_box(&x, x_lo, x_hi) {
        return Rk4StepResult {
            x_next: x,
            cost: f64::INFINITY,
            admissible: false,
            terminal: false,
        };
    }
    if !t_lo.is_empty() && in_box(&x, t_lo, t_hi) {
        return Rk4StepResult {
            x_next: x,
            cost: 0.0,
            admissible: true,
            terminal: true,
        };
    }

    let mut xu = vec![0.0; d + m];
    xu[d..].copy_from_slice(u);
    let mut k1 = vec![0.0; d];
    let mut k2 = vec![0.0; d];
    let mut k3 = vec![0.0; d];
    let mut k4 = vec![0.0; d];
    let mut x_tmp = vec![0.0; d];
    let mut c_buf = [0.0_f64; 1];

    for step in 0..substeps {
        if let Some(buf) = retained.as_deref_mut() {
            buf[4 * step * d..(4 * step + 1) * d].copy_from_slice(&x);
        }
        xu[..d].copy_from_slice(&x);
        if dyn_tape.forward_row(&xu, ws_dyn, &mut k1).is_err() {
            return Rk4StepResult {
                x_next: x,
                cost: f64::INFINITY,
                admissible: false,
                terminal: false,
            };
        }
        for i in 0..d {
            x_tmp[i] = x[i] + 0.5 * h * k1[i];
        }
        if !in_box(&x_tmp, x_lo, x_hi) {
            return Rk4StepResult {
                x_next: x_tmp,
                cost: f64::INFINITY,
                admissible: false,
                terminal: false,
            };
        }
        xu[..d].copy_from_slice(&x_tmp);
        if let Some(buf) = retained.as_deref_mut() {
            buf[(4 * step + 1) * d..(4 * step + 2) * d].copy_from_slice(&x_tmp);
        }
        if dyn_tape.forward_row(&xu, ws_dyn, &mut k2).is_err() {
            return Rk4StepResult {
                x_next: x,
                cost: f64::INFINITY,
                admissible: false,
                terminal: false,
            };
        }
        for i in 0..d {
            x_tmp[i] = x[i] + 0.5 * h * k2[i];
        }
        if !in_box(&x_tmp, x_lo, x_hi) {
            return Rk4StepResult {
                x_next: x_tmp,
                cost: f64::INFINITY,
                admissible: false,
                terminal: false,
            };
        }
        xu[..d].copy_from_slice(&x_tmp);
        if let Some(buf) = retained.as_deref_mut() {
            buf[(4 * step + 2) * d..(4 * step + 3) * d].copy_from_slice(&x_tmp);
        }
        if dyn_tape.forward_row(&xu, ws_dyn, &mut k3).is_err() {
            return Rk4StepResult {
                x_next: x,
                cost: f64::INFINITY,
                admissible: false,
                terminal: false,
            };
        }
        for i in 0..d {
            x_tmp[i] = x[i] + h * k3[i];
        }
        if !in_box(&x_tmp, x_lo, x_hi) {
            return Rk4StepResult {
                x_next: x_tmp,
                cost: f64::INFINITY,
                admissible: false,
                terminal: false,
            };
        }
        xu[..d].copy_from_slice(&x_tmp);
        if let Some(buf) = retained.as_deref_mut() {
            buf[(4 * step + 3) * d..(4 * step + 4) * d].copy_from_slice(&x_tmp);
        }
        if dyn_tape.forward_row(&xu, ws_dyn, &mut k4).is_err() {
            return Rk4StepResult {
                x_next: x,
                cost: f64::INFINITY,
                admissible: false,
                terminal: false,
            };
        }

        for i in 0..d {
            x[i] += h * (k1[i] / 6.0 + k2[i] / 3.0 + k3[i] / 3.0 + k4[i] / 6.0);
        }
        if !in_box(&x, x_lo, x_hi) {
            return Rk4StepResult {
                x_next: x,
                cost: f64::INFINITY,
                admissible: false,
                terminal: false,
            };
        }
    }

    let terminal = !t_lo.is_empty() && in_box(&x, t_lo, t_hi);
    let total_cost = if let Some(ct) = cost_tape {
        xu[..d].copy_from_slice(x0);
        if ct.forward_row(&xu, ws_cost, &mut c_buf).is_err() || c_buf[0] < 0.0 {
            return Rk4StepResult {
                x_next: x,
                cost: f64::INFINITY,
                admissible: false,
                terminal: false,
            };
        }
        let l0 = c_buf[0];
        xu[..d].copy_from_slice(&x);
        if ct.forward_row(&xu, ws_cost, &mut c_buf).is_err() || c_buf[0] < 0.0 {
            return Rk4StepResult {
                x_next: x,
                cost: f64::INFINITY,
                admissible: false,
                terminal: false,
            };
        }
        let l1 = c_buf[0];
        0.5 * dt * (l0 + l1)
    } else {
        dt
    };

    Rk4StepResult {
        x_next: x,
        cost: total_cost,
        admissible: true,
        terminal,
    }
}

/// Evaluate a batch of `(x, u)` pairs through RK4 + trapezoidal cost.
pub fn rk4_batch(
    dyn_tape: &Tape,
    cost_tape: Option<&Tape>,
    x_batch: &[f64],
    u_batch: &[f64],
    d: usize,
    m: usize,
    dt: f64,
    substeps: usize,
    x_lo: &[f64],
    x_hi: &[f64],
    t_lo: &[f64],
    t_hi: &[f64],
    out_x_next: &mut [f64],
    out_cost: &mut [f64],
    out_admissible: &mut [i32],
    out_terminal: &mut [i32],
) -> Result<(), i32> {
    rk4_batch_retained(dyn_tape, cost_tape, x_batch, u_batch, d, m, dt, substeps,
        x_lo, x_hi, t_lo, t_hi, out_x_next, out_cost, out_admissible, out_terminal, None)
}

pub(crate) fn rk4_batch_retained(
    dyn_tape: &Tape,
    cost_tape: Option<&Tape>,
    x_batch: &[f64],
    u_batch: &[f64],
    d: usize,
    m: usize,
    dt: f64,
    substeps: usize,
    x_lo: &[f64],
    x_hi: &[f64],
    t_lo: &[f64],
    t_hi: &[f64],
    out_x_next: &mut [f64],
    out_cost: &mut [f64],
    out_admissible: &mut [i32],
    out_terminal: &mut [i32],
    mut retained: Option<&mut [f64]>,
) -> Result<(), i32> {
    if d == 0 || m == 0 || substeps == 0 || dt <= 0.0 || !dt.is_finite() {
        return Err(1);
    }
    if x_batch.len() % d != 0 {
        return Err(1);
    }
    let rows = x_batch.len() / d;
    if u_batch.len() != rows * m
        || out_x_next.len() != rows * d
        || out_cost.len() != rows
        || out_admissible.len() != rows
        || out_terminal.len() != rows
    {
        return Err(1);
    }
    let stride = 4 * d * substeps;
    if retained.as_ref().is_some_and(|buf| buf.len() != rows * stride) {
        return Err(1);
    }
    let mut ws_dyn = TapeWorkspace::default();
    let mut ws_cost = TapeWorkspace::default();
    for r in 0..rows {
        let res = rk4_step_retained(
            dyn_tape,
            cost_tape,
            &x_batch[r * d..(r + 1) * d],
            &u_batch[r * m..(r + 1) * m],
            dt,
            substeps,
            x_lo,
            x_hi,
            t_lo,
            t_hi,
            &mut ws_dyn,
            &mut ws_cost,
            retained.as_deref_mut().map(|buf| &mut buf[r * stride..(r + 1) * stride]),
        );
        out_x_next[r * d..(r + 1) * d].copy_from_slice(&res.x_next);
        out_cost[r] = res.cost;
        out_admissible[r] = if res.admissible { 1 } else { 0 };
        out_terminal[r] = if res.terminal { 1 } else { 0 };
    }
    Ok(())
}

/// Deterministic greedy selection across a candidate grid for each state,
/// with optional damped Gauss–Newton 1D/box refinement on the best action.
pub fn select_best_candidate(
    scores: &[f64],
    admissible: &[bool],
    tie_tol: f64,
) -> Option<(usize, f64)> {
    let mut best: Option<(usize, f64)> = None;
    for (i, (&s, &ok)) in scores.iter().zip(admissible.iter()).enumerate() {
        if !ok || !s.is_finite() {
            continue;
        }
        match best {
            None => best = Some((i, s)),
            Some((_, bs)) => {
                if s < bs - tie_tol {
                    best = Some((i, s));
                }
            }
        }
    }
    best
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn rk4_linear_decay_and_target_contact() {
        // x0' = -0.5*x0 + u  -> nodes: 0:sym(x0), 1:sym(u), 2:const(-0.5), 3:*(2,0), 4:+(3,1)
        let dyn_tape = Tape::from_parts(
            2,
            &[1, 1, 0, 6, 4],
            &[0, 1, -1, 2, 3],
            &[-1, -1, -1, 0, 1],
            &[0.0, 0.0, -0.5, 0.0, 0.0],
            &[1, 1, 0, 1, 1],
            &[4],
        )
        .unwrap();
        let mut ws_d = TapeWorkspace::default();
        let mut ws_c = TapeWorkspace::default();
        let res = rk4_step_and_cost(
            &dyn_tape,
            None,
            &[0.8],
            &[-0.4],
            0.05,
            2,
            &[-2.0],
            &[2.0],
            &[-0.1],
            &[0.1],
            &mut ws_d,
            &mut ws_c,
        );
        assert!(res.admissible);
        assert!(!res.terminal);
        assert!((res.cost - 0.05).abs() < 1e-14);
        let x_eq = -0.8_f64;
        let expected = x_eq + (0.8 - x_eq) * (-0.025_f64).exp();
        assert!((res.x_next[0] - expected).abs() < 1e-11);
    }

    #[test]
    fn harmonic_compose_and_deterministic_tie_break() {
        assert_eq!(harmonic_compose(0.5, 1.0), 1.0);
        let z = harmonic_compose(0.25, 0.5);
        assert!((z - 0.625 / 1.125).abs() < 1e-14);
        let best = select_best_candidate(&[0.42, 0.42 - 1e-15, 0.40], &[true, true, false], 1e-12);
        assert_eq!(best, Some((0, 0.42)));
    }
}
