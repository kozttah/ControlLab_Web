//! Full conventional GPI Gauss-Newton batch proposal and critic MLP forward kernel.
//!
//! Preserves exact scalar `meshless_greedy.py` mathematics:
//! - free-coordinate normalization (`center = 0.5*lo + 0.5*hi`, `half = 0.5*hi - 0.5*lo`)
//! - fixed incumbent tail scale (`reference = 0 if terminal else max(0, 0.5 * logit)`)
//! - scalar/symbolic (`sqrt(g)`) and trapezoidal quadratic stage residuals
//! - central and clipped/inadmissible one-sided stencils (`h = 2e-5`)
//! - dense normal equations `J^T J + max(1e-12, 1e-6 * ||J||_F^2) I`, partial pivoting
//! - infinity-norm trust region (`0.5 / max(0.5, ||d||_inf)`)
//! - 8-step halving backtracking line search with strict `< original - 64*eps` acceptance

use std::slice;

const MAX_BATCH: usize = 128;
const MAX_STATE: usize = 20;
const MAX_ACTION: usize = 8;
const MAX_MLP_LAYERS: usize = 10;
const MAX_MLP_WIDTH: usize = 256;
const MAX_MLP_PARAMS: usize = 262_144;
const STENCIL_H: f64 = 2e-5;
const EXP_OVERFLOW_LIMIT: f64 = 709.782_712_893_384;

pub const REASON_ACCEPTED: i32 = 0;
pub const REASON_NO_ADMISSIBLE: i32 = 1;
pub const REASON_NO_FREE_COORDINATE: i32 = 2;
pub const REASON_NONFINITE_RESIDUAL: i32 = 3;
pub const REASON_STENCIL_INADMISSIBLE: i32 = 4;
pub const REASON_FLAT_DERIVATIVE: i32 = 5;
pub const REASON_NONFINITE_STEP: i32 = 6;
pub const REASON_NUMERICAL_REFINEMENT_FAILURE: i32 = 7;
pub const REASON_BACKTRACKING_REJECTED: i32 = 8;

const REJ_INVALID_ACTION: usize = 0;
const REJ_INADMISSIBLE_TRANSITION: usize = 1;
const REJ_INVALID_COST: usize = 2;
const REJ_NONFINITE_TRANSITION: usize = 3;
const REJ_INVALID_CRITIC: usize = 4;
const REJ_NUMERICAL_FAILURE: usize = 5;
const REJ_NO_Q_IMPROVEMENT: usize = 6;
const NUM_REJECT_KINDS: usize = 7;

const STATUS_OK: i32 = 0;
const STATUS_INADMISSIBLE: i32 = 1;
const STATUS_INVALID_COST: i32 = 2;
const STATUS_NONFINITE_TRANSITION: i32 = 3;
const STATUS_INVALID_CRITIC: i32 = 4;
const STATUS_NUMERICAL_FAILURE: i32 = 5;
const STATUS_INVALID_ACTION: i32 = 6;
const STATUS_LOGIT_FAILURE: i32 = 7;

/// Batched transition/critic callback for `cl_gpi_gn_propose_batch`.
///
/// All 10 arguments are pointer/integer types (`i32` on `wasm32`) for direct
/// compatibility with indirect-table trampolines.
///
/// `phase`: `0` = stencil, `1` = trial.
/// `out_w` and `out_logit`: initialized to `NaN` by Rust before invoking the
/// callback. When a native critic MLP is supplied and `out_term[r] == 0`,
/// leaving `out_w[r]` / `out_logit[r]` as `NaN` delegates critic evaluation
/// natively to Rust. Filling finite values overrides the critic (e.g. LQR
/// terminal or frozen-critic unit test).
pub type GpiGnEvalCallback = unsafe extern "C" fn(
    i32,
    usize,
    *const i32,
    *const f64,
    *mut f64,
    *mut f64,
    *mut i32,
    *mut f64,
    *mut f64,
    *mut i32,
) -> i32;

#[inline]
fn expit(x: f64) -> f64 {
    if x >= 0.0 {
        1.0 / (1.0 + (-x).exp())
    } else {
        let e = x.exp();
        e / (1.0 + e)
    }
}

#[inline]
fn harmonic_score(g: f64, w: f64) -> f64 {
    let z = g * (1.0 - w);
    (w + z) / (1.0 + z)
}

#[inline]
fn safe_exp(arg: f64) -> Result<f64, ()> {
    if arg.is_nan() {
        return Ok(f64::NAN);
    }
    if arg > EXP_OVERFLOW_LIMIT {
        return Err(());
    }
    let val = arg.exp();
    if !val.is_finite() {
        return Err(());
    }
    Ok(val)
}

struct CriticMlp<'a> {
    widths: Vec<usize>,
    param_offsets: Vec<usize>,
    params: &'a [f64],
    xc: Vec<f64>,
    xs: Vec<f64>,
    normalize: bool,
}

