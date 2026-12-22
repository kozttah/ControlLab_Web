"""Optional bounded Rust network kernels for the harmonic VI actor."""

import ctypes
import hashlib

import numpy as np

from control_lab.diagnostics import CancelledError, ValidationError

from .meshless_gpi import Network
from .rust_bridge import load_native_lib

_BLOCK = 512


def _checked_inputs(widths, params, x, cols):
    x = np.ascontiguousarray(x, dtype=np.float64)
    if x.ndim != 2 or not 0 < len(x) <= _BLOCK or x.shape[1] != cols:
        raise ValidationError("Dimensões inválidas para lote MLP Rust.")
    if widths.dtype != np.int32 or params.dtype != np.float64 or params.ndim != 1:
        raise ValidationError("Descritor inválido para lote MLP Rust.")
    return x


def actor_forward_native(widths, params, inputs):
    x = _checked_inputs(widths, params, inputs, int(widths[0]))
    dims = int(widths.sum())
    saved = np.empty((len(x), dims), dtype=np.float64)
    raw = np.empty((len(x), int(widths[-1])), dtype=np.float64)
    f64p = ctypes.POINTER(ctypes.c_double)
    i32p = ctypes.POINTER(ctypes.c_int32)
    usize = ctypes.c_size_t
    fn = load_native_lib().cl_actor_mlp_forward_batch
    fn.argtypes = [usize, usize, i32p, usize, usize, f64p, f64p, f64p, f64p]
    fn.restype = ctypes.c_int32
    rc = fn(
        len(x),
        len(widths),
        widths.ctypes.data_as(i32p),
        params.size,
        dims,
        *(a.ctypes.data_as(f64p) for a in (params, x, saved, raw)),
    )
    if rc:
        raise ValidationError(f"Forward MLP Rust falhou (código {rc}).")
    return saved, raw


def actor_vjp_native(widths, params, saved, delta, flags):
    saved = _checked_inputs(widths, params, saved, int(widths.sum()))
    delta = _checked_inputs(widths, params, delta, int(widths[-1]))
    if len(saved) != len(delta) or flags not in (2, 3, 4, 5, 6, 7):
        raise ValidationError("Cotangente ou modo inválido para VJP MLP Rust.")
    gp = np.empty(params.size if flags & 2 else 0, dtype=np.float64)
    gx = np.empty((len(saved), int(widths[0]) if flags & 4 else 0), dtype=np.float64)
    f64p = ctypes.POINTER(ctypes.c_double)
    i32p = ctypes.POINTER(ctypes.c_int32)
    usize = ctypes.c_size_t
    fn = load_native_lib().cl_actor_mlp_vjp_batch
    fn.argtypes = [usize, usize, i32p, usize, usize, ctypes.c_int32, f64p, f64p, f64p, f64p, f64p]
    fn.restype = ctypes.c_int32
    rc = fn(
        len(saved),
        len(widths),
        widths.ctypes.data_as(i32p),
        params.size,
        saved.shape[1],
        flags,
        *(a.ctypes.data_as(f64p) for a in (params, saved, delta, gp, gx)),
    )
    if rc:
        raise ValidationError(f"VJP MLP Rust falhou (código {rc}).")
    return gp, gx


