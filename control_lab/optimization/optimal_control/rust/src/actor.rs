//! Reverse-mode RK4 adjoint, harmonic return BPTT, and actor loss terms in f64
//! (Phase 13 Stage 2 — WP-V2-P13-05-F6-ACTOR).

use crate::tape::{Tape, TapeError, TapeWorkspace};

/// Exact analytical value and partial derivatives `(val, d_g, d_z)` of
/// `H_compose(g, z) = (z + g*(1 - z)) / (1 + g*(1 - z))`.
#[inline]
pub fn harmonic_compose_with_grad(g: f64, z: f64) -> (f64, f64, f64) {
    let one_minus_z = 1.0 - z;
    let den = 1.0 + g * one_minus_z;
    let val = (z + g * one_minus_z) / den;
    let inv_den2 = 1.0 / (den * den);
    let dg = (one_minus_z * one_minus_z) * inv_den2;
    let dz = inv_den2;
    (val, dg, dz)
}

/// Forward + reverse-mode VJP of a multi-substep RK4 transition `[x0, u] -> (x_next, cost)`.
/// Given cotangents `(cot_x_next, cot_cost)`, computes exact `(dx0, du)`.
pub fn rk4_step_vjp(
    dyn_tape: &Tape,
    cost_tape: Option<&Tape>,
    x0: &[f64],
    u: &[f64],
    dt: f64,
    substeps: usize,
    cot_x_next: &[f64],
    cot_cost: f64,
    out_x_next: &mut [f64],
    out_cost: &mut f64,
    out_dx0: &mut [f64],
    out_du: &mut [f64],
) -> Result<(), TapeError> {
    let d = x0.len();
    let m = u.len();
    let h = dt / (substeps as f64);

    // Save per-substep states and RK4 stages for exact reverse-mode adjoint.
    let mut s1s: Vec<Vec<f64>> = Vec::with_capacity(substeps);
    let mut s2s: Vec<Vec<f64>> = Vec::with_capacity(substeps);
    let mut s3s: Vec<Vec<f64>> = Vec::with_capacity(substeps);
    let mut s4s: Vec<Vec<f64>> = Vec::with_capacity(substeps);

    let mut ws = TapeWorkspace::default();
    let mut xu = vec![0.0; d + m];
    xu[d..].copy_from_slice(u);

    let mut cur = x0.to_vec();

    let mut k1 = vec![0.0; d];
    let mut k2 = vec![0.0; d];
    let mut k3 = vec![0.0; d];
    let mut k4 = vec![0.0; d];
    let mut tmp = vec![0.0; d];

    for _ in 0..substeps {
        s1s.push(cur.clone());
        xu[..d].copy_from_slice(&cur);
        dyn_tape.forward_row(&xu, &mut ws, &mut k1)?;

        for i in 0..d {
            tmp[i] = cur[i] + 0.5 * h * k1[i];
        }
        s2s.push(tmp.clone());
        xu[..d].copy_from_slice(&tmp);
        dyn_tape.forward_row(&xu, &mut ws, &mut k2)?;

        for i in 0..d {
            tmp[i] = cur[i] + 0.5 * h * k2[i];
        }
        s3s.push(tmp.clone());
        xu[..d].copy_from_slice(&tmp);
        dyn_tape.forward_row(&xu, &mut ws, &mut k3)?;

        for i in 0..d {
            tmp[i] = cur[i] + h * k3[i];
        }
        s4s.push(tmp.clone());
        xu[..d].copy_from_slice(&tmp);
        dyn_tape.forward_row(&xu, &mut ws, &mut k4)?;

        for i in 0..d {
            cur[i] += h * (k1[i] / 6.0 + k2[i] / 3.0 + k3[i] / 3.0 + k4[i] / 6.0);
        }
    }

    out_x_next.copy_from_slice(&cur);

    rk4_saved_vjp(dyn_tape, cost_tape, x0, u, dt, substeps, cot_x_next,
        cot_cost, &cur, out_cost, out_dx0, out_du, |step, stage| match stage {
            0 => &s1s[step],
            1 => &s2s[step],
            2 => &s3s[step],
            _ => &s4s[step],
        })
}

