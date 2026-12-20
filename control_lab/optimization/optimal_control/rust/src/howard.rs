//! Stationary harmonic Howard policy iteration in Rust (Phase 13 Stage 3 — WP-V2-P13-06-F6-HOWARD).
//!
//! Imports transport costs, admissibility masks, interpolation indices and weights
//! once per table, reproduces reverse BFS witness, lower/upper evaluation,
//! tie-breaking, cycle detection, and unreachable-state clamping.

use std::collections::{HashMap, VecDeque};

const TIE_REL: f64 = 8.0 * f64::EPSILON;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
#[repr(i32)]
pub enum HowardStatus {
    Converged = 0,
    ValueIterationLimit = 1,
    PolicyIterationLimit = 2,
    PolicyCycle = 3,
}

#[derive(Clone, Debug)]
pub struct HowardResult {
    pub values: Vec<f64>,
    pub policy: Vec<i32>,
    pub status: HowardStatus,
    pub policy_iterations: usize,
    pub value_iterations: usize,
    pub residual: f64,
    pub value_span: f64,
    pub cycle_period: usize,
}

#[inline]
fn harmonic_update(z: f64, g: f64) -> f64 {
    let prod = (1.0 - z) * g;
    (z + prod) / (1.0 + prod)
}

#[inline]
fn score_pair(
    v: &[f64],
    inds: &[i32],
    weights: &[f64],
    g: f64,
    k: usize,
    base: usize,
    terminal_val: f64,
) -> f64 {
    let z = if terminal_val.is_finite() {
        terminal_val
    } else {
        let mut s = 0.0;
        for c in 0..k {
            let w = weights[base + c];
            if w > 0.0 {
                s += v[inds[base + c] as usize] * w;
            }
        }
        if s > 0.5 {
            let mut comp = 0.0;
            for c in 0..k {
                let w = weights[base + c];
                if w > 0.0 {
                    comp += (1.0 - v[inds[base + c] as usize]) * w;
                }
            }
            1.0 - comp
        } else {
            s
        }
    };
    harmonic_update(z, g)
}

/// Reverse BFS from target (and finite terminal successors) to find reachable nodes
/// and a proper witness policy.
fn reverse_support(
    n: usize,
    a: usize,
    k: usize,
    target_mask: &[i32],
    admissible: &[i32],
    indices: &[i32],
    weights: &[f64],
    terminal_succ: Option<&[f64]>,
    policy: Option<&[i32]>,
) -> (Vec<bool>, Vec<i32>) {
    let mut rev_adj: Vec<Vec<(usize, i32)>> = vec![Vec::new(); n];
    match policy {
        None => {
            for i in 0..n {
                for act in 0..a {
                    let pa = i * a + act;
                    if admissible[pa] == 0 {
                        continue;
                    }
                    let base = pa * k;
                    for c in 0..k {
                        if weights[base + c] > 0.0 {
                            let dst = indices[base + c] as usize;
                            rev_adj[dst].push((i, act as i32));
                        }
                    }
                }
            }
        }
        Some(pol) => {
            for i in 0..n {
                let act = pol[i];
                if act < 0 {
                    continue;
                }
                let pa = i * a + (act as usize);
                if admissible[pa] == 0 {
                    continue;
                }
                let base = pa * k;
                for c in 0..k {
                    if weights[base + c] > 0.0 {
                        let dst = indices[base + c] as usize;
                        rev_adj[dst].push((i, act));
                    }
                }
            }
        }
    }

    let mut reachable: Vec<bool> = target_mask.iter().map(|&t| t != 0).collect();
    let mut witness = vec![-1_i32; n];
    if policy.is_none() {
        for i in 0..n {
            if !reachable[i] {
                for act in 0..a {
                    if admissible[i * a + act] != 0 {
                        witness[i] = act as i32;
                        break;
                    }
                }
            }
        }
    }

    if let Some(ts) = terminal_succ {
        match policy {
            None => {
                for i in 0..n {
                    for act in 0..a {
                        if ts[i * a + act].is_finite() {
                            reachable[i] = true;
                            witness[i] = act as i32;
                            break;
                        }
                    }
                }
            }
            Some(pol) => {
                for i in 0..n {
                    let act = pol[i];
                    if act >= 0 && ts[i * a + (act as usize)].is_finite() {
                        reachable[i] = true;
                        witness[i] = act;
                    }
                }
            }
        }
    }

    let mut queue = VecDeque::new();
    for (i, &r) in reachable.iter().enumerate() {
        if r {
            queue.push_back(i);
        }
    }
    while let Some(dst) = queue.pop_front() {
        for &(src, act) in &rev_adj[dst] {
            if !reachable[src] {
                reachable[src] = true;
                witness[src] = act;
                queue.push_back(src);
            }
        }
    }

    (reachable, witness)
}