class AcceleratedActor(Network):
    """Preserve the Network DTO and Adam; use bounded kernels for actor algebra only."""

    def __init__(self, n, m, rng, hidden_layers, kernels, check):
        super().__init__(n, m, rng, True, hidden_layers=hidden_layers)
        self.widths = np.asarray((n, *hidden_layers, m), dtype=np.int32)
        self.kernels = kernels
        self.check = check
        self.offsets = np.cumsum(self.widths[:-1])
        self.parameter_offsets = np.cumsum([a.size for a in self.params])[:-1]
        self._flat = None

    def _parameters(self):
        if self._flat is None:
            self._flat = np.concatenate([a.ravel() for a in self.params])
        return self._flat

    def _record(self, key, count):
        counters = self.kernels["counters"]
        counters[key] = counters.get(key, 0) + count

    def _cancel(self):
        if self.check():
            raise CancelledError("Lote da rede do ator cancelado.")

    def apply_gradients(self, grads):
        if self.kernels is not None and self.kernels.get("ellipsoid_pre_adam_guard") is True:
            # Hardware callbacks can signal cancellation while a VJP is in
            # flight. Validate all rows before touching any Adam/actor slot.
            self._cancel()
            if len(grads) != len(self.params) or any(
                g.shape != p.shape or not np.isfinite(g).all()
                for g, p in zip(grads, self.params, strict=True)
            ):
                raise ValidationError("Gradientes do ator LQR inválidos antes de Adam.")
            self._cancel()
        self._flat = None
        super().apply_gradients(grads)

    def forward(self, x):
        x = np.asarray(x)
        if self.kernels is None or len(x) == 0:
            return super().forward(x)
        packed = None
        raw_all = None
        try:
            flat = self._parameters()
            for start in range(0, len(x), _BLOCK):
                self._cancel()
                rows = x[start : start + _BLOCK]
                saved, raw = self.kernels["network_forward"](self.widths, flat, rows)
                if saved.shape != (len(rows), int(self.widths.sum())) or raw.shape != (
                    len(rows),
                    self.widths[-1],
                ):
                    raise ValidationError("Saída inválida do forward MLP Rust.")
                self._record("rust_actor_mlp_forward_batches", 1)
                self._record("rust_actor_mlp_forward_rows", len(rows))
                if len(x) == len(rows):
                    packed, raw_all = saved, raw
                else:
                    if packed is None:
                        packed = np.empty((len(x), saved.shape[1]), dtype=np.float64)
                        raw_all = np.empty((len(x), raw.shape[1]), dtype=np.float64)
                    packed[start : start + len(rows)] = saved
                    raw_all[start : start + len(rows)] = raw
        except (ValidationError, ArithmeticError, ValueError):
            self._record("python_actor_mlp_forward_fallback_rows", len(x))
            return super().forward(x)
        *activations, output = np.split(packed, self.offsets, axis=1)
        return output, activations, raw_all

    def _vjp(self, y, activations, delta, flags):
        flat = self._parameters()
        gradients = np.zeros_like(flat) if flags & 2 else None
        inputs = []
        for start in range(0, len(y), _BLOCK):
            self._cancel()
            rows = slice(start, start + _BLOCK)
            data = np.column_stack([a[rows] for a in (*activations, y)])
            g, dx = self.kernels["network_vjp"](self.widths, flat, data, delta[rows], flags)
            if (flags & 2 and g.shape != flat.shape) or (
                flags & 4 and dx.shape != (len(data), self.widths[0])
            ):
                raise ValidationError("Saída inválida do VJP MLP Rust.")
            self._record("rust_actor_mlp_vjp_batches", 1)
            self._record("rust_actor_mlp_vjp_rows", len(data))
            if self.kernels.get("point_d_active"):
                if flags & 2:
                    self._record("rust_actor_mlp_param_vjp_rows", len(data))
                if flags & 4:
                    self._record("rust_actor_mlp_input_vjp_rows", len(data))
            if self.kernels.get("point_e_active") and flags & 3 == 3:
                self._record("rust_actor_mlp_raw_param_vjp_rows", len(data))
            if gradients is not None:
                gradients += g
            if flags & 4:
                inputs.append(dx)
        return gradients, np.concatenate(inputs) if inputs else None

    def parameter_gradients(self, y, activations, delta, *, raw=False):
        if self.kernels is not None and len(y):
            try:
                g, _ = self._vjp(y, activations, delta, 2 | int(raw))
                return [
                    a.reshape(p.shape)
                    for a, p in zip(np.split(g, self.parameter_offsets), self.params, strict=True)
                ]
            except (ValidationError, ArithmeticError, ValueError):
                self._record("python_actor_mlp_vjp_fallback_rows", len(y))
        return super().parameter_gradients(y, activations, delta, raw=raw)

    def input_pullback(self, y, activations, delta):
        if self.kernels is not None and len(y):
            try:
                return self._vjp(y, activations, delta, 4)[1]
            except (ValidationError, ArithmeticError, ValueError):
                self._record("python_actor_mlp_vjp_fallback_rows", len(y))
        return None

    def trajectory_pullback(self, y, activations, delta, stage, tail, model_dx, scale):
        kernel = self.kernels.get("trajectory_adjoint") if self.kernels is not None else None
        if kernel is None:
            return None
        actor_dx = self.input_pullback(y, activations, delta)
        if actor_dx is None:
            return None
        self._cancel()
        try:
            result = kernel(stage, tail, model_dx, actor_dx, scale)
            if result[0].shape != model_dx.shape or result[1].shape != stage.shape:
                raise ValidationError("Saída inválida do adjunto de trajetória Rust.")
        except (ValidationError, ArithmeticError, ValueError):
            self._record("python_actor_trajectory_fallback_rows", len(y))
            return None
        self._record("rust_actor_trajectory_batches", 1)
        self._record("rust_actor_trajectory_rows", len(y))
        return result


