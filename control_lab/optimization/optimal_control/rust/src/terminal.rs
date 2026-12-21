//! Runtime-only evaluator for an independently prepared LQR ellipsoid.

pub(crate) fn evaluate(
    x: &[f64],
    center: &[f64],
    trim_action: &[f64],
    active: &[usize],
    p: &[f64],
    gain: &[f64],
    rho: f64,
    lo: &[f64],
    hi: &[f64],
    quadratic: bool,
    action: &mut [f64],
    gradient: &mut [f64],
) -> Option<[f64; 4]> {
    let q = active.len();
    let e: Vec<_> = active.iter().map(|&j| x[j] - center[j]).collect();
    let mut pe = vec![0.0; q];
    let mut scale = 0.0_f64;
    for i in 0..q {
        for j in 0..q {
            let product = p[i * q + j] * e[j];
            pe[i] += product;
            scale += (e[i] * product).abs();
        }
    }
    let w = e.iter().zip(&pe).map(|(x, y)| x * y).sum::<f64>();
    if !w.is_finite() || !scale.is_finite() {
        return None;
    }
    let guard = 8.0 * ((q * q + q) as f64) * f64::EPSILON * scale.max(rho);
    let fixed_ok = x
        .iter()
        .zip(center)
        .enumerate()
        .all(|(i, (x, c))| active.contains(&i) || x == c);
    let membership = if !fixed_ok {
        0.0
    } else if (w - rho).abs() <= guard {
        -1.0
    } else if w <= rho {
        1.0
    } else {
        0.0
    };
    let mut valid = true;
    let mut action_ambiguous = false;
    for i in 0..action.len() {
        let mut scale_u = trim_action[i].abs();
        let mut correction = 0.0;
        for j in 0..q {
            let product = gain[i * q + j] * e[j];
            scale_u += product.abs();
            correction += product;
        }
        action[i] = trim_action[i] - correction;
        if !action[i].is_finite() || !scale_u.is_finite() {
            return None;
        }
        valid &= lo[i] <= action[i] && action[i] <= hi[i];
        let guard_u =
            8.0 * (q as f64 + 1.) * f64::EPSILON * scale_u.max(lo[i].abs()).max(hi[i].abs());
        action_ambiguous |=
            (action[i] - lo[i]).abs() <= guard_u || (action[i] - hi[i]).abs() <= guard_u;
    }
    gradient.fill(0.0);
    let w_out = if quadratic {
        let inv = 1.0 / (1.0 + w);
        for (i, &idx) in active.iter().enumerate() {
            gradient[idx] = 2.0 * (pe[i] * inv) * inv;
        }
        w * inv
    } else {
        0.0
    };
    if !w_out.is_finite() || !gradient.iter().all(|v| v.is_finite()) {
        return None;
    }
    Some([
        w,
        w_out,
        membership,
        if action_ambiguous {
            -1.0
        } else if valid {
            1.0
        } else {
            0.0
        },
    ])
}