impl<'a> CriticMlp<'a> {
    unsafe fn from_abi(
        d: usize,
        layers: usize,
        widths_ptr: *const i32,
        param_count: usize,
        params_ptr: *const f64,
        state_lo_ptr: *const f64,
        state_hi_ptr: *const f64,
    ) -> Result<Option<Self>, i32> {
        if layers == 0 {
            return Ok(None);
        }
        if !(2..=MAX_MLP_LAYERS).contains(&layers) || widths_ptr.is_null() || params_ptr.is_null() {
            return Err(1);
        }
        let widths_raw = slice::from_raw_parts(widths_ptr, layers);
        let mut widths = Vec::with_capacity(layers);
        for &w in widths_raw {
            if w < 1 || (w as usize) > MAX_MLP_WIDTH {
                return Err(1);
            }
            widths.push(w as usize);
        }
        if widths[0] != d || *widths.last().unwrap() != 1 {
            return Err(1);
        }
        let mut param_offsets = Vec::with_capacity(layers);
        param_offsets.push(0);
        for pair in widths.windows(2) {
            let next = param_offsets.last().unwrap() + (pair[0] + 1) * pair[1];
            param_offsets.push(next);
        }
        let expected_params = *param_offsets.last().unwrap();
        if expected_params != param_count || expected_params > MAX_MLP_PARAMS {
            return Err(1);
        }
        let params = slice::from_raw_parts(params_ptr, param_count);
        if params.iter().any(|v| !v.is_finite()) {
            return Err(2);
        }
        let (xc, xs, normalize) = if !state_lo_ptr.is_null() && !state_hi_ptr.is_null() {
            let lo = slice::from_raw_parts(state_lo_ptr, d);
            let hi = slice::from_raw_parts(state_hi_ptr, d);
            let mut xc = Vec::with_capacity(d);
            let mut xs = Vec::with_capacity(d);
            for j in 0..d {
                let c = lo[j] * 0.5 + hi[j] * 0.5;
                let s = hi[j] * 0.5 - lo[j] * 0.5;
                if !lo[j].is_finite() || !hi[j].is_finite() || !s.is_finite() || s <= 0.0 {
                    return Err(1);
                }
                xc.push(c);
                xs.push(s);
            }
            (xc, xs, true)
        } else if state_lo_ptr.is_null() && state_hi_ptr.is_null() {
            (Vec::new(), Vec::new(), false)
        } else {
            return Err(1);
        };
        Ok(Some(Self {
            widths,
            param_offsets,
            params,
            xc,
            xs,
            normalize,
        }))
    }

    fn eval_row(&self, state: &[f64]) -> Result<(f64, f64), ()> {
        let d = self.widths[0];
        let mut buf_a = [0.0_f64; MAX_MLP_WIDTH];
        let mut buf_b = [0.0_f64; MAX_MLP_WIDTH];
        for j in 0..d {
            let x = if self.normalize {
                (state[j] - self.xc[j]) / self.xs[j]
            } else {
                state[j]
            };
            if !x.is_finite() {
                return Err(());
            }
            buf_a[j] = x;
        }
        let layers = self.widths.len();
        for layer in 0..layers - 1 {
            let ins = self.widths[layer];
            let outs = self.widths[layer + 1];
            let base = self.param_offsets[layer];
            let bias_base = base + ins * outs;
            buf_b[..outs].fill(0.0);
            for k in 0..ins {
                let inp = buf_a[k];
                let w_row = &self.params[base + k * outs..base + (k + 1) * outs];
                for j in 0..outs {
                    buf_b[j] += inp * w_row[j];
                }
            }
            for j in 0..outs {
                let sum = buf_b[j] + self.params[bias_base + j];
                if !sum.is_finite() {
                    return Err(());
                }
                if layer == layers - 2 {
                    return Ok((expit(sum), sum));
                }
                buf_b[j] = sum.max(0.0);
            }
            buf_a[..outs].copy_from_slice(&buf_b[..outs]);
        }
        Err(())
    }
}

/// Evaluate critic MLP forward in batch, returning `(w = expit(raw), logit = raw)`.
/// If `state_lo` and `state_hi` are non-null, normalizes physical states first.
#[no_mangle]
pub unsafe extern "C" fn cl_critic_mlp_forward_batch(
    rows: usize,
    d: usize,
    layers: usize,
    widths: *const i32,
    param_count: usize,
    params: *const f64,
    state_lo: *const f64,
    state_hi: *const f64,
    states: *const f64,
    out_w: *mut f64,
    out_logit: *mut f64,
) -> i32 {
    if rows == 0
        || rows > 512
        || !(1..=MAX_STATE).contains(&d)
        || states.is_null()
        || out_w.is_null()
        || out_logit.is_null()
    {
        return 1;
    }
    let critic = match CriticMlp::from_abi(d, layers, widths, param_count, params, state_lo, state_hi)
    {
        Ok(Some(c)) => c,
        Ok(None) => return 1,
        Err(rc) => return rc,
    };
    let x = slice::from_raw_parts(states, rows * d);
    let w_out = slice::from_raw_parts_mut(out_w, rows);
    let l_out = slice::from_raw_parts_mut(out_logit, rows);
    for r in 0..rows {
        match critic.eval_row(&x[r * d..(r + 1) * d]) {
            Ok((w, logit)) => {
                w_out[r] = w;
                l_out[r] = logit;
            }
            Err(()) => return 2,
        }
    }
    0
}

struct QuadStage<'a> {
    sqrt_dt_floor: f64,
    sqrt_dt_half: f64,
    sqrt_dt: f64,
    lq: &'a [f64],
    lr: &'a [f64],
    x_ref: &'a [f64],
    u_ref: &'a [f64],
    d: usize,
    m: usize,
}

impl<'a> QuadStage<'a> {
    fn write_stage(&self, x: &[f64], u: &[f64], y: &[f64], scale: f64, out: &mut [f64]) {
        let mut idx = 0;
        out[idx] = scale * self.sqrt_dt_floor;
        idx += 1;
        for row in 0..self.d {
            let mut sum = 0.0;
            let base = row * self.d;
            for col in 0..self.d {
                sum += self.lq[base + col] * (x[col] - self.x_ref[col]);
            }
            out[idx] = scale * (self.sqrt_dt_half * sum);
            idx += 1;
        }
        for row in 0..self.d {
            let mut sum = 0.0;
            let base = row * self.d;
            for col in 0..self.d {
                sum += self.lq[base + col] * (y[col] - self.x_ref[col]);
            }
            out[idx] = scale * (self.sqrt_dt_half * sum);
            idx += 1;
        }
        for row in 0..self.m {
            let mut sum = 0.0;
            let base = row * self.m;
            for col in 0..self.m {
                sum += self.lr[base + col] * (u[col] - self.u_ref[col]);
            }
            out[idx] = scale * (self.sqrt_dt * sum);
            idx += 1;
        }
    }
}

