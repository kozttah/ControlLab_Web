//! Generic topological expression-graph interpreter and reverse-mode VJP in f64.
//!
//! Mirrors `control_lab.core.optimal_rust_contract` (`optimal-rust-ir/1.0`) and
//! `control_lab.optimization.optimal_control.reverse_gpi_tape.ReverseTape`.

pub const MAX_NODES: usize = 4096;
pub const MAX_SYMBOLS: usize = 64;
pub const MAX_OUTPUTS: usize = 64;

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Node {
    pub opcode: i32,
    pub a: i32,
    pub b: i32,
    pub c: f64,
    pub active: bool,
}

#[derive(Clone, Debug)]
pub struct Tape {
    pub num_symbols: usize,
    pub nodes: Vec<Node>,
    pub outputs: Vec<usize>,
}

#[derive(Default, Clone, Debug)]
pub struct TapeWorkspace {
    pub vals: Vec<f64>,
    pub adj: Vec<f64>,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
#[repr(i32)]
pub enum TapeError {
    InvalidGraph = 1,
    NonFiniteInput = 2,
    DomainError = 3,
    NonFiniteDerivative = 4,
    SizeLimitExceeded = 5,
}

#[inline]
fn sinc_rad(u: f64) -> f64 {
    if u.abs() < 1e-4 {
        let u2 = u * u;
        1.0 - (u2 / 6.0) + (u2 * u2 / 120.0)
    } else {
        u.sin() / u
    }
}

#[inline]
fn dsinc_rad(u: f64) -> f64 {
    if u.abs() < 1e-3 {
        let u2 = u * u;
        u * (-1.0 / 3.0 + (u2 / 30.0) - (u2 * u2 / 840.0))
    } else {
        (u.cos() - u.sin() / u) / u
    }
}

#[inline]
fn cos1m_div_u(u: f64) -> f64 {
    if u.abs() < 1e-4 {
        let u2 = u * u;
        u * (0.5 - (u2 / 24.0) + (u2 * u2 / 720.0))
    } else {
        (1.0 - u.cos()) / u
    }
}

#[inline]
fn dcos1m_div_u(u: f64) -> f64 {
    if u.abs() < 1e-3 {
        let u2 = u * u;
        0.5 - (u2 / 8.0) + (u2 * u2 / 144.0) - (u2 * u2 * u2 / 5760.0)
    } else {
        (u.sin() - (1.0 - u.cos()) / u) / u
    }
}

#[inline]
fn sign_zero(x: f64) -> f64 {
    if x > 0.0 {
        1.0
    } else if x < 0.0 {
        -1.0
    } else {
        0.0
    }
}

impl Tape {
    pub fn from_parts(
        num_symbols: usize,
        opcodes: &[i32],
        arg_a: &[i32],
        arg_b: &[i32],
        consts: &[f64],
        active: &[i32],
        outputs: &[i32],
    ) -> Result<Self, TapeError> {
        let n_nodes = opcodes.len();
        if num_symbols == 0 || n_nodes == 0 || outputs.is_empty() {
            return Err(TapeError::InvalidGraph);
        }
        if num_symbols > MAX_SYMBOLS || n_nodes > MAX_NODES || outputs.len() > MAX_OUTPUTS {
            return Err(TapeError::SizeLimitExceeded);
        }
        if arg_a.len() != n_nodes
            || arg_b.len() != n_nodes
            || consts.len() != n_nodes
            || active.len() != n_nodes
        {
            return Err(TapeError::InvalidGraph);
        }

        let mut nodes = Vec::with_capacity(n_nodes);
        for i in 0..n_nodes {
            let op = opcodes[i];
            let a = arg_a[i];
            let b = arg_b[i];
            let c = consts[i];
            if !(0..=24).contains(&op) || !c.is_finite() {
                return Err(TapeError::InvalidGraph);
            }
            match op {
                0 => {
                    if a != -1 || b != -1 {
                        return Err(TapeError::InvalidGraph);
                    }
                }
                1 => {
                    if a < 0 || (a as usize) >= num_symbols || b != -1 {
                        return Err(TapeError::InvalidGraph);
                    }
                }
                4..=8 => {
                    if a < 0 || (a as usize) >= i || b < 0 || (b as usize) >= i {
                        return Err(TapeError::InvalidGraph);
                    }
                }
                _ => {
                    if a < 0 || (a as usize) >= i || b != -1 {
                        return Err(TapeError::InvalidGraph);
                    }
                }
            }
            nodes.push(Node {
                opcode: op,
                a,
                b,
                c,
                active: active[i] != 0,
            });
        }

        let mut out_idx = Vec::with_capacity(outputs.len());
        for &o in outputs {
            if o < 0 || (o as usize) >= n_nodes {
                return Err(TapeError::InvalidGraph);
            }
            out_idx.push(o as usize);
        }

        Ok(Self {
            num_symbols,
            nodes,
            outputs: out_idx,
        })
    }