fn evaluate_policy(
    n: usize,
    a: usize,
    k: usize,
    target_mask: &[i32],
    boundary_values: &[f64],
    admissible: &[i32],
    costs: &[f64],
    indices: &[i32],
    weights: &[f64],
    terminal_succ: Option<&[f64]>,
    policy: &[i32],
    tol: f64,
    max_vi: usize,
) -> (Vec<f64>, f64, f64, usize, bool) {
    let (support, _) = reverse_support(
        n,
        a,
        k,
        target_mask,
        admissible,
        indices,
        weights,
        terminal_succ,
        Some(policy),
    );
    let mut lower = vec![1.0_f64; n];
    let mut upper = vec![1.0_f64; n];
    for i in 0..n {
        if target_mask[i] != 0 {
            let bv = boundary_values[i];
            lower[i] = bv;
            upper[i] = bv;
        } else if support[i] {
            lower[i] = 0.0;
            upper[i] = 1.0;
        }
    }

    let active_nodes: Vec<usize> = (0..n)
        .filter(|&i| support[i] && target_mask[i] == 0 && policy[i] >= 0)
        .collect();
    if active_nodes.is_empty() {
        return (upper, 0.0, 0.0, 0, true);
    }

    let mut next_lo = lower.clone();
    let mut next_hi = upper.clone();
    let mut residual = f64::INFINITY;
    let mut span = f64::INFINITY;

    for it in 1..=max_vi {
        let mut max_res = 0.0_f64;
        let mut max_span = 0.0_f64;
        for &i in &active_nodes {
            let pa = i * a + (policy[i] as usize);
            let base = pa * k;
            let g = costs[pa];
            let tv = terminal_succ.map_or(f64::NAN, |ts| ts[pa]);
            let nl = score_pair(&lower, indices, weights, g, k, base, tv);
            let nh = score_pair(&upper, indices, weights, g, k, base, tv);
            max_res = max_res.max((nl - lower[i]).abs()).max((nh - upper[i]).abs());
            max_span = max_span.max((nh - nl).abs());
            next_lo[i] = nl;
            next_hi[i] = nh;
        }
        std::mem::swap(&mut lower, &mut next_lo);
        std::mem::swap(&mut upper, &mut next_hi);
        residual = max_res;
        span = max_span;
        if residual <= tol && span <= tol {
            let vals = lower
                .iter()
                .zip(upper.iter())
                .map(|(&l, &u)| 0.5 * (l + u))
                .collect();
            return (vals, residual, span, it, true);
        }
    }

    let vals = lower
        .iter()
        .zip(upper.iter())
        .map(|(&l, &u)| 0.5 * (l + u))
        .collect();
    (vals, residual, span, max_vi, false)
}

