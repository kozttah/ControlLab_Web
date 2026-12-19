"""Test-only adapter for the fixed benchmark models. No changes in the product."""

import numpy as np
from control_lab.optimization.optimal_control import actor_loss_train as trainer
from control_lab.optimization.optimal_control import harmonic_batch as hb
from control_lab.optimization.optimal_control.actor_loss_terms import ActorTerm


def bind(name):
    if name is None:
        import js

        def call(op, rows, h, packed):
            return np.frombuffer(js.compute(op, rows, h, packed).to_py(), dtype=np.float64).copy()
    else:
        import ctypes as ct

        lib = ct.CDLL(f"./out/{name}-native.so")
        lib.input.restype = lib.output.restype = ct.POINTER(ct.c_double)
        lib.run.argtypes = [ct.c_uint32, ct.c_size_t, ct.c_size_t]
        lib.run.restype = ct.c_size_t

        def call(op, rows, h, packed):
            assert packed.size <= 131072
            np.ctypeslib.as_array(lib.input(), shape=packed.shape)[:] = packed
            n = lib.run(op, rows, h)
            assert n
            return np.ctypeslib.as_array(lib.output(), shape=(n,)).copy()

    return call


def install(name=None):
    call = bind(name)

    def compute(batch, op, x, extra=(), h=0):
        batch.check()
        packed = np.concatenate([v.ravel() for v in (*batch.network.params, x, *extra)])
        return call(op, len(x), h, packed)

    def greedy(score, batch, x, lo, hi, nominal, steps, gn, cancel, outputs):
        assert np.all(nominal == 0) and tuple(steps) == (0, 0.25, 0.5, 1.0)
        actions, values, dx, valid = outputs
        r = compute(batch, int(gn is not None), x).reshape(len(x), -1)
        values[:] = r[:, 0]
        actions[:] = r[:, 1:3]
        valid[:] = r[:, 3]
        dx[:] = r[:, 5:]
        return int(r[:, 4].sum())

    def evaluate(batch, scalar, x, u):
        r = compute(batch, 2, x, [u]).reshape(len(x), -1)
        return hb.Scores(r[:, 0], r[:, 5:], r[:, 1:3], r[:, 3].astype(bool))

    def pathwise(p, m, a, c, obj, x, h, cancel=None):
        result = compute(obj.batch, 3, x, a.params, h)
        grads = []
        i = 2
        for v in a.params:
            grads.append(result[i : i + v.size].reshape(v.shape))
            i += v.size
        assert i == len(result)
        return ActorTerm(float(result[0]), grads, int(result[1]))

    hb.greedy_batch = greedy
    hb.BatchObjective.evaluate = evaluate
    trainer.pathwise_term = pathwise
