"""Native Rust cdylib bridge (ctypes) for CPython parity testing in Phase 13."""

from __future__ import annotations

import ctypes
import subprocess
from collections.abc import Mapping, Sequence
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np

from control_lab.core.optimal_rust_contract import validate_expression_graph
from control_lab.diagnostics import InternalError, ValidationError

RUST_CRATE_DIR = Path(__file__).resolve().parent / "rust"
RUST_MANIFEST = RUST_CRATE_DIR / "Cargo.toml"


def _native_lib_path() -> Path:
    release_dir = RUST_CRATE_DIR / "target" / "release"
    for name in (
        "liboptimal_control_rust.so",
        "liboptimal_control_rust.dylib",
        "optimal_control_rust.dll",
    ):
        candidate = release_dir / name
        if candidate.exists():
            return candidate
    return release_dir / "liboptimal_control_rust.so"


@lru_cache(maxsize=1)
def load_native_lib() -> ctypes.CDLL:
    """Build (if needed) and load the native Rust cdylib for parity verification."""
    path = _native_lib_path()
    if not path.exists():
        subprocess.run(
            ["cargo", "build", "--locked", "--release", "--manifest-path", str(RUST_MANIFEST)],
            check=True,
        )
    lib = ctypes.CDLL(str(path))
    lib.cl_abi_version.restype = ctypes.c_uint32
    lib.cl_tape_eval_vjp.argtypes = [
        ctypes.c_size_t,
        ctypes.c_size_t,
        ctypes.c_size_t,
        ctypes.c_size_t,
        ctypes.POINTER(ctypes.c_int32),
        ctypes.POINTER(ctypes.c_int32),
        ctypes.POINTER(ctypes.c_int32),
        ctypes.POINTER(ctypes.c_double),
        ctypes.POINTER(ctypes.c_int32),
        ctypes.POINTER(ctypes.c_int32),
        ctypes.POINTER(ctypes.c_double),
        ctypes.POINTER(ctypes.c_double),
        ctypes.POINTER(ctypes.c_double),
        ctypes.POINTER(ctypes.c_double),
    ]
    lib.cl_tape_eval_vjp.restype = ctypes.c_int32
    return lib


def native_lib_available() -> bool:
    """Return True iff the native Rust cdylib is available and ABI v1 compatible."""
    try:
        lib = load_native_lib()
        return int(lib.cl_abi_version()) == 1
    except (RuntimeError, OSError):
        return False


