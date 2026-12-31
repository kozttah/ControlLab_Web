"""Offline authentic Q01 regression of the historical stock comparator."""

from __future__ import annotations

import ast
import copy
import importlib.util
import inspect
from pathlib import Path

import numpy as np

import compare_gate as fix
import gate


def require_raises(fn, expected, label):
    try:
        fn()
    except expected as exc:
        assert exc.args == (label,), exc.args
    else:
        raise AssertionError("expected refusal: " + label)


def fixture(root, numeric):
    path = root / "tests/unit/f1/rva_historical_fixture.py"
    spec = importlib.util.spec_from_file_location("a6_q01", path)
    assert spec and spec.loader
    hist = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(hist)
    dto, cp_le, prepared = hist.historical()
    from control_lab.core.meshless import MeshlessProblem
    from control_lab.optimization.optimal_control.webgpu_rva_reference import CRITIC_SHAPES

    problem = MeshlessProblem.from_dict(dto)
    cflat = np.frombuffer(cp_le, "<f8")
    at = 0
    cp = []
    for shape in CRITIC_SHAPES:
        size = int(np.prod(shape))
        cp.append(cflat[at : at + size].reshape(shape).astype("<f4").astype("<f8"))
        at += size
    assert at == len(cflat)
    p = tuple(a.astype("<f4").astype("<f8") for a in prepared["raw"]["params"])
    x = prepared["raw"]["states"]
    u = prepared["raw"]["actions"].astype("<f4")
    q = prepared["raw"]["scores"].astype("<f4")
    model = numeric.MeshlessModel.from_problem(problem)
    actor = numeric.Network(6, 2, np.random.default_rng(0), True, hidden_layers=(14, 14))
    actor.params = [a.copy() for a in p]
    critic = numeric._network_from_weights(
        problem,
        model,
        "critic",
        dict(weights=[a.tolist() for a in cp[::2]], biases=[a.tolist() for a in cp[1::2]]),
    )
    objective = numeric.adjoint_problem_score(problem, model, critic, batched=True)
    independent = numeric.reference_model(problem, tuple(cp), np.float64)
    return model, actor, objective, independent, p, x, u, q, problem


def same_assertions(old, new):
    # Every literal original per-term, combined, and loss assertion is
    # byte-equivalent at AST level. Only the branch guard/placement changes.
    a = fix.stock_assertion_program(old)
    b = fix.stock_assertion_program(new)
    assert ast.dump(ast.Module(body=a.body[1:], type_ignores=[])) == ast.dump(
        ast.Module(body=b.body[1:], type_ignores=[])
    )
    assert not a.body[0].orelse == b.body[0].orelse
    assert ast.dump(a.body[0].test) == ast.dump(b.body[0].test)
    assert ast.dump(a.body[0].orelse[0]) == ast.dump(b.body[0].body[0])
    return compile(a, "historical_stock_assertions", "exec"), compile(
        b, "corrected_stock_assertions", "exec"
    )


def regression(bg, root):
    numeric = __import__("c_numeric")
    old = inspect.getsource(bg.check_actor_epoch)
    new = fix.corrected_source(old)
    assert new.replace(fix.REPLACEMENT, fix.ANCHOR) == old
    assert len(new) - len(old) == len('            if profile == "RBC":\n')
    require_raises(lambda: fix.corrected_source(new), ValueError, "compare_anchor")
    require_raises(lambda: fix.corrected_source(""), ValueError, "compare_anchor")
    original, corrected = same_assertions(old, new)
    from control_lab.optimization.optimal_control.webgpu_rva_c_reference import c_batch

    model, actor, objective, independent, p, states, actions, scores, problem = fixture(
        root, numeric
    )
    cases = 0
    for profile in ("C", "RBC"):
        for start, n in ((0, 1), (0, 62), (0, 63), (0, 64), (64, 64), (128, 64)):
            x = states[start : start + n].copy()
            tu, tq = actions[start : start + n], scores[start : start + n]
            want = c_batch(independent, x, tu.astype("<f8"), tq.astype("<f8"), p, profile)
            sx = numeric.visited_states(problem, model, actor, x, 16)
            assert np.allclose(sx, want["visits"]["states"], atol=1e-10, rtol=1e-8)
            initial = numeric.one_step_terms(actor, model, objective, sx, None, None, {"C"})

            def run(program, ref=None):
                scope = dict(numeric.__dict__)
                scope.update(
                    actor=actor,
                    model=model,
                    objective=objective,
                    x=x,
                    tu=tu,
                    tq=tq,
                    profile=profile,
                    want=want if ref is None else ref,
                    terms=dict(initial),
                )
                exec(program, scope)
                assert set(scope["terms"]) == set(profile)

            if profile == "C":
                require_raises(lambda: run(original), KeyError, "R")
            else:
                require_raises(lambda: run(original), numeric.GateError, "stock_combined")
            run(corrected)
            if start == 0 and n == 64:
                # Independent gradients, combined gradient and losses remain
                # active refusal paths; tests perturb oracle only locally.
                for key in profile:
                    bad = copy.deepcopy(want)
                    bad["terms"][key]["grads"][0].flat[0] += 1
                    require_raises(
                        lambda: run(corrected, bad), numeric.GateError, "stock_gradient_" + key
                    )
                    bad = copy.deepcopy(want)
                    bad["terms"][key]["value"] += 1
                    require_raises(
                        lambda: run(corrected, bad), numeric.GateError, "stock_loss_" + key
                    )
                bad = copy.deepcopy(want)
                bad["grads"][0].flat[0] += 1
                require_raises(lambda: run(corrected, bad), numeric.GateError, "stock_combined")
            cases += 1
    assert cases == 12
    original_function = bg.check_actor_epoch
    assert fix.install_compare(bg) is original_function
    assert bg.check_actor_epoch is not original_function
    # A5 store compiler captures the A6 comparator while the source stays
    # pinned. This is the exact call path that ran A5 in CI.
    original_store = gate.install_cleanup(bg)
    try:
        assert bg.store_cls.__globals__["check_actor_epoch"] is bg.check_actor_epoch
        assert bg.check_actor_epoch.__code__.co_filename == str(bg.HERE / "c_numeric.py")
    finally:
        bg.store_cls = original_store
        bg.check_actor_epoch = original_function
    print("A6 offline 12 authentic Q01 minibatch comparisons + adversarial refusals passed")


if __name__ == "__main__":
    root = Path.cwd().resolve()
    regression(gate.load(root), root)
