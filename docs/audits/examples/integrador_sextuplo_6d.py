"""Run with PYTHONPATH=ControlLab_Web; no changes to the installed engine."""

import argparse
import json
from math import ceil, factorial
from pathlib import Path

import numpy as np
from scipy.linalg import solve_continuous_are
from scipy.optimize import linprog

from control_lab.core.meshless import MeshlessProblem
from control_lab.core.rpc_meshless import handle
from control_lab.io.ctrlab import export_ctrlab_bytes, load_ctrlab_objects
from control_lab.io.meshless import validate_meshless_record
from control_lab.optimization.optimal_control.meshless_gpi import diagnose_meshless_actor

STARTS = [[0.5, 0, 0, 0, 0, 0], [0, 0.3, 0, 0, 0, 0], [0, 0, 0, 0, 0, 0.3], [0.2, 0, 0, 0, 0, 0.1]]


def config(seed=0, gn=False, step=0.2, substeps=1):
    return {
        "mode": "meshless",
        "profile": "desktop",
        "states": [{"name": f"x{i}", "lower": -1, "upper": 1} for i in range(1, 7)],
        "actions": [{"name": "u1", "lower": -1, "upper": 1}],
        "dynamics": ["x2", "x3", "x4", "x5", "x6", "u1"],
        "target": {"lower": [-0.1] * 6, "upper": [0.1] * 6},
        "dt": step,
        "substeps": substeps,
        "use_gauss_newton": gn,
        "nominal_action": [0.0],
        "training": {
            "seed": seed,
            "points": 3072,
            "validation_points": 512,
            "updates": 64,
            "warmup": 8,
            "block_size": 8,
            "batch_size": 128,
        },
        "test_battery": {
            "initial_states": STARTS,
            "arrival_timeout": 12.0,
            "post_contact_window": 1.0,
            "substeps": 4,
        },
    }


def results(diag):
    return [
        {
            "t": r["arrival_time"],
            "stop": r["reason"],
            "trace_until": r["times"][-1],
            "first_controls": np.round(r["actions"][:5], 6).ravel().tolist(),
            "final_state": np.round(r["states"][-1], 6).tolist(),
            "stays": r.get("stayed", r.get("uninterrupted")),
        }
        for r in diag["runs"]
    ]


def exact_zoh_oracle(initial, dt, horizon):
    # Order six, zero-order hold. LP enforces states at command samples,
    # not between samples. This is an arrival diagnostic, not a feedback design.
    F = np.array(
        [[dt ** (j - i) / factorial(j - i) if j >= i else 0.0 for j in range(6)] for i in range(6)]
    )
    g = np.array([dt ** (6 - i) / factorial(6 - i) for i in range(6)])
    for n in range(1, ceil(horizon / dt) + 1):
        C = np.zeros((n, 6, n))
        free = np.zeros((n, 6))
        x = np.asarray(initial, dtype=float)
        for k in range(n):
            if k:
                C[k, :, :k] = F @ C[k - 1, :, :k]
            C[k, :, k] = g
            x = F @ x
            free[k] = x
        C, free = C.reshape(-1, n), free.ravel()
        limits = np.r_[np.ones(6 * (n - 1)), np.full(6, 0.1)]
        lp = linprog(
            np.zeros(n),
            A_ub=np.vstack((C, -C)),
            b_ub=np.r_[limits - free, limits + free],
            bounds=(-1.0, 1.0),
            method="highs",
        )
        if lp.success:
            return {
                "t": n * dt,
                "first_control": float(lp.x[0]),
                "constraint_sampling": "command_instants_only",
            }
        if lp.status != 2:
            return {"t": None, "solver_status": lp.status, "solver_message": lp.message}
    return {"t": None, "infeasible_through_steps": ceil(horizon / dt)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--gn", action="store_true")
    ap.add_argument("--step", type=float, default=0.2)
    ap.add_argument("--substeps", type=int, default=1)
    ap.add_argument("--export-only", type=Path)
    ap.add_argument("--oracle-only", action="store_true")
    args = ap.parse_args()
    p = MeshlessProblem.from_dict(config(args.seed, args.gn, args.step, args.substeps))
    if args.export_only:
        record = validate_meshless_record({"problem": p.to_dict()})
        data = export_ctrlab_bytes(exports={"meshless_control.json": record})
        load_ctrlab_objects(data)
        args.export_only.write_bytes(data)
        return
    oracle = [exact_zoh_oracle(x, args.step, 12.0) for x in STARTS]
    if args.oracle_only:
        print(json.dumps(oracle, indent=2))
        return
    A = np.diag(np.ones(5), 1)
    B = np.eye(6)[:, [-1]]
    K = B.T @ solve_continuous_are(A, B, np.eye(6), np.eye(1))
    ref = diagnose_meshless_actor(p, lambda x: np.clip(-K @ x, -1.0, 1.0))
    req = {
        "operation": "optimal_control.meshless_train",
        "payload": {"problem": p.to_dict()},
        "request_id": "integrator6",
        "project_id": "integrator6",
        "project_revision": 0,
    }
    r = handle(req)
    out = r["result"]
    print(
        json.dumps(
            {
                "status": r["status"],
                "warnings": r["warnings"],
                "budget": out["budget"],
                "validation": out.get("validation"),
                "last_history": out["history"][-1],
                "exact_zoh_oracle": oracle,
                "lqr": results(ref),
                "actor": results(out["diagnostic"]),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
