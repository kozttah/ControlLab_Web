"""Carry the native solver invariants across the extracted module boundaries."""

from __future__ import annotations

import ast
from contextvars import Context
from pathlib import Path

from control_lab.optimization.backends import _native_instrumentation, native_core


def test_native_module_boundaries_preserve_numeric_guards() -> None:
    backends = Path(native_core.__file__).parent
    source_modules = [
        "native_core",
        "_native_linalg",
        "_native_cones",
        "_native_certificates",
        "_native_hsde",
        "_native_primal_dual",
        "_native_preprocess",
    ]
    for module in source_modules:
        source = backends / f"{module}.py"
        tree = ast.parse(source.read_text(encoding="utf-8"), filename=str(source))
        for node in ast.walk(tree):
            is_inverse = (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "inv"
            )
            assert not is_inverse, f"Use a factored solve, not inv(): {source}:{node.lineno}"
            is_aliased_update = (
                isinstance(node, ast.AugAssign)
                and isinstance(node.op, ast.Add)
                and isinstance(node.value, ast.Call)
                and isinstance(node.value.func, ast.Attribute)
                and node.value.func.attr == "swapaxes"
            )
            assert not is_aliased_update, f"Aliased swapaxes() update: {source}:{node.lineno}"


def test_facade_shares_context_local_instrumentation() -> None:
    assert native_core.IterationRecord is _native_instrumentation.IterationRecord
    records = []
    progress = records.append

    def cancel() -> bool:
        return True

    def exercise_facade() -> None:
        native_core.set_progress_callback(progress)
        _native_instrumentation.set_cancel_check(cancel)
        assert _native_instrumentation.get_progress_callback() is progress
        assert native_core.get_cancel_check() is cancel
        assert Context().run(native_core.get_cancel_check) is None
        assert Context().run(native_core.get_progress_callback) is None
        _native_instrumentation.clear_progress_callback()
        native_core.clear_cancel_check()
        assert _native_instrumentation.get_cancel_check() is None
        assert native_core.get_progress_callback() is None

    Context().run(exercise_facade)