fn solve_dense(normal: &mut [f64], rhs: &mut [f64], f: usize) -> bool {
    for k in 0..f {
        let mut pivot = k;
        let mut max_val = normal[k * f + k].abs();
        for i in k + 1..f {
            let v = normal[i * f + k].abs();
            if v > max_val {
                max_val = v;
                pivot = i;
            }
        }
        if !max_val.is_finite() || max_val == 0.0 {
            return false;
        }
        if pivot != k {
            for j in 0..f {
                normal.swap(k * f + j, pivot * f + j);
            }
            rhs.swap(k, pivot);
        }
        let diag = normal[k * f + k];
        for i in k + 1..f {
            let factor = normal[i * f + k] / diag;
            for j in k + 1..f {
                normal[i * f + j] -= factor * normal[k * f + j];
            }
            rhs[i] -= factor * rhs[k];
        }
    }
    for i in (0..f).rev() {
        for k in i + 1..f {
            rhs[i] -= normal[i * f + k] * rhs[k];
        }
        rhs[i] /= normal[i * f + i];
    }
    true
}

#[derive(Clone)]
struct EvalRow {
    y: Vec<f64>,
    g: f64,
    w: f64,
    logit: f64,
    logit_error: bool,
    terminal: bool,
    score: f64,
}

fn actor_log_value(row: &EvalRow, has_logit: bool) -> Result<f64, ()> {
    if has_logit {
        if row.logit_error {
            Err(())
        } else {
            Ok(row.logit)
        }
    } else if row.w > 0.0 && row.w < 1.0 {
        Ok(row.w.ln() - (-row.w).ln_1p())
    } else {
        Err(())
    }
}

fn fill_residual(
    origin: &[f64],
    u: &[f64],
    row: &EvalRow,
    inc_terminal: bool,
    has_logit: bool,
    reference: f64,
    stage_scale: f64,
    quad: Option<&QuadStage<'_>>,
    out: &mut [f64],
) -> Result<(), ()> {
    let stage_dim = out.len() - 1;
    if let Some(q) = quad {
        q.write_stage(origin, u, &row.y, stage_scale, &mut out[..stage_dim]);
    } else {
        if row.g < 0.0 || !row.g.is_finite() {
            return Err(());
        }
        out[0] = stage_scale * row.g.sqrt();
    }
    let tail = if inc_terminal {
        0.0
    } else {
        let lv = actor_log_value(row, has_logit)?;
        safe_exp(0.5 * lv - reference)?
    };
    out[stage_dim] = tail;
    Ok(())
}

