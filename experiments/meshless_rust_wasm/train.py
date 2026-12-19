import json
from dataclasses import replace
from time import perf_counter

from control_lab.optimization.optimal_control.actor_loss_train import train_harmonic_vi

from cases import problem


def train(name, epochs=40, seed=0, gn=True, short=False):
    p = problem(name, epochs, gn, seed)
    if short:
        a = p.actor_loss
        p = replace(
            p,
            actor_loss=replace(
                a,
                pretrain=replace(a.pretrain, epochs=1),
                refinement=replace(a.refinement, epochs=2),
            ),
        )
    start = perf_counter()

    def progress(r):
        if r.get("completed", 1) % 10 == 0:
            print(r["phase"], r["completed"], round(perf_counter() - start, 2), flush=True)

    c = train_harmonic_vi(p, critic_only=True, progress=progress)
    middle = perf_counter()
    r = train_harmonic_vi(p, critic_weights=c["critic"], progress=progress)
    end = perf_counter()
    d = r["diagnostic"]
    return json.dumps(
        dict(
            critic_s=middle - start,
            actor_s=end - middle,
            total_s=end - start,
            arrivals=d["arrived"],
            stays=d["uninterrupted"],
            times=[row.get("arrival_time") for row in d["runs"]],
            evals=c["validation"]["vi_evaluations"],
            actor=r["actor"],
            critic=c["critic"],
            history=r["history"],
        ),
        allow_nan=False,
    )
