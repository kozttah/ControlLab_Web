//! ControlLab Web Phase 13 generic optimal-control numerical kernel.

pub mod actor;
pub mod gpi_gn;
mod greedy_abi;
pub mod howard;
mod network;
pub mod tape;
mod sim;
mod terminal;
pub mod transport;
pub mod vi;

use std::slice;

pub const ABI_VERSION: u32 = 1;

#[no_mangle]
pub extern "C" fn cl_abi_version() -> u32 {
    ABI_VERSION
}

#[no_mangle]
pub extern "C" fn cl_alloc_f64(len: usize) -> *mut f64 {
    let mut v = vec![0.0_f64; len];
    let ptr = v.as_mut_ptr();
    std::mem::forget(v);
    ptr
}

#[no_mangle]
pub unsafe extern "C" fn cl_free_f64(ptr: *mut f64, len: usize) {
    if !ptr.is_null() {
        let _ = Vec::from_raw_parts(ptr, len, len);
    }
}

#[no_mangle]
pub extern "C" fn cl_alloc_i32(len: usize) -> *mut i32 {
    let mut v = vec![0_i32; len];
    let ptr = v.as_mut_ptr();
    std::mem::forget(v);
    ptr
}

#[no_mangle]
pub unsafe extern "C" fn cl_free_i32(ptr: *mut i32, len: usize) {
    if !ptr.is_null() {
        let _ = Vec::from_raw_parts(ptr, len, len);
    }
}

/// Evaluate a validated topological expression graph and reverse-mode VJP over a batch.
/// Returns `0` on success or a non-zero `TapeError` code on validation/domain failure.
#[no_mangle]
pub unsafe extern "C" fn cl_tape_eval_vjp(
    num_symbols: usize,
    n_nodes: usize,
    n_outputs: usize,
    n_rows: usize,
    opcodes_ptr: *const i32,
    arg_a_ptr: *const i32,
    arg_b_ptr: *const i32,
    consts_ptr: *const f64,
    active_ptr: *const i32,
    outputs_ptr: *const i32,
    xy_ptr: *const f64,
    cot_ptr: *const f64,
    out_ptr: *mut f64,
    dx_ptr: *mut f64,
) -> i32 {
    if opcodes_ptr.is_null()
        || arg_a_ptr.is_null()
        || arg_b_ptr.is_null()
        || consts_ptr.is_null()
        || active_ptr.is_null()
        || outputs_ptr.is_null()
        || xy_ptr.is_null()
        || cot_ptr.is_null()
        || out_ptr.is_null()
        || dx_ptr.is_null()
    {
        return tape::TapeError::InvalidGraph as i32;
    }

    let opcodes = slice::from_raw_parts(opcodes_ptr, n_nodes);
    let arg_a = slice::from_raw_parts(arg_a_ptr, n_nodes);
    let arg_b = slice::from_raw_parts(arg_b_ptr, n_nodes);
    let consts = slice::from_raw_parts(consts_ptr, n_nodes);
    let active = slice::from_raw_parts(active_ptr, n_nodes);
    let outputs = slice::from_raw_parts(outputs_ptr, n_outputs);

    let graph = match tape::Tape::from_parts(
        num_symbols,
        opcodes,
        arg_a,
        arg_b,
        consts,
        active,
        outputs,
    ) {
        Ok(g) => g,
        Err(e) => return e as i32,
    };

    let xy = slice::from_raw_parts(xy_ptr, n_rows * num_symbols);
    let cot = slice::from_raw_parts(cot_ptr, n_rows * n_outputs);
    let out = slice::from_raw_parts_mut(out_ptr, n_rows * n_outputs);
    let dx = slice::from_raw_parts_mut(dx_ptr, n_rows * num_symbols);

    match graph.eval_batch_vjp(xy, cot, out, dx) {
        Ok(()) => 0,
        Err(e) => e as i32,
    }
}