/// Full conventional GPI Gauss-Newton batch proposal kernel.
///
/// Returns `0` on normal completion, `1` on invalid ABI arguments, or a
/// non-zero status propagated from `callback` (e.g. cancellation).
#[no_mangle]
#[allow(clippy::too_many_arguments)]
pub unsafe extern "C" fn cl_gpi_gn_propose_batch(
    n: usize,
    d: usize,
    m: usize,
    lo_ptr: *const f64,
    hi_ptr: *const f64,
    origins_ptr: *const f64,
    inc_actions_ptr: *const f64,
    inc_y_ptr: *const f64,
    inc_g_ptr: *const f64,
    inc_w_ptr: *const f64,
    inc_logit_ptr: *const f64,
    inc_terminal_ptr: *const i32,
    inc_valid_ptr: *const i32,
    has_logit_flag: i32,
    has_quad_flag: i32,
    dt: f64,
    cost_floor: f64,
    lq_ptr: *const f64,
    lr_ptr: *const f64,
    x_ref_ptr: *const f64,
    u_ref_ptr: *const f64,
    critic_layers: usize,
    critic_widths_ptr: *const i32,
    critic_param_count: usize,
    critic_params_ptr: *const f64,
    state_lo_ptr: *const f64,
    state_hi_ptr: *const f64,
    callback: GpiGnEvalCallback,
    out_actions_ptr: *mut f64,
    out_scores_ptr: *mut f64,
    out_gains_ptr: *mut f64,
    out_reasons_ptr: *mut i32,
    out_evals_ptr: *mut i32,
    out_rejects_ptr: *mut i32,
    out_telemetry_ptr: *mut i32,
) -> i32 {
    if n == 0
        || n > MAX_BATCH
        || !(1..=MAX_STATE).contains(&d)
        || !(1..=MAX_ACTION).contains(&m)
        || lo_ptr.is_null()
        || hi_ptr.is_null()
        || origins_ptr.is_null()
        || inc_actions_ptr.is_null()
        || inc_y_ptr.is_null()
        || inc_g_ptr.is_null()
        || inc_w_ptr.is_null()
        || inc_logit_ptr.is_null()
        || inc_terminal_ptr.is_null()
        || inc_valid_ptr.is_null()
        || out_actions_ptr.is_null()
        || out_scores_ptr.is_null()
        || out_gains_ptr.is_null()
        || out_reasons_ptr.is_null()
        || out_evals_ptr.is_null()
        || out_rejects_ptr.is_null()
        || out_telemetry_ptr.is_null()
    {
        return 1;
    }

    let lo = slice::from_raw_parts(lo_ptr, m);
    let hi = slice::from_raw_parts(hi_ptr, m);
    for j in 0..m {
        if !lo[j].is_finite() || !hi[j].is_finite() || lo[j] > hi[j] {
            return 1;
        }
    }

    let critic = match CriticMlp::from_abi(
        d,
        critic_layers,
        critic_widths_ptr,
        critic_param_count,
        critic_params_ptr,
        state_lo_ptr,
        state_hi_ptr,
    ) {
        Ok(c) => c,
        Err(rc) => return rc,
    };

    let has_logit = has_logit_flag != 0;
    let quad = if has_quad_flag != 0 {
        if !dt.is_finite()
            || dt <= 0.0
            || !cost_floor.is_finite()
            || cost_floor < 0.0
            || lq_ptr.is_null()
            || lr_ptr.is_null()
            || x_ref_ptr.is_null()
            || u_ref_ptr.is_null()
        {
            return 1;
        }
        Some(QuadStage {
            sqrt_dt_floor: (dt * cost_floor).sqrt(),
            sqrt_dt_half: (dt / 2.0).sqrt(),
            sqrt_dt: dt.sqrt(),
            lq: slice::from_raw_parts(lq_ptr, d * d),
            lr: slice::from_raw_parts(lr_ptr, m * m),
            x_ref: slice::from_raw_parts(x_ref_ptr, d),
            u_ref: slice::from_raw_parts(u_ref_ptr, m),
            d,
            m,
        })
    } else {
        None
    };

    let origins = slice::from_raw_parts(origins_ptr, n * d);
    let inc_actions = slice::from_raw_parts(inc_actions_ptr, n * m);
    let inc_y = slice::from_raw_parts(inc_y_ptr, n * d);
    let inc_g = slice::from_raw_parts(inc_g_ptr, n);
    let inc_w = slice::from_raw_parts(inc_w_ptr, n);
    let inc_logit = slice::from_raw_parts(inc_logit_ptr, n);
    let inc_terminal = slice::from_raw_parts(inc_terminal_ptr, n);
    let inc_valid = slice::from_raw_parts(inc_valid_ptr, n);

    let out_actions = slice::from_raw_parts_mut(out_actions_ptr, n * m);
    let out_scores = slice::from_raw_parts_mut(out_scores_ptr, n);
    let out_gains = slice::from_raw_parts_mut(out_gains_ptr, n);
    let out_reasons = slice::from_raw_parts_mut(out_reasons_ptr, n);
    let out_evals = slice::from_raw_parts_mut(out_evals_ptr, n);
    let out_rejects = slice::from_raw_parts_mut(out_rejects_ptr, n * NUM_REJECT_KINDS);
    let out_telemetry = slice::from_raw_parts_mut(out_telemetry_ptr, 8);

    out_actions.copy_from_slice(inc_actions);
    out_gains.fill(0.0);
    out_evals.fill(0);
    out_rejects.fill(0);
    out_telemetry.fill(0);

    let free: Vec<usize> = (0..m).filter(|&j| hi[j] > lo[j]).collect();
    let f = free.len();
    let center: Vec<f64> = (0..m).map(|j| 0.5 * lo[j] + 0.5 * hi[j]).collect();
    let half: Vec<f64> = (0..m).map(|j| 0.5 * hi[j] - 0.5 * lo[j]).collect();
    let stage_dim = if quad.is_some() { 1 + d + d + m } else { 1 };
    let r_dim = stage_dim + 1;
    let tol = 64.0 * f64::EPSILON;

    let mut active = vec![false; n];
    let mut best_rows: Vec<EvalRow> = Vec::with_capacity(n);
    let mut v_base = vec![0.0_f64; n * f];
    let mut references = vec![0.0_f64; n];
    let mut stage_scales = vec![0.0_f64; n];
    let mut r_inc = vec![0.0_f64; n * r_dim];
    let mut jacobians = vec![0.0_f64; n * r_dim * f];

    let mut native_critic_rows: i32 = 0;

    for r in 0..n {
        if inc_valid[r] == 0 {
            out_scores[r] = 1.0;
            out_reasons[r] = REASON_NO_ADMISSIBLE;
            best_rows.push(EvalRow {
                y: vec![0.0; d],
                g: 0.0,
                w: 1.0,
                logit: 0.0,
                logit_error: false,
                terminal: false,
                score: 1.0,
            });
            continue;
        }
        let term = inc_terminal[r] != 0;
        let y_slice = &inc_y[r * d..(r + 1) * d];
        let mut w = inc_w[r];
        let mut lv = inc_logit[r];
        let mut lv_err = false;
        if !term && (w.is_nan() || (has_logit && lv.is_nan())) {
            if let Some(ref mlp) = critic {
                match mlp.eval_row(y_slice) {
                    Ok((cw, cl)) => {
                        if w.is_nan() {
                            w = cw;
                        }
                        if lv.is_nan() {
                            lv = cl;
                        }
                        native_critic_rows += 1;
                    }
                    Err(()) => {
                        lv_err = true;
                    }
                }
            } else if has_logit && lv.is_nan() {
                lv_err = true;
            }
        }
        let orig_score = harmonic_score(inc_g[r], w);
        out_scores[r] = orig_score;
        let row = EvalRow {
            y: y_slice.to_vec(),
            g: inc_g[r],
            w,
            logit: lv,
            logit_error: lv_err,
            terminal: term,
            score: orig_score,
        };
        if f == 0 {
            out_reasons[r] = REASON_NO_FREE_COORDINATE;
            best_rows.push(row);
            continue;
        }
        let act = &inc_actions[r * m..(r + 1) * m];
        for (c, &j) in free.iter().enumerate() {
            v_base[r * f + c] = (act[j] - center[j]) / half[j];
        }
        let reference = if term {
            0.0
        } else {
            match actor_log_value(&row, has_logit) {
                Ok(val) => {
                    let half_lv = 0.5 * val;
                    if half_lv.is_nan() {
                        f64::NAN
                    } else if half_lv > 0.0 {
                        half_lv
                    } else {
                        0.0
                    }
                }
                Err(()) => {
                    out_reasons[r] = REASON_NUMERICAL_REFINEMENT_FAILURE;
                    best_rows.push(row);
                    continue;
                }
            }
        };
        if !reference.is_finite() {
            out_reasons[r] = REASON_NONFINITE_RESIDUAL;
            best_rows.push(row);
            continue;
        }
        let stage_scale = match safe_exp(-reference) {
            Ok(s) => s,
            Err(()) => {
                out_reasons[r] = REASON_NUMERICAL_REFINEMENT_FAILURE;
                best_rows.push(row);
                continue;
            }
        };
        if fill_residual(
            &origins[r * d..(r + 1) * d],
            act,
            &row,
            term,
            has_logit,
            reference,
            stage_scale,
            quad.as_ref(),
            &mut r_inc[r * r_dim..(r + 1) * r_dim],
        )
        .is_err()
        {
            out_reasons[r] = REASON_NUMERICAL_REFINEMENT_FAILURE;
            best_rows.push(row);
            continue;
        }
        references[r] = reference;
        stage_scales[r] = stage_scale;
        best_rows.push(row);
        active[r] = true;
    }

    let physical = |base_act: &[f64], z: &[f64], dst: &mut [f64]| {
        dst.copy_from_slice(base_act);
        for (c, &j) in free.iter().enumerate() {
            let val = center[j] + half[j] * z[c].clamp(-1.0, 1.0);
            dst[j] = val.clamp(lo[j], hi[j]);
        }
        for j in 0..m {
            dst[j] = dst[j].clamp(lo[j], hi[j]);
        }
    };

    let mut stencil_batches: i32 = 0;
    let mut stencil_evals: i32 = 0;
    let mut trial_batches: i32 = 0;
    let mut trial_evals: i32 = 0;
    let mut j_solve_rows: i32 = 0;
    let mut accepted_rows: i32 = 0;
    let mut callback_batches: i32 = 0;

    // Reusable batch buffers for callback invocations
    let mut req_ids: Vec<i32> = Vec::with_capacity(n);
    let mut req_u: Vec<f64> = Vec::with_capacity(n * m);
    let mut cb_y: Vec<f64> = vec![0.0; n * d];
    let mut cb_g: Vec<f64> = vec![0.0; n];
    let mut cb_term: Vec<i32> = vec![0; n];
    let mut cb_w: Vec<f64> = vec![0.0; n];
    let mut cb_logit: Vec<f64> = vec![0.0; n];
    let mut cb_status: Vec<i32> = vec![0; n];

    let mut eval_batch = |phase: i32,
                          ids: &[i32],
                          cmds: &[f64],
                          out_evals: &mut [i32],
                          out_rejects: &mut [i32]|
     -> Result<Vec<Option<EvalRow>>, i32> {
        let k = ids.len();
        if k == 0 {
            return Ok(Vec::new());
        }
        cb_w[..k].fill(f64::NAN);
        cb_logit[..k].fill(f64::NAN);
        cb_status[..k].fill(STATUS_OK);
        let rc = callback(
            phase,
            k,
            ids.as_ptr(),
            cmds.as_ptr(),
            cb_y.as_mut_ptr(),
            cb_g.as_mut_ptr(),
            cb_term.as_mut_ptr(),
            cb_w.as_mut_ptr(),
            cb_logit.as_mut_ptr(),
            cb_status.as_mut_ptr(),
        );
        if rc != 0 {
            return Err(rc);
        }
        callback_batches += 1;
        if phase == 0 {
            stencil_batches += 1;
            stencil_evals += k as i32;
        } else {
            trial_batches += 1;
            trial_evals += k as i32;
        }
        let mut parsed: Vec<Option<EvalRow>> = Vec::with_capacity(k);
        for idx in 0..k {
            let r = ids[idx] as usize;
            out_evals[r] += 1;
            let status = cb_status[idx];
            let logit_failed = status == STATUS_LOGIT_FAILURE;
            if status != STATUS_OK && !logit_failed {
                let kind = match status {
                    STATUS_INADMISSIBLE => REJ_INADMISSIBLE_TRANSITION,
                    STATUS_INVALID_COST => REJ_INVALID_COST,
                    STATUS_NONFINITE_TRANSITION => REJ_NONFINITE_TRANSITION,
                    STATUS_INVALID_CRITIC => REJ_INVALID_CRITIC,
                    STATUS_NUMERICAL_FAILURE => REJ_NUMERICAL_FAILURE,
                    STATUS_INVALID_ACTION => REJ_INVALID_ACTION,
                    _ => REJ_NUMERICAL_FAILURE,
                };
                out_rejects[r * NUM_REJECT_KINDS + kind] += 1;
                parsed.push(None);
                continue;
            }
            let g = cb_g[idx];
            if !g.is_finite() || g < 0.0 {
                out_rejects[r * NUM_REJECT_KINDS + REJ_INVALID_COST] += 1;
                parsed.push(None);
                continue;
            }
            let y_slice = &cb_y[idx * d..(idx + 1) * d];
            if y_slice.iter().any(|v| !v.is_finite()) {
                out_rejects[r * NUM_REJECT_KINDS + REJ_NONFINITE_TRANSITION] += 1;
                parsed.push(None);
                continue;
            }
            let term = cb_term[idx] != 0;
            let mut w = if term { 0.0 } else { cb_w[idx] };
            let mut lv = cb_logit[idx];
            let mut lv_err = logit_failed;
            // On stencil (phase == 0) with has_logit, meshless_greedy evaluates logit(y)
            // even when a probe crosses into a terminal target while the incumbent is
            // non-terminal. Keep w = 0.0 for terminal probes, but evaluate raw logit!
            let need_w = !term && w.is_nan();
            let need_logit = phase == 0 && has_logit && !lv_err && lv.is_nan();
            if need_w || need_logit {
                if let Some(ref mlp) = critic {
                    match mlp.eval_row(y_slice) {
                        Ok((cw, cl)) => {
                            if need_w {
                                w = cw;
                            }
                            if need_logit {
                                lv = cl;
                            }
                            native_critic_rows += 1;
                        }
                        Err(()) => {
                            if need_w {
                                out_rejects[r * NUM_REJECT_KINDS + REJ_INVALID_CRITIC] += 1;
                                parsed.push(None);
                                continue;
                            }
                            lv_err = true;
                        }
                    }
                }
            }
            if !w.is_finite() || !(0.0..=1.0).contains(&w) {
                out_rejects[r * NUM_REJECT_KINDS + REJ_INVALID_CRITIC] += 1;
                parsed.push(None);
                continue;
            }
            let score = harmonic_score(g, w);
            parsed.push(Some(EvalRow {
                y: y_slice.to_vec(),
                g,
                w,
                logit: lv,
                logit_error: lv_err,
                terminal: term,
                score,
            }));
        }
        Ok(parsed)
    };

    // Stencil construction across free coordinates c = 0..f
    let mut z_tmp = vec![0.0_f64; f];
    let mut u_tmp = vec![0.0_f64; m];
    let mut res_a = vec![0.0_f64; r_dim];
    let mut res_b = vec![0.0_f64; r_dim];

    for c in 0..f {
        // Side A: v - h
        req_ids.clear();
        req_u.clear();
        let mut va_coord = vec![0.0_f64; n];
        let mut ua_all = vec![0.0_f64; n * m];
        let mut need_a = vec![false; n];
        for r in 0..n {
            if !active[r] {
                continue;
            }
            let vr = &v_base[r * f..(r + 1) * f];
            z_tmp.copy_from_slice(vr);
            z_tmp[c] = (vr[c] - STENCIL_H).clamp(-1.0, 1.0);
            va_coord[r] = z_tmp[c];
            physical(&inc_actions[r * m..(r + 1) * m], &z_tmp, &mut u_tmp);
            ua_all[r * m..(r + 1) * m].copy_from_slice(&u_tmp);
            if z_tmp[c] != vr[c] {
                need_a[r] = true;
                req_ids.push(r as i32);
                req_u.extend_from_slice(&u_tmp);
            }
        }
        let side_a_parsed = match eval_batch(0, &req_ids, &req_u, out_evals, out_rejects) {
            Ok(v) => v,
            Err(rc) => return rc,
        };
        let mut side_a: Vec<Option<EvalRow>> = vec![None; n];
        let mut cursor = 0;
        for r in 0..n {
            if need_a[r] {
                side_a[r] = side_a_parsed[cursor].clone();
                cursor += 1;
            }
        }

        // Side B: v + h
        req_ids.clear();
        req_u.clear();
        let mut vb_coord = vec![0.0_f64; n];
        let mut ub_all = vec![0.0_f64; n * m];
        let mut need_b = vec![false; n];
        for r in 0..n {
            if !active[r] {
                continue;
            }
            let vr = &v_base[r * f..(r + 1) * f];
            z_tmp.copy_from_slice(vr);
            z_tmp[c] = (vr[c] + STENCIL_H).clamp(-1.0, 1.0);
            vb_coord[r] = z_tmp[c];
            physical(&inc_actions[r * m..(r + 1) * m], &z_tmp, &mut u_tmp);
            ub_all[r * m..(r + 1) * m].copy_from_slice(&u_tmp);
            if z_tmp[c] != vr[c] {
                need_b[r] = true;
                req_ids.push(r as i32);
                req_u.extend_from_slice(&u_tmp);
            }
        }
        let side_b_parsed = match eval_batch(0, &req_ids, &req_u, out_evals, out_rejects) {
            Ok(v) => v,
            Err(rc) => return rc,
        };
        let mut side_b: Vec<Option<EvalRow>> = vec![None; n];
        cursor = 0;
        for r in 0..n {
            if need_b[r] {
                side_b[r] = side_b_parsed[cursor].clone();
                cursor += 1;
            }
        }

        // Assemble column c of J for each active row
        for r in 0..n {
            if !active[r] {
                continue;
            }
            let vr_c = v_base[r * f + c];
            let inc_term = best_rows[r].terminal;

            let mut ra_opt = if need_a[r] {
                side_a[r].take()
            } else {
                Some(best_rows[r].clone())
            };
            if let Some(ref ra) = ra_opt {
                if !has_logit && ra.terminal != inc_term {
                    ra_opt = None;
                }
            }
            let (va_eff, ua_slice, ra_ref) = match ra_opt {
                Some(ref ra) => (va_coord[r], &ua_all[r * m..(r + 1) * m], ra),
                None => (vr_c, &inc_actions[r * m..(r + 1) * m], &best_rows[r]),
            };

            let mut rb_opt = if need_b[r] {
                side_b[r].take()
            } else {
                Some(best_rows[r].clone())
            };
            if let Some(ref rb) = rb_opt {
                if !has_logit && rb.terminal != inc_term {
                    rb_opt = None;
                }
            }
            let (vb_eff, ub_slice, rb_ref) = match rb_opt {
                Some(ref rb) => (vb_coord[r], &ub_all[r * m..(r + 1) * m], rb),
                None => (vr_c, &inc_actions[r * m..(r + 1) * m], &best_rows[r]),
            };

            let width = vb_eff - va_eff;
            if width <= 0.0 {
                out_reasons[r] = REASON_STENCIL_INADMISSIBLE;
                active[r] = false;
                continue;
            }
            let origin = &origins[r * d..(r + 1) * d];
            if fill_residual(
                origin,
                ub_slice,
                rb_ref,
                inc_term,
                has_logit,
                references[r],
                stage_scales[r],
                quad.as_ref(),
                &mut res_b,
            )
            .is_err()
                || fill_residual(
                    origin,
                    ua_slice,
                    ra_ref,
                    inc_term,
                    has_logit,
                    references[r],
                    stage_scales[r],
                    quad.as_ref(),
                    &mut res_a,
                )
                .is_err()
            {
                out_reasons[r] = REASON_NUMERICAL_REFINEMENT_FAILURE;
                active[r] = false;
                continue;
            }
            let j_base = r * r_dim * f;
            for k in 0..r_dim {
                jacobians[j_base + k * f + c] = (res_b[k] - res_a[k]) / width;
            }
        }
    }

    // Normal equations, damping, solve, and trust-region scaling
    let mut dirs = vec![0.0_f64; n * f];
    let mut normal = vec![0.0_f64; f * f];
    let mut rhs = vec![0.0_f64; f];

    for r in 0..n {
        if !active[r] {
            continue;
        }
        let jac = &jacobians[r * r_dim * f..(r + 1) * r_dim * f];
        let rv = &r_inc[r * r_dim..(r + 1) * r_dim];
        if jac.iter().any(|v| !v.is_finite()) || rv.iter().any(|v| !v.is_finite()) {
            out_reasons[r] = REASON_NONFINITE_RESIDUAL;
            active[r] = false;
            continue;
        }
        j_solve_rows += 1;
        normal.fill(0.0);
        rhs.fill(0.0);
        let mut scale = 0.0_f64;
        for row_k in 0..r_dim {
            let jrow = &jac[row_k * f..(row_k + 1) * f];
            let rk = rv[row_k];
            for i in 0..f {
                let ji = jrow[i];
                scale += ji * ji;
                rhs[i] += ji * rk;
                for j in 0..f {
                    normal[i * f + j] += ji * jrow[j];
                }
            }
        }
        let grad_inf = rhs.iter().map(|v| v.abs()).fold(0.0_f64, f64::max);
        if !scale.is_finite() || grad_inf <= tol * 1.0_f64.max(scale) {
            out_reasons[r] = REASON_FLAT_DERIVATIVE;
            active[r] = false;
            continue;
        }
        let damping = 1e-12_f64.max(1e-6 * scale);
        for i in 0..f {
            normal[i * f + i] += damping;
            rhs[i] = -rhs[i];
        }
        if !solve_dense(&mut normal, &mut rhs, f) {
            out_reasons[r] = REASON_NUMERICAL_REFINEMENT_FAILURE;
            active[r] = false;
            continue;
        }
        if rhs.iter().any(|v| !v.is_finite()) {
            out_reasons[r] = REASON_NONFINITE_STEP;
            active[r] = false;
            continue;
        }
        let step_inf = rhs.iter().map(|v| v.abs()).fold(0.0_f64, f64::max);
        let trust = (0.5 / 0.5_f64.max(step_inf)).min(1.0);
        for c in 0..f {
            dirs[r * f + c] = rhs[c] * trust;
        }
    }

    // 8-step halving backtracking line search
    for step in 0..8 {
        req_ids.clear();
        req_u.clear();
        let alpha = 0.5_f64.powi(step);
        for r in 0..n {
            if !active[r] {
                continue;
            }
            let vr = &v_base[r * f..(r + 1) * f];
            let dr = &dirs[r * f..(r + 1) * f];
            for c in 0..f {
                z_tmp[c] = vr[c] + alpha * dr[c];
            }
            let base_act = &inc_actions[r * m..(r + 1) * m];
            physical(base_act, &z_tmp, &mut u_tmp);
            if u_tmp.as_slice() == base_act {
                continue;
            }
            req_ids.push(r as i32);
            req_u.extend_from_slice(&u_tmp);
        }
        if req_ids.is_empty() {
            continue;
        }
        let trial_parsed = match eval_batch(1, &req_ids, &req_u, out_evals, out_rejects) {
            Ok(v) => v,
            Err(rc) => return rc,
        };
        for (idx, &rr) in req_ids.iter().enumerate() {
            let r = rr as usize;
            if let Some(ref tr) = trial_parsed[idx] {
                let original = best_rows[r].score;
                if tr.score < original - tol {
                    out_actions[r * m..(r + 1) * m].copy_from_slice(&req_u[idx * m..(idx + 1) * m]);
                    out_scores[r] = tr.score;
                    out_gains[r] = original - tr.score;
                    out_reasons[r] = REASON_ACCEPTED;
                    accepted_rows += 1;
                    active[r] = false;
                } else {
                    out_rejects[r * NUM_REJECT_KINDS + REJ_NO_Q_IMPROVEMENT] += 1;
                }
            }
        }
    }

    for r in 0..n {
        if active[r] {
            out_reasons[r] = REASON_BACKTRACKING_REJECTED;
        }
    }

    out_telemetry[0] = stencil_batches;
    out_telemetry[1] = stencil_evals;
    out_telemetry[2] = trial_batches;
    out_telemetry[3] = trial_evals;
    out_telemetry[4] = j_solve_rows;
    out_telemetry[5] = accepted_rows;
    out_telemetry[6] = native_critic_rows;
    out_telemetry[7] = callback_batches;
    0
}