def eval_tape_vjp_native(
    ir: Mapping[str, Any],
    xy: np.ndarray,
    cotangent: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """Evaluate a validated IR graph and reverse-mode VJP through the native Rust cdylib."""
    valid = validate_expression_graph(ir)
    lib = load_native_lib()

    nodes = valid["nodes"]
    outputs = valid["outputs"]
    num_symbols = len(valid["symbols"])
    n_nodes = len(nodes)
    n_outputs = len(outputs)

    xy_arr = np.ascontiguousarray(xy, dtype=np.float64)
    cot_arr = np.ascontiguousarray(cotangent, dtype=np.float64)
    if xy_arr.ndim == 1:
        xy_2d = xy_arr.reshape(1, -1)
        cot_2d = cot_arr.reshape(1, -1)
        squeeze = True
    else:
        xy_2d = xy_arr.reshape(-1, num_symbols)
        cot_2d = cot_arr.reshape(-1, n_outputs)
        squeeze = False
    n_rows = xy_2d.shape[0]

    opcodes = np.array([n["opcode"] for n in nodes], dtype=np.int32)
    arg_a = np.array([n["a"] for n in nodes], dtype=np.int32)
    arg_b = np.array([n["b"] for n in nodes], dtype=np.int32)
    consts = np.array([n["c"] for n in nodes], dtype=np.float64)
    active = np.array([1 if n["active"] else 0 for n in nodes], dtype=np.int32)
    out_idx = np.array(outputs, dtype=np.int32)

    out_buf = np.empty((n_rows, n_outputs), dtype=np.float64)
    dx_buf = np.empty((n_rows, num_symbols), dtype=np.float64)

    rc = lib.cl_tape_eval_vjp(
        num_symbols,
        n_nodes,
        n_outputs,
        n_rows,
        opcodes.ctypes.data_as(ctypes.POINTER(ctypes.c_int32)),
        arg_a.ctypes.data_as(ctypes.POINTER(ctypes.c_int32)),
        arg_b.ctypes.data_as(ctypes.POINTER(ctypes.c_int32)),
        consts.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
        active.ctypes.data_as(ctypes.POINTER(ctypes.c_int32)),
        out_idx.ctypes.data_as(ctypes.POINTER(ctypes.c_int32)),
        xy_2d.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
        cot_2d.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
        out_buf.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
        dx_buf.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
    )
    if rc != 0:
        raise ValidationError(f"Erro na execução da fita Rust (código {rc}).")
    if squeeze:
        return out_buf[0], dx_buf[0]
    return out_buf.reshape(*xy_arr.shape[:-1], n_outputs), dx_buf.reshape(*xy_arr.shape)


def _pack_ir(
    ir: Mapping[str, Any],
) -> tuple[int, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    valid = validate_expression_graph(ir)
    nodes = valid["nodes"]
    return (
        len(nodes),
        np.array([n["opcode"] for n in nodes], dtype=np.int32),
        np.array([n["a"] for n in nodes], dtype=np.int32),
        np.array([n["b"] for n in nodes], dtype=np.int32),
        np.array([n["c"] for n in nodes], dtype=np.float64),
        np.array([1 if n["active"] else 0 for n in nodes], dtype=np.int32),
        np.array(valid["outputs"], dtype=np.int32),
    )


def eval_vi_rk4_batch_native(
    dyn_ir: Mapping[str, Any],
    cost_ir: Mapping[str, Any] | None,
    x_batch: np.ndarray,
    u_batch: np.ndarray,
    *,
    dt: float,
    substeps: int,
    x_lo: np.ndarray,
    x_hi: np.ndarray,
    t_lo: np.ndarray,
    t_hi: np.ndarray,
    retained: np.ndarray | None = None,
    domain_only: bool = False,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Evaluate batch RK4 + trapezoidal cost via native Rust cdylib."""
    lib = load_native_lib()
    if domain_only:
        if retained is None:
            raise ValidationError("RK4 domínio-only requer buffer retido.")
        fn = lib.cl_vi_rk4_domain_retain_batch
    else:
        fn = lib.cl_vi_rk4_batch if retained is None else lib.cl_vi_rk4_retain_batch
    types: list[type[ctypes._SimpleCData[Any]] | type[ctypes._Pointer[Any]]] = [
        ctypes.c_size_t,
        ctypes.c_size_t,
        ctypes.c_size_t,
        ctypes.c_double,
        ctypes.c_size_t,
        ctypes.c_size_t,
        ctypes.POINTER(ctypes.c_int32),
        ctypes.POINTER(ctypes.c_int32),
        ctypes.POINTER(ctypes.c_int32),
        ctypes.POINTER(ctypes.c_double),
        ctypes.POINTER(ctypes.c_int32),
        ctypes.POINTER(ctypes.c_int32),
        ctypes.c_int32,
        ctypes.c_size_t,
        ctypes.POINTER(ctypes.c_int32),
        ctypes.POINTER(ctypes.c_int32),
        ctypes.POINTER(ctypes.c_int32),
        ctypes.POINTER(ctypes.c_double),
        ctypes.POINTER(ctypes.c_int32),
        ctypes.POINTER(ctypes.c_int32),
        ctypes.POINTER(ctypes.c_double),
        ctypes.POINTER(ctypes.c_double),
        ctypes.POINTER(ctypes.c_double),
        ctypes.POINTER(ctypes.c_double),
        ctypes.POINTER(ctypes.c_double),
        ctypes.POINTER(ctypes.c_double),
        ctypes.POINTER(ctypes.c_double),
        ctypes.POINTER(ctypes.c_double),
        ctypes.POINTER(ctypes.c_int32),
        ctypes.POINTER(ctypes.c_int32),
    ]
    fn.restype = ctypes.c_int32

    dn, dop, da, db, dc, dact, dout = _pack_ir(dyn_ir)
    if cost_ir is not None:
        has_cost = 1
        cn, cop, ca, cb, cc, cact, cout = _pack_ir(cost_ir)
    else:
        has_cost = 0
        cn = 0
        cop = ca = cb = cact = cout = np.zeros(1, dtype=np.int32)
        cc = np.zeros(1, dtype=np.float64)

    x_arr = np.ascontiguousarray(x_batch, dtype=np.float64)
    u_arr = np.ascontiguousarray(u_batch, dtype=np.float64)
    n_rows, d = x_arr.shape
    m = u_arr.shape[1]
    x_lo_a = np.ascontiguousarray(x_lo, dtype=np.float64)
    x_hi_a = np.ascontiguousarray(x_hi, dtype=np.float64)
    t_lo_a = np.ascontiguousarray(t_lo, dtype=np.float64)
    t_hi_a = np.ascontiguousarray(t_hi, dtype=np.float64)

    out_x = np.empty((n_rows, d), dtype=np.float64)
    out_cost = np.empty(n_rows, dtype=np.float64)
    out_adm = np.empty(n_rows, dtype=np.int32)
    out_term = np.empty(n_rows, dtype=np.int32)

    i32p = ctypes.POINTER(ctypes.c_int32)
    f64p = ctypes.POINTER(ctypes.c_double)
    extra: tuple[()] | tuple[ctypes._Pointer[ctypes.c_double], int] = ()
    if retained is not None:
        if (
            retained.shape != (n_rows, substeps, 4, d)
            or retained.dtype != np.float64
            or not retained.flags.c_contiguous
            or not retained.flags.writeable
        ):
            raise ValidationError("Buffer inválido para RK4 retido.")
        types.extend((f64p, ctypes.c_size_t))
        extra = (retained.ctypes.data_as(f64p), retained.size)
    fn.argtypes = types
    rc = fn(
        d,
        m,
        n_rows,
        float(dt),
        int(substeps),
        dn,
        dop.ctypes.data_as(i32p),
        da.ctypes.data_as(i32p),
        db.ctypes.data_as(i32p),
        dc.ctypes.data_as(f64p),
        dact.ctypes.data_as(i32p),
        dout.ctypes.data_as(i32p),
        has_cost,
        cn,
        cop.ctypes.data_as(i32p),
        ca.ctypes.data_as(i32p),
        cb.ctypes.data_as(i32p),
        cc.ctypes.data_as(f64p),
        cact.ctypes.data_as(i32p),
        cout.ctypes.data_as(i32p),
        x_lo_a.ctypes.data_as(f64p),
        x_hi_a.ctypes.data_as(f64p),
        t_lo_a.ctypes.data_as(f64p),
        t_hi_a.ctypes.data_as(f64p),
        x_arr.ctypes.data_as(f64p),
        u_arr.ctypes.data_as(f64p),
        out_x.ctypes.data_as(f64p),
        out_cost.ctypes.data_as(f64p),
        out_adm.ctypes.data_as(i32p),
        out_term.ctypes.data_as(i32p),
        *extra,
    )
    if rc != 0:
        raise ValidationError(f"Erro na execução de lote VI RK4 Rust (código {rc}).")
    return out_x, out_cost, out_adm.astype(bool), out_term.astype(bool)


def eval_actor_rk4_vjp_native(
    dyn_ir: Mapping[str, Any],
    cost_ir: Mapping[str, Any] | None,
    x0: np.ndarray,
    u: np.ndarray,
    cot_x: np.ndarray,
    cot_cost: float,
    *,
    dt: float,
    substeps: int,
) -> tuple[np.ndarray, float, np.ndarray, np.ndarray]:
    """Evaluate RK4 step and reverse-mode VJP (dx0, du) via native Rust cdylib."""
    lib = load_native_lib()
    i32p = ctypes.POINTER(ctypes.c_int32)
    f64p = ctypes.POINTER(ctypes.c_double)
    lib.cl_actor_rk4_vjp.argtypes = [
        ctypes.c_size_t,
        ctypes.c_size_t,
        ctypes.c_double,
        ctypes.c_size_t,
        ctypes.c_size_t,
        i32p,
        i32p,
        i32p,
        f64p,
        i32p,
        i32p,
        ctypes.c_int32,
        ctypes.c_size_t,
        i32p,
        i32p,
        i32p,
        f64p,
        i32p,
        i32p,
        f64p,
        f64p,
        f64p,
        ctypes.c_double,
        f64p,
        f64p,
        f64p,
        f64p,
    ]
    lib.cl_actor_rk4_vjp.restype = ctypes.c_int32

    dn, dop, da, db, dc, dact, dout = _pack_ir(dyn_ir)
    if cost_ir is not None:
        has_cost = 1
        cn, cop, ca, cb, cc, cact, cout = _pack_ir(cost_ir)
    else:
        has_cost = 0
        cn = 0
        cop = ca = cb = cact = cout = np.zeros(1, dtype=np.int32)
        cc = np.zeros(1, dtype=np.float64)

    x0_a = np.ascontiguousarray(x0, dtype=np.float64)
    u_a = np.ascontiguousarray(u, dtype=np.float64)
    cot_x_a = np.ascontiguousarray(cot_x, dtype=np.float64)
    d = len(x0_a)
    m = len(u_a)

    out_x = np.empty(d, dtype=np.float64)
    out_cost = ctypes.c_double(0.0)
    out_dx0 = np.empty(d, dtype=np.float64)
    out_du = np.empty(m, dtype=np.float64)

    rc = lib.cl_actor_rk4_vjp(
        d,
        m,
        float(dt),
        int(substeps),
        dn,
        dop.ctypes.data_as(i32p),
        da.ctypes.data_as(i32p),
        db.ctypes.data_as(i32p),
        dc.ctypes.data_as(f64p),
        dact.ctypes.data_as(i32p),
        dout.ctypes.data_as(i32p),
        has_cost,
        cn,
        cop.ctypes.data_as(i32p),
        ca.ctypes.data_as(i32p),
        cb.ctypes.data_as(i32p),
        cc.ctypes.data_as(f64p),
        cact.ctypes.data_as(i32p),
        cout.ctypes.data_as(i32p),
        x0_a.ctypes.data_as(f64p),
        u_a.ctypes.data_as(f64p),
        cot_x_a.ctypes.data_as(f64p),
        float(cot_cost),
        out_x.ctypes.data_as(f64p),
        ctypes.byref(out_cost),
        out_dx0.ctypes.data_as(f64p),
        out_du.ctypes.data_as(f64p),
    )
    if rc != 0:
        raise ValidationError(f"Erro na execução de VJP RK4 Rust (código {rc}).")
    return out_x, float(out_cost.value), out_dx0, out_du


def eval_actor_rk4_vjp_batch_native(
    dyn_ir: Mapping[str, Any],
    cost_ir: Mapping[str, Any] | None,
    x0_batch: np.ndarray,
    u_batch: np.ndarray,
    cot_x_batch: np.ndarray,
    cot_cost_batch: np.ndarray,
    *,
    dt: float,
    substeps: int,
    endpoint: np.ndarray | None = None,
    retained: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Evaluate RK4 step and reverse-mode VJP (dx0, du) for a batch of rows in native Rust."""
    lib = load_native_lib()
    i32p = ctypes.POINTER(ctypes.c_int32)
    f64p = ctypes.POINTER(ctypes.c_double)
    fn = lib.cl_actor_rk4_vjp_batch if retained is None else lib.cl_vi_rk4_retained_vjp_batch
    types: list[type[ctypes._SimpleCData[Any]] | type[ctypes._Pointer[Any]]] = [
        ctypes.c_size_t,
        ctypes.c_size_t,
        ctypes.c_size_t,
        ctypes.c_double,
        ctypes.c_size_t,
        ctypes.c_size_t,
        i32p,
        i32p,
        i32p,
        f64p,
        i32p,
        i32p,
        ctypes.c_int32,
        ctypes.c_size_t,
        i32p,
        i32p,
        i32p,
        f64p,
        i32p,
        i32p,
        f64p,
        f64p,
        f64p,
        f64p,
        f64p,
        f64p,
        f64p,
        f64p,
        i32p,
    ]
    fn.restype = ctypes.c_int32

    dn, dop, da, db, dc, dact, dout = _pack_ir(dyn_ir)
    if cost_ir is not None:
        has_cost = 1
        cn, cop, ca, cb, cc, cact, cout = _pack_ir(cost_ir)
    else:
        has_cost = 0
        cn = 0
        cop = ca = cb = cact = cout = np.zeros(1, dtype=np.int32)
        cc = np.zeros(1, dtype=np.float64)

    x0_a = np.ascontiguousarray(x0_batch, dtype=np.float64)
    u_a = np.ascontiguousarray(u_batch, dtype=np.float64)
    cot_x_a = np.ascontiguousarray(cot_x_batch, dtype=np.float64)
    cot_c_a = np.ascontiguousarray(cot_cost_batch, dtype=np.float64)
    n_rows, d = x0_a.shape
    m = u_a.shape[1]

    out_x = np.empty((n_rows, d), dtype=np.float64)
    out_cost = np.empty(n_rows, dtype=np.float64)
    out_dx0 = np.empty((n_rows, d), dtype=np.float64)
    out_du = np.empty((n_rows, m), dtype=np.float64)
    out_valid = np.empty(n_rows, dtype=np.int32)

    transition: (
        tuple[ctypes._Pointer[ctypes.c_double], ctypes._Pointer[ctypes.c_double]]
        | tuple[ctypes._Pointer[ctypes.c_double], ctypes._Pointer[ctypes.c_double], int]
    ) = (
        out_x.ctypes.data_as(f64p),
        out_cost.ctypes.data_as(f64p),
    )
    if retained is not None:
        if endpoint is None:
            raise ValidationError("Endpoint ausente para VJP RK4 retido.")
        out_x = np.ascontiguousarray(endpoint, dtype=np.float64)
        retained = np.ascontiguousarray(retained, dtype=np.float64)
        if out_x.shape != (n_rows, d) or retained.shape != (n_rows, substeps, 4, d):
            raise ValidationError("Dimensões inválidas para VJP RK4 retido.")
        types.insert(-3, ctypes.c_size_t)
        transition = (out_x.ctypes.data_as(f64p), retained.ctypes.data_as(f64p), retained.size)
        out_cost.fill(np.nan)
    fn.argtypes = types
    rc = fn(
        d,
        m,
        n_rows,
        float(dt),
        int(substeps),
        dn,
        dop.ctypes.data_as(i32p),
        da.ctypes.data_as(i32p),
        db.ctypes.data_as(i32p),
        dc.ctypes.data_as(f64p),
        dact.ctypes.data_as(i32p),
        dout.ctypes.data_as(i32p),
        has_cost,
        cn,
        cop.ctypes.data_as(i32p),
        ca.ctypes.data_as(i32p),
        cb.ctypes.data_as(i32p),
        cc.ctypes.data_as(f64p),
        cact.ctypes.data_as(i32p),
        cout.ctypes.data_as(i32p),
        x0_a.ctypes.data_as(f64p),
        u_a.ctypes.data_as(f64p),
        cot_x_a.ctypes.data_as(f64p),
        cot_c_a.ctypes.data_as(f64p),
        *transition,
        out_dx0.ctypes.data_as(f64p),
        out_du.ctypes.data_as(f64p),
        out_valid.ctypes.data_as(i32p),
    )
    if rc != 0:
        raise ValidationError(f"Erro na execução em lote de VJP RK4 Rust (código {rc}).")
    return out_x, out_cost, out_dx0, out_du, out_valid.astype(bool)


def solve_howard_native(
    transport: Any,
    *,
    initial_values: np.ndarray | None = None,
    tol: float = 1e-8,
    max_pi: int = 64,
    max_vi: int = 2000,
) -> dict[str, Any]:
    """Solve Howard policy iteration in native Rust directly from a Python Transport table."""
    lib = load_native_lib()
    i32p = ctypes.POINTER(ctypes.c_int32)
    f64p = ctypes.POINTER(ctypes.c_double)
    lib.cl_howard_solve.argtypes = [
        ctypes.c_size_t,
        ctypes.c_size_t,
        ctypes.c_size_t,
        i32p,
        f64p,
        i32p,
        f64p,
        i32p,
        f64p,
        ctypes.c_int32,
        f64p,
        ctypes.c_int32,
        f64p,
        ctypes.c_double,
        ctypes.c_size_t,
        ctypes.c_size_t,
        f64p,
        i32p,
        f64p,
        f64p,
    ]
    lib.cl_howard_solve.restype = ctypes.c_int32

    n, a = transport.admissible.shape
    k = transport.indices.shape[-1]
    target = np.ascontiguousarray(transport.mesh.target_mask, dtype=np.int32)
    bvals = np.ascontiguousarray(transport.boundary_values(), dtype=np.float64)
    adm = np.ascontiguousarray(transport.admissible, dtype=np.int32)
    costs = np.ascontiguousarray(
        np.where(transport.admissible, transport.costs, 0.0), dtype=np.float64
    )
    indices = np.ascontiguousarray(transport.indices, dtype=np.int32)
    weights = np.ascontiguousarray(transport.weights, dtype=np.float64)

    has_terminal = 1 if transport.terminal_successors is not None else 0
    terminal = (
        np.ascontiguousarray(transport.terminal_successors, dtype=np.float64)
        if has_terminal
        else np.zeros(1, dtype=np.float64)
    )

    has_initial = 1 if initial_values is not None else 0
    initial_arr = (
        np.ascontiguousarray(initial_values, dtype=np.float64)
        if has_initial
        else np.zeros(1, dtype=np.float64)
    )

    out_vals = np.empty(n, dtype=np.float64)
    out_pol = np.empty(n, dtype=np.int32)
    out_meta = np.empty(7, dtype=np.float64)
    out_history = np.empty((max(1, int(max_pi)), 8), dtype=np.float64)

    status_code = lib.cl_howard_solve(
        n,
        a,
        k,
        target.ctypes.data_as(i32p),
        bvals.ctypes.data_as(f64p),
        adm.ctypes.data_as(i32p),
        costs.ctypes.data_as(f64p),
        indices.ctypes.data_as(i32p),
        weights.ctypes.data_as(f64p),
        has_terminal,
        terminal.ctypes.data_as(f64p),
        has_initial,
        initial_arr.ctypes.data_as(f64p),
        float(tol),
        int(max_pi),
        int(max_vi),
        out_vals.ctypes.data_as(f64p),
        out_pol.ctypes.data_as(i32p),
        out_meta.ctypes.data_as(f64p),
        out_history.ctypes.data_as(f64p),
    )
    if status_code < 0:
        raise ValidationError(f"Erro no solver Howard Rust (código {status_code}).")
    names = {
        0: "converged",
        1: "value_iteration_limit",
        2: "policy_iteration_limit",
        3: "policy_cycle",
    }
    n_iters = int(out_meta[0])
    history = [
        {
            "iteration": int(out_history[idx, 0]),
            "value_iterations": int(out_history[idx, 1]),
            "fixed_residual": float(out_history[idx, 2]),
            "value_span": float(out_history[idx, 3]),
            "bellman_residual": float(out_history[idx, 4]),
            "mean_value": float(out_history[idx, 5]),
            "saturated_fraction": float(out_history[idx, 6]),
            "changed_actions": int(out_history[idx, 7]),
        }
        for idx in range(n_iters)
    ]
    return {
        "values": out_vals,
        "policy": out_pol,
        "status": names[status_code],
        "policy_iterations": n_iters,
        "value_iterations": int(out_meta[1]),
        "fixed_residual": float(out_meta[2]),
        "bellman_residual": float(out_meta[5]),
        "residual": float(out_meta[5]),
        "value_span": float(out_meta[3]),
        "cycle_period": int(out_meta[4]) if out_meta[4] > 0 else None,
        "changed_actions": int(out_meta[6]),
        "history": history,
    }


def build_transport_uniform_native(
    dyn_ir: Mapping[str, Any],
    cost_ir: Mapping[str, Any] | None,
    *,
    points: Sequence[int],
    x_lo: np.ndarray,
    x_hi: np.ndarray,
    nodes: np.ndarray,
    actions: np.ndarray,
    dt: float,
    max_picard: int = 32,
    picard_tol: float = 1e-12,
    lqr: tuple[np.ndarray, np.ndarray, float] | None = None,
) -> dict[str, Any]:
    """Build uniform implicit-trapezoidal transport table in native Rust."""
    lib = load_native_lib()
    i32p = ctypes.POINTER(ctypes.c_int32)
    f64p = ctypes.POINTER(ctypes.c_double)
    lib.cl_transport_uniform.argtypes = [
        ctypes.c_size_t,
        ctypes.c_size_t,
        ctypes.c_size_t,
        ctypes.c_size_t,
        ctypes.c_double,
        ctypes.c_size_t,
        ctypes.c_double,
        ctypes.c_size_t,
        i32p,
        i32p,
        i32p,
        f64p,
        i32p,
        i32p,
        ctypes.c_int32,
        ctypes.c_size_t,
        i32p,
        i32p,
        i32p,
        f64p,
        i32p,
        i32p,
        i32p,
        f64p,
        f64p,
        f64p,
        f64p,
        ctypes.c_int32,
        f64p,
        f64p,
        ctypes.c_double,
        i32p,
        f64p,
        i32p,
        f64p,
        f64p,
    ]
    lib.cl_transport_uniform.restype = ctypes.c_int32

    dn, dop, da, db, dc, dact, dout = _pack_ir(dyn_ir)
    if cost_ir is not None:
        has_cost = 1
        cn, cop, ca, cb, cc, cact, cout = _pack_ir(cost_ir)
    else:
        has_cost = 0
        cn = 0
        cop = ca = cb = cact = cout = np.zeros(1, dtype=np.int32)
        cc = np.zeros(1, dtype=np.float64)

    nodes_a = np.ascontiguousarray(nodes, dtype=np.float64)
    actions_a = np.ascontiguousarray(actions, dtype=np.float64)
    n_nodes, d = nodes_a.shape
    n_actions, m = actions_a.shape
    k = d + 1

    pts_a = np.array(points, dtype=np.int32)
    x_lo_a = np.ascontiguousarray(x_lo, dtype=np.float64)
    x_hi_a = np.ascontiguousarray(x_hi, dtype=np.float64)

    if lqr is not None:
        has_lqr = 1
        lqr_xeq = np.ascontiguousarray(lqr[0], dtype=np.float64)
        lqr_p = np.ascontiguousarray(lqr[1], dtype=np.float64)
        lqr_cmax = float(lqr[2])
    else:
        has_lqr = 0
        lqr_xeq = np.zeros(1, dtype=np.float64)
        lqr_p = np.zeros(1, dtype=np.float64)
        lqr_cmax = 0.0

    out_adm = np.empty((n_nodes, n_actions), dtype=np.int32)
    out_costs = np.empty((n_nodes, n_actions), dtype=np.float64)
    out_indices = np.empty((n_nodes, n_actions, k), dtype=np.int32)
    out_weights = np.empty((n_nodes, n_actions, k), dtype=np.float64)
    out_terminal = np.empty((n_nodes, n_actions), dtype=np.float64)

    fails = lib.cl_transport_uniform(
        d,
        m,
        n_nodes,
        n_actions,
        float(dt),
        int(max_picard),
        float(picard_tol),
        dn,
        dop.ctypes.data_as(i32p),
        da.ctypes.data_as(i32p),
        db.ctypes.data_as(i32p),
        dc.ctypes.data_as(f64p),
        dact.ctypes.data_as(i32p),
        dout.ctypes.data_as(i32p),
        has_cost,
        cn,
        cop.ctypes.data_as(i32p),
        ca.ctypes.data_as(i32p),
        cb.ctypes.data_as(i32p),
        cc.ctypes.data_as(f64p),
        cact.ctypes.data_as(i32p),
        cout.ctypes.data_as(i32p),
        pts_a.ctypes.data_as(i32p),
        x_lo_a.ctypes.data_as(f64p),
        x_hi_a.ctypes.data_as(f64p),
        nodes_a.ctypes.data_as(f64p),
        actions_a.ctypes.data_as(f64p),
        has_lqr,
        lqr_xeq.ctypes.data_as(f64p),
        lqr_p.ctypes.data_as(f64p),
        lqr_cmax,
        out_adm.ctypes.data_as(i32p),
        out_costs.ctypes.data_as(f64p),
        out_indices.ctypes.data_as(i32p),
        out_weights.ctypes.data_as(f64p),
        out_terminal.ctypes.data_as(f64p),
    )
    if fails < 0:
        raise ValidationError(f"Erro no transporte uniforme Rust (código {fails}).")
    return {
        "admissible": out_adm.astype(bool),
        "costs": out_costs,
        "indices": out_indices,
        "weights": out_weights,
        "terminal_successors": out_terminal if has_lqr else None,
        "picard_failures": int(fails),
    }


def advance_transport_native(
    dyn_ir: Mapping[str, Any],
    cost_ir: Mapping[str, Any] | None,
    *,
    x_lo: np.ndarray,
    x_hi: np.ndarray,
    nodes: np.ndarray,
    actions: np.ndarray,
    dt: float,
    max_picard: int = 32,
    picard_tol: float = 1e-12,
) -> dict[str, Any]:
    """Advance arbitrary mesh nodes across actions via implicit-trapezoidal Picard in native Rust."""
    lib = load_native_lib()
    i32p = ctypes.POINTER(ctypes.c_int32)
    f64p = ctypes.POINTER(ctypes.c_double)
    lib.cl_transport_advance.argtypes = [
        ctypes.c_size_t,
        ctypes.c_size_t,
        ctypes.c_size_t,
        ctypes.c_size_t,
        ctypes.c_double,
        ctypes.c_size_t,
        ctypes.c_double,
        ctypes.c_size_t,
        i32p,
        i32p,
        i32p,
        f64p,
        i32p,
        i32p,
        ctypes.c_int32,
        ctypes.c_size_t,
        i32p,
        i32p,
        i32p,
        f64p,
        i32p,
        i32p,
        f64p,
        f64p,
        f64p,
        f64p,
        i32p,
        f64p,
        f64p,
    ]
    lib.cl_transport_advance.restype = ctypes.c_int32

    dn, dop, da, db, dc, dact, dout = _pack_ir(dyn_ir)
    if cost_ir is not None:
        has_cost = 1
        cn, cop, ca, cb, cc, cact, cout = _pack_ir(cost_ir)
    else:
        has_cost = 0
        cn = 0
        cop = ca = cb = cact = cout = np.zeros(1, dtype=np.int32)
        cc = np.zeros(1, dtype=np.float64)

    nodes_a = np.ascontiguousarray(nodes, dtype=np.float64)
    actions_a = np.ascontiguousarray(actions, dtype=np.float64)
    n_nodes, d = nodes_a.shape
    n_actions, m = actions_a.shape
    x_lo_a = np.ascontiguousarray(x_lo, dtype=np.float64)
    x_hi_a = np.ascontiguousarray(x_hi, dtype=np.float64)

    out_adm = np.empty((n_nodes, n_actions), dtype=np.int32)
    out_costs = np.empty((n_nodes, n_actions), dtype=np.float64)
    out_next = np.empty((n_nodes, n_actions, d), dtype=np.float64)

    fails = lib.cl_transport_advance(
        d,
        m,
        n_nodes,
        n_actions,
        float(dt),
        int(max_picard),
        float(picard_tol),
        dn,
        dop.ctypes.data_as(i32p),
        da.ctypes.data_as(i32p),
        db.ctypes.data_as(i32p),
        dc.ctypes.data_as(f64p),
        dact.ctypes.data_as(i32p),
        dout.ctypes.data_as(i32p),
        has_cost,
        cn,
        cop.ctypes.data_as(i32p),
        ca.ctypes.data_as(i32p),
        cb.ctypes.data_as(i32p),
        cc.ctypes.data_as(f64p),
        cact.ctypes.data_as(i32p),
        cout.ctypes.data_as(i32p),
        x_lo_a.ctypes.data_as(f64p),
        x_hi_a.ctypes.data_as(f64p),
        nodes_a.ctypes.data_as(f64p),
        actions_a.ctypes.data_as(f64p),
        out_adm.ctypes.data_as(i32p),
        out_costs.ctypes.data_as(f64p),
        out_next.ctypes.data_as(f64p),
    )
    if fails < 0:
        raise ValidationError(f"Erro no avanço de transporte Rust (código {fails}).")
    return {
        "admissible": out_adm.astype(bool),
        "costs": out_costs,
        "next_states": out_next,
        "picard_failures": int(fails),
    }


def compose_vi_adjoint_native(
    stage: np.ndarray, tail: np.ndarray
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return harmonic value and its tail/cost scales for a batch."""
    g = np.ascontiguousarray(stage, dtype=np.float64)
    w = np.ascontiguousarray(tail, dtype=np.float64)
    if g.ndim != 1 or g.shape != w.shape:
        raise ValidationError("Dimensões inválidas para composição VI Rust.")
    value, scale_x, scale_g = (np.empty_like(g) for _ in range(3))
    f64p = ctypes.POINTER(ctypes.c_double)
    fn = load_native_lib().cl_vi_compose_adjoint_batch
    fn.argtypes = [ctypes.c_size_t, *([f64p] * 5)]
    fn.restype = ctypes.c_int32
    if fn(g.size, *(arr.ctypes.data_as(f64p) for arr in (g, w, value, scale_x, scale_g))):
        raise ValidationError("Composição VI Rust não finita.")
    return value, scale_x, scale_g


def _ffi_callback_firewall(callback):
    """Return a fail-closed native callback and its deferred Python exception."""
    errors: list[BaseException] = []

    def guarded(*args):
        try:
            return callback(*args)
        except BaseException as exc:
            # Never let ctypes suppress a Python exception and return an
            # undefined status to Rust. The bridge re-raises after unwinding.
            errors.append(exc)
            return 1

    return guarded, errors


def greedy_search_native(score, gn, cancel, states, lo, hi, nominal, steps, outputs):
    """Native batch candidate orchestration, with external critic/adjoint callback."""
    f64p = ctypes.POINTER(ctypes.c_double)
    i32p = ctypes.POINTER(ctypes.c_int32)
    usize = ctypes.c_size_t
    callback_t = ctypes.CFUNCTYPE(
        ctypes.c_int32, ctypes.c_int32, usize, i32p, f64p, f64p, f64p, f64p, i32p
    )
    n, d = states.shape
    m = len(lo)

    def callback(op, k, indices, commands, v, dx, du, valid):
        if cancel is not None and cancel():
            from control_lab.diagnostics import CancelledError

            raise CancelledError("Busca VI cancelada.")
        if k == 0:
            return 0
        ids = np.ctypeslib.as_array(indices, shape=(k,))
        u = np.ctypeslib.as_array(commands, shape=(k * m,)).reshape(k, m)
        if op == 0:
            result = score(states[ids], u)
            np.ctypeslib.as_array(v, shape=(k,))[:] = result.value
            np.ctypeslib.as_array(dx, shape=(k * d,))[:] = result.dx.reshape(-1)
            np.ctypeslib.as_array(du, shape=(k * m,))[:] = result.du.reshape(-1)
            np.ctypeslib.as_array(valid, shape=(k,))[:] = result.valid
        elif op == 1 and gn is not None:
            np.ctypeslib.as_array(v, shape=(k * m,))[:] = gn(states[ids], u).reshape(-1)
        else:
            return 1
        return 0

    guarded, errors = _ffi_callback_firewall(callback)
    native_callback = callback_t(guarded)

    fn = load_native_lib().cl_vi_greedy_search_batch
    fn.argtypes = [
        usize,
        usize,
        usize,
        f64p,
        f64p,
        f64p,
        f64p,
        usize,
        ctypes.c_int32,
        callback_t,
        f64p,
        f64p,
        f64p,
        i32p,
        ctypes.POINTER(usize),
    ]
    fn.restype = ctypes.c_int32
    args = [np.ascontiguousarray(a, dtype=np.float64) for a in (lo, hi, nominal, steps)]
    acts, vals, grads, ok = outputs
    valid = np.empty(n, dtype=np.int32)
    count = usize()
    rc = fn(
        n,
        d,
        m,
        *(a.ctypes.data_as(f64p) for a in args),
        len(steps),
        int(gn is not None),
        native_callback,
        *(a.ctypes.data_as(f64p) for a in (acts, vals, grads)),
        valid.ctypes.data_as(i32p),
        ctypes.byref(count),
    )
    if errors:
        raise errors[0]
    if rc != 0:
        raise ValidationError("Falha na busca gulosa Rust em lote.")
    ok[:] = valid != 0
    return count.value


def greedy_gn_native(batch, states, incumbents):
    """Rust GN search, using host only to evaluate model and frozen critic."""
    f64p = ctypes.POINTER(ctypes.c_double)
    i32p = ctypes.POINTER(ctypes.c_int32)
    usize = ctypes.c_size_t
    callback_t = ctypes.CFUNCTYPE(ctypes.c_int32, usize, i32p, f64p, f64p, f64p, i32p)
    n, m = incumbents.shape

    def callback(k, indices, commands, cost, tail, valid):
        batch.check()
        ids = np.ctypeslib.as_array(indices, shape=(k,))
        u = np.ctypeslib.as_array(commands, shape=(k * m,)).reshape(k, m)
        y, g, ok, _ = batch.hold(states[ids], u)
        counters = batch.rust_context["counters"]
        counters["gn_model_batches"] = counters.get("gn_model_batches", 0) + 1
        counters["gn_model_rows"] = counters.get("gn_model_rows", 0) + k
        w = batch.network.forward(batch.model.normalize_state(y))[0][:, 0]
        w = np.where(batch.target(y), 0.0, w)
        np.ctypeslib.as_array(cost, shape=(k,))[:] = g
        np.ctypeslib.as_array(tail, shape=(k,))[:] = w
        np.ctypeslib.as_array(valid, shape=(k,))[:] = ok
        return 0

    guarded, errors = _ffi_callback_firewall(callback)
    native_callback = callback_t(guarded)

    fn = load_native_lib().cl_vi_gn_propose_batch
    fn.argtypes = [usize, usize, f64p, f64p, f64p, callback_t, f64p]
    fn.restype = ctypes.c_int32
    output = np.empty((n, m), dtype=np.float64)
    args = [
        np.ascontiguousarray(a, dtype=np.float64)
        for a in (batch.model.action_lower, batch.model.action_upper, incumbents)
    ]
    rc = fn(
        n, m, *(a.ctypes.data_as(f64p) for a in args), native_callback, output.ctypes.data_as(f64p)
    )
    if errors:
        raise errors[0]
    if rc != 0:
        raise ValidationError("Falha na proposta Gauss–Newton Rust em lote.")
    return output


def terminal_lqr_native(states, center, trim, active, p, k, lower, upper, rho, quadratic):
    """Native ABI comparator for the optional runtime terminal kernel."""
    lib = load_native_lib()
    fn = lib.cl_terminal_lqr_batch
    f64p, i32p = ctypes.POINTER(ctypes.c_double), ctypes.POINTER(ctypes.c_int32)
    states, center, trim, p, k, lower, upper = (
        np.ascontiguousarray(a, dtype=np.float64)
        for a in (states, center, trim, p, k, lower, upper)
    )
    active = np.ascontiguousarray(active, dtype=np.int32)
    d, m, q = center.size, trim.size, active.size
    if (
        states.ndim != 2
        or states.shape[1] != d
        or center.shape != (d,)
        or trim.shape != (m,)
        or active.shape != (q,)
        or p.shape != (q, q)
        or k.shape != (m, q)
        or lower.shape != (m,)
        or upper.shape != (m,)
    ):
        raise ValidationError("Dimensões inválidas para avaliação terminal Rust.")
    rows = len(states)
    meta = np.empty((rows, 4))
    action = np.empty((rows, m))
    gradient = np.empty_like(states)
    fn.argtypes = (
        [ctypes.c_size_t] * 4
        + [ctypes.c_int32, ctypes.c_double]
        + [f64p, f64p, f64p, i32p, f64p, f64p, f64p, f64p, f64p, f64p, f64p]
    )
    fn.restype = ctypes.c_int32
    status = fn(
        d,
        m,
        q,
        rows,
        int(quadratic),
        float(rho),
        states.ctypes.data_as(f64p),
        center.ctypes.data_as(f64p),
        trim.ctypes.data_as(f64p),
        active.ctypes.data_as(i32p),
        p.ctypes.data_as(f64p),
        k.ctypes.data_as(f64p),
        lower.ctypes.data_as(f64p),
        upper.ctypes.data_as(f64p),
        meta.ctypes.data_as(f64p),
        action.ctypes.data_as(f64p),
        gradient.ctypes.data_as(f64p),
    )
    if status != 0:
        raise ValidationError(f"Falha na avaliação terminal Rust ({status}).")
    return meta, action, gradient


def eval_sim_rk4_batch_native(graph, x, u, duration, *, mode, substeps, bounds):
    """Call the same versioned simulation export that will be wired in the Worker."""
    fn = load_native_lib().cl_sim_rk4_batch_v1
    i32 = ctypes.POINTER(ctypes.c_int32)
    f64 = ctypes.POINTER(ctypes.c_double)
    fn.argtypes = [
        ctypes.c_int32,
        *([ctypes.c_size_t] * 5),
        i32,
        i32,
        i32,
        f64,
        i32,
        i32,
        *([f64] * 6),
        i32,
    ]
    fn.restype = ctypes.c_int32
    n_nodes, op, a, b, c, active, output = _pack_ir(graph)
    xx, uu, tt, box = (np.ascontiguousarray(v, dtype=np.float64) for v in (x, u, duration, bounds))
    n, d = xx.shape
    m = uu.shape[1]
    if (
        uu.shape[0] != n
        or tt.shape != (n,)
        or box.shape != (2 * (d + m),)
        or output.shape != (d,)
        or len(graph["symbols"]) != d + m
    ):
        raise ValidationError("Buffers incompatíveis com a ABI Rust de simulação.")
    y = np.zeros_like(xx)
    stages = np.zeros((n, 4 if mode == 0 else 0, d))
    status = np.empty(n, dtype=np.int32)
    rc = fn(
        mode,
        d,
        m,
        n,
        substeps,
        n_nodes,
        op.ctypes.data_as(i32),
        a.ctypes.data_as(i32),
        b.ctypes.data_as(i32),
        c.ctypes.data_as(f64),
        active.ctypes.data_as(i32),
        output.ctypes.data_as(i32),
        *(v.ctypes.data_as(f64) for v in (box, xx, uu, tt, y, stages)),
        status.ctypes.data_as(i32),
    )
    if rc != 0:
        raise InternalError(f"Erro na ABI Rust de simulação (código {rc}).")
    return y, stages, status


_GPI_GN_REASONS = (
    "accepted",
    "no_admissible",
    "no_free_coordinate",
    "nonfinite_residual",
    "stencil_inadmissible",
    "flat_derivative",
    "nonfinite_step",
    "numerical_refinement_failure",
    "backtracking_rejected",
)
_GPI_GN_REJECT_KEYS = (
    "invalid_action",
    "inadmissible_transition",
    "invalid_cost",
    "nonfinite_transition",
    "invalid_critic",
    "numerical_failure",
    "no_q_improvement",
)


def eval_critic_mlp_forward_native(
    widths: np.ndarray,
    params: np.ndarray,
    states: np.ndarray,
    *,
    state_lo: np.ndarray | None = None,
    state_hi: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """Evaluate critic MLP forward in batch via Rust (`w = expit(logit)`, `logit`)."""
    w_arr = np.ascontiguousarray(widths, dtype=np.int32)
    p_arr = np.ascontiguousarray(params, dtype=np.float64)
    x_arr = np.ascontiguousarray(states, dtype=np.float64)
    if (
        w_arr.ndim != 1
        or w_arr.size < 2
        or p_arr.ndim != 1
        or x_arr.ndim != 2
        or x_arr.shape[0] == 0
        or x_arr.shape[1] != int(w_arr[0])
        or int(w_arr[-1]) != 1
    ):
        raise ValidationError("Dimensões inválidas para lote do crítico MLP Rust.")
    n, d = x_arr.shape
    if (state_lo is None) != (state_hi is None):
        raise ValidationError("Limites de estado parciais para o crítico MLP Rust.")
    lo_c = np.ascontiguousarray(state_lo, dtype=np.float64) if state_lo is not None else None
    hi_c = np.ascontiguousarray(state_hi, dtype=np.float64) if state_hi is not None else None
    if lo_c is not None and hi_c is not None and (lo_c.shape != (d,) or hi_c.shape != (d,)):
        raise ValidationError("Formato inválido dos limites de estado do crítico MLP Rust.")
    f64p = ctypes.POINTER(ctypes.c_double)
    i32p = ctypes.POINTER(ctypes.c_int32)
    usize = ctypes.c_size_t
    fn = load_native_lib().cl_critic_mlp_forward_batch
    fn.argtypes = [usize, usize, usize, i32p, usize, f64p, f64p, f64p, f64p, f64p, f64p]
    fn.restype = ctypes.c_int32
    out_w = np.empty(n, dtype=np.float64)
    out_l = np.empty(n, dtype=np.float64)
    rc = fn(
        n,
        d,
        len(w_arr),
        w_arr.ctypes.data_as(i32p),
        p_arr.size,
        p_arr.ctypes.data_as(f64p),
        lo_c.ctypes.data_as(f64p) if lo_c is not None else ctypes.cast(0, f64p),
        hi_c.ctypes.data_as(f64p) if hi_c is not None else ctypes.cast(0, f64p),
        x_arr.ctypes.data_as(f64p),
        out_w.ctypes.data_as(f64p),
        out_l.ctypes.data_as(f64p),
    )
    if rc != 0:
        raise ValidationError(f"Forward do crítico MLP Rust falhou (código {rc}).")
    return out_w, out_l


def gpi_gn_propose_batch_native(
    *,
    lo: np.ndarray,
    hi: np.ndarray,
    origins: np.ndarray,
    inc_actions: np.ndarray,
    inc_y: np.ndarray,
    inc_g: np.ndarray,
    inc_w: np.ndarray,
    inc_logit: np.ndarray,
    inc_terminal: np.ndarray,
    inc_valid: np.ndarray,
    has_logit: bool,
    eval_transitions: Any,
    quad_stage: tuple[float, float, np.ndarray, np.ndarray, np.ndarray, np.ndarray] | None = None,
    critic_mlp: tuple[np.ndarray, np.ndarray, np.ndarray | None, np.ndarray | None] | None = None,
    cancel: Any = None,
    base_evals: np.ndarray | None = None,
    base_rejects: list[dict[str, int]] | None = None,
) -> tuple[list[Any], dict[str, int]]:
    """Run full conventional GPI Gauss-Newton batch proposal natively in Rust."""
    from .meshless_greedy import GreedyResult

    lo_a = np.ascontiguousarray(lo, dtype=np.float64)
    hi_a = np.ascontiguousarray(hi, dtype=np.float64)
    orig_a = np.ascontiguousarray(origins, dtype=np.float64)
    act_a = np.ascontiguousarray(inc_actions, dtype=np.float64)
    y_a = np.ascontiguousarray(inc_y, dtype=np.float64)
    g_a = np.ascontiguousarray(inc_g, dtype=np.float64)
    w_a = np.ascontiguousarray(inc_w, dtype=np.float64)
    l_a = np.ascontiguousarray(inc_logit, dtype=np.float64)
    t_a = np.ascontiguousarray(inc_terminal, dtype=np.int32)
    v_a = np.ascontiguousarray(inc_valid, dtype=np.int32)

    if lo_a.ndim != 1 or hi_a.shape != lo_a.shape or orig_a.ndim != 2:
        raise ValidationError("Buffers incompatíveis com a ABI Rust da proposta GN GPI.")
    n, d = orig_a.shape
    m = len(lo_a)
    if (
        not (1 <= n <= 128)
        or not (1 <= d <= 20)
        or not (1 <= m <= 8)
        or act_a.shape != (n, m)
        or y_a.shape != (n, d)
        or g_a.shape != (n,)
        or w_a.shape != (n,)
        or l_a.shape != (n,)
        or t_a.shape != (n,)
        or v_a.shape != (n,)
    ):
        raise ValidationError("Buffers incompatíveis com a ABI Rust da proposta GN GPI.")

    f64p = ctypes.POINTER(ctypes.c_double)
    i32p = ctypes.POINTER(ctypes.c_int32)
    usize = ctypes.c_size_t
    null_f64 = ctypes.cast(0, f64p)
    null_i32 = ctypes.cast(0, i32p)

    callback_t = ctypes.CFUNCTYPE(
        ctypes.c_int32,
        ctypes.c_int32,
        usize,
        i32p,
        f64p,
        f64p,
        f64p,
        i32p,
        f64p,
        f64p,
        i32p,
    )

    def callback(phase, k, ids_ptr, cmds_ptr, out_y, out_g, out_term, out_w, out_logit, out_status):
        if cancel is not None and cancel():
            from control_lab.diagnostics import CancelledError

            raise CancelledError("Proposta GN GPI cancelada.")
        if k == 0:
            return 0
        ids = np.ctypeslib.as_array(ids_ptr, shape=(k,)).copy()
        cmds = np.ctypeslib.as_array(cmds_ptr, shape=(k * m,)).reshape(k, m).copy()
        y_buf = np.ctypeslib.as_array(out_y, shape=(k * d,)).reshape(k, d)
        g_buf = np.ctypeslib.as_array(out_g, shape=(k,))
        term_buf = np.ctypeslib.as_array(out_term, shape=(k,))
        w_buf = np.ctypeslib.as_array(out_w, shape=(k,))
        l_buf = np.ctypeslib.as_array(out_logit, shape=(k,))
        st_buf = np.ctypeslib.as_array(out_status, shape=(k,))
        eval_transitions(phase, ids, cmds, y_buf, g_buf, term_buf, w_buf, l_buf, st_buf)
        return 0

    guarded, errors = _ffi_callback_firewall(callback)
    native_cb = callback_t(guarded)

    lq_a: np.ndarray | None
    lr_a: np.ndarray | None
    xr_a: np.ndarray | None
    ur_a: np.ndarray | None
    if quad_stage is not None:
        dt_val, floor_val, lq, lr, x_ref, u_ref = quad_stage
        lq_a = np.ascontiguousarray(lq, dtype=np.float64)
        lr_a = np.ascontiguousarray(lr, dtype=np.float64)
        xr_a = np.ascontiguousarray(x_ref, dtype=np.float64)
        ur_a = np.ascontiguousarray(u_ref, dtype=np.float64)
        if lq_a.shape != (d, d) or lr_a.shape != (m, m) or xr_a.shape != (d,) or ur_a.shape != (m,):
            raise ValidationError("Fatores quadráticos incompatíveis com a ABI Rust GN GPI.")
        has_quad = 1
    else:
        dt_val, floor_val = 0.0, 0.0
        lq_a = lr_a = xr_a = ur_a = None
        has_quad = 0

    cw_a: np.ndarray | None
    cp_a: np.ndarray | None
    if critic_mlp is not None:
        cw, cp, slo, shi = critic_mlp
        cw_a = np.ascontiguousarray(cw, dtype=np.int32)
        cp_a = np.ascontiguousarray(cp, dtype=np.float64)
        if (slo is None) != (shi is None):
            raise ValidationError("Limites de estado parciais para o crítico MLP na ABI GN GPI.")
        slo_a = np.ascontiguousarray(slo, dtype=np.float64) if slo is not None else None
        shi_a = np.ascontiguousarray(shi, dtype=np.float64) if shi is not None else None
        if (
            cw_a.ndim != 1
            or not (2 <= len(cw_a) <= 10)
            or int(cw_a[0]) != d
            or int(cw_a[-1]) != 1
            or cp_a.ndim != 1
            or (
                slo_a is not None
                and shi_a is not None
                and (slo_a.shape != (d,) or shi_a.shape != (d,))
            )
        ):
            raise ValidationError("Descritor do crítico MLP incompatível com a ABI Rust GN GPI.")
        c_layers = len(cw_a)
        c_count = cp_a.size
    else:
        cw_a = cp_a = slo_a = shi_a = None
        c_layers = 0
        c_count = 0

    out_actions = np.empty((n, m), dtype=np.float64)
    out_scores = np.empty(n, dtype=np.float64)
    out_gains = np.empty(n, dtype=np.float64)
    out_reasons = np.empty(n, dtype=np.int32)
    out_evals = np.empty(n, dtype=np.int32)
    out_rejects = np.empty((n, len(_GPI_GN_REJECT_KEYS)), dtype=np.int32)
    out_telemetry = np.empty(8, dtype=np.int32)

    fn = load_native_lib().cl_gpi_gn_propose_batch
    fn.argtypes = [
        usize,
        usize,
        usize,
        f64p,
        f64p,
        f64p,
        f64p,
        f64p,
        f64p,
        f64p,
        f64p,
        i32p,
        i32p,
        ctypes.c_int32,
        ctypes.c_int32,
        ctypes.c_double,
        ctypes.c_double,
        f64p,
        f64p,
        f64p,
        f64p,
        usize,
        i32p,
        usize,
        f64p,
        f64p,
        f64p,
        callback_t,
        f64p,
        f64p,
        f64p,
        i32p,
        i32p,
        i32p,
        i32p,
    ]
    fn.restype = ctypes.c_int32

    rc = fn(
        n,
        d,
        m,
        lo_a.ctypes.data_as(f64p),
        hi_a.ctypes.data_as(f64p),
        orig_a.ctypes.data_as(f64p),
        act_a.ctypes.data_as(f64p),
        y_a.ctypes.data_as(f64p),
        g_a.ctypes.data_as(f64p),
        w_a.ctypes.data_as(f64p),
        l_a.ctypes.data_as(f64p),
        t_a.ctypes.data_as(i32p),
        v_a.ctypes.data_as(i32p),
        1 if has_logit else 0,
        has_quad,
        float(dt_val),
        float(floor_val),
        lq_a.ctypes.data_as(f64p) if lq_a is not None else null_f64,
        lr_a.ctypes.data_as(f64p) if lr_a is not None else null_f64,
        xr_a.ctypes.data_as(f64p) if xr_a is not None else null_f64,
        ur_a.ctypes.data_as(f64p) if ur_a is not None else null_f64,
        c_layers,
        cw_a.ctypes.data_as(i32p) if cw_a is not None else null_i32,
        c_count,
        cp_a.ctypes.data_as(f64p) if cp_a is not None else null_f64,
        slo_a.ctypes.data_as(f64p) if slo_a is not None else null_f64,
        shi_a.ctypes.data_as(f64p) if shi_a is not None else null_f64,
        native_cb,
        out_actions.ctypes.data_as(f64p),
        out_scores.ctypes.data_as(f64p),
        out_gains.ctypes.data_as(f64p),
        out_reasons.ctypes.data_as(i32p),
        out_evals.ctypes.data_as(i32p),
        out_rejects.ctypes.data_as(i32p),
        out_telemetry.ctypes.data_as(i32p),
    )
    if errors:
        raise errors[0]
    if rc != 0:
        raise ValidationError(f"Falha na proposta GN GPI completa em Rust (código {rc}).")

    results: list[Any] = []
    for r in range(n):
        reason_idx = int(out_reasons[r])
        reason = (
            _GPI_GN_REASONS[reason_idx]
            if 0 <= reason_idx < len(_GPI_GN_REASONS)
            else "numerical_refinement_failure"
        )
        valid_inc = bool(v_a[r])
        rejs: dict[str, int] = dict(base_rejects[r]) if base_rejects is not None else {}
        for j, key in enumerate(_GPI_GN_REJECT_KEYS):
            val = int(out_rejects[r, j])
            if val:
                rejs[key] = rejs.get(key, 0) + val
        prev_ev = int(base_evals[r]) if base_evals is not None else 0
        results.append(
            GreedyResult(
                out_actions[r].copy() if valid_inc else None,
                float(out_scores[r]),
                prev_ev + int(out_evals[r]),
                valid_inc,
                reason,
                float(out_gains[r]),
                rejs,
            )
        )

    telemetry = {
        "gn_full_proposal_stencil_batches": int(out_telemetry[0]),
        "gn_full_proposal_stencil_evals": int(out_telemetry[1]),
        "gn_full_proposal_trial_batches": int(out_telemetry[2]),
        "gn_full_proposal_trial_evals": int(out_telemetry[3]),
        "gn_full_proposal_j_solve_rows": int(out_telemetry[4]),
        "gn_full_proposal_accepted_rows": int(out_telemetry[5]),
        "gn_full_proposal_native_critic_rows": int(out_telemetry[6]),
        "gn_full_proposal_callback_batches": int(out_telemetry[7]),
    }
    return results, telemetry