/// Evaluate a batch of `(x, u)` transitions with RK4 + trapezoidal cost in f64.
/// Pass `has_cost == 0` for minimum-time cost (`L = 1`).
#[no_mangle]
pub unsafe extern "C" fn cl_vi_rk4_batch(
    d: usize,
    m: usize,
    n_rows: usize,
    dt: f64,
    substeps: usize,
    dyn_n_nodes: usize,
    dyn_opcodes: *const i32,
    dyn_a: *const i32,
    dyn_b: *const i32,
    dyn_c: *const f64,
    dyn_active: *const i32,
    dyn_outputs: *const i32,
    has_cost: i32,
    cost_n_nodes: usize,
    cost_opcodes: *const i32,
    cost_a: *const i32,
    cost_b: *const i32,
    cost_c: *const f64,
    cost_active: *const i32,
    cost_outputs: *const i32,
    x_lo_ptr: *const f64,
    x_hi_ptr: *const f64,
    t_lo_ptr: *const f64,
    t_hi_ptr: *const f64,
    x_ptr: *const f64,
    u_ptr: *const f64,
    out_x_ptr: *mut f64,
    out_cost_ptr: *mut f64,
    out_adm_ptr: *mut i32,
    out_term_ptr: *mut i32,
) -> i32 {
    let dyn_tape = match tape::Tape::from_parts(
        d + m,
        slice::from_raw_parts(dyn_opcodes, dyn_n_nodes),
        slice::from_raw_parts(dyn_a, dyn_n_nodes),
        slice::from_raw_parts(dyn_b, dyn_n_nodes),
        slice::from_raw_parts(dyn_c, dyn_n_nodes),
        slice::from_raw_parts(dyn_active, dyn_n_nodes),
        slice::from_raw_parts(dyn_outputs, d),
    ) {
        Ok(t) => t,
        Err(e) => return e as i32,
    };

    let cost_tape_opt = if has_cost != 0 {
        match tape::Tape::from_parts(
            d + m,
            slice::from_raw_parts(cost_opcodes, cost_n_nodes),
            slice::from_raw_parts(cost_a, cost_n_nodes),
            slice::from_raw_parts(cost_b, cost_n_nodes),
            slice::from_raw_parts(cost_c, cost_n_nodes),
            slice::from_raw_parts(cost_active, cost_n_nodes),
            slice::from_raw_parts(cost_outputs, 1),
        ) {
            Ok(t) => Some(t),
            Err(e) => return e as i32,
        }
    } else {
        None
    };

    match vi::rk4_batch(
        &dyn_tape,
        cost_tape_opt.as_ref(),
        slice::from_raw_parts(x_ptr, n_rows * d),
        slice::from_raw_parts(u_ptr, n_rows * m),
        d,
        m,
        dt,
        substeps,
        slice::from_raw_parts(x_lo_ptr, d),
        slice::from_raw_parts(x_hi_ptr, d),
        slice::from_raw_parts(t_lo_ptr, d),
        slice::from_raw_parts(t_hi_ptr, d),
        slice::from_raw_parts_mut(out_x_ptr, n_rows * d),
        slice::from_raw_parts_mut(out_cost_ptr, n_rows),
        slice::from_raw_parts_mut(out_adm_ptr, n_rows),
        slice::from_raw_parts_mut(out_term_ptr, n_rows),
    ) {
        Ok(()) => 0,
        Err(rc) => rc,
    }
}

/// Evaluate a batch of `(x, u)` transitions with RK4 + trapezoidal cost in f64.
/// Pass `has_cost == 0` for minimum-time cost (`L = 1`).
#[no_mangle]
pub unsafe extern "C" fn cl_vi_rk4_retain_batch(
    d: usize,
    m: usize,
    n_rows: usize,
    dt: f64,
    substeps: usize,
    dyn_n_nodes: usize,
    dyn_opcodes: *const i32,
    dyn_a: *const i32,
    dyn_b: *const i32,
    dyn_c: *const f64,
    dyn_active: *const i32,
    dyn_outputs: *const i32,
    has_cost: i32,
    cost_n_nodes: usize,
    cost_opcodes: *const i32,
    cost_a: *const i32,
    cost_b: *const i32,
    cost_c: *const f64,
    cost_active: *const i32,
    cost_outputs: *const i32,
    x_lo_ptr: *const f64,
    x_hi_ptr: *const f64,
    t_lo_ptr: *const f64,
    t_hi_ptr: *const f64,
    x_ptr: *const f64,
    u_ptr: *const f64,
    out_x_ptr: *mut f64,
    out_cost_ptr: *mut f64,
    out_adm_ptr: *mut i32,
    out_term_ptr: *mut i32,
    retained_ptr: *mut f64,
    retained_len: usize,
) -> i32 {
    rk4_retain_dispatch(
        d,
        m,
        n_rows,
        dt,
        substeps,
        dyn_n_nodes,
        dyn_opcodes,
        dyn_a,
        dyn_b,
        dyn_c,
        dyn_active,
        dyn_outputs,
        has_cost,
        cost_n_nodes,
        cost_opcodes,
        cost_a,
        cost_b,
        cost_c,
        cost_active,
        cost_outputs,
        x_lo_ptr,
        x_hi_ptr,
        t_lo_ptr,
        t_hi_ptr,
        x_ptr,
        u_ptr,
        out_x_ptr,
        out_cost_ptr,
        out_adm_ptr,
        out_term_ptr,
        retained_ptr,
        retained_len,
        false,
    )
}

/// Additive retained RK4 ABI: terminal arguments are ignored, domain stages still checked.
#[no_mangle]
pub unsafe extern "C" fn cl_vi_rk4_domain_retain_batch(
    d: usize,
    m: usize,
    n_rows: usize,
    dt: f64,
    substeps: usize,
    dyn_n_nodes: usize,
    dyn_opcodes: *const i32,
    dyn_a: *const i32,
    dyn_b: *const i32,
    dyn_c: *const f64,
    dyn_active: *const i32,
    dyn_outputs: *const i32,
    has_cost: i32,
    cost_n_nodes: usize,
    cost_opcodes: *const i32,
    cost_a: *const i32,
    cost_b: *const i32,
    cost_c: *const f64,
    cost_active: *const i32,
    cost_outputs: *const i32,
    x_lo_ptr: *const f64,
    x_hi_ptr: *const f64,
    t_lo_ptr: *const f64,
    t_hi_ptr: *const f64,
    x_ptr: *const f64,
    u_ptr: *const f64,
    out_x_ptr: *mut f64,
    out_cost_ptr: *mut f64,
    out_adm_ptr: *mut i32,
    out_term_ptr: *mut i32,
    retained_ptr: *mut f64,
    retained_len: usize,
) -> i32 {
    rk4_retain_dispatch(
        d,
        m,
        n_rows,
        dt,
        substeps,
        dyn_n_nodes,
        dyn_opcodes,
        dyn_a,
        dyn_b,
        dyn_c,
        dyn_active,
        dyn_outputs,
        has_cost,
        cost_n_nodes,
        cost_opcodes,
        cost_a,
        cost_b,
        cost_c,
        cost_active,
        cost_outputs,
        x_lo_ptr,
        x_hi_ptr,
        t_lo_ptr,
        t_hi_ptr,
        x_ptr,
        u_ptr,
        out_x_ptr,
        out_cost_ptr,
        out_adm_ptr,
        out_term_ptr,
        retained_ptr,
        retained_len,
        true,
    )
}

