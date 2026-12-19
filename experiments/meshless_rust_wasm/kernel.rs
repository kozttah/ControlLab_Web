// Prepended by build.py: sizes, box, step, dynamics and exact graph VJP.
// Unit running cost, two inputs, one RK4 step. All coordinates in [-1,1].
type X = [f64; N];
type U = [f64; 2];
type Hidden = [f64; H];
const BASE: usize = N * H + H + H * H + H;
const C: usize = BASE + H + 1;
const A: usize = BASE + H * 2 + 2;
fn inside(x: X) -> bool {
    x.iter().all(|v| v.abs() <= 1.)
}
fn hit(x: X) -> bool {
    (0..N).all(|i| x[i].abs() <= BOX[i])
}
fn add(x: X, k: X, h: f64) -> X {
    std::array::from_fn(|i| x[i] + h * k[i])
}
fn hold(x: X, u: U, t: &mut [Tape; 4]) -> Option<X> {
    let k1 = dynamics(x, u, &mut t[0]);
    let a = add(x, k1, DT / 2.);
    if !inside(a) {
        return None;
    }
    let k2 = dynamics(a, u, &mut t[1]);
    let b = add(x, k2, DT / 2.);
    if !inside(b) {
        return None;
    }
    let k3 = dynamics(b, u, &mut t[2]);
    let c = add(x, k3, DT);
    if !inside(c) {
        return None;
    }
    let k4 = dynamics(c, u, &mut t[3]);
    let y =
        std::array::from_fn(|i| x[i] + DT * (k1[i] / 6. + k2[i] / 3. + k3[i] / 3. + k4[i] / 6.));
    inside(y).then_some(y)
}
fn pull(t: &[Tape; 4], l: X) -> (X, U) {
    let q4 = vjp(&t[3], l.map(|z| DT / 6. * z));
    let q3 = vjp(&t[2], std::array::from_fn(|i| DT / 3. * l[i] + DT * q4[i]));
    let q2 = vjp(
        &t[1],
        std::array::from_fn(|i| DT / 3. * l[i] + DT / 2. * q3[i]),
    );
    let q1 = vjp(
        &t[0],
        std::array::from_fn(|i| DT / 6. * l[i] + DT / 2. * q2[i]),
    );
    let sum = |i: usize| q1[i] + q2[i] + q3[i] + q4[i];
    (std::array::from_fn(|i| l[i] + sum(i)), [sum(N), sum(N + 1)])
}
fn layer<const I: usize, const O: usize>(x: [f64; I], w: &[f64]) -> [f64; O] {
    let mut y: [f64; O] = w[I * O..I * O + O].try_into().unwrap();
    for i in 0..I {
        for j in 0..O {
            y[j] += x[i] * w[i * O + j];
        }
    }
    y
}
fn net<const O: usize>(x: X, w: &[f64]) -> (Hidden, Hidden, [f64; O]) {
    let a = layer::<N, H>(x, w).map(|z| z.max(0.));
    let b = layer::<H, H>(a, &w[N * H + H..]).map(|z| z.max(0.));
    (a, b, layer(b, &w[BASE..]))
}
fn back<const I: usize, const O: usize>(d: [f64; O], w: &[f64]) -> [f64; I] {
    std::array::from_fn(|i| (0..O).map(|j| w[i * O + j] * d[j]).sum())
}
fn hidden<const O: usize>(w: &[f64], a: Hidden, b: Hidden, d: [f64; O]) -> (Hidden, Hidden) {
    let mut db: Hidden = back(d, &w[BASE..]);
    for i in 0..H {
        if b[i] <= 0. {
            db[i] = 0.;
        }
    }
    let mut da: Hidden = back(db, &w[N * H + H..]);
    for i in 0..H {
        if a[i] <= 0. {
            da[i] = 0.;
        }
    }
    (da, db)
}
fn tail(x: X, w: &[f64]) -> (f64, X) {
    if hit(x) {
        return (0., [0.; N]);
    }
    let (a, b, [z]) = net(x, w);
    let y = 1. / (1. + (-z).exp());
    let (da, _) = hidden(w, a, b, [y * (1. - y)]);
    (y, back(da, w))
}
fn harmonic(y: f64) -> (f64, f64) {
    let g = DT * (1. - y);
    let inv = 1. / (1. + g);
    ((y + g) * inv, inv * inv)
}
#[derive(Clone, Copy)]
struct Score {
    q: f64,
    dx: X,
    du: U,
    ok: bool,
}
const BAD: Score = Score {
    q: 1.,
    dx: [0.; N],
    du: [0.; 2],
    ok: false,
};
fn score(x: X, u: U, w: &[f64]) -> Score {
    #[cfg(not(heap_scratch))]
    let mut tape = [[0.; T]; 4];
    #[cfg(heap_scratch)]
    let mut tape = std::hint::black_box(Box::new([[0.; T]; 4]));
    let Some(y) = hold(x, u, &mut tape) else {
        return BAD;
    };
    let (v, grad) = tail(y, w);
    let (q, f) = harmonic(v);
    let (dx, du) = pull(&tape, grad.map(|v| v * f));
    Score {
        q,
        dx,
        du,
        ok: true,
    }
}
fn gn(x: X, u: U, w: &[f64]) -> U {
    // Constant stage cost: first Jacobian row vanishes. Solve the damped
    // rank-one normal system exactly via (J'J+mu I)^(-1)J'=J'/(||J||²+mu).
    let eval = |cmd| {
        let y = hold(x, cmd, &mut [[0.; T]; 4])?;
        let v = if hit(y) {
            0.
        } else {
            1. / (1. + (-net::<1>(y, w).2[0]).exp())
        };
        Some(v)
    };
    let Some(v) = eval(u) else { return u };
    if v == 0. || v == 1. {
        return u;
    }
    let log = |z: f64| 0.5 * (z.ln() - (-z).ln_1p());
    let origin = log(v).max(0.);
    let r = (log(v) - origin).exp();
    let mut j = [0.; 2];
    for i in 0..2 {
        let mut side = [(u[i], r); 2];
        for (k, h) in [-2e-5, 2e-5].into_iter().enumerate() {
            let mut a = u;
            a[i] = (u[i] + h).clamp(-1., 1.);
            if a[i] == u[i] {
                continue;
            }
            if let Some(t) = eval(a) {
                if t == 1. {
                    return u;
                }
                if t > 0. {
                    side[k] = (a[i], (log(t) - origin).exp())
                }
            }
        }
        let width = side[1].0 - side[0].0;
        if width <= 0. {
            return u;
        }
        j[i] = (side[1].1 - side[0].1) / width;
    }
    let norm = j[0] * j[0] + j[1] * j[1];
    let tol = 64. * f64::EPSILON;
    let largest = j[0].abs().max(j[1].abs());
    if largest * r <= tol * norm.max(1.) {
        return u;
    }
    let step = (r / (norm + (1e-6 * norm).max(1e-12))).min(0.5 / largest);
    let mut h = step;
    for _ in 0..8 {
        let a = std::array::from_fn(|i| (u[i] - h * j[i]).clamp(-1., 1.));
        if a != u && eval(a).is_some_and(|t| harmonic(t).0 < harmonic(v).0 - tol) {
            return a;
        }
        h *= 0.5;
    }
    u
}
fn greedy(x: X, w: &[f64], refine: bool) -> (Score, U, usize) {
    let mut best = BAD;
    let mut action = [f64::NAN; 2];
    let mut seen = [[0.; 2]; 9];
    let mut count = 0;
    let mut consider = |a: U, best: &mut Score, action: &mut U| {
        if seen[..count].contains(&a) {
            return;
        }
        seen[count] = a;
        count += 1;
        let s = score(x, a, w);
        if s.ok && (!best.ok || s.q < best.q) {
            *best = s;
            *action = a
        }
    };
    for a in [[0., 0.], [-1., 0.], [1., 0.], [0., -1.], [0., 1.]] {
        consider(a, &mut best, &mut action);
    }
    let base = action;
    let d = best.du;
    let len = d[0].abs().max(d[1].abs());
    if len > 0. {
        for h in [0.25, 0.5, 1.] {
            consider(
                std::array::from_fn(|i| (base[i] - h * d[i] / len).clamp(-1., 1.)),
                &mut best,
                &mut action,
            );
        }
    }
    if refine && best.ok {
        consider(gn(x, action, w), &mut best, &mut action)
    }
    (best, action, count)
}
fn outer<const I: usize, const O: usize>(g: &mut [f64], x: [f64; I], d: [f64; O], scale: f64) {
    for i in 0..I {
        for j in 0..O {
            g[i * O + j] += x[i] * d[j] * scale;
        }
    }
    for j in 0..O {
        g[I * O + j] += d[j] * scale;
    }
}
fn path(mut x: X, w: &[f64], actor: &[f64], g: &mut [f64], h: usize) -> (f64, bool) {
    // Store sampled states only. An invalid rollout is discarded in its entirety.
    #[cfg(not(heap_scratch))]
    let mut states = [[0.; N]; 16];
    #[cfg(heap_scratch)]
    let mut states = std::hint::black_box(Box::new([[0.; N]; 16]));
    let mut k = 0;
    #[cfg(not(heap_scratch))]
    let mut t = [[0.; T]; 4];
    #[cfg(heap_scratch)]
    let mut t = std::hint::black_box(Box::new([[0.; T]; 4]));
    while k < h && !hit(x) {
        states[k] = x;
        k += 1;
        let u = net::<2>(x, actor).2.map(f64::tanh);
        let Some(y) = hold(x, u, &mut t) else {
            return (1., false);
        };
        x = y;
    }
    let (mut value, mut l) = tail(x, w);
    for i in (0..k).rev() {
        let state = states[i];
        let (a, b, raw) = net::<2>(state, actor);
        let u = raw.map(f64::tanh);
        hold(state, u, &mut t).unwrap();
        let (q, f) = harmonic(value);
        let (dx, du) = pull(&t, l.map(|z| z * f));
        value = q;
        let delta: U = std::array::from_fn(|j| du[j] * (1. - u[j] * u[j]));
        let (da, db) = hidden(actor, a, b, delta);
        let feedback: X = back(da, actor);
        l = add(dx, feedback, 1.);
        // Chain rule for i earlier costs via the harmonic semigroup.
        let prefix = 1. / (1. + (i as f64) * DT * (1. - q)).powi(2);
        outer(g, state, da, prefix);
        outer(&mut g[N * H + H..], a, db, prefix);
        outer(&mut g[BASE..], b, delta, prefix);
    }
    (value, true)
}
// A single-threaded WASM instance owns both I/O buffers. The native test
// harness uses the same interface in one thread. No pointer supplied by JS.
const CAP: usize = 131072;
static mut INPUT: [f64; CAP] = [0.; CAP];
static mut OUTPUT: [f64; CAP] = [0.; CAP];
#[no_mangle]
pub extern "C" fn input() -> *mut f64 {
    std::ptr::addr_of_mut!(INPUT).cast()
}
#[no_mangle]
pub extern "C" fn output() -> *mut f64 {
    std::ptr::addr_of_mut!(OUTPUT).cast()
}
/// # Safety
/// Input must be filled for this exact model and call. No concurrent access
/// to either static buffer is permitted while running.
#[no_mangle]
pub unsafe extern "C" fn run(kind: u32, num: usize, h: usize) -> usize {
    if num == 0 || num > 4096 || kind > 3 || h > 16 {
        return 0;
    }
    let len = if kind == 3 { A + 2 } else { num * (N + 5) };
    let size = C
        + N * num
        + match kind {
            3 => A,
            2 => 2 * num,
            _ => 0,
        };
    if len > CAP || size > CAP {
        return 0;
    }
    let data = std::slice::from_raw_parts(input(), size);
    let out = std::slice::from_raw_parts_mut(output(), len);
    let (w, rest) = data.split_at(C);
    let (xs, extra) = rest.split_at(N * num);
    out.fill(0.);
    for (i, x) in xs.chunks_exact(N).enumerate() {
        let state: X = x.try_into().unwrap();
        if kind == 3 {
            let (q, valid) = path(state, w, extra, &mut out[2..], h);
            out[0] += q;
            out[1] += (!valid) as u8 as f64;
        } else {
            let (s, u, count) = if kind == 2 {
                let cmd = [extra[2 * i], extra[2 * i + 1]];
                let r = score(state, cmd, w);
                (r, r.du, 1)
            } else {
                greedy(state, w, kind == 1)
            };
            let row = &mut out[i * (N + 5)..(i + 1) * (N + 5)];
            row[..5].copy_from_slice(&[s.q, u[0], u[1], s.ok as u8 as f64, count as f64]);
            row[5..].copy_from_slice(&s.dx);
        }
    }
    if kind == 3 {
        out[0] /= num as f64;
        for v in &mut out[2..] {
            *v /= num as f64;
        }
    }
    len
}