#[cfg(test)]
mod tests {
    use super::*;

    unsafe extern "C" fn quad_cost_cb(
        _phase: i32,
        k: usize,
        _ids: *const i32,
        cmds: *const f64,
        out_y: *mut f64,
        out_g: *mut f64,
        out_term: *mut i32,
        out_w: *mut f64,
        out_logit: *mut f64,
        out_status: *mut i32,
    ) -> i32 {
        let u = slice::from_raw_parts(cmds, k);
        let y = slice::from_raw_parts_mut(out_y, k);
        let g = slice::from_raw_parts_mut(out_g, k);
        let term = slice::from_raw_parts_mut(out_term, k);
        let w = slice::from_raw_parts_mut(out_w, k);
        let logit = slice::from_raw_parts_mut(out_logit, k);
        let status = slice::from_raw_parts_mut(out_status, k);
        for i in 0..k {
            y[i] = 0.0;
            g[i] = (u[i] - 0.25).powi(2) + 0.2;
            term[i] = 1;
            w[i] = 0.0;
            logit[i] = 0.0;
            status[i] = STATUS_OK;
        }
        0
    }

    #[test]
    fn test_gpi_gn_clipped_one_sided_stencil_exact_formula() {
        let lo = [-2.0_f64];
        let hi = [1.0_f64];
        let origins = [0.0_f64, 0.0];
        let inc_actions = [1.0_f64, -2.0];
        let inc_y = [0.0_f64, 0.0];
        let inc_g = [(1.0 - 0.25_f64).powi(2) + 0.2, (-2.0 - 0.25_f64).powi(2) + 0.2];
        let inc_w = [0.0_f64, 0.0];
        let inc_logit = [0.0_f64, 0.0];
        let inc_term = [1_i32, 1];
        let inc_valid = [1_i32, 1];
        let mut out_act = [0.0_f64; 2];
        let mut out_sc = [0.0_f64; 2];
        let mut out_gn = [0.0_f64; 2];
        let mut out_rsn = [0_i32; 2];
        let mut out_ev = [0_i32; 2];
        let mut out_rej = [0_i32; 14];
        let mut out_tel = [0_i32; 8];
        let rc = unsafe {
            cl_gpi_gn_propose_batch(
                2,
                1,
                1,
                lo.as_ptr(),
                hi.as_ptr(),
                origins.as_ptr(),
                inc_actions.as_ptr(),
                inc_y.as_ptr(),
                inc_g.as_ptr(),
                inc_w.as_ptr(),
                inc_logit.as_ptr(),
                inc_term.as_ptr(),
                inc_valid.as_ptr(),
                0,
                0,
                0.1,
                0.0,
                std::ptr::null(),
                std::ptr::null(),
                std::ptr::null(),
                std::ptr::null(),
                0,
                std::ptr::null(),
                0,
                std::ptr::null(),
                std::ptr::null(),
                std::ptr::null(),
                quad_cost_cb,
                out_act.as_mut_ptr(),
                out_sc.as_mut_ptr(),
                out_gn.as_mut_ptr(),
                out_rsn.as_mut_ptr(),
                out_ev.as_mut_ptr(),
                out_rej.as_mut_ptr(),
                out_tel.as_mut_ptr(),
            )
        };
        assert_eq!(rc, 0);
        assert_eq!(out_rsn, [REASON_ACCEPTED, REASON_ACCEPTED]);
        assert_eq!(out_ev, [2, 2]);
        assert_eq!(out_tel[4], 2); // j_solve_rows
        assert_eq!(out_tel[5], 2); // accepted_rows
        let h = STENCIL_H * 1.5;
        for (idx, (orig, inward)) in [(1.0, 1.0 - h), (-2.0, -2.0 + h)].iter().enumerate() {
            let r = ((orig - 0.25_f64).powi(2) + 0.2).sqrt();
            let slope = (((inward - 0.25_f64).powi(2) + 0.2).sqrt() - r) / ((inward - orig) / 1.5);
            let step = (-slope * r / (slope * slope + 1e-12_f64.max(1e-6 * slope * slope)))
                .clamp(-0.5, 0.5);
            let expected = orig + 1.5 * step;
            assert!((out_act[idx] - expected).abs() < 1e-12);
        }
    }

