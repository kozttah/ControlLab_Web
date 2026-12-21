//! Bounded held RK4 dynamics for physical diagnostics, separate from VI.
use crate::tape::{Tape, TapeWorkspace};
use crate::vi::in_box;
use std::slice;

const OK: i32 = 0;
const DOMAIN: i32 = 1;
const NUMERICAL: i32 = 2;
const ACTION: i32 = 3;

fn check(x: &[f64], lo: &[f64], hi: &[f64]) -> Result<(), i32> {
    if x.iter().any(|v| !v.is_finite()) {
        Err(NUMERICAL)
    } else if !in_box(x, lo, hi) {
        Err(DOMAIN)
    } else {
        Ok(())
    }
}

// A single export with uniform shape but separate cost contracts. Meshless
// returns endpoints only for trapezoid; grid returns all four RK stages for
// the host's original cost expressions, fsum, and exact error reporting.
/// Sim ABI v1. Grid=0, meshless=1. Row status 0/1/2/3 means
/// ok/domain exit/numerical failure/invalid command. Failed row stage/endpoint
/// outputs are placeholders. Global nonzero return is a contract error.
///
/// # Safety
/// Graph pointer widths follow cl_vi_rk4_batch. Input lengths: 2*d+2*m
/// for bounds, rows*d/m for x/u, rows for duration. Output lengths: rows*d
/// for endpoint, rows*4*d for grid stage states (unused in meshless), rows
/// for status. Buffers must be initialized, aligned, valid and not alias.
#[no_mangle]
pub unsafe extern "C" fn cl_sim_rk4_batch_v1(
    mode: i32,
    d: usize,
    m: usize,
    rows: usize,
    substeps: usize,
    nodes: usize,
    op: *const i32,
    a: *const i32,
    b: *const i32,
    c: *const f64,
    active: *const i32,
    output: *const i32,
    bounds: *const f64,
    x: *const f64,
    u: *const f64,
    duration: *const f64,
    y: *mut f64,
    stage: *mut f64,
    status: *mut i32,
) -> i32 {
    if !matches!(mode, 0 | 1)
        || !(1..=20).contains(&d)
        || !(1..=20).contains(&m)
        || !(1..=128).contains(&rows)
        || !(1..=256).contains(&substeps)
        || rows * substeps > 1024
        || (mode == 0 && substeps != 1)
        || !(1..=4096).contains(&nodes)
        || [op, a, b, active, output].iter().any(|p| p.is_null())
        || [c, bounds, x, u, duration].iter().any(|p| p.is_null())
        || y.is_null()
        || (mode == 0 && stage.is_null())
        || status.is_null()
    {
        return -1;
    }
    let tape = match Tape::from_parts(
        d + m,
        slice::from_raw_parts(op, nodes),
        slice::from_raw_parts(a, nodes),
        slice::from_raw_parts(b, nodes),
        slice::from_raw_parts(c, nodes),
        slice::from_raw_parts(active, nodes),
        slice::from_raw_parts(output, d),
    ) {
        Ok(t) => t,
        Err(e) => return e as i32,
    };
    let bounds = slice::from_raw_parts(bounds, 2 * (d + m));
    let (lo, tail) = bounds.split_at(d);
    let (hi, tail) = tail.split_at(d);
    let (u_lo, u_hi) = tail.split_at(m);
    if bounds.iter().any(|v| !v.is_finite())
        || lo.iter().zip(hi).any(|(a, b)| a > b)
        || u_lo.iter().zip(u_hi).any(|(a, b)| a > b)
    {
        return -1;
    }
    let xs = slice::from_raw_parts(x, rows * d);
    let us = slice::from_raw_parts(u, rows * m);
    let ts = slice::from_raw_parts(duration, rows);
    let ys = slice::from_raw_parts_mut(y, rows * d);
    let status = slice::from_raw_parts_mut(status, rows);
    let stages = if mode == 0 {
        Some(slice::from_raw_parts_mut(stage, rows * 4 * d))
    } else {
        None
    };
    let mut stages = stages;
    let mut ws = TapeWorkspace::default();
    let mut xy = vec![0.; d + m];
    let mut q = vec![0.; 4 * d];
    let mut k = vec![0.; 4 * d];
    for row in 0..rows {
        let y = &mut ys[row * d..(row + 1) * d];
        let x = &xs[row * d..(row + 1) * d];
        let u = &us[row * m..(row + 1) * m];
        y.copy_from_slice(x);
        let h = ts[row] / substeps as f64;
        let result = (|| {
            check(x, lo, hi)?;
            if !u.iter().all(|v| v.is_finite()) || !in_box(u, u_lo, u_hi) {
                return Err(ACTION);
            }
            if !h.is_finite() || h <= 0. {
                return Err(NUMERICAL);
            }
            xy[d..].copy_from_slice(u);
            for _ in 0..substeps {
                for s in 0..4 {
                    for i in 0..d {
                        q[s * d + i] = match s {
                            0 => y[i],
                            1 | 2 => y[i] + (0.5 * h) * k[(s - 1) * d + i],
                            _ => y[i] + h * k[(s - 1) * d + i],
                        };
                    }
                    let z = &q[s * d..(s + 1) * d];
                    check(z, lo, hi)?;
                    xy[..d].copy_from_slice(z);
                    tape.forward_row(&xy, &mut ws, &mut k[s * d..(s + 1) * d])
                        .map_err(|_| NUMERICAL)?;
                }
                for i in 0..d {
                    let (a, b, c, e) = (k[i], k[d + i], k[2 * d + i], k[3 * d + i]);
                    let slope = if mode == 0 && a == b && a == c && a == e {
                        a
                    } else {
                        a / 6. + b / 3. + c / 3. + e / 6.
                    };
                    y[i] += h * slope;
                }
                check(y, lo, hi)?;
            }
            if let Some(stages) = stages.as_deref_mut() {
                stages[row * 4 * d..(row + 1) * 4 * d].copy_from_slice(&q);
            }
            Ok(())
        })();
        status[row] = result.err().unwrap_or(OK);
    }
    0
}
