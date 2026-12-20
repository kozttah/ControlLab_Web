//! Generic VI search and GN batch drivers with host-owned critic callbacks.

use std::slice;

/// Host callback evaluates candidate rows (op 0), or proposes one normalized GN
/// command per row (op 1). A zero-row scoring call gives a cancellation point.
type ViSearchCallback = unsafe extern "C" fn(
    i32,
    usize,
    *const i32,
    *const f64,
    *mut f64,
    *mut f64,
    *mut f64,
    *mut i32,
) -> i32;

/// Rust owns candidate ordering, deduplication, normalized descent, and ranking.
/// Numerical callbacks are needed because the critic tail remains host-owned.
#[no_mangle]
pub unsafe extern "C" fn cl_vi_greedy_search_batch(
    n: usize,
    d: usize,
    m: usize,
    lo: *const f64,
    hi: *const f64,
    nominal: *const f64,
    steps: *const f64,
    n_steps: usize,
    gn_on: i32,
    callback: ViSearchCallback,
    out_actions: *mut f64,
    out_values: *mut f64,
    out_dx: *mut f64,
    out_ok: *mut i32,
    out_count: *mut usize,
) -> i32 {
    if n == 0 || d == 0 || m == 0 || n > 512 || d > 20 || m > 8 || n_steps > 32 {
        return 1;
    }
    let lo = slice::from_raw_parts(lo, m);
    let hi = slice::from_raw_parts(hi, m);
    let nominal = slice::from_raw_parts(nominal, m);
    let steps = slice::from_raw_parts(steps, n_steps);
    let mut seen = vec![Vec::<Vec<f64>>::new(); n];
    let mut actions = vec![f64::NAN; n * m];
    let mut values = vec![1.0; n];
    let mut dx = vec![0.0; n * d];
    let mut du = vec![0.0; n * m];
    let mut ok = vec![0; n];
    let mut count = 0;
    let mid: Vec<_> = (0..m).map(|j| hi[j] / 2.0 + lo[j] / 2.0).collect();
    let half: Vec<_> = (0..m).map(|j| hi[j] / 2.0 - lo[j] / 2.0).collect();
    if (0..m).any(|j| {
        !(lo[j].is_finite()
            && hi[j].is_finite()
            && nominal[j] >= lo[j]
            && nominal[j] <= hi[j]
            && half[j] > 0.0)
    }) {
        return 1;
    }
    let project = |v: f64, j: usize| (mid[j] + v.clamp(-1.0, 1.0) * half[j]).clamp(lo[j], hi[j]);
    let mut consider = |candidate: &[f64],
                        enabled: &[bool],
                        actions: &mut [f64],
                        values: &mut [f64],
                        dx: &mut [f64],
                        du: &mut [f64],
                        ok: &mut [i32]| {
        let mut rows = Vec::new();
        let mut packed = Vec::new();
        for (r, active) in enabled.iter().enumerate() {
            if *active {
                let cmd = &candidate[r * m..(r + 1) * m];
                if !seen[r].iter().any(|old| old == cmd) {
                    seen[r].push(cmd.to_vec());
                    rows.push(r as i32);
                    packed.extend_from_slice(cmd);
                }
            }
        }
        let k = rows.len();
        let mut v = vec![0.0; k];
        let mut gx = vec![0.0; k * d];
        let mut gu = vec![0.0; k * m];
        let mut valid = vec![0; k];
        let rc = callback(
            0,
            k,
            rows.as_ptr(),
            packed.as_ptr(),
            v.as_mut_ptr(),
            gx.as_mut_ptr(),
            gu.as_mut_ptr(),
            valid.as_mut_ptr(),
        );
        if rc != 0 {
            return rc;
        }
        count += k;
        for (i, &rr) in rows.iter().enumerate() {
            let r = rr as usize;
            if valid[i] != 0 && (0.0..=1.0).contains(&v[i]) && (ok[r] == 0 || v[i] < values[r]) {
                values[r] = v[i];
                ok[r] = 1;
                actions[r * m..(r + 1) * m].copy_from_slice(&packed[i * m..(i + 1) * m]);
                dx[r * d..(r + 1) * d].copy_from_slice(&gx[i * d..(i + 1) * d]);
                du[r * m..(r + 1) * m].copy_from_slice(&gu[i * m..(i + 1) * m]);
            }
        }
        0
    };
    let initial = nominal.repeat(n);
    let all = vec![true; n];
    let mut rc = consider(
        &initial,
        &all,
        &mut actions,
        &mut values,
        &mut dx,
        &mut du,
        &mut ok,
    );
    if rc != 0 {
        return rc;
    }
    for j in 0..m {
        for edge in [lo[j], hi[j]] {
            let mut cmd = initial.clone();
            for row in cmd.chunks_mut(m) {
                row[j] = edge;
            }
            rc = consider(
                &cmd,
                &all,
                &mut actions,
                &mut values,
                &mut dx,
                &mut du,
                &mut ok,
            );
            if rc != 0 {
                return rc;
            }
        }
    }
    let base: Vec<_> = actions
        .iter()
        .enumerate()
        .map(|(i, &u)| ((u - mid[i % m]) / half[i % m]).clamp(-1.0, 1.0))
        .collect();
    let direction: Vec<_> = du
        .iter()
        .enumerate()
        .map(|(i, &v)| -v * half[i % m])
        .collect();
    let scale: Vec<_> = direction
        .chunks(m)
        .map(|r| {
            if r.iter().any(|x| x.is_nan()) {
                f64::NAN
            } else {
                r.iter().map(|x| x.abs()).fold(0.0, f64::max)
            }
        })
        .collect();
    let enabled: Vec<_> = (0..n)
        .map(|i| ok[i] != 0 && scale[i] > 0.0 && scale[i].is_finite())
        .collect();
    for &step in steps {
        if step == 0.0 {
            continue;
        }
        let cmd: Vec<_> = base
            .iter()
            .enumerate()
            .map(|(i, &b)| {
                let row = i / m;
                if enabled[row] {
                    project(b + step * direction[i] / scale[row], i % m)
                } else {
                    nominal[i % m]
                }
            })
            .collect();
        rc = consider(
            &cmd,
            &enabled,
            &mut actions,
            &mut values,
            &mut dx,
            &mut du,
            &mut ok,
        );
        if rc != 0 {
            return rc;
        }
    }
    if gn_on != 0 {
        let rows: Vec<_> = (0..n).filter(|&r| ok[r] != 0).map(|r| r as i32).collect();
        if !rows.is_empty() {
            let packed: Vec<_> = rows
                .iter()
                .flat_map(|&r| {
                    let r = r as usize;
                    actions[r * m..(r + 1) * m].iter().copied()
                })
                .collect();
            let mut normalized = vec![0.0; packed.len()];
            rc = callback(
                1,
                rows.len(),
                rows.as_ptr(),
                packed.as_ptr(),
                normalized.as_mut_ptr(),
                std::ptr::null_mut(),
                std::ptr::null_mut(),
                std::ptr::null_mut(),
            );
            if rc != 0 {
                return rc;
            }
            let mut cmd = initial;
            for (i, &r) in rows.iter().enumerate() {
                for j in 0..m {
                    cmd[r as usize * m + j] = project(normalized[i * m + j], j);
                }
            }
            let enabled: Vec<_> = ok.iter().map(|&v| v != 0).collect();
            rc = consider(
                &cmd,
                &enabled,
                &mut actions,
                &mut values,
                &mut dx,
                &mut du,
                &mut ok,
            );
            if rc != 0 {
                return rc;
            }
        }
    }
    slice::from_raw_parts_mut(out_actions, n * m).copy_from_slice(&actions);
    slice::from_raw_parts_mut(out_values, n).copy_from_slice(&values);
    slice::from_raw_parts_mut(out_dx, n * d).copy_from_slice(&dx);
    slice::from_raw_parts_mut(out_ok, n).copy_from_slice(&ok);
    *out_count = count;
    0
}