unsafe fn rk4_retain_dispatch(
    d: usize,
    m: usize,
    n_rows: usize,
    dt: f64,
    substeps: usize,
    dyn_n_nodes: usize,
    dyn_opcodes: *const i32,
    dyn_a: *const i32,
    dyn_b: *const i32,
    dyn_c: *const f64,
    dyn_active: *const i32,
    dyn_outputs: *const i32,
    has_cost: i32,
    cost_n_nodes: usize,
    cost_opcodes: *const i32,
    cost_a: *const i32,
    cost_b: *const i32,
    cost_c: *const f64,
    cost_active: *const i32,
    cost_outputs: *const i32,
    x_lo_ptr: *const f64,
    x_hi_ptr: *const f64,
    t_lo_ptr: *const f64,
    t_hi_ptr: *const f64,
    x_ptr: *const f64,
    u_ptr: *const f64,
    out_x_ptr: *mut f64,
    out_cost_ptr: *mut f64,
    out_adm_ptr: *mut i32,
    out_term_ptr: *mut i32,
    retained_ptr: *mut f64,
    retained_len: usize,
    domain_only: bool,
) -> i32 {
    if d.checked_mul(substeps).and_then(|v| v.checked_mul(4))
        .and_then(|v| v.checked_mul(n_rows)) != Some(retained_len)
        || retained_len > 1_048_576 || retained_ptr.is_null() {
        return 1;
    }
    let dyn_tape = match tape::Tape::from_parts(
        d + m,
        slice::from_raw_parts(dyn_opcodes, dyn_n_nodes),
        slice::from_raw_parts(dyn_a, dyn_n_nodes),
        slice::from_raw_parts(dyn_b, dyn_n_nodes),
        slice::from_raw_parts(dyn_c, dyn_n_nodes),
        slice::from_raw_parts(dyn_active, dyn_n_nodes),
        slice::from_raw_parts(dyn_outputs, d),
    ) {
        Ok(t) => t,
        Err(e) => return e as i32,
    };

    let cost_tape_opt = if has_cost != 0 {
        match tape::Tape::from_parts(
            d + m,
            slice::from_raw_parts(cost_opcodes, cost_n_nodes),
            slice::from_raw_parts(cost_a, cost_n_nodes),
            slice::from_raw_parts(cost_b, cost_n_nodes),
            slice::from_raw_parts(cost_c, cost_n_nodes),
            slice::from_raw_parts(cost_active, cost_n_nodes),
            slice::from_raw_parts(cost_outputs, 1),
        ) {
            Ok(t) => Some(t),
            Err(e) => return e as i32,
        }
    } else {
        None
    };

    match vi::rk4_batch_retained(
        &dyn_tape,
        cost_tape_opt.as_ref(),
        slice::from_raw_parts(x_ptr, n_rows * d),
        slice::from_raw_parts(u_ptr, n_rows * m),
        d,
        m,
        dt,
        substeps,
        slice::from_raw_parts(x_lo_ptr, d),
        slice::from_raw_parts(x_hi_ptr, d),
        if domain_only { &[] } else { slice::from_raw_parts(t_lo_ptr, d) },
        if domain_only { &[] } else { slice::from_raw_parts(t_hi_ptr, d) },
        slice::from_raw_parts_mut(out_x_ptr, n_rows * d),
        slice::from_raw_parts_mut(out_cost_ptr, n_rows),
        slice::from_raw_parts_mut(out_adm_ptr, n_rows),
        slice::from_raw_parts_mut(out_term_ptr, n_rows),
        Some(slice::from_raw_parts_mut(retained_ptr, retained_len)),
    ) {
        Ok(()) => 0,
        Err(rc) => rc,
    }
}