pub(crate) fn rk4_saved_vjp<'a>(
    dyn_tape: &Tape,
    cost_tape: Option<&Tape>,
    x0: &[f64],
    u: &[f64],
    dt: f64,
    substeps: usize,
    cot_x_next: &[f64],
    cot_cost: f64,
    endpoint: &[f64],
    out_cost: &mut f64,
    out_dx0: &mut [f64],
    out_du: &mut [f64],
    stage: impl Fn(usize, usize) -> &'a [f64],
) -> Result<(), TapeError> {
    let d = x0.len();
    let m = u.len();
    let h = dt / substeps as f64;
    let mut ws = TapeWorkspace::default();
    let mut xu = vec![0.0; d + m];
    xu[d..].copy_from_slice(u);

    // Initialize adjoints from terminal state + macro-step trapezoidal cost.
    let mut adj_x = cot_x_next.to_vec();
    let mut adj_x0_extra = vec![0.0; d];
    let mut adj_u = vec![0.0; m];
    let mut grad_xu = vec![0.0; d + m];

    if let Some(ct) = cost_tape {
        let mut c0 = [0.0; 1];
        let mut c1 = [0.0; 1];
        let mut ws_c = TapeWorkspace::default();

        xu[..d].copy_from_slice(x0);
        ct.forward_row(&xu, &mut ws_c, &mut c0)?;
        if cot_cost != 0.0 {
            ct.backward_row(&[0.5 * dt * cot_cost], &mut ws_c, &mut grad_xu)?;
            for i in 0..d {
                adj_x0_extra[i] += grad_xu[i];
            }
            for j in 0..m {
                adj_u[j] += grad_xu[d + j];
            }
        }

        xu[..d].copy_from_slice(endpoint);
        ct.forward_row(&xu, &mut ws_c, &mut c1)?;
        if cot_cost != 0.0 {
            ct.backward_row(&[0.5 * dt * cot_cost], &mut ws_c, &mut grad_xu)?;
            for i in 0..d {
                adj_x[i] += grad_xu[i];
            }
            for j in 0..m {
                adj_u[j] += grad_xu[d + j];
            }
        }
        *out_cost = 0.5 * dt * (c0[0] + c1[0]);
    } else {
        *out_cost = dt;
    }

    let mut dk1 = vec![0.0; d];
    let mut dk2 = vec![0.0; d];
    let mut dk3 = vec![0.0; d];
    let mut dk4 = vec![0.0; d];
    let mut dummy_out = vec![0.0; d];

    // Reverse sweep over RK4 substeps.
    for s in (0..substeps).rev() {
        for i in 0..d {
            dk4[i] = (h / 6.0) * adj_x[i];
            dk3[i] = (h / 3.0) * adj_x[i];
            dk2[i] = (h / 3.0) * adj_x[i];
            dk1[i] = (h / 6.0) * adj_x[i];
        }

        // Stage 4: s4 = x + h * k3
        xu[..d].copy_from_slice(stage(s, 3));
        dyn_tape.forward_row(&xu, &mut ws, &mut dummy_out)?;
        dyn_tape.backward_row(&dk4, &mut ws, &mut grad_xu)?;
        for i in 0..d {
            adj_x[i] += grad_xu[i];
            dk3[i] += h * grad_xu[i];
        }
        for j in 0..m {
            adj_u[j] += grad_xu[d + j];
        }

        // Stage 3: s3 = x + 0.5 * h * k2
        xu[..d].copy_from_slice(stage(s, 2));
        dyn_tape.forward_row(&xu, &mut ws, &mut dummy_out)?;
        dyn_tape.backward_row(&dk3, &mut ws, &mut grad_xu)?;
        for i in 0..d {
            adj_x[i] += grad_xu[i];
            dk2[i] += 0.5 * h * grad_xu[i];
        }
        for j in 0..m {
            adj_u[j] += grad_xu[d + j];
        }

        // Stage 2: s2 = x + 0.5 * h * k1
        xu[..d].copy_from_slice(stage(s, 1));
        dyn_tape.forward_row(&xu, &mut ws, &mut dummy_out)?;
        dyn_tape.backward_row(&dk2, &mut ws, &mut grad_xu)?;
        for i in 0..d {
            adj_x[i] += grad_xu[i];
            dk1[i] += 0.5 * h * grad_xu[i];
        }
        for j in 0..m {
            adj_u[j] += grad_xu[d + j];
        }

        // Stage 1: s1 = x
        xu[..d].copy_from_slice(stage(s, 0));
        dyn_tape.forward_row(&xu, &mut ws, &mut dummy_out)?;
        dyn_tape.backward_row(&dk1, &mut ws, &mut grad_xu)?;
        for i in 0..d {
            adj_x[i] += grad_xu[i];
        }
        for j in 0..m {
            adj_u[j] += grad_xu[d + j];
        }
    }

    for i in 0..d {
        out_dx0[i] = adj_x[i] + adj_x0_extra[i];
    }
    out_du.copy_from_slice(&adj_u);
    Ok(())
}