/// Host callback evaluates the physical command and supplies uncomposed stage
/// cost, tail and admissibility; it never selects or changes a proposal.
type ViGnCallback =
    unsafe extern "C" fn(usize, *const i32, *const f64, *mut f64, *mut f64, *mut i32) -> i32;

fn solve_gn(normal: &mut [f64], rhs: &mut [f64], m: usize) -> bool {
    for k in 0..m {
        let pivot = (k..m)
            .max_by(|&i, &j| normal[i * m + k].abs().total_cmp(&normal[j * m + k].abs()))
            .unwrap();
        if normal[pivot * m + k] == 0.0 {
            return false;
        }
        if pivot != k {
            for j in 0..m {
                normal.swap(k * m + j, pivot * m + j);
            }
            rhs.swap(k, pivot);
        }
        for i in k + 1..m {
            let factor = normal[i * m + k] / normal[k * m + k];
            for j in k + 1..m {
                normal[i * m + j] -= factor * normal[k * m + j];
            }
            rhs[i] -= factor * rhs[k];
        }
    }
    for i in (0..m).rev() {
        for k in i + 1..m {
            rhs[i] -= normal[i * m + k] * rhs[k];
        }
        rhs[i] /= normal[i * m + i];
    }
    rhs.iter().all(|x| x.is_finite())
}