/// Evaluate exact RK4 step + reverse-mode VJP `(dx0, du)` for one transition in f64.
#[no_mangle]
pub unsafe extern "C" fn cl_actor_rk4_vjp(
    d: usize,
    m: usize,
    dt: f64,
    substeps: usize,
    dyn_n_nodes: usize,
    dyn_opcodes: *const i32,
    dyn_a: *const i32,
    dyn_b: *const i32,
    dyn_c: *const f64,
    dyn_active: *const i32,
    dyn_outputs: *const i32,
    has_cost: i32,
    cost_n_nodes: usize,
    cost_opcodes: *const i32,
    cost_a: *const i32,
    cost_b: *const i32,
    cost_c: *const f64,
    cost_active: *const i32,
    cost_outputs: *const i32,
    x0_ptr: *const f64,
    u_ptr: *const f64,
    cot_x_ptr: *const f64,
    cot_cost: f64,
    out_x_ptr: *mut f64,
    out_cost_ptr: *mut f64,
    out_dx0_ptr: *mut f64,
    out_du_ptr: *mut f64,
) -> i32 {
    let dyn_tape = match tape::Tape::from_parts(
        d + m,
        slice::from_raw_parts(dyn_opcodes, dyn_n_nodes),
        slice::from_raw_parts(dyn_a, dyn_n_nodes),
        slice::from_raw_parts(dyn_b, dyn_n_nodes),
        slice::from_raw_parts(dyn_c, dyn_n_nodes),
        slice::from_raw_parts(dyn_active, dyn_n_nodes),
        slice::from_raw_parts(dyn_outputs, d),
    ) {
        Ok(t) => t,
        Err(e) => return e as i32,
    };
    let cost_tape_opt = if has_cost != 0 {
        match tape::Tape::from_parts(
            d + m,
            slice::from_raw_parts(cost_opcodes, cost_n_nodes),
            slice::from_raw_parts(cost_a, cost_n_nodes),
            slice::from_raw_parts(cost_b, cost_n_nodes),
            slice::from_raw_parts(cost_c, cost_n_nodes),
            slice::from_raw_parts(cost_active, cost_n_nodes),
            slice::from_raw_parts(cost_outputs, 1),
        ) {
            Ok(t) => Some(t),
            Err(e) => return e as i32,
        }
    } else {
        None
    };

    match actor::rk4_step_vjp(
        &dyn_tape,
        cost_tape_opt.as_ref(),
        slice::from_raw_parts(x0_ptr, d),
        slice::from_raw_parts(u_ptr, m),
        dt,
        substeps,
        slice::from_raw_parts(cot_x_ptr, d),
        cot_cost,
        slice::from_raw_parts_mut(out_x_ptr, d),
        &mut *out_cost_ptr,
        slice::from_raw_parts_mut(out_dx0_ptr, d),
        slice::from_raw_parts_mut(out_du_ptr, m),
    ) {
        Ok(()) => 0,
        Err(e) => e as i32,
    }
}

/// Evaluate exact RK4 step + reverse-mode VJP `(dx0, du)` for a batch of `n_rows` transitions in f64.
#[no_mangle]
pub unsafe extern "C" fn cl_actor_rk4_vjp_batch(
    d: usize,
    m: usize,
    n_rows: usize,
    dt: f64,
    substeps: usize,
    dyn_n_nodes: usize,
    dyn_opcodes: *const i32,
    dyn_a: *const i32,
    dyn_b: *const i32,
    dyn_c: *const f64,
    dyn_active: *const i32,
    dyn_outputs: *const i32,
    has_cost: i32,
    cost_n_nodes: usize,
    cost_opcodes: *const i32,
    cost_a: *const i32,
    cost_b: *const i32,
    cost_c: *const f64,
    cost_active: *const i32,
    cost_outputs: *const i32,
    x0_ptr: *const f64,
    u_ptr: *const f64,
    cot_x_ptr: *const f64,
    cot_cost_ptr: *const f64,
    out_x_ptr: *mut f64,
    out_cost_ptr: *mut f64,
    out_dx0_ptr: *mut f64,
    out_du_ptr: *mut f64,
    out_valid_ptr: *mut i32,
) -> i32 {
    let dyn_tape = match tape::Tape::from_parts(
        d + m,
        slice::from_raw_parts(dyn_opcodes, dyn_n_nodes),
        slice::from_raw_parts(dyn_a, dyn_n_nodes),
        slice::from_raw_parts(dyn_b, dyn_n_nodes),
        slice::from_raw_parts(dyn_c, dyn_n_nodes),
        slice::from_raw_parts(dyn_active, dyn_n_nodes),
        slice::from_raw_parts(dyn_outputs, d),
    ) {
        Ok(t) => t,
        Err(e) => return e as i32,
    };
    let cost_tape_opt = if has_cost != 0 {
        match tape::Tape::from_parts(
            d + m,
            slice::from_raw_parts(cost_opcodes, cost_n_nodes),
            slice::from_raw_parts(cost_a, cost_n_nodes),
            slice::from_raw_parts(cost_b, cost_n_nodes),
            slice::from_raw_parts(cost_c, cost_n_nodes),
            slice::from_raw_parts(cost_active, cost_n_nodes),
            slice::from_raw_parts(cost_outputs, 1),
        ) {
            Ok(t) => Some(t),
            Err(e) => return e as i32,
        }
    } else {
        None
    };

    match actor::rk4_batch_vjp(
        &dyn_tape,
        cost_tape_opt.as_ref(),
        slice::from_raw_parts(x0_ptr, n_rows * d),
        slice::from_raw_parts(u_ptr, n_rows * m),
        d,
        m,
        dt,
        substeps,
        slice::from_raw_parts(cot_x_ptr, n_rows * d),
        slice::from_raw_parts(cot_cost_ptr, n_rows),
        slice::from_raw_parts_mut(out_x_ptr, n_rows * d),
        slice::from_raw_parts_mut(out_cost_ptr, n_rows),
        slice::from_raw_parts_mut(out_dx0_ptr, n_rows * d),
        slice::from_raw_parts_mut(out_du_ptr, n_rows * m),
        slice::from_raw_parts_mut(out_valid_ptr, n_rows),
    ) {
        Ok(()) => 0,
        Err(e) => e as i32,
    }
}