    #[test]
    fn test_critic_mlp_forward_matches_expit() {
        let widths = [2_i32, 2, 1];
        // W1 (2x2), b1 (2), W2 (2x1), b2 (1)
        let params = [0.5_f64, -0.3, 0.2, 0.7, 0.1, -0.1, 0.8, -0.4, 0.25];
        let state_lo = [-1.0_f64, -2.0];
        let state_hi = [1.0_f64, 2.0];
        let states = [0.5_f64, -1.0];
        let mut out_w = [0.0_f64; 1];
        let mut out_l = [0.0_f64; 1];
        let rc = unsafe {
            cl_critic_mlp_forward_batch(
                1,
                2,
                3,
                widths.as_ptr(),
                params.len(),
                params.as_ptr(),
                state_lo.as_ptr(),
                state_hi.as_ptr(),
                states.as_ptr(),
                out_w.as_mut_ptr(),
                out_l.as_mut_ptr(),
            )
        };
        assert_eq!(rc, 0);
        // norm = [0.5, -0.5]
        let h0 = (0.5 * 0.5 + (-0.5) * 0.2 + 0.1_f64).max(0.0);
        let h1 = (0.5 * (-0.3) + (-0.5) * 0.7 - 0.1_f64).max(0.0);
        let raw = h0 * 0.8 + h1 * (-0.4) + 0.25;
        let expected_w = 1.0 / (1.0 + (-raw).exp());
        assert!((out_l[0] - raw).abs() < 1e-15);
        assert!((out_w[0] - expected_w).abs() < 1e-15);
    }
}
