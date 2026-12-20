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

#[derive(Clone, Copy, Debug)]
pub struct HowardProgress {
    pub iteration: usize,
    pub value_iterations: usize,
    pub fixed_residual: f64,
    pub value_span: f64,
    pub bellman_residual: f64,
    pub mean_value: f64,
    pub saturated_fraction: f64,
    pub changed_actions: usize,
}

#[derive(Clone, Debug)]
pub struct HowardResult {
    pub values: Vec<f64>,
    pub policy: Vec<i32>,
    pub status: HowardStatus,
    pub policy_iterations: usize,
    pub value_iterations: usize,
    pub fixed_residual: f64,
    pub bellman_residual: f64,
    pub value_span: f64,
    pub cycle_period: usize,
    pub history: Vec<HowardProgress>,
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
/// and a proper witness policy, matching Python `policy._support`.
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

/// Evaluate a fixed policy from both lower and upper envelopes, matching Python `policy._evaluate`.
/// Returns `(lower_values, fixed_residual, value_span, iterations, converged)`.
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
    let mut v = vec![1.0_f64; n];
    let mut upper = vec![1.0_f64; n];
    for i in 0..n {
        if target_mask[i] != 0 {
            let bv = boundary_values[i];
            v[i] = bv;
            upper[i] = bv;
        } else if support[i] {
            v[i] = 0.0;
            upper[i] = 1.0;
        }
    }

    let active_nodes: Vec<usize> = (0..n)
        .filter(|&i| support[i] && target_mask[i] == 0 && policy[i] >= 0)
        .collect();

    let mut next_v = v.clone();
    let mut next_upper = upper.clone();

    for i in 0..=max_vi {
        let mut span = 0.0_f64;
        for j in 0..n {
            let diff = upper[j] - v[j];
            if diff > span {
                span = diff;
            }
        }
        let mut residual = 0.0_f64;
        next_v.copy_from_slice(&v);
        next_upper.copy_from_slice(&upper);
        for &idx in &active_nodes {
            let pa = idx * a + (policy[idx] as usize);
            let base = pa * k;
            let g = costs[pa];
            let tv = terminal_succ.map_or(f64::NAN, |ts| ts[pa]);
            let nxt = score_pair(&v, indices, weights, g, k, base, tv);
            let res_i = (nxt - v[idx]).abs();
            if res_i > residual {
                residual = res_i;
            }
            next_v[idx] = nxt;
            next_upper[idx] = score_pair(&upper, indices, weights, g, k, base, tv);
        }
        let converged = residual <= tol && span <= tol;
        if converged || i == max_vi {
            return (v, residual, span, i, converged);
        }
        std::mem::swap(&mut v, &mut next_v);
        std::mem::swap(&mut upper, &mut next_upper);
    }
    unreachable!("value iteration bounds")
}

/// Greedy discrete policy improvement with incumbent tie-breaking, matching Python `policy._greedy`.
fn greedy_step(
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
    v: &[f64],
    incumbent: &[i32],
) -> (Vec<i32>, f64) {
    let mut out = incumbent.to_vec();
    let mut residual = 0.0_f64;

    for i in 0..n {
        if incumbent[i] < 0 {
            let fixed = if target_mask[i] != 0 {
                boundary_values[i]
            } else {
                1.0
            };
            let diff = (fixed - v[i]).abs();
            if diff > residual {
                residual = diff;
            }
        }
    }

    for i in 0..n {
        if target_mask[i] != 0 {
            continue;
        }
        let mut has_any = false;
        let mut best_act = -1_i32;
        let mut best_score = f64::INFINITY;
        let cur_act = incumbent[i];
        let mut prev_score = f64::INFINITY;

        for act in 0..a {
            let pa = i * a + act;
            if admissible[pa] == 0 {
                continue;
            }
            has_any = true;
            let tv = terminal_succ.map_or(f64::NAN, |ts| ts[pa]);
            let sc = score_pair(v, indices, weights, costs[pa], k, pa * k, tv);
            if sc < best_score {
                best_score = sc;
                best_act = act as i32;
            }
            if act as i32 == cur_act {
                prev_score = sc;
            }
        }
        if !has_any {
            continue;
        }
        let keep = cur_act >= 0
            && prev_score.is_finite()
            && (prev_score - best_score) <= (TIE_REL * prev_score.max(best_score));
        out[i] = if keep { cur_act } else { best_act };
        let diff = (best_score - v[i]).abs();
        if diff > residual {
            residual = diff;
        }
    }

    (out, residual)
}

