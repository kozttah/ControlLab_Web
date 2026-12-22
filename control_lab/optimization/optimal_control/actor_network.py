"""Optional bounded Rust network kernels for the harmonic VI actor."""

import ctypes
import hashlib
import weakref
from itertools import count
from time import perf_counter_ns

import numpy as np

from control_lab.diagnostics import CancelledError, ValidationError

from .meshless_gpi import Network
from .rust_bridge import load_native_lib

_BLOCK = 512
_ACTOR_IDENTITIES = count(1)
_MAX_SAFE_ID = (1 << 53) - 1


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


class ActorGenerationMismatch(RuntimeError):
    """A VJP cannot combine old activations and changed actor parameters."""


class AcceleratedActor(Network):
    """Preserve the Network DTO and Adam; use bounded kernels for actor algebra only."""

    def __init__(self, n, m, rng, hidden_layers, kernels, check):
        super().__init__(n, m, rng, True, hidden_layers=hidden_layers)
        self.widths = np.asarray((n, *hidden_layers, m), dtype=np.int32)
        self._actor_identity = next(_ACTOR_IDENTITIES)
        self._expected_widths = tuple(int(w) for w in self.widths)
        self._generation = 0
        self._resident = None
        self._forward_generations = {}
        self._parameter_epoch = 0
        self._parameter_snapshot = None
        self._parameter_sources = None
        self._parameter_width_source = None
        self._resident_stats = {
            "validations": 0,
            "validation_ns": 0,
            "packing_ns": 0,
            "validation_elements": 0,
            "generations": 0,
        }
        self.kernels = kernels
        self.check = check
        self.offsets = np.cumsum(self.widths[:-1])
        self.parameter_offsets = np.cumsum([a.size for a in self.params])[:-1]
        self._flat = None

    def __copy__(self):
        raise TypeError("O adaptador MLP privado não pode ser clonado; crie uma nova rede.")

    def __deepcopy__(self, memo):
        raise TypeError("O adaptador MLP privado não pode ser clonado; crie uma nova rede.")

    def _remember_forward_generation(self, y, generation):
        # Keep provenance only while the caller owns the returned activation.
        # The address is a local lookup key, never the exported private token.
        key = id(y)
        owner = weakref.ref(self)

        def forget(ref):
            actor = owner()
            if actor is not None:
                current = actor._forward_generations.get(key)
                if current is not None and current[0] is ref:
                    actor._forward_generations.pop(key, None)

        self._forward_generations[key] = weakref.ref(y, forget), self._parameter_epoch

    def _checked_activation_generation(self, y, generation):
        record = self._forward_generations.get(id(y))
        if record is None or record[0]() is not y:
            # A copied/manually supplied activation is not a residency proof.
            return None
        if self._ensure_parameter_snapshot() is None or record[1] != self._parameter_epoch:
            self._invalidate_resident()
            raise ActorGenerationMismatch(
                "Ativações de uma geração MLP anterior; refaça o forward."
            )
        return generation

    @property
    def kernels(self):
        return self._kernels

    @kernels.setter
    def kernels(self, value):
        if getattr(self, "_kernels", None) is not value:
            self._invalidate_resident()
        self._kernels = value

    def _invalidate_resident(self):
        if getattr(self, "_resident", None) is not None:
            self._flat = None
        self._resident = None
        self._resident_callback_sources = None

    def _invalidate_parameters(self):
        self._invalidate_resident()
        self._parameter_epoch += 1
        self._parameter_snapshot = None
        self._parameter_sources = None
        self._parameter_width_source = None
        self._flat = None

    def _resident_callback(self, name):
        if self.kernels is None:
            return None
        # VI/refit builds a restricted map of its existing callbacks, so the
        # private adapter may attach capability to those callable objects.
        # An explicit-but-partial mapping is not completed from attributes.
        if "network_forward_resident" in self.kernels or "network_vjp_resident" in self.kernels:
            return self.kernels.get(name + "_resident")
        return getattr(self.kernels.get(name), "_cl_resident", None)

    def _resident_enabled(self):
        return all(
            callable(self._resident_callback(name)) for name in ("network_forward", "network_vjp")
        )

    def _matches_parameters(self):
        if self._parameter_snapshot is None or self._parameter_width_source is not self.widths:
            return False
        source_list, sources = self._parameter_sources
        if source_list is not self.params or len(sources) != len(self.params):
            return False
        if any(a is not b for a, b in zip(sources, self.params, strict=True)):
            return False
        widths, flat = self._parameter_snapshot
        if (
            widths.flags.writeable
            or flat.flags.writeable
            or not isinstance(widths.base, bytes)
            or not isinstance(flat.base, bytes)
        ):
            return False
        if (
            self.widths.dtype != np.int32
            or self.widths.shape != widths.shape
            or not np.array_equal(self.widths, widths)
        ):
            return False
        offset = 0
        for p, shape in zip(self.params, self._parameter_shapes, strict=True):
            if p.shape != shape or p.dtype != np.float64 or not p.flags.c_contiguous:
                return False
            self._resident_stats["validation_elements"] += p.size
            if not np.array_equal(
                p.reshape(-1).view(np.uint64), flat[offset : offset + p.size].view(np.uint64)
            ):
                return False
            offset += p.size
        return offset == flat.size

    def _ensure_parameter_snapshot(self):
        """Exact parameter epoch; independent of disposable transport generations."""
        started = perf_counter_ns()
        self._resident_stats["validations"] += 1
        pack_elapsed = 0
        try:
            if self._matches_parameters():
                return self._parameter_snapshot
            if self._parameter_snapshot is not None:
                self._invalidate_parameters()
            widths = self.widths
            if (
                not isinstance(widths, np.ndarray)
                or widths.dtype != np.int32
                or widths.ndim != 1
                or not 2 <= len(widths) <= 10
                or not widths.flags.c_contiguous
                or tuple(int(w) for w in widths) != self._expected_widths
                or np.any(widths < 1)
                or np.any(widths > 256)
            ):
                return None
            shapes = tuple(
                shape
                for a, b in zip(widths[:-1], widths[1:], strict=True)
                for shape in ((int(a), int(b)), (int(b),))
            )
            if len(self.params) != len(shapes) or any(
                not isinstance(p, np.ndarray)
                or p.shape != shape
                or p.dtype != np.float64
                or not p.flags.c_contiguous
                or not np.isfinite(p).all()
                for p, shape in zip(self.params, shapes, strict=True)
            ):
                return None
            if sum(p.size for p in self.params) > 262_144:
                return None
            packed_at = perf_counter_ns()
            flat = np.frombuffer(
                b"".join(p.tobytes(order="C") for p in self.params), dtype=np.float64
            )
            desc = np.frombuffer(widths.tobytes(order="C"), dtype=np.int32)
            pack_elapsed = perf_counter_ns() - packed_at
            self._flat = None
            self._parameter_snapshot = desc, flat
            self._parameter_sources = self.params, tuple(self.params)
            self._parameter_width_source = self.widths
            self._parameter_shapes = shapes
            return self._parameter_snapshot
        finally:
            self._resident_stats["packing_ns"] += pack_elapsed
            self._resident_stats["validation_ns"] += perf_counter_ns() - started - pack_elapsed

    def _resident_generation(self):
        """Mint transport generation without changing the mathematical epoch."""
        if not self._resident_enabled():
            self._invalidate_resident()
            return None
        snapshot = self._ensure_parameter_snapshot()
        if (
            snapshot is None
            or self._actor_identity > _MAX_SAFE_ID
            or self._generation >= _MAX_SAFE_ID
        ):
            self._invalidate_resident()
            return None
        callbacks = tuple(
            self._resident_callback(name) for name in ("network_forward", "network_vjp")
        )
        if (
            self._resident is not snapshot
            or self._resident_callback_sources is None
            or any(
                a is not b for a, b in zip(callbacks, self._resident_callback_sources, strict=True)
            )
        ):
            self._invalidate_resident()
            self._resident = snapshot
            self._resident_callback_sources = callbacks
            self._generation += 1
            self._resident_stats["generations"] += 1
        return self._actor_identity, self._generation, *self._resident

    @staticmethod
    def _validate_resident_result(name, generation, args, result):
        """Check a trusted resident callback's entire output before publishing it."""
        if not isinstance(result, tuple) or len(result) != 2:
            raise ValidationError("Descritor de saída MLP residente inválido.")
        widths, flat = generation[2:]
        n, saved, inputs, outputs = len(args[0]), int(widths.sum()), int(widths[0]), int(widths[-1])
        if name == "network_forward":
            shapes = ((n, saved), (n, outputs))
        else:
            flags = args[2]
            shapes = ((flat.size,) if flags & 2 else None, (n, inputs) if flags & 4 else None)
        for array, shape in zip(result, shapes, strict=True):
            if shape is None:
                # Disabled outputs have no consumer and both old native ABIs
                # return either None or an empty FP64 array.
                if array is not None and (
                    not isinstance(array, np.ndarray)
                    or array.dtype != np.float64
                    or array.size != 0
                ):
                    raise ValidationError("Saída desabilitada do VJP MLP residente inválida.")
            elif (
                not isinstance(array, np.ndarray)
                or array.shape != shape
                or array.dtype != np.float64
                or not np.isfinite(array).all()
            ):
                raise ValidationError("Saída MLP residente inválida.")
        return result

    def _resident_call(self, name, generation, *args):
        if generation is None:
            return self.kernels[name](self.widths, self._parameters(), *args)
        # One native algebra operation cannot silently mix generations across
        # batches or callbacks, including synchronous re-entry/reset/Adam.
        epoch = self._parameter_epoch
        completed = False
        try:
            current = self._resident_generation()
            if current is None or current[:2] != generation[:2]:
                if name == "network_vjp" and epoch != self._parameter_epoch:
                    raise ActorGenerationMismatch("Geração MLP alterada durante VJP.")
                raise ValidationError("Geração MLP alterada durante operação.")
            result = self._resident_callback(name)(*generation, *args)
            self._cancel()
            current = self._resident_generation()
            if current is None or current[:2] != generation[:2]:
                if name == "network_vjp" and epoch != self._parameter_epoch:
                    raise ActorGenerationMismatch("Geração MLP alterada durante callback VJP.")
                raise ValidationError("Geração MLP alterada durante callback.")
            validated = self._validate_resident_result(name, generation, args, result)
            completed = True
            return validated
        except (ValidationError, ArithmeticError, ValueError) as exc:
            changed = name == "network_vjp" and (
                epoch != self._parameter_epoch or not self._matches_parameters()
            )
            self._invalidate_resident()
            if changed:
                self._invalidate_parameters()
                raise ActorGenerationMismatch(
                    "Parâmetros alterados durante VJP; sem fallback."
                ) from exc
            raise
        finally:
            if not completed:
                self._invalidate_resident()

    def _parameters(self):
        if self._flat is None:
            self._flat = np.concatenate([a.ravel() for a in self.params])
        return self._flat

    def _record(self, key, count):
        counters = self.kernels["counters"]
        counters[key] = counters.get(key, 0) + count

    def _cancel(self):
        if self.check():
            self._invalidate_resident()
            raise CancelledError("Lote da rede do ator cancelado.")

    def apply_gradients(self, grads):
        self._invalidate_resident()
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
        self._invalidate_parameters()
        super().apply_gradients(grads)

    def forward(self, x):
        x = np.asarray(x)
        if self.kernels is None or len(x) == 0:
            return super().forward(x)
        packed = None
        raw_all = None
        completed = False
        try:
            if self._resident is not None and not self._resident_enabled():
                self._invalidate_resident()
            generation = self._resident_generation() if self._resident_enabled() else None
            if self._resident_enabled() and generation is None:
                self._flat = None  # no stale legacy flat for an unidentified generation
            flat = generation[3] if generation is not None else self._parameters()
            for start in range(0, len(x), _BLOCK):
                self._cancel()
                rows = x[start : start + _BLOCK]
                saved, raw = (
                    self._resident_call("network_forward", generation, rows)
                    if generation is not None
                    else self.kernels["network_forward"](self.widths, flat, rows)
                )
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
            completed = True
        except (ValidationError, ArithmeticError, ValueError):
            self._invalidate_resident()
            self._record("python_actor_mlp_forward_fallback_rows", len(x))
            return super().forward(x)
        finally:
            if not completed:
                self._invalidate_resident()
        *activations, output = np.split(packed, self.offsets, axis=1)
        if generation is not None:
            self._remember_forward_generation(output, generation)
        return output, activations, raw_all

    def _vjp(self, y, activations, delta, flags):
        if self._resident is not None and not self._resident_enabled():
            self._invalidate_resident()
        generation = self._resident_generation() if self._resident_enabled() else None
        generation = self._checked_activation_generation(y, generation)
        if self._resident_enabled() and generation is None:
            self._flat = None
        flat = generation[3] if generation is not None else self._parameters()
        gradients = np.zeros_like(flat) if flags & 2 else None
        inputs = []
        for start in range(0, len(y), _BLOCK):
            self._cancel()
            rows = slice(start, start + _BLOCK)
            data = np.column_stack([a[rows] for a in (*activations, y)])
            g, dx = (
                self._resident_call("network_vjp", generation, data, delta[rows], flags)
                if generation is not None
                else self.kernels["network_vjp"](self.widths, flat, data, delta[rows], flags)
            )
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
        if self.kernels is None:
            self._checked_activation_generation(y, None)
        if self.kernels is not None and len(y):
            completed = False
            try:
                g, _ = self._vjp(y, activations, delta, 2 | int(raw))
                result = [
                    a.reshape(p.shape)
                    for a, p in zip(np.split(g, self.parameter_offsets), self.params, strict=True)
                ]
                completed = True
                return result
            except (ValidationError, ArithmeticError, ValueError):
                self._invalidate_resident()
                self._record("python_actor_mlp_vjp_fallback_rows", len(y))
            finally:
                if not completed:
                    self._invalidate_resident()
        return super().parameter_gradients(y, activations, delta, raw=raw)

    def input_pullback(self, y, activations, delta):
        if self.kernels is None:
            self._checked_activation_generation(y, None)
        if self.kernels is not None and len(y):
            completed = False
            try:
                result = self._vjp(y, activations, delta, 4)[1]
                completed = True
                return result
            except (ValidationError, ArithmeticError, ValueError):
                self._invalidate_resident()
                self._record("python_actor_mlp_vjp_fallback_rows", len(y))
            finally:
                if not completed:
                    self._invalidate_resident()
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