/// Evaluate exact RK4 step + reverse-mode VJP `(dx0, du)` for a batch of `n_rows` transitions in f64.
#[no_mangle]
pub unsafe extern "C" fn cl_vi_rk4_retained_vjp_batch(
    d: usize,
    m: usize,
    n_rows: usize,
    dt: f64,
    substeps: usize,
    dyn_n_nodes: usize,
    dyn_opcodes: *const i32,
    dyn_a: *const i32,
    dyn_b: *const i32,
    dyn_c: *const f64,
    dyn_active: *const i32,
    dyn_outputs: *const i32,
    has_cost: i32,
    cost_n_nodes: usize,
    cost_opcodes: *const i32,
    cost_a: *const i32,
    cost_b: *const i32,
    cost_c: *const f64,
    cost_active: *const i32,
    cost_outputs: *const i32,
    x0_ptr: *const f64,
    u_ptr: *const f64,
    cot_x_ptr: *const f64,
    cot_cost_ptr: *const f64,
    endpoint_ptr: *const f64,
    retained_ptr: *const f64,
    retained_len: usize,
    out_dx0_ptr: *mut f64,
    out_du_ptr: *mut f64,
    out_valid_ptr: *mut i32,
) -> i32 {
    if d == 0 || m == 0 || substeps == 0 || dt <= 0.0 || !dt.is_finite()
        || d.checked_mul(substeps).and_then(|v| v.checked_mul(4))
            .and_then(|v| v.checked_mul(n_rows)) != Some(retained_len)
        || retained_len > 1_048_576 || retained_ptr.is_null() {
        return 1;
    }
    let dyn_tape = match tape::Tape::from_parts(
        d + m,
        slice::from_raw_parts(dyn_opcodes, dyn_n_nodes),
        slice::from_raw_parts(dyn_a, dyn_n_nodes),
        slice::from_raw_parts(dyn_b, dyn_n_nodes),
        slice::from_raw_parts(dyn_c, dyn_n_nodes),
        slice::from_raw_parts(dyn_active, dyn_n_nodes),
        slice::from_raw_parts(dyn_outputs, d),
    ) {
        Ok(t) => t,
        Err(e) => return e as i32,
    };
    let cost_tape_opt = if has_cost != 0 {
        match tape::Tape::from_parts(
            d + m,
            slice::from_raw_parts(cost_opcodes, cost_n_nodes),
            slice::from_raw_parts(cost_a, cost_n_nodes),
            slice::from_raw_parts(cost_b, cost_n_nodes),
            slice::from_raw_parts(cost_c, cost_n_nodes),
            slice::from_raw_parts(cost_active, cost_n_nodes),
            slice::from_raw_parts(cost_outputs, 1),
        ) {
            Ok(t) => Some(t),
            Err(e) => return e as i32,
        }
    } else {
        None
    };

    let stride = 4 * d * substeps;
    let x = slice::from_raw_parts(x0_ptr, n_rows * d);
    let u = slice::from_raw_parts(u_ptr, n_rows * m);
    let endpoint = slice::from_raw_parts(endpoint_ptr, n_rows * d);
    let saved = slice::from_raw_parts(retained_ptr, retained_len);
    let cot_x = slice::from_raw_parts(cot_x_ptr, n_rows * d);
    let cot_cost = slice::from_raw_parts(cot_cost_ptr, n_rows);
    let dx = slice::from_raw_parts_mut(out_dx0_ptr, n_rows * d);
    let du = slice::from_raw_parts_mut(out_du_ptr, n_rows * m);
    let ok = slice::from_raw_parts_mut(out_valid_ptr, n_rows);
    for r in 0..n_rows {
        let mut cost = 0.0;
        let rs = r * d..(r + 1) * d;
        let us = r * m..(r + 1) * m;
        let result = actor::rk4_saved_vjp(
            &dyn_tape, cost_tape_opt.as_ref(), &x[rs.clone()], &u[us.clone()], dt,
            substeps, &cot_x[rs.clone()], cot_cost[r], &endpoint[rs.clone()], &mut cost,
            &mut dx[rs.clone()], &mut du[us.clone()], |i, j| {
                let offset = r * stride + (4 * i + j) * d;
                &saved[offset..offset + d]
            },
        );
        ok[r] = i32::from(result.is_ok());
        if result.is_err() {
            dx[rs].fill(0.0);
            du[us].fill(0.0);
        }
    }
    0
}

