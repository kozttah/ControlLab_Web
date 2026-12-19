"""Frozen paired checks: time greedy targets and one batch of pathwise loss."""

import json
import time
from pathlib import Path

import numpy as np
from control_lab.optimization.optimal_control import actor_loss_train as tr
from control_lab.optimization.optimal_control.harmonic_gn import propose
from control_lab.optimization.optimal_control.meshless_gpi import Network

from cases import CASES, problem


def run(name, seed):
    p = problem(name, gn=True, seed=seed)
    d = len(p.states)
    m = tr.MeshlessModel.from_problem(p)
    cr, ar = [np.random.default_rng(s) for s in np.random.SeedSequence(seed).spawn(2)]
    c = Network(d, 1, cr, hidden_layers=p.critic_hidden_layers)
    a = Network(d, 2, ar, True, hidden_layers=p.actor_hidden_layers)
    obj = tr.adjoint_problem_score(p, m, c, batched=True)
    x = m.sample_splits(256, 8, 1, seed)["train"]

    def gn(*_):
        raise AssertionError("unexpected scalar fallback")

    gn.propose_batch = propose

    def teach():
        return tr.vi_targets(
            x,
            m.action_lower,
            m.action_upper,
            np.zeros(2),
            c.params,
            lambda _: obj,
            evaluation_budget=256 * 9,
            gauss_newton=gn,
        )

    def path():
        return tr.pathwise_term(p, m, a, c, obj, x[:64], 16)

    def bench(f):
        f()
        samples = []
        for _ in range(3):
            t = time.perf_counter()
            y = f()
            samples.append(1000 * (time.perf_counter() - t))
        return y, samples

    y, ms = bench(teach)
    b, bs = bench(path)
    u = a.forward(x)[0]
    r = obj.batch.evaluate(obj, x, u)
    return json.dumps(
        dict(
            vi_ms=ms,
            bptt_ms=bs,
            admitted=int(y.admissible.sum()),
            count=y.evaluations,
            invalid=b.invalid,
            mask=y.admissible.tolist(),
            scores=y.scores.tolist(),
            dx=y.state_gradients.tolist(),
            actions=np.nan_to_num(y.actions).tolist(),
            loss=b.value,
            grad=np.concatenate([v.ravel() for v in b.gradients]).tolist(),
            one_step=np.column_stack([r.value, r.dx, r.du, r.valid]).tolist(),
        ),
        allow_nan=False,
    )


if __name__ == "__main__":
    import adapter

    for case in CASES:
        for kind in ["ref", "native"]:
            if kind == "native":
                adapter.install(case)
            out = run(case, 0)
            print(case, kind, out[:170], flush=True)
            Path(f"out/{case}-cpu-{kind}.json").write_text(out)
            if kind == "native":
                import importlib

                importlib.reload(adapter.hb)
                importlib.reload(tr)