def checked_point_forward(actor, x, counters, *, term):
    """Native-only forward plus per-row fingerprints of the entire activation tape.

    Keep only 32 bytes per row/hold, rather than all hidden activations, while
    checking the rollout, reverse and parameter sweeps before any term credit.
    """
    before = counters.get("rust_actor_mlp_forward_rows", 0)
    fallback = counters.get("python_actor_mlp_forward_fallback_rows", 0)
    y, layers, raw = actor.forward(x)
    if (
        counters.get("rust_actor_mlp_forward_rows", 0) - before != len(x)
        or counters.get("python_actor_mlp_forward_fallback_rows", 0) != fallback
    ):
        raise ValidationError(f"Forward {term} sem autoridade nativa; repetir referência escalar.")
    fields = (*layers, y, raw)
    if any(not np.isfinite(a).all() for a in fields):
        raise ValidationError(f"Ativações {term} não finitas; repetir referência escalar.")
    # Include field boundaries, dtype and row shape/order in the integrity
    # witness; SHA identity is not a mathematical bitwise-equality proof.
    # Host overhead: at most 128 rows * 64 holds * 32 B in the stored tape
    # (256 KiB), plus bounded current-row temporaries and array descriptors.
    metadata = [f"{a.dtype.str}:{a.shape[1:]}:C;".encode("ascii") for a in fields]
    signatures = []
    for i in range(len(x)):
        digest = hashlib.sha256()
        for a, header in zip(fields, metadata, strict=True):
            digest.update(header)
            digest.update(a[i].tobytes(order="C"))
        signatures.append(digest.digest())
    return y, layers, raw, np.asarray(signatures, dtype="S32")


def checked_point_d_forward(actor, x, counters):
    y, layers, _, signatures = checked_point_forward(actor, x, counters, term="D")
    return y, layers, signatures


def trajectory_adjoint_native(stage, tail, model_dx, actor_dx, scale):
    stage, tail, model_dx, actor_dx, scale = (
        np.ascontiguousarray(a, dtype=np.float64) for a in (stage, tail, model_dx, actor_dx, scale)
    )
    if (
        model_dx.ndim != 2
        or not 0 < len(model_dx) <= _BLOCK
        or stage.shape != (len(model_dx),)
        or tail.shape != stage.shape
        or actor_dx.shape != model_dx.shape
        or scale.shape != (model_dx.shape[1],)
    ):
        raise ValidationError("Dimensões inválidas para adjunto de trajetória Rust.")
    out = np.empty_like(model_dx)
    factor = np.empty_like(stage)
    f64p = ctypes.POINTER(ctypes.c_double)
    fn = load_native_lib().cl_actor_trajectory_adjoint_batch
    fn.argtypes = [ctypes.c_size_t, ctypes.c_size_t, *([f64p] * 7)]
    fn.restype = ctypes.c_int32
    rc = fn(
        *model_dx.shape,
        *(a.ctypes.data_as(f64p) for a in (stage, tail, model_dx, actor_dx, scale, out, factor)),
    )
    if rc:
        raise ValidationError(f"Adjunto de trajetória Rust falhou (código {rc}).")
    return out, factor