    pub fn forward_row(
        &self,
        xy: &[f64],
        ws: &mut TapeWorkspace,
        out: &mut [f64],
    ) -> Result<(), TapeError> {
        if xy.len() != self.num_symbols || out.len() != self.outputs.len() {
            return Err(TapeError::InvalidGraph);
        }
        if xy.iter().any(|v| !v.is_finite()) {
            return Err(TapeError::NonFiniteInput);
        }
        let n = self.nodes.len();
        if ws.vals.len() < n {
            ws.vals.resize(n, 0.0);
        }

        for i in 0..n {
            let node = self.nodes[i];
            let v = match node.opcode {
                0 => node.c,
                1 => xy[node.a as usize],
                2 => ws.vals[node.a as usize],
                3 => -ws.vals[node.a as usize],
                4 => ws.vals[node.a as usize] + ws.vals[node.b as usize],
                5 => ws.vals[node.a as usize] - ws.vals[node.b as usize],
                6 => ws.vals[node.a as usize] * ws.vals[node.b as usize],
                7 => ws.vals[node.a as usize] / ws.vals[node.b as usize],
                8 => ws.vals[node.a as usize].powf(ws.vals[node.b as usize]),
                9 => ws.vals[node.a as usize].sin(),
                10 => ws.vals[node.a as usize].cos(),
                11 => ws.vals[node.a as usize].tan(),
                12 => ws.vals[node.a as usize].asin(),
                13 => ws.vals[node.a as usize].acos(),
                14 => ws.vals[node.a as usize].atan(),
                15 => ws.vals[node.a as usize].sinh(),
                16 => ws.vals[node.a as usize].cosh(),
                17 => ws.vals[node.a as usize].tanh(),
                18 => ws.vals[node.a as usize].exp(),
                19 => ws.vals[node.a as usize].ln(),
                20 => ws.vals[node.a as usize].sqrt(),
                21 => ws.vals[node.a as usize].abs(),
                22 => sign_zero(ws.vals[node.a as usize]),
                23 => sinc_rad(ws.vals[node.a as usize]),
                24 => cos1m_div_u(ws.vals[node.a as usize]),
                _ => return Err(TapeError::InvalidGraph),
            };
            if !v.is_finite() {
                return Err(TapeError::DomainError);
            }
            ws.vals[i] = v;
        }

        for (j, &idx) in self.outputs.iter().enumerate() {
            out[j] = ws.vals[idx];
        }
        Ok(())
    }

    pub fn backward_row(
        &self,
        cotangent: &[f64],
        ws: &mut TapeWorkspace,
        dx: &mut [f64],
    ) -> Result<(), TapeError> {
        if cotangent.len() != self.outputs.len() || dx.len() != self.num_symbols {
            return Err(TapeError::InvalidGraph);
        }
        if cotangent.iter().any(|v| !v.is_finite()) {
            return Err(TapeError::NonFiniteInput);
        }
        let n = self.nodes.len();
        if ws.adj.len() < n {
            ws.adj.resize(n, 0.0);
        }
        for v in &mut ws.adj[..n] {
            *v = 0.0;
        }
        for v in dx.iter_mut() {
            *v = 0.0;
        }
        for (j, &idx) in self.outputs.iter().enumerate() {
            ws.adj[idx] += cotangent[j];
        }

        for i in (0..n).rev() {
            let node = self.nodes[i];
            let q = ws.adj[i];
            if !node.active || q == 0.0 {
                continue;
            }
            match node.opcode {
                1 => {
                    dx[node.a as usize] += q;
                }
                2 => {
                    let a = node.a as usize;
                    if self.nodes[a].active {
                        ws.adj[a] += q;
                    }
                }
                3 => {
                    let a = node.a as usize;
                    if self.nodes[a].active {
                        ws.adj[a] -= q;
                    }
                }
                4 => {
                    let (a, b) = (node.a as usize, node.b as usize);
                    if self.nodes[a].active {
                        ws.adj[a] += q;
                    }
                    if self.nodes[b].active {
                        ws.adj[b] += q;
                    }
                }
                5 => {
                    let (a, b) = (node.a as usize, node.b as usize);
                    if self.nodes[a].active {
                        ws.adj[a] += q;
                    }
                    if self.nodes[b].active {
                        ws.adj[b] -= q;
                    }
                }
                6 => {
                    let (a, b) = (node.a as usize, node.b as usize);
                    if self.nodes[a].active {
                        ws.adj[a] += q * ws.vals[b];
                    }
                    if self.nodes[b].active {
                        ws.adj[b] += q * ws.vals[a];
                    }
                }
                7 => {
                    let (a, b) = (node.a as usize, node.b as usize);
                    let denom = ws.vals[b];
                    if self.nodes[a].active {
                        ws.adj[a] += q / denom;
                    }
                    if self.nodes[b].active {
                        ws.adj[b] += q * (-ws.vals[i] / denom);
                    }
                }
                8 => {
                    let (a, b) = (node.a as usize, node.b as usize);
                    let x = ws.vals[a];
                    let y = ws.vals[b];
                    if self.nodes[a].active {
                        let slope = if y == 0.0 { 0.0 } else { y * x.powf(y - 1.0) };
                        ws.adj[a] += q * slope;
                    }
                    if self.nodes[b].active {
                        ws.adj[b] += q * (ws.vals[i] * x.ln());
                    }
                }
                op => {
                    let a = node.a as usize;
                    if self.nodes[a].active {
                        let x = ws.vals[a];
                        let y = ws.vals[i];
                        let slope = match op {
                            9 => x.cos(),
                            10 => -x.sin(),
                            11 => 1.0 + y * y,
                            12 => 1.0 / ((1.0 - x) * (1.0 + x)).sqrt(),
                            13 => -1.0 / ((1.0 - x) * (1.0 + x)).sqrt(),
                            14 => 1.0 / (1.0 + x * x),
                            15 => x.cosh(),
                            16 => x.sinh(),
                            17 => 1.0 - y * y,
                            18 => y,
                            19 => 1.0 / x,
                            20 => 0.5 / y,
                            21 => sign_zero(x),
                            22 => 0.0,
                            23 => dsinc_rad(x),
                            24 => dcos1m_div_u(x),
                            _ => return Err(TapeError::InvalidGraph),
                        };
                        ws.adj[a] += q * slope;
                    }
                }
            }
        }

        if dx.iter().any(|v| !v.is_finite()) {
            return Err(TapeError::NonFiniteDerivative);
        }
        Ok(())
    }

