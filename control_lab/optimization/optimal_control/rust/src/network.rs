//! Dense ReLU/tanh actor kernels using a bounded row-major batch layout.
use std::slice;

const MAX_BATCH: usize = 512;
const MAX_PARAMS: usize = 262_144;

struct Layout {
    widths: Vec<usize>,
    offsets: Vec<usize>,
    params: Vec<usize>,
    saved: usize,
    count: usize,
}

impl Layout {
    unsafe fn from_abi(
        rows: usize,
        layers: usize,
        ptr: *const i32,
        count: usize,
        saved: usize,
    ) -> Option<Self> {
        if rows == 0 || rows > MAX_BATCH || !(2..=10).contains(&layers) || ptr.is_null() {
            return None;
        }
        let widths: Vec<usize> = slice::from_raw_parts(ptr, layers)
            .iter()
            .map(|&w| w as usize)
            .collect();
        if widths.iter().any(|&w| !(1..=256).contains(&w)) {
            return None;
        }
        let mut offsets = vec![0];
        let mut params = vec![0];
        for pair in widths.windows(2) {
            offsets.push(offsets.last()? + pair[0]);
            params.push(params.last()? + (pair[0] + 1) * pair[1]);
        }
        let found_saved = offsets.last()? + widths.last()?;
        let found_count = *params.last()?;
        if found_count != count || found_saved != saved || found_count > MAX_PARAMS {
            return None;
        }
        Some(Self {
            widths,
            offsets,
            params,
            saved,
            count,
        })
    }
}

/// Actor F64 forward. Widths include input/output. Saved layout per row:
/// input, each hidden ReLU output, final tanh output. Parameters are alternating
/// row-major weights (input × output) and bias vectors, with no per-layer padding.
#[no_mangle]
pub unsafe extern "C" fn cl_actor_mlp_forward_batch(
    rows: usize,
    layers: usize,
    widths: *const i32,
    count: usize,
    saved: usize,
    params: *const f64,
    inputs: *const f64,
    activations: *mut f64,
    raw: *mut f64,
) -> i32 {
    let Some(l) = Layout::from_abi(rows, layers, widths, count, saved) else {
        return 1;
    };
    if [params, inputs, activations, raw]
        .iter()
        .any(|p| p.is_null())
    {
        return 1;
    }
    let p = slice::from_raw_parts(params, l.count);
    let x = slice::from_raw_parts(inputs, rows * l.widths[0]);
    let a = slice::from_raw_parts_mut(activations, rows * l.saved);
    let last = l.widths[layers - 1];
    let y = slice::from_raw_parts_mut(raw, rows * last);
    let mut sums = [0.0; 256];
    for r in 0..rows {
        let a = &mut a[r * l.saved..(r + 1) * l.saved];
        a[..l.widths[0]].copy_from_slice(&x[r * l.widths[0]..(r + 1) * l.widths[0]]);
        if a[..l.widths[0]].iter().any(|v| !v.is_finite()) {
            return 2;
        }
        for i in 0..layers - 1 {
            let (ins, outs) = (l.widths[i], l.widths[i + 1]);
            let w = l.params[i];
            sums[..outs].fill(0.0);
            for k in 0..ins {
                let input = a[l.offsets[i] + k];
                let weights = &p[w + k * outs..w + (k + 1) * outs];
                for (sum, &weight) in sums[..outs].iter_mut().zip(weights) {
                    *sum += input * weight;
                }
            }
            for j in 0..outs {
                let sum = sums[j] + p[w + ins * outs + j];
                if !sum.is_finite() {
                    return 2;
                }
                if i == layers - 2 {
                    y[r * last + j] = sum;
                    a[l.offsets[i + 1] + j] = sum.tanh();
                } else {
                    a[l.offsets[i + 1] + j] = sum.max(0.0);
                }
            }
        }
    }
    0
}

