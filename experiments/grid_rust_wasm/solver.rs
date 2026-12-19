// Experimental ABI: one owner per Worker, numeric inputs from the validated DTO.
use std::cell::RefCell;
type State = [f64; 5];
#[derive(Clone, Default)]
struct Row {
    ix: [u32; 6],
    w: [f64; 6],
    g: f64,
}
#[derive(Default)]
struct Table {
    n: usize,
    m: usize,
    d: usize,
    target: Vec<bool>,
    rows: Vec<Row>,
}
struct Graph {
    ops: Vec<(usize, usize, usize, f64)>,
    out: Vec<usize>,
    d: usize,
    dt: f64,
    cost: Vec<f64>,
}
impl Graph {
    fn rate(&self, x: State, u: f64) -> State {
        let mut v = [0.; 512];
        for (k, &(op, a, b, c)) in self.ops.iter().enumerate() {
            v[k] = match op {
                0 => c,
                1 => {
                    if a == self.d {
                        u
                    } else {
                        x[a]
                    }
                }
                2 => -v[a],
                3 => v[a] + v[b],
                4 => v[a] - v[b],
                5 => v[a] * v[b],
                6 => v[a] / v[b],
                7 => v[a].powf(v[b]),
                8 => v[a].sin(),
                9 => v[a].cos(),
                _ => panic!("unsupported op"),
            }
        }
        let mut f = [0.; 5];
        for i in 0..self.d {
            f[i] = v[self.out[i]];
            assert!(f[i].is_finite())
        }
        f
    }
    fn running(&self, x: State, u: f64) -> f64 {
        let q = (0..self.d)
            .map(|i| self.cost[i + 1] * (x[i] * x[i]))
            .sum::<f64>();
        self.cost[0] + q + u * self.cost[self.d + 1] * u
    }
    fn step(&self, x: State, u: f64) -> Option<State> {
        let f = self.rate(x, u);
        let mut y = x;
        for i in 0..self.d {
            y[i] += self.dt * f[i]
        }
        for _ in 0..48 {
            let h = self.rate(y, u);
            let mut ok = true;
            let mut z = x;
            for i in 0..self.d {
                let delta = self.dt
                    * if f[i] == h[i] {
                        f[i]
                    } else {
                        0.5 * f[i] + 0.5 * h[i]
                    };
                let mag = y[i].abs().max(x[i].abs());
                let ulp = mag - f64::from_bits(mag.to_bits().saturating_sub(1));
                ok &= ((y[i] - x[i]) - delta).abs() <= 32. * f64::EPSILON * delta.abs() + 2. * ulp;
                z[i] += delta;
            }
            if ok {
                return Some(y);
            }
            y = z;
        }
        None // caller must use Python's checked nonlinear root fallback
    }
}
fn build(data: &[f64], import: bool) -> Option<Table> {
    let (n, m, d) = (data[0] as usize, data[1] as usize, data[2] as usize);
    assert!((1..=5).contains(&d) && n > 0 && n <= 100000 && m > 0 && m <= 125 && n * m <= 1000000);
    let mut table = Table {
        n,
        m,
        d,
        target: Vec::with_capacity(n),
        rows: vec![Row::default(); n * m],
    };
    let mut p = 3;
    if import {
        table.target.extend(data[p..p + n].iter().map(|v| *v != 0.));
        p += n;
        for row in &mut table.rows {
            row.g = data[p];
            p += 1;
            for j in 0..=d {
                row.ix[j] = data[p] as u32;
                p += 1;
            }
            row.w[..=d].copy_from_slice(&data[p..p + d + 1]);
            p += d + 1;
        }
        assert_eq!(p, data.len());
        return Some(table);
    }
    let dt = data[p];
    p += 1;
    let lo = &data[p..p + d];
    p += d;
    let hi = &data[p..p + d];
    p += d;
    let actions = &data[p..p + m];
    p += m;
    let mut axes = vec![];
    for _ in 0..d {
        let len = data[p] as usize;
        p += 1;
        axes.push(&data[p..p + len]);
        p += len;
    }
    let mut stride = [1usize; 5];
    for i in (1..d).rev() {
        stride[i - 1] = stride[i] * axes[i].len();
    }
    assert_eq!(n, stride[0] * axes[0].len());
    let cost = data[p..p + d + 2].to_vec();
    p += d + 2;
    let out = data[p..p + d].iter().map(|v| *v as usize).collect();
    p += d;
    let ops = data[p..]
        .chunks_exact(4)
        .map(|c| (c[0] as usize, c[1] as usize, c[2] as usize, c[3]))
        .collect();
    let graph = Graph {
        d,
        dt,
        cost,
        out,
        ops,
    };
    assert!(graph.ops.len() <= 512);
    for i in 0..n {
        let mut x = [0.; 5];
        for j in 0..d {
            x[j] = axes[j][i / stride[j] % axes[j].len()];
        }
        let hit = (0..d).all(|j| x[j] >= lo[j] && x[j] <= hi[j]);
        table.target.push(hit);
        if hit {
            continue;
        }
        for (a, &u) in actions.iter().enumerate() {
            let y = graph.step(x, u)?;
            if !(0..d).all(|j| y[j] >= axes[j][0] && y[j] <= *axes[j].last().unwrap()) {
                continue;
            }
            let r = &mut table.rows[i * m + a];
            let mut f = [0.; 5];
            let mut order = [0, 1, 2, 3, 4];
            let mut corner = 0;
            for j in 0..d {
                let axis = axes[j];
                let k = (axis.partition_point(|&s| s <= y[j]) - 1).min(axis.len() - 2);
                f[j] = (y[j] - axis[k]) / (axis[k + 1] - axis[k]);
                corner += k * stride[j];
                let mut t = j;
                while t > 0 && f[order[t]] > f[order[t - 1]] {
                    order.swap(t, t - 1);
                    t -= 1
                }
            }
            let mut last = 1.;
            for j in 0..d {
                let k = order[j];
                r.ix[j] = corner as u32;
                r.w[j] = last - f[k];
                last = f[k];
                corner += stride[k];
            }
            r.ix[d] = corner as u32;
            r.w[d] = last;
            let l = graph.running(x, u);
            let b = graph.running(y, u);
            r.g = dt * if l == b { l } else { 0.5 * l + 0.5 * b };
            assert!(r.g.is_finite() && r.g > 0.);
        }
    }
    Some(table)
}
fn score(r: &Row, v: &[f64], d: usize) -> f64 {
    let mut z = 0.;
    for k in 0..=d {
        z += r.w[k] * v[r.ix[k] as usize];
    }
    if z > 0.5 {
        let mut cost = 0.;
        for k in 0..=d {
            cost += r.w[k] * (1. - v[r.ix[k] as usize]);
        }
        z = 1. - cost;
    }
    let g = (1. - z) * r.g;
    (z + g) / (1. + g)
}
impl Table {
    fn support(&self, pol: Option<&[i32]>) -> (Vec<bool>, Vec<i32>) {
        let mut incoming = vec![Vec::<u32>::new(); self.n];
        let mut witness = vec![-1; self.n];
        for (k, r) in self.rows.iter().enumerate() {
            if r.g == 0. {
                continue;
            }
            let i = k / self.m;
            let a = (k % self.m) as i32;
            if pol.is_some_and(|p| p[i] != a) {
                continue;
            }
            if witness[i] < 0 {
                witness[i] = a
            }
            for j in 0..=self.d {
                if r.w[j] > 0. {
                    incoming[r.ix[j] as usize].push(k as u32)
                }
            }
        }
        let mut seen = self.target.clone();
        let mut q: Vec<_> = (0..self.n).filter(|&i| seen[i]).collect();
        let mut cursor = 0;
        while cursor < q.len() {
            for &k in &incoming[q[cursor]] {
                let i = k as usize / self.m;
                if !seen[i] {
                    seen[i] = true;
                    witness[i] = (k as usize % self.m) as i32;
                    q.push(i);
                }
            }
            cursor += 1;
        }
        (seen, witness)
    }
    fn solve(&self, tol: f64, outer: usize, inner: usize) -> Vec<f64> {
        let (_, mut policy) = self.support(None);
        let mut seen = vec![policy.clone()];
        let mut history = vec![];
        for stage in 1..=outer {
            let (support, _) = self.support(Some(&policy));
            let mut v: Vec<f64> = support.iter().map(|&s| if s { 0. } else { 1. }).collect();
            let mut top: Vec<f64> = self
                .target
                .iter()
                .map(|&s| if s { 0. } else { 1. })
                .collect();
            let mut nv = v.clone();
            let mut nt = top.clone();
            let active: Vec<_> = (0..self.n)
                .filter(|&i| support[i] && !self.target[i])
                .map(|i| (i, &self.rows[i * self.m + policy[i] as usize]))
                .collect();
            let mut steps = 0;
            let (res, span) = loop {
                let mut res = 0_f64;
                let mut span = 0_f64;
                for &(i, r) in &active {
                    span = span.max(top[i] - v[i]);
                    nv[i] = score(r, &v, self.d);
                    nt[i] = score(r, &top, self.d);
                    res = res.max((nv[i] - v[i]).abs());
                }
                if steps == inner || (res <= tol && span <= tol) {
                    break (res, span);
                }
                std::mem::swap(&mut v, &mut nv);
                std::mem::swap(&mut top, &mut nt);
                steps += 1;
            };
            let mut improved = policy.clone();
            let mut bell = 0_f64;
            let mut changes = 0;
            for i in 0..self.n {
                if policy[i] < 0 {
                    continue;
                }
                let mut best = f64::INFINITY;
                let mut prev = f64::INFINITY;
                let mut choice = -1;
                for a in 0..self.m {
                    let r = &self.rows[i * self.m + a];
                    if r.g == 0. {
                        continue;
                    }
                    let s = score(r, &v, self.d);
                    if s < best {
                        best = s;
                        choice = a as i32
                    }
                    if a as i32 == policy[i] {
                        prev = s
                    }
                }
                if prev - best > 8. * f64::EPSILON * prev.max(best) {
                    improved[i] = choice;
                    changes += 1;
                }
                bell = bell.max((best - v[i]).abs());
            }
            history.extend([steps as f64, res, span, bell, changes as f64]);
            let status = if res > tol || span > tol {
                1
            } else if changes == 0 && bell <= tol {
                0
            } else if changes > 0 && seen.contains(&improved) {
                2
            } else if stage == outer {
                3
            } else {
                -1
            };
            if status >= 0 {
                let mut out = vec![status as f64];
                out.extend(v);
                out.extend(policy.iter().map(|&a| a as f64));
                out.extend(history);
                return out;
            }
            seen.push(improved.clone());
            policy = improved;
        }
        unreachable!()
    }
}
thread_local! {
    static IO:RefCell<Vec<f64>>=const{RefCell::new(Vec::new())};
    static TAB:RefCell<Option<Table>>=const{RefCell::new(None)};
}
#[no_mangle]
pub extern "C" fn reserve(n: usize) -> *mut f64 {
    assert!(n <= 13200003);
    IO.with_borrow_mut(|b| {
        b.resize(n, 0.);
        b.as_mut_ptr()
    })
}
#[no_mangle]
pub extern "C" fn prepare(import: u32) -> bool {
    let t = IO.with_borrow(|b| build(b, import != 0));
    let ok = t.is_some();
    TAB.with_borrow_mut(|v| *v = t);
    ok
}
#[no_mangle]
pub extern "C" fn solve(tol: f64, outer: usize, inner: usize) -> usize {
    let sol = TAB.with_borrow(|v| v.as_ref().unwrap().solve(tol, outer, inner));
    let len = sol.len();
    IO.with_borrow_mut(|b| *b = sol);
    len
}
#[no_mangle]
pub extern "C" fn data() -> *const f64 {
    IO.with_borrow(|b| b.as_ptr())
}
#[no_mangle]
pub extern "C" fn dump() -> usize {
    TAB.with_borrow(|t| {
        IO.with_borrow_mut(|b| {
            let t = t.as_ref().unwrap();
            b.clear();
            b.extend(t.target.iter().map(|&x| x as u8 as f64));
            for r in &t.rows {
                b.push(r.g);
                b.extend(r.ix[..=t.d].iter().map(|&x| x as f64));
                b.extend_from_slice(&r.w[..=t.d]);
            }
            b.len()
        })
    })
}