/// Batched, damped two-residual GN with the same fixed incumbent tail scale,
/// finite differences, masks, and first acceptable backtracking step.
#[no_mangle]
pub unsafe extern "C" fn cl_vi_gn_propose_batch(
    n: usize,
    m: usize,
    lo: *const f64,
    hi: *const f64,
    incumbent: *const f64,
    callback: ViGnCallback,
    output: *mut f64,
) -> i32 {
    if n == 0 || n > 512 || m == 0 || m > 8 {
        return 1;
    }
    let lo = slice::from_raw_parts(lo, m);
    let hi = slice::from_raw_parts(hi, m);
    let current = slice::from_raw_parts(incumbent, n * m);
    let out = slice::from_raw_parts_mut(output, n * m);
    out.copy_from_slice(current);
    let mid: Vec<_> = (0..m).map(|j| hi[j] / 2.0 + lo[j] / 2.0).collect();
    let half: Vec<_> = (0..m).map(|j| hi[j] / 2.0 - lo[j] / 2.0).collect();
    if (0..m).any(|j| !(lo[j].is_finite() && hi[j].is_finite() && half[j] > 0.0)) {
        return 1;
    }
    let z: Vec<_> = current
        .iter()
        .enumerate()
        .map(|(i, &u)| (u - mid[i % m]) / half[i % m])
        .collect();
    let project = |v: f64, j: usize| (mid[j] + v.clamp(-1.0, 1.0) * half[j]).clamp(lo[j], hi[j]);
    let all: Vec<_> = (0..n as i32).collect();
    let evaluate = |ids: &[i32], u: &[f64]| {
        let mut g = vec![0.0; ids.len()];
        let mut w = vec![0.0; ids.len()];
        let mut ok = vec![0; ids.len()];
        let rc = callback(
            ids.len(),
            ids.as_ptr(),
            u.as_ptr(),
            g.as_mut_ptr(),
            w.as_mut_ptr(),
            ok.as_mut_ptr(),
        );
        for i in 0..ids.len() {
            if !(0.0..=1.0).contains(&w[i]) {
                ok[i] = 0;
            }
        }
        (rc, g, w, ok)
    };
    let log_tail = |w: f64| {
        let safe = if w > 0.0 && w < 1.0 { w } else { 0.5 };
        0.5 * (safe.ln() - (-safe).ln_1p())
    };
    let residual = |g: f64, w: f64, reference: f64, terminal| {
        [
            (-reference).exp() * g.max(0.0).sqrt(),
            if terminal {
                0.0
            } else {
                (log_tail(w) - reference).exp()
            },
        ]
    };
    let compose = |g: f64, w: f64| {
        let v = g * (1.0 - w);
        (w + v) / (1.0 + v)
    };
    let tol = 64.0 * f64::EPSILON;
    let (rc, g, w, ok) = evaluate(&all, current);
    if rc != 0 {
        return rc;
    }
    let terminal: Vec<_> = w.iter().map(|&v| v == 0.0).collect();
    let reference: Vec<_> = w.iter().map(|&v| log_tail(v).max(0.0)).collect();
    let original: Vec<_> = (0..n).map(|i| compose(g[i], w[i])).collect();
    let mut active: Vec<_> = (0..n).map(|i| ok[i] != 0 && w[i] < 1.0).collect();
    let r: Vec<_> = (0..n)
        .map(|i| residual(g[i], w[i], reference[i], terminal[i]))
        .collect();
    let mut jac = vec![0.0; n * 2 * m];
    for j in 0..m {
        let mut sides = Vec::new();
        for step in [-2e-5, 2e-5] {
            let mut side = z.to_vec();
            for row in side.chunks_mut(m) {
                row[j] += step;
            }
            for v in &mut side {
                *v = v.clamp(-1.0, 1.0);
            }
            let u: Vec<_> = side
                .iter()
                .enumerate()
                .map(|(i, &v)| project(v, i % m))
                .collect();
            let (rc, g, w, ok) = evaluate(&all, &u);
            if rc != 0 {
                return rc;
            }
            sides.push(
                (0..n)
                    .map(|i| {
                        let k = i * m + j;
                        let valid = ok[i] != 0 && side[k] != z[k] && ((w[i] == 0.0) == terminal[i]);
                        active[i] &= !(valid && w[i] == 1.0);
                        if valid {
                            (side[k], residual(g[i], w[i], reference[i], terminal[i]))
                        } else {
                            (z[k], r[i])
                        }
                    })
                    .collect::<Vec<_>>(),
            );
        }
        for i in 0..n {
            let (left, a) = sides[0][i];
            let (right, b) = sides[1][i];
            let width = right - left;
            active[i] &= width > 0.0;
            for k in 0..2 {
                jac[(i * 2 + k) * m + j] = (b[k] - a[k]) / if width > 0.0 { width } else { 1.0 };
            }
        }
    }
    let mut direction = vec![0.0; n * m];
    for i in 0..n {
        let a = &jac[i * 2 * m..i * 2 * m + m];
        let b = &jac[i * 2 * m + m..(i + 1) * 2 * m];
        let scale: f64 = a.iter().chain(b).map(|v| v * v).sum();
        let damping = 1e-12_f64.max(1e-6 * scale);
        let mut grad: Vec<_> = (0..m).map(|k| a[k] * r[i][0] + b[k] * r[i][1]).collect();
        active[i] &= grad.iter().map(|v| v.abs()).fold(0.0, f64::max) > tol * 1.0_f64.max(scale);
        let mut normal = vec![0.0; m * m];
        for j in 0..m {
            for k in 0..m {
                normal[j * m + k] = a[j] * a[k] + b[j] * b[k] + if j == k { damping } else { 0.0 };
            }
        }
        for v in &mut grad {
            *v = -*v;
        }
        if !solve_gn(&mut normal, &mut grad, m) {
            return 1;
        }
        let factor = 0.5 / grad.iter().map(|v| v.abs()).fold(0.5, f64::max);
        for j in 0..m {
            direction[i * m + j] = grad[j] * factor;
        }
    }
    for step in 0..8 {
        let mut ids = Vec::new();
        let mut commands = Vec::new();
        let factor = 0.5_f64.powi(step);
        for i in 0..n {
            if !active[i] {
                continue;
            }
            let candidate: Vec<_> = (0..m)
                .map(|j| project(z[i * m + j] + factor * direction[i * m + j], j))
                .collect();
            if candidate != current[i * m..(i + 1) * m] {
                ids.push(i as i32);
                commands.extend(candidate);
            }
        }
        if ids.is_empty() {
            continue;
        }
        let (rc, g, w, ok) = evaluate(&ids, &commands);
        if rc != 0 {
            return rc;
        }
        for (k, &i) in ids.iter().enumerate() {
            let i = i as usize;
            if ok[k] != 0 && compose(g[k], w[k]) < original[i] - tol {
                out[i * m..(i + 1) * m].copy_from_slice(&commands[k * m..(k + 1) * m]);
                active[i] = false;
            }
        }
    }
    0
}