    pub fn eval_batch_vjp(
        &self,
        xy_batch: &[f64],
        cot_batch: &[f64],
        out_batch: &mut [f64],
        dx_batch: &mut [f64],
    ) -> Result<(), TapeError> {
        let s = self.num_symbols;
        let o = self.outputs.len();
        if xy_batch.len() % s != 0 {
            return Err(TapeError::InvalidGraph);
        }
        let rows = xy_batch.len() / s;
        if cot_batch.len() != rows * o
            || out_batch.len() != rows * o
            || dx_batch.len() != rows * s
        {
            return Err(TapeError::InvalidGraph);
        }
        let mut ws = TapeWorkspace::default();
        for r in 0..rows {
            let x_slice = &xy_batch[r * s..(r + 1) * s];
            let c_slice = &cot_batch[r * o..(r + 1) * o];
            let y_slice = &mut out_batch[r * o..(r + 1) * o];
            let d_slice = &mut dx_batch[r * s..(r + 1) * s];
            self.forward_row(x_slice, &mut ws, y_slice)?;
            self.backward_row(c_slice, &mut ws, d_slice)?;
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn shared_subexpression_and_abs_origin_vjp() {
        // f0 = sin(x0 * x1) + abs(u)
        // nodes: 0:sym(x0), 1:sym(x1), 2:sym(u), 3:*(0,1), 4:sin(3), 5:abs(2), 6:+(4,5)
        let tape = Tape::from_parts(
            3,
            &[1, 1, 1, 6, 9, 21, 4],
            &[0, 1, 2, 0, 3, 2, 4],
            &[-1, -1, -1, 1, -1, -1, 5],
            &[0.0; 7],
            &[1, 1, 1, 1, 1, 1, 1],
            &[6],
        )
        .unwrap();

        let mut out = [0.0; 1];
        let mut dx = [0.0; 3];
        tape.eval_batch_vjp(&[0.6, -0.5, 0.0], &[1.5], &mut out, &mut dx)
            .unwrap();
        let p = 0.6_f64 * -0.5_f64;
        assert!((out[0] - p.sin()).abs() < 1e-14);
        assert!((dx[0] - 1.5 * p.cos() * -0.5).abs() < 1e-13);
        assert!((dx[1] - 1.5 * p.cos() * 0.6).abs() < 1e-13);
        assert_eq!(dx[2], 0.0);
    }

    #[test]
    fn rejects_cycle_and_sqrt_domain_end() {
        assert_eq!(
            Tape::from_parts(1, &[1, 9], &[0, 1], &[-1, -1], &[0.0, 0.0], &[1, 1], &[1]).unwrap_err(),
            TapeError::InvalidGraph
        );
        let sqrt_tape =
            Tape::from_parts(1, &[1, 20], &[0, 0], &[-1, -1], &[0.0, 0.0], &[1, 1], &[1]).unwrap();
        let mut out = [0.0; 1];
        let mut dx = [0.0; 1];
        assert_eq!(
            sqrt_tape.eval_batch_vjp(&[-1.0], &[1.0], &mut out, &mut dx),
            Err(TapeError::DomainError)
        );
        assert_eq!(
            sqrt_tape.eval_batch_vjp(&[0.0], &[1.0], &mut out, &mut dx),
            Err(TapeError::NonFiniteDerivative)
        );
    }
}
