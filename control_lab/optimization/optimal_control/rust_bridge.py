"""Native Rust cdylib bridge (ctypes) for CPython parity testing in Phase 13."""

from __future__ import annotations

import ctypes
import subprocess
from collections.abc import Mapping
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np

from control_lab.core.optimal_rust_contract import validate_expression_graph
from control_lab.diagnostics import ValidationError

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