/// Batched RK4 forward + reverse-mode VJP over `n_rows` transitions.
/// Invalid rows (tape domain/numeric error) receive `out_valid[r] = 0` and zeroed gradients.
#[allow(clippy::too_many_arguments)]
pub fn rk4_batch_vjp(
    dyn_tape: &Tape,
    cost_tape: Option<&Tape>,
    x0_batch: &[f64],
    u_batch: &[f64],
    d: usize,
    m: usize,
    dt: f64,
    substeps: usize,
    cot_x_batch: &[f64],
    cot_cost_batch: &[f64],
    out_x_batch: &mut [f64],
    out_cost_batch: &mut [f64],
    out_dx0_batch: &mut [f64],
    out_du_batch: &mut [f64],
    out_valid: &mut [i32],
) -> Result<(), TapeError> {
    if d == 0 || m == 0 || substeps == 0 || !dt.is_finite() || dt <= 0.0 {
        return Err(TapeError::InvalidGraph);
    }
    let n_rows = out_valid.len();
    if x0_batch.len() != n_rows * d
        || u_batch.len() != n_rows * m
        || cot_x_batch.len() != n_rows * d
        || cot_cost_batch.len() != n_rows
        || out_x_batch.len() != n_rows * d
        || out_cost_batch.len() != n_rows
        || out_dx0_batch.len() != n_rows * d
        || out_du_batch.len() != n_rows * m
    {
        return Err(TapeError::InvalidGraph);
    }
    for r in 0..n_rows {
        let xd = r * d..(r + 1) * d;
        let um = r * m..(r + 1) * m;
        let mut cost_val = 0.0;
        match rk4_step_vjp(
            dyn_tape,
            cost_tape,
            &x0_batch[xd.clone()],
            &u_batch[um.clone()],
            dt,
            substeps,
            &cot_x_batch[xd.clone()],
            cot_cost_batch[r],
            &mut out_x_batch[xd.clone()],
            &mut cost_val,
            &mut out_dx0_batch[xd.clone()],
            &mut out_du_batch[um.clone()],
        ) {
            Ok(()) => {
                out_cost_batch[r] = cost_val;
                out_valid[r] = 1;
            }
            Err(_) => {
                out_x_batch[xd.clone()].copy_from_slice(&x0_batch[xd.clone()]);
                out_cost_batch[r] = 0.0;
                out_dx0_batch[xd].fill(0.0);
                out_du_batch[um].fill(0.0);
                out_valid[r] = 0;
            }
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn rk4_vjp_matches_central_finite_differences() {
        // x0' = -0.5*x0 + sin(u), cost = 0.2 + x0^2 + 0.5*u^2
        // dyn: 0:x0, 1:u, 2:const(-0.5), 3:*(2,0), 4:sin(1), 5:+(3,4)
        let dyn_tape = Tape::from_parts(
            2,
            &[1, 1, 0, 6, 9, 4],
            &[0, 1, -1, 2, 1, 3],
            &[-1, -1, -1, 0, -1, 4],
            &[0.0, 0.0, -0.5, 0.0, 0.0, 0.0],
            &[1, 1, 0, 1, 1, 1],
            &[5],
        )
        .unwrap();
        // cost: 0:x0, 1:u, 2:const(0.2), 3:*(0,0), 4:const(0.5), 5:*(1,1), 6:*(4,5), 7:+(2,3), 8:+(7,6)
        let cost_tape = Tape::from_parts(
            2,
            &[1, 1, 0, 6, 0, 6, 6, 4, 4],
            &[0, 1, -1, 0, -1, 1, 4, 2, 7],
            &[-1, -1, -1, 0, -1, 1, 5, 3, 6],
            &[0.0, 0.0, 0.2, 0.0, 0.5, 0.0, 0.0, 0.0, 0.0],
            &[1, 1, 0, 1, 0, 1, 1, 1, 1],
            &[8],
        )
        .unwrap();

        let x0 = [0.65];
        let u = [0.35];
        let cot_x = [1.3];
        let cot_c = 0.7;
        let mut x_next = [0.0];
        let mut cost = 0.0;
        let mut dx0 = [0.0];
        let mut du = [0.0];
        rk4_step_vjp(
            &dyn_tape,
            Some(&cost_tape),
            &x0,
            &u,
            0.1,
            3,
            &cot_x,
            cot_c,
            &mut x_next,
            &mut cost,
            &mut dx0,
            &mut du,
        )
        .unwrap();

        let eps = 1e-6;
        let eval_obj = |xv: f64, uv: f64| {
            let mut xn = [0.0];
            let mut c = 0.0;
            let mut g1 = [0.0];
            let mut g2 = [0.0];
            rk4_step_vjp(
                &dyn_tape,
                Some(&cost_tape),
                &[xv],
                &[uv],
                0.1,
                3,
                &[0.0],
                0.0,
                &mut xn,
                &mut c,
                &mut g1,
                &mut g2,
            )
            .unwrap();
            cot_x[0] * xn[0] + cot_c * c
        };
        let fd_x = (eval_obj(x0[0] + eps, u[0]) - eval_obj(x0[0] - eps, u[0])) / (2.0 * eps);
        let fd_u = (eval_obj(x0[0], u[0] + eps) - eval_obj(x0[0], u[0] - eps)) / (2.0 * eps);
        assert!((dx0[0] - fd_x).abs() < 1e-9);
        assert!((du[0] - fd_u).abs() < 1e-9);
    }

    #[test]
    fn harmonic_compose_grad_matches_fd() {
        let (v, dg, dz) = harmonic_compose_with_grad(0.45, 0.32);
        let eps = 1e-6;
        let f = |g: f64, z: f64| (z + g * (1.0 - z)) / (1.0 + g * (1.0 - z));
        assert!((v - f(0.45, 0.32)).abs() < 1e-14);
        assert!((dg - (f(0.45 + eps, 0.32) - f(0.45 - eps, 0.32)) / (2.0 * eps)).abs() < 1e-9);
        assert!((dz - (f(0.45, 0.32 + eps) - f(0.45, 0.32 - eps)) / (2.0 * eps)).abs() < 1e-9);
    }
}
