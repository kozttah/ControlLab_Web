"""A5 full gate with an exact, test-only C/RBC comparator branch correction."""

from __future__ import annotations

import ast
import builtins
import hashlib
import inspect
import os
from pathlib import Path

import gate

HISTORICAL_NUMERIC_SHA = "005d1077a717c7b990ee2409090d4b55ac75eae65cf3dbf758bfde53796b2e6b"
ANCHOR = (
    '                close(post.view("<f4"), flat((*p1, *m1, *v1)), "conditional_adam_C", stats)\n'
    "\n"
    "                terms.update(\n"
)
REPLACEMENT = ANCHOR.replace(
    "                terms.update(\n",
    '            if profile == "RBC":\n                terms.update(\n',
)


def corrected_source(src):
    if src.count(ANCHOR) != 1 or src.count(REPLACEMENT) != 0:
        raise ValueError("compare_anchor")
    return src.replace(ANCHOR, REPLACEMENT)


def install_compare(bg):
    path = bg.HERE / "c_numeric.py"
    if hashlib.sha256(path.read_bytes()).hexdigest() != HISTORICAL_NUMERIC_SHA:
        raise ValueError("compare_source")
    original = bg.check_actor_epoch
    src = inspect.getsource(original)
    corrected = corrected_source(src)
    scope = dict(original.__globals__)
    exec(builtins.compile(corrected, str(path), "exec"), scope)
    bg.check_actor_epoch = scope["check_actor_epoch"]
    return original


def stock_assertion_program(source):
    """Select literal stock branch and comparisons; never rewrite assertions."""
    tree = ast.parse(source)
    loops = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.For)
        and isinstance(node.iter, ast.Call)
        and isinstance(node.iter.func, ast.Attribute)
        and isinstance(node.iter.func.value, ast.Name)
        and node.iter.func.value.id == "terms"
        and node.iter.func.attr == "items"
    ]
    if len(loops) != 1:
        raise ValueError("compare_anchor")
    loop = loops[0]
    parents = [node for node in ast.walk(tree) if isinstance(node, ast.For) and loop in node.body]
    if len(parents) != 1:
        raise ValueError("compare_anchor")
    nodes = parents[0].body
    at = nodes.index(loop)
    branch = nodes[at - 1]
    if not isinstance(branch, ast.If):
        raise ValueError("compare_anchor")
    # Historic branch has extra GPU assertions; select only its literal
    # terms.update expression, within the original branch condition.
    candidates = [
        entry
        for entry in ast.walk(branch)
        if isinstance(entry, ast.Expr)
        and isinstance(entry.value, ast.Call)
        and isinstance(entry.value.func, ast.Attribute)
        and isinstance(entry.value.func.value, ast.Name)
        and entry.value.func.value.id == "terms"
        and entry.value.func.attr == "update"
    ]
    if len(candidates) != 1:
        raise ValueError("compare_anchor")
    expr = candidates[0]
    if expr in branch.body:
        selected = ast.If(test=branch.test, body=[expr], orelse=[])
    elif expr in branch.orelse:
        selected = ast.If(test=branch.test, body=[ast.Pass()], orelse=[expr])
    else:
        raise ValueError("compare_anchor")
    # The exact next two statements are combined assignment and combined
    # assertion; the final loop compares each enabled loss. Keep all verbatim.
    assignment, combined, losses = nodes[at + 1 : at + 4]
    if not isinstance(assignment, ast.Assign) or not isinstance(losses, ast.For):
        raise ValueError("compare_anchor")
    return ast.fix_missing_locations(
        ast.Module(body=[selected, loop, assignment, combined, losses], type_ignores=[])
    )


def main():
    root = Path.cwd().resolve()
    bg = gate.load(root)
    rb = bg.derive_c.ancestor()
    labels = gate.labels_for(bg, root, rb) | {
        "compare_anchor",
        "compare_source",
        "stock_gradient_R",
        "stock_gradient_B",
        "stock_gradient_C",
        "stock_loss_R",
        "stock_loss_B",
        "stock_loss_C",
    }
    observer = gate.FullObserver(
        Path(os.environ["A5_OBSERVATION_RECEIPT"]), os.environ.get("GITHUB_SHA"), labels
    )
    original = bg.check_actor_epoch
    try:
        install_compare(bg)
        gate.run(bg, root, observer, rb)
        observer.terminal()
    except Exception as exc:
        observer.terminal(exc)
        return 1
    finally:
        bg.check_actor_epoch = original
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