/// Solve stationary harmonic Howard policy iteration on a pre-built transport table.
/// Returns status code (`0`=converged, `1`=vi_limit, `2`=pi_limit, `3`=cycle, `<0`=error).
/// `out_meta_ptr` (if non-null) receives 7 f64s:
///   [0] policy_iterations, [1] total_value_iterations, [2] fixed_residual,
///   [3] value_span, [4] cycle_period, [5] bellman_residual, [6] last_changed_actions.
/// `out_history_ptr` (if non-null) receives `policy_iterations * 8` f64s (up to `max_pi * 8`):
///   per iteration: [iteration, value_iterations, fixed_residual, value_span,
///                   bellman_residual, mean_value, saturated_fraction, changed_actions].
#[no_mangle]
pub unsafe extern "C" fn cl_howard_solve(
    n: usize,
    a: usize,
    k: usize,
    target_ptr: *const i32,
    bvals_ptr: *const f64,
    adm_ptr: *const i32,
    costs_ptr: *const f64,
    indices_ptr: *const i32,
    weights_ptr: *const f64,
    has_terminal: i32,
    terminal_ptr: *const f64,
    has_initial: i32,
    initial_ptr: *const f64,
    tol: f64,
    max_pi: usize,
    max_vi: usize,
    out_values_ptr: *mut f64,
    out_policy_ptr: *mut i32,
    out_meta_ptr: *mut f64,
    out_history_ptr: *mut f64,
) -> i32 {
    let terminal_opt = if has_terminal != 0 && !terminal_ptr.is_null() {
        Some(slice::from_raw_parts(terminal_ptr, n * a))
    } else {
        None
    };
    let initial_opt = if has_initial != 0 && !initial_ptr.is_null() {
        Some(slice::from_raw_parts(initial_ptr, n))
    } else {
        None
    };
    match howard::solve_howard(
        n,
        a,
        k,
        slice::from_raw_parts(target_ptr, n),
        slice::from_raw_parts(bvals_ptr, n),
        slice::from_raw_parts(adm_ptr, n * a),
        slice::from_raw_parts(costs_ptr, n * a),
        slice::from_raw_parts(indices_ptr, n * a * k),
        slice::from_raw_parts(weights_ptr, n * a * k),
        terminal_opt,
        initial_opt,
        tol,
        max_pi,
        max_vi,
    ) {
        Ok(res) => {
            slice::from_raw_parts_mut(out_values_ptr, n).copy_from_slice(&res.values);
            slice::from_raw_parts_mut(out_policy_ptr, n).copy_from_slice(&res.policy);
            if !out_meta_ptr.is_null() {
                let meta = slice::from_raw_parts_mut(out_meta_ptr, 7);
                meta[0] = res.policy_iterations as f64;
                meta[1] = res.value_iterations as f64;
                meta[2] = res.fixed_residual;
                meta[3] = res.value_span;
                meta[4] = res.cycle_period as f64;
                meta[5] = res.bellman_residual;
                meta[6] = res
                    .history
                    .last()
                    .map_or(0.0, |h| h.changed_actions as f64);
            }
            if !out_history_ptr.is_null() {
                let hist = slice::from_raw_parts_mut(out_history_ptr, res.history.len() * 8);
                for (idx, h) in res.history.iter().enumerate() {
                    let base = idx * 8;
                    hist[base] = h.iteration as f64;
                    hist[base + 1] = h.value_iterations as f64;
                    hist[base + 2] = h.fixed_residual;
                    hist[base + 3] = h.value_span;
                    hist[base + 4] = h.bellman_residual;
                    hist[base + 5] = h.mean_value;
                    hist[base + 6] = h.saturated_fraction;
                    hist[base + 7] = h.changed_actions as f64;
                }
            }
            res.status as i32
        }
        Err(code) => -code,
    }
}