pub fn solve_howard(
    n: usize,
    a: usize,
    k: usize,
    target_mask: &[i32],
    boundary_values: &[f64],
    admissible: &[i32],
    costs: &[f64],
    indices: &[i32],
    weights: &[f64],
    terminal_succ: Option<&[f64]>,
    tol: f64,
    max_pi: usize,
    max_vi: usize,
) -> Result<HowardResult, i32> {
    if n == 0 || a == 0 || k == 0 || !tol.is_finite() || tol <= 0.0 || max_pi == 0 || max_vi == 0 {
        return Err(1);
    }
    let (_, mut policy) = reverse_support(
        n,
        a,
        k,
        target_mask,
        admissible,
        indices,
        weights,
        terminal_succ,
        None,
    );
    for i in 0..n {
        if target_mask[i] != 0 {
            policy[i] = -1;
        }
    }

    let mut seen: HashMap<Vec<i32>, usize> = HashMap::new();
    let mut total_vi = 0;

    for it in 1..=max_pi {
        seen.insert(policy.clone(), it);
        let (values, residual, span, vi_iters, converged) = evaluate_policy(
            n,
            a,
            k,
            target_mask,
            boundary_values,
            admissible,
            costs,
            indices,
            weights,
            terminal_succ,
            &policy,
            tol,
            max_vi,
        );
        total_vi += vi_iters;
        if !converged {
            return Ok(HowardResult {
                values,
                policy,
                status: HowardStatus::ValueIterationLimit,
                policy_iterations: it,
                value_iterations: total_vi,
                residual,
                value_span: span,
                cycle_period: 0,
            });
        }

        let mut next_policy = policy.clone();
        let mut changed = 0_usize;
        let mut bellman_res = 0.0_f64;

        for i in 0..n {
            if target_mask[i] != 0 {
                next_policy[i] = -1;
                continue;
            }
            let cur_act = policy[i];
            let cur_score = if cur_act >= 0 {
                let pa = i * a + (cur_act as usize);
                if admissible[pa] != 0 {
                    let tv = terminal_succ.map_or(f64::NAN, |ts| ts[pa]);
                    score_pair(&values, indices, weights, costs[pa], k, pa * k, tv)
                } else {
                    1.0
                }
            } else {
                1.0
            };
            let mut best_act = cur_act;
            let mut best_score = cur_score;
            for act in 0..a {
                let pa = i * a + act;
                if admissible[pa] == 0 {
                    continue;
                }
                let tv = terminal_succ.map_or(f64::NAN, |ts| ts[pa]);
                let sc = score_pair(&values, indices, weights, costs[pa], k, pa * k, tv);
                if best_act < 0 || sc < best_score - TIE_REL * (1.0 + best_score.abs()) {
                    best_score = sc;
                    best_act = act as i32;
                }
            }
            bellman_res = bellman_res.max((values[i] - best_score).abs());
            if best_act != cur_act {
                next_policy[i] = best_act;
                changed += 1;
            }
        }

        if changed == 0 {
            return Ok(HowardResult {
                values,
                policy: next_policy,
                status: HowardStatus::Converged,
                policy_iterations: it,
                value_iterations: total_vi,
                residual: residual.max(bellman_res),
                value_span: span,
                cycle_period: 0,
            });
        }

        if let Some(&prev_it) = seen.get(&next_policy) {
            return Ok(HowardResult {
                values,
                policy: next_policy,
                status: HowardStatus::PolicyCycle,
                policy_iterations: it,
                value_iterations: total_vi,
                residual: residual.max(bellman_res),
                value_span: span,
                cycle_period: it + 1 - prev_it,
            });
        }
        policy = next_policy;
    }

    let (values, residual, span, vi_iters, _) = evaluate_policy(
        n,
        a,
        k,
        target_mask,
        boundary_values,
        admissible,
        costs,
        indices,
        weights,
        terminal_succ,
        &policy,
        tol,
        max_vi,
    );
    total_vi += vi_iters;
    Ok(HowardResult {
        values,
        policy,
        status: HowardStatus::PolicyIterationLimit,
        policy_iterations: max_pi,
        value_iterations: total_vi,
        residual,
        value_span: span,
        cycle_period: 0,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn solves_1d_chain_and_clamps_unreachable() {
        // 4 nodes: node 0 is target; node 1 -> 0 (cost 0.5); node 2 -> 1 (cost 0.5); node 3 unreachable.
        let n = 4;
        let a = 2;
        let k = 1;
        let target = [1, 0, 0, 0];
        let bvals = [0.0; 4];
        let adm = [
            0, 0, // node 0 (target)
            1, 1, // node 1: act 0 -> node 0 (g=0.5), act 1 -> node 2 (g=0.5)
            1, 0, // node 2: act 0 -> node 1 (g=0.5)
            1, 0, // node 3: act 0 -> node 3 (self-loop, unreachable)
        ];
        let costs = [0.0, 0.0, 0.5, 0.5, 0.5, 0.0, 0.5, 0.0];
        let indices = [0, 0, 0, 2, 1, 0, 3, 0];
        let weights = [1.0; 8];
        let res = solve_howard(
            n, a, k, &target, &bvals, &adm, &costs, &indices, &weights, None, 1e-12, 32, 200,
        )
        .unwrap();
        assert_eq!(res.status, HowardStatus::Converged);
        assert_eq!(res.policy[1], 0);
        assert_eq!(res.policy[2], 0);
        assert!((res.values[0] - 0.0).abs() < 1e-14);
        assert!((res.values[1] - 0.5 / 1.5).abs() < 1e-12);
        assert!((res.values[2] - 1.0 / 2.0).abs() < 1e-12);
        assert!((res.values[3] - 1.0).abs() < 1e-14);
    }
}