/// Actor VJP. Bit 0: raw-output cotangent, bit 1: sum parameter gradients,
/// bit 2: return input cotangents. A disabled output pointer may be null.
/// Inputs to this kernel must be the exact packed activations returned by forward.
#[no_mangle]
pub unsafe extern "C" fn cl_actor_mlp_vjp_batch(
    rows: usize,
    layers: usize,
    widths: *const i32,
    count: usize,
    saved: usize,
    flags: i32,
    params: *const f64,
    activations: *const f64,
    cotangent: *const f64,
    grad_params: *mut f64,
    grad_inputs: *mut f64,
) -> i32 {
    let Some(l) = Layout::from_abi(rows, layers, widths, count, saved) else {
        return 1;
    };
    if flags & !7 != 0
        || flags & 6 == 0
        || params.is_null()
        || activations.is_null()
        || cotangent.is_null()
    {
        return 1;
    }
    let get_param = flags & 2 != 0;
    let get_input = flags & 4 != 0;
    if (get_param && grad_params.is_null()) || (get_input && grad_inputs.is_null()) {
        return 1;
    }
    let p = slice::from_raw_parts(params, l.count);
    let a = slice::from_raw_parts(activations, rows * l.saved);
    let last = l.widths[layers - 1];
    let cot = slice::from_raw_parts(cotangent, rows * last);
    let mut gp = if get_param {
        Some(slice::from_raw_parts_mut(grad_params, l.count))
    } else {
        None
    };
    let mut gx = if get_input {
        Some(slice::from_raw_parts_mut(grad_inputs, rows * l.widths[0]))
    } else {
        None
    };
    if let Some(g) = gp.as_deref_mut() {
        g.fill(0.0);
    }
    let mut delta = [0.0; 256];
    let mut next = [0.0; 256];
    for r in 0..rows {
        let row = &a[r * l.saved..(r + 1) * l.saved];
        for j in 0..last {
            let y = row[l.offsets[layers - 1] + j];
            delta[j] = if flags & 1 != 0 {
                cot[r * last + j]
            } else {
                cot[r * last + j] * (1.0 - y * y)
            };
        }
        for i in (0..layers - 1).rev() {
            let (ins, outs) = (l.widths[i], l.widths[i + 1]);
            let w = l.params[i];
            if let Some(g) = gp.as_deref_mut() {
                for j in 0..outs {
                    g[w + ins * outs + j] += delta[j];
                }
                for k in 0..ins {
                    for j in 0..outs {
                        g[w + k * outs + j] += row[l.offsets[i] + k] * delta[j];
                    }
                }
            }
            if i > 0 || get_input {
                for k in 0..ins {
                    let mut sum = 0.0;
                    for j in 0..outs {
                        sum += delta[j] * p[w + k * outs + j];
                    }
                    next[k] = if i > 0 && row[l.offsets[i] + k] <= 0.0 {
                        0.0
                    } else {
                        sum
                    };
                }
                delta[..ins].copy_from_slice(&next[..ins]);
            }
        }
        if let Some(g) = gx.as_deref_mut() {
            let n = l.widths[0];
            g[r * n..(r + 1) * n].copy_from_slice(&delta[..n]);
        }
    }
    if gp
        .iter()
        .flat_map(|a| a.iter())
        .chain(gx.iter().flat_map(|a| a.iter()))
        .any(|v| !v.is_finite())
    {
        2
    } else {
        0
    }
}

/// Complete one backward trajectory slice, combining physical model adjoints
/// with the normalized actor input cotangent and harmonic prefix factor.
#[no_mangle]
pub unsafe extern "C" fn cl_actor_trajectory_adjoint_batch(
    rows: usize,
    d: usize,
    stage: *const f64,
    tail: *const f64,
    model_dx: *const f64,
    actor_dx: *const f64,
    scale: *const f64,
    output_dx: *mut f64,
    output_factor: *mut f64,
) -> i32 {
    if rows == 0
        || rows > MAX_BATCH
        || !(1..=20).contains(&d)
        || [
            stage,
            tail,
            model_dx,
            actor_dx,
            scale,
            output_dx,
            output_factor,
        ]
        .iter()
        .any(|p| p.is_null())
    {
        return 1;
    }
    let g = slice::from_raw_parts(stage, rows);
    let w = slice::from_raw_parts(tail, rows);
    let model = slice::from_raw_parts(model_dx, rows * d);
    let actor = slice::from_raw_parts(actor_dx, rows * d);
    let scale = slice::from_raw_parts(scale, d);
    let out = slice::from_raw_parts_mut(output_dx, rows * d);
    let factors = slice::from_raw_parts_mut(output_factor, rows);
    if scale.iter().any(|s| !s.is_finite() || *s <= 0.0) {
        return 2;
    }
    for r in 0..rows {
        let inv = 1.0 / (1.0 + g[r] * (1.0 - w[r]));
        factors[r] = inv * inv;
        for j in 0..d {
            out[r * d + j] = model[r * d + j] + actor[r * d + j] / scale[j];
        }
    }
    if out.iter().chain(factors.iter()).any(|x| !x.is_finite()) {
        2
    } else {
        0
    }
}