/// Build uniform implicit-trapezoidal transport table in f64.
/// Returns `>= 0` (number of Picard failures; `0` = all steps converged) or `< 0` on invalid input.
#[no_mangle]
pub unsafe extern "C" fn cl_transport_uniform(
    d: usize,
    m: usize,
    n_nodes: usize,
    n_actions: usize,
    dt: f64,
    max_picard: usize,
    picard_tol: f64,
    dyn_n_nodes: usize,
    dyn_opcodes: *const i32,
    dyn_a: *const i32,
    dyn_b: *const i32,
    dyn_c: *const f64,
    dyn_active: *const i32,
    dyn_outputs: *const i32,
    has_cost: i32,
    cost_n_nodes: usize,
    cost_opcodes: *const i32,
    cost_a: *const i32,
    cost_b: *const i32,
    cost_c: *const f64,
    cost_active: *const i32,
    cost_outputs: *const i32,
    points_ptr: *const i32,
    x_lo_ptr: *const f64,
    x_hi_ptr: *const f64,
    nodes_ptr: *const f64,
    actions_ptr: *const f64,
    has_lqr: i32,
    lqr_xeq_ptr: *const f64,
    lqr_p_ptr: *const f64,
    lqr_cmax: f64,
    out_adm_ptr: *mut i32,
    out_costs_ptr: *mut f64,
    out_indices_ptr: *mut i32,
    out_weights_ptr: *mut f64,
    out_terminal_ptr: *mut f64,
) -> i32 {
    let dyn_tape = match tape::Tape::from_parts(
        d + m,
        slice::from_raw_parts(dyn_opcodes, dyn_n_nodes),
        slice::from_raw_parts(dyn_a, dyn_n_nodes),
        slice::from_raw_parts(dyn_b, dyn_n_nodes),
        slice::from_raw_parts(dyn_c, dyn_n_nodes),
        slice::from_raw_parts(dyn_active, dyn_n_nodes),
        slice::from_raw_parts(dyn_outputs, d),
    ) {
        Ok(t) => t,
        Err(_) => return -1,
    };
    let cost_tape_opt = if has_cost != 0 {
        match tape::Tape::from_parts(
            d + m,
            slice::from_raw_parts(cost_opcodes, cost_n_nodes),
            slice::from_raw_parts(cost_a, cost_n_nodes),
            slice::from_raw_parts(cost_b, cost_n_nodes),
            slice::from_raw_parts(cost_c, cost_n_nodes),
            slice::from_raw_parts(cost_active, cost_n_nodes),
            slice::from_raw_parts(cost_outputs, 1),
        ) {
            Ok(t) => Some(t),
            Err(_) => return -1,
        }
    } else {
        None
    };

    let pts_i32 = slice::from_raw_parts(points_ptr, d);
    let points: Vec<usize> = pts_i32.iter().map(|&v| v as usize).collect();
    let lqr_opt = if has_lqr != 0 && !lqr_xeq_ptr.is_null() && !lqr_p_ptr.is_null() {
        Some((
            slice::from_raw_parts(lqr_xeq_ptr, d),
            slice::from_raw_parts(lqr_p_ptr, d * d),
            lqr_cmax,
        ))
    } else {
        None
    };

    let k = d + 1;
    let fails = transport::build_uniform_transport(
        &dyn_tape,
        cost_tape_opt.as_ref(),
        d,
        m,
        &points,
        slice::from_raw_parts(x_lo_ptr, d),
        slice::from_raw_parts(x_hi_ptr, d),
        slice::from_raw_parts(nodes_ptr, n_nodes * d),
        slice::from_raw_parts(actions_ptr, n_actions * m),
        dt,
        max_picard,
        picard_tol,
        lqr_opt,
        slice::from_raw_parts_mut(out_adm_ptr, n_nodes * n_actions),
        slice::from_raw_parts_mut(out_costs_ptr, n_nodes * n_actions),
        slice::from_raw_parts_mut(out_indices_ptr, n_nodes * n_actions * k),
        slice::from_raw_parts_mut(out_weights_ptr, n_nodes * n_actions * k),
        slice::from_raw_parts_mut(out_terminal_ptr, n_nodes * n_actions),
    );
    match fails {
        Ok(count) => count as i32,
        Err(_) => -2, // Existing negative status range: fatal expression evaluation.
    }
}

/// Mesh-agnostic implicit-trapezoidal Picard advance for adaptive / arbitrary meshes in f64.
/// Returns `>= 0` (Picard failure count) or `< 0` on invalid input.
#[no_mangle]
pub unsafe extern "C" fn cl_transport_advance(
    d: usize,
    m: usize,
    n_nodes: usize,
    n_actions: usize,
    dt: f64,
    max_picard: usize,
    picard_tol: f64,
    dyn_n_nodes: usize,
    dyn_opcodes: *const i32,
    dyn_a: *const i32,
    dyn_b: *const i32,
    dyn_c: *const f64,
    dyn_active: *const i32,
    dyn_outputs: *const i32,
    has_cost: i32,
    cost_n_nodes: usize,
    cost_opcodes: *const i32,
    cost_a: *const i32,
    cost_b: *const i32,
    cost_c: *const f64,
    cost_active: *const i32,
    cost_outputs: *const i32,
    x_lo_ptr: *const f64,
    x_hi_ptr: *const f64,
    nodes_ptr: *const f64,
    actions_ptr: *const f64,
    out_adm_ptr: *mut i32,
    out_costs_ptr: *mut f64,
    out_next_ptr: *mut f64,
) -> i32 {
    let dyn_tape = match tape::Tape::from_parts(
        d + m,
        slice::from_raw_parts(dyn_opcodes, dyn_n_nodes),
        slice::from_raw_parts(dyn_a, dyn_n_nodes),
        slice::from_raw_parts(dyn_b, dyn_n_nodes),
        slice::from_raw_parts(dyn_c, dyn_n_nodes),
        slice::from_raw_parts(dyn_active, dyn_n_nodes),
        slice::from_raw_parts(dyn_outputs, d),
    ) {
        Ok(t) => t,
        Err(_) => return -1,
    };
    let cost_tape_opt = if has_cost != 0 {
        match tape::Tape::from_parts(
            d + m,
            slice::from_raw_parts(cost_opcodes, cost_n_nodes),
            slice::from_raw_parts(cost_a, cost_n_nodes),
            slice::from_raw_parts(cost_b, cost_n_nodes),
            slice::from_raw_parts(cost_c, cost_n_nodes),
            slice::from_raw_parts(cost_active, cost_n_nodes),
            slice::from_raw_parts(cost_outputs, 1),
        ) {
            Ok(t) => Some(t),
            Err(_) => return -1,
        }
    } else {
        None
    };

    let fails = transport::advance_nodes_actions(
        &dyn_tape,
        cost_tape_opt.as_ref(),
        d,
        m,
        slice::from_raw_parts(x_lo_ptr, d),
        slice::from_raw_parts(x_hi_ptr, d),
        slice::from_raw_parts(nodes_ptr, n_nodes * d),
        slice::from_raw_parts(actions_ptr, n_actions * m),
        dt,
        max_picard,
        picard_tol,
        slice::from_raw_parts_mut(out_adm_ptr, n_nodes * n_actions),
        slice::from_raw_parts_mut(out_costs_ptr, n_nodes * n_actions),
        slice::from_raw_parts_mut(out_next_ptr, n_nodes * n_actions * d),
    );
    match fails {
        Ok(count) => count as i32,
        Err(_) => -2,
    }
}

