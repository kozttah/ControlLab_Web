//! ControlLab Web Phase 13 generic optimal-control numerical kernel.

pub mod tape;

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