#[allow(clippy::too_many_arguments)]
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
    initial_values: Option<&[f64]>,
    tol: f64,
    max_pi: usize,
    max_vi: usize,
) -> Result<HowardResult, i32> {
    if n == 0 || a == 0 || k == 0 || !tol.is_finite() || tol <= 0.0 || max_pi == 0 || max_vi == 0 {
        return Err(1);
    }
    let (support, mut policy) = reverse_support(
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

    if let Some(init_v) = initial_values {
        if init_v.len() != n {
            return Err(2);
        }
        let mut warm = vec![0.0_f64; n];
        for i in 0..n {
            let val = init_v[i];
            if !val.is_finite() || !(0.0..=1.0).contains(&val) {
                return Err(2);
            }
            warm[i] = if target_mask[i] != 0 {
                boundary_values[i]
            } else {
                val
            };
        }
        let (proposed, _) = greedy_step(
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
            &warm,
            &policy,
        );
        let (proposed_support, _) = reverse_support(
            n,
            a,
            k,
            target_mask,
            admissible,
            indices,
            weights,
            terminal_succ,
            Some(&proposed),
        );
        if proposed_support == support {
            policy = proposed;
        }
    }

    let mut seen: HashMap<Vec<i32>, usize> = HashMap::new();
    seen.insert(policy.clone(), 0);
    let mut history: Vec<HowardProgress> = Vec::with_capacity(max_pi);
    let mut total_vi = 0_usize;

    for it in 1..=max_pi {
        let (values, fixed_res, span, vi_iters, eval_converged) = evaluate_policy(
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

        let (improved, bellman_res) = greedy_step(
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
            &values,
            &policy,
        );
        let changed = improved
            .iter()
            .zip(policy.iter())
            .filter(|&(&a_i, &b_i)| a_i != b_i)
            .count();
        let mean_value = values.iter().sum::<f64>() / (n as f64);
        let saturated_fraction =
            (values.iter().filter(|&&x| x == 1.0).count() as f64) / (n as f64);

        history.push(HowardProgress {
            iteration: it,
            value_iterations: vi_iters,
            fixed_residual: fixed_res,
            value_span: span,
            bellman_residual: bellman_res,
            mean_value,
            saturated_fraction,
            changed_actions: changed,
        });

        if !eval_converged {
            return Ok(HowardResult {
                values,
                policy,
                status: HowardStatus::ValueIterationLimit,
                policy_iterations: it,
                value_iterations: total_vi,
                fixed_residual: fixed_res,
                bellman_residual: bellman_res,
                value_span: span,
                cycle_period: 0,
                history,
            });
        }

        if changed == 0 && bellman_res <= tol {
            return Ok(HowardResult {
                values,
                policy,
                status: HowardStatus::Converged,
                policy_iterations: it,
                value_iterations: total_vi,
                fixed_residual: fixed_res,
                bellman_residual: bellman_res,
                value_span: span,
                cycle_period: 0,
                history,
            });
        }

        if let Some(&prev_it) = seen.get(&improved) {
            if changed > 0 {
                return Ok(HowardResult {
                    values,
                    policy,
                    status: HowardStatus::PolicyCycle,
                    policy_iterations: it,
                    value_iterations: total_vi,
                    fixed_residual: fixed_res,
                    bellman_residual: bellman_res,
                    value_span: span,
                    cycle_period: it - prev_it,
                    history,
                });
            }
        }

        if it == max_pi {
            return Ok(HowardResult {
                values,
                policy,
                status: HowardStatus::PolicyIterationLimit,
                policy_iterations: it,
                value_iterations: total_vi,
                fixed_residual: fixed_res,
                bellman_residual: bellman_res,
                value_span: span,
                cycle_period: 0,
                history,
            });
        }

        seen.insert(improved.clone(), it);
        policy = improved;
    }

    unreachable!("policy iteration bounds")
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
            n, a, k, &target, &bvals, &adm, &costs, &indices, &weights, None, None, 1e-12, 32, 200,
        )
        .unwrap();
        assert_eq!(res.status, HowardStatus::Converged);
        assert_eq!(res.policy[1], 0);
        assert_eq!(res.policy[2], 0);
        assert!((res.values[0] - 0.0).abs() < 1e-14);
        assert!((res.values[1] - 0.5 / 1.5).abs() < 1e-12);
        assert!((res.values[2] - 1.0 / 2.0).abs() < 1e-12);
        assert!((res.values[3] - 1.0).abs() < 1e-14);
        assert!(res.fixed_residual <= 1e-12);
        assert!(res.bellman_residual <= 1e-12);
        assert_eq!(res.history.len(), res.policy_iterations);
    }

    #[test]
    fn stops_at_policy_iteration_limit_without_extra_eval() {
        // 3 nodes: node 0 target; node 1 has act 0 -> 2 (cost 0.1), act 1 -> 0 (cost 0.2)
        // node 2 -> 0 (cost 0.5). Initial witness for node 1 picks act 1 (direct to target).
        // With max_pi = 1, must return evaluated policy and not advance.
        let n = 3;
        let a = 2;
        let k = 1;
        let target = [1, 0, 0];
        let bvals = [0.0; 3];
        let adm = [0, 0, 1, 1, 1, 0];
        let costs = [0.0, 0.0, 0.05, 1.0, 0.05, 0.0];
        let indices = [0, 0, 2, 0, 0, 0];
        let weights = [1.0; 6];
        let res = solve_howard(
            n, a, k, &target, &bvals, &adm, &costs, &indices, &weights, None, None, 1e-12, 1, 200,
        )
        .unwrap();
        assert_eq!(res.status, HowardStatus::PolicyIterationLimit);
        assert_eq!(res.policy_iterations, 1);
        assert_eq!(res.policy[1], 1); // evaluated witness policy, NOT improved act 0
        assert!((res.values[1] - 0.5).abs() < 1e-12); // cost 1.0 -> 1/(1+1) = 0.5
        assert!(res.bellman_residual > 0.3);
        assert!(res.fixed_residual <= 1e-12);
    }
}