/// Compose one candidate per lane with the frozen critic's external tail.
/// Uses multiplication by the reciprocal, as in the Python score path.
/// The caller retains admissibility and candidate ordering.
#[no_mangle]
pub unsafe extern "C" fn cl_vi_compose_adjoint_batch(
    rows: usize,
    stage_ptr: *const f64,
    tail_ptr: *const f64,
    value_ptr: *mut f64,
    scale_x_ptr: *mut f64,
    scale_g_ptr: *mut f64,
) -> i32 {
    let stages = slice::from_raw_parts(stage_ptr, rows);
    let tails = slice::from_raw_parts(tail_ptr, rows);
    let values = slice::from_raw_parts_mut(value_ptr, rows);
    let scale_x = slice::from_raw_parts_mut(scale_x_ptr, rows);
    let scale_g = slice::from_raw_parts_mut(scale_g_ptr, rows);
    for r in 0..rows {
        let rem = 1.0 - tails[r];
        let inc = stages[r] * rem;
        let inv = 1.0 / (1.0 + inc);
        values[r] = (tails[r] + inc) * inv;
        scale_x[r] = inv * inv;
        let scaled_rem = rem * inv;
        scale_g[r] = scaled_rem * scaled_rem;
        if !values[r].is_finite() || !scale_x[r].is_finite() || !scale_g[r].is_finite() {
            return 1;
        }
    }
    0
}

/// Additive ABI v1 kernel: batched LQR terminal value, mask, action and adjoint.
/// Active indices follow the order of physical-state coordinates in P and K.
/// Output metadata is [W, Wbar, membership, action_in_bounds]; a -1 flag
/// requests reference reevaluation when floating-point classification is ambiguous.
/// Pointers must refer to non-overlapping suitably sized buffers.
#[no_mangle]
pub unsafe extern "C" fn cl_terminal_lqr_batch(
    d: usize,
    m: usize,
    q: usize,
    rows: usize,
    quadratic: i32,
    rho: f64,
    x_ptr: *const f64,
    center_ptr: *const f64,
    trim_ptr: *const f64,
    active_ptr: *const i32,
    p_ptr: *const f64,
    k_ptr: *const f64,
    lo_ptr: *const f64,
    hi_ptr: *const f64,
    meta_ptr: *mut f64,
    action_ptr: *mut f64,
    gradient_ptr: *mut f64,
) -> i32 {
    if d == 0
        || d > 20
        || m == 0
        || m > 8
        || q == 0
        || q > d
        || rows == 0
        || rows > 65_536
        || !matches!(quadratic, 0 | 1)
        || !rho.is_finite()
        || rho <= 0.0
        || [x_ptr, center_ptr, trim_ptr, p_ptr, k_ptr, lo_ptr, hi_ptr]
            .iter()
            .any(|p| p.is_null())
        || active_ptr.is_null()
        || meta_ptr.is_null()
        || action_ptr.is_null()
        || gradient_ptr.is_null()
    {
        return -1;
    }
    let x = slice::from_raw_parts(x_ptr, rows * d);
    let c = slice::from_raw_parts(center_ptr, d);
    let u = slice::from_raw_parts(trim_ptr, m);
    let indices = slice::from_raw_parts(active_ptr, q);
    let mut active = Vec::with_capacity(q);
    for &index in indices {
        if index < 0 || index as usize >= d || active.contains(&(index as usize)) {
            return -1;
        }
        active.push(index as usize);
    }
    let p = slice::from_raw_parts(p_ptr, q * q);
    let k = slice::from_raw_parts(k_ptr, m * q);
    let lo = slice::from_raw_parts(lo_ptr, m);
    let hi = slice::from_raw_parts(hi_ptr, m);
    if [x, c, u, p, k, lo, hi]
        .into_iter()
        .flatten()
        .any(|v| !v.is_finite())
        || lo.iter().zip(hi).any(|(a, b)| a >= b)
    {
        return -1;
    }
    let meta = slice::from_raw_parts_mut(meta_ptr, rows * 4);
    let action = slice::from_raw_parts_mut(action_ptr, rows * m);
    let gradient = slice::from_raw_parts_mut(gradient_ptr, rows * d);
    for i in 0..rows {
        let result = terminal::evaluate(
            &x[i * d..(i + 1) * d],
            c,
            u,
            &active,
            p,
            k,
            rho,
            lo,
            hi,
            quadratic == 1,
            &mut action[i * m..(i + 1) * m],
            &mut gradient[i * d..(i + 1) * d],
        );
        if let Some(row) = result {
            meta[i * 4..(i + 1) * 4].copy_from_slice(&row);
        } else {
            return -2;
        }
    }
    0
}
