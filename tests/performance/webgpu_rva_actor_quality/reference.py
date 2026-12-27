"""Independent source and actor reference orchestration, no output until gate."""

from __future__ import annotations

import importlib.util
import types
import sys

import numpy as np

from derive import ROOT, rep, sha, need
from r80_numeric import compact_reference

RVT = ROOT / "tests/performance/webgpu_rvi_selective_train/scan_split_a2"


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def historical_critic(seed):
    mod = load(ROOT / "tests/unit/f6/test_webgpu_rvi_selective_train_reference.py", "_r80_historic")
    return mod.historical_q01_critic(seed)


def source_reference(quality, private, seed, count):
    from control_lab.optimization.optimal_control.meshless_model import MeshlessModel

    problem, updates = quality.problem_for("u40", "q01", seed)
    need(updates == 40, "reference_problem")
    split = MeshlessModel.from_problem(problem).sample_splits(1536, 96, 1, seed)
    d, p, m, v, _, _, _, _, _, _ = quality.packet(private, 39, 40)
    final, _, _, _, _, _, rows, tele, meta, wit = quality.packet(private, 40, 40)
    need(
        d["checkpoint"]["digest"] == final["checkpoint"]["digest"] == final["checkpoint"]["prior"]
        and d["checkpoint"]["clock"] == final["checkpoint"]["clock"] == 960,
        "source_final_packet",
    )
    _, valid, science = quality.teacher(
        problem,
        p,
        split["train"].astype("<f4"),
        rows,
        tele,
        meta,
        wit,
        profile="q01",
        seed=seed,
        ordinal=40,
        split="train",
    )
    need(int(valid.sum()) == count, "source_final_active")
    return (
        problem,
        compact_reference(np.asarray(split["train"], dtype="<f8", order="C"), rows, p, m, v, count),
        science,
    )


def derived_quality(seed, production_capture):
    """RVT05 exact prior science, canonical+fresh CPU adaptation for each admitted seed."""
    from control_lab.optimization.optimal_control.harmonic_vi import frozen_critic
    from control_lab.optimization.optimal_control.webgpu_rva_r80_reference import r80_profile
    from control_lab.optimization.optimal_control.webgpu_rvi_selective_train_reference import TOL64

    path = RVT / "quality_check.py"
    s = path.read_text()
    s = rep(
        s,
        "    receipt = json.loads(receipt_path.read_text())\n",
        "    receipt = json.loads(receipt_path.read_text())\n    check((stage,profile,seed)==('u40','q01',_f9_seed),'R80 source roster')\n",
    )
    s = rep(
        s,
        '            check(\n                production["checkpoint_sha"] == expected_checkpoints[seed],\n                "Q01 historical production checkpoint",\n            )',
        "            canonical_params, runtime_stock_reference = _f9_stock(problem,production,expected_checkpoints[seed],check)\n",
    )
    s = rep(
        s,
        '            quality = quality_q01(problem, points, p, production["params"], seed)',
        '            quality = _f9_quality(problem,points,p,production["params"],canonical_params,seed,quality_q01,runtime_stock_reference)',
    )
    s = rep(
        s,
        '        success = quality["status"] == "accepted" or (stage == "u2" and quality["status"] == "ND")',
        '        success = quality["status"] == "accepted" and runtime_stock_reference["all_quality_accepted"]',
    )
    s = rep(
        s,
        "            quality=quality,\n",
        "            quality=quality,\n            runtime_stock_reference=runtime_stock_reference,\n",
    )
    s = rep(
        s,
        '        roster.add("diagnostic.json")',
        "        # Supplemental mini already exercised in exact old-path gate.",
    )
    a = s.index("        diagnostic = old.diagnostic(\n")
    z = s.index("        witness_result = None", a)
    s = rep(s, s[a:z], '        diagnostic = {"scope":"legacy_mini_separate"}\n')

    def stock(problem, production, expected, check):
        meta = r80_profile(problem)
        canonical = historical_critic(seed)
        check(
            frozen_critic(canonical)[1] == expected == meta["stock_critic_sha"],
            "historical critic exact",
        )
        actual = production["params"]
        check(frozen_critic(actual)[1] == production["checkpoint_sha"], "fresh actual hash")
        check(
            production["audit"] is True
            and production["actual_updates"] == 40
            and production["clock"] == 960
            and production["evaluations"] == meta["candidates"]
            and len(production["teacher_rows"]) == 81,
            "fresh full work",
        )
        check(
            all(
                np.array_equal(x.shape, y.shape)
                and np.isfinite(x).all()
                and np.allclose(x, y, **TOL64)
                for x, y in zip(actual, canonical, strict=True)
            ),
            "fresh critic TOL64",
        )
        dif = max(float(np.max(abs(x - y))) for x, y in zip(actual, canonical, strict=True))
        # Independently audited production retained only in host-side capture.
        production_capture["actual"] = production
        production_capture["historical"] = canonical
        return canonical, dict(
            canonical_checkpoint_sha=expected,
            actual_checkpoint_sha=production["checkpoint_sha"],
            max_abs=dif,
            tol64=TOL64,
            teacher_records=81,
        )

    def quality(problem, points, gpu, actual, canonical, seed, fn, report):
        cpu = fn(problem, points, actual, canonical, seed)
        fresh = fn(problem, points, gpu, actual, seed)
        canon = fn(problem, points, gpu, canonical, seed)
        cpu["arms"] = {
            "canonical_cpu_fp64": cpu["arms"]["fp64"],
            "fresh_cpu_fp64": cpu["arms"]["gpu_fp32"],
            "zero": cpu["arms"]["zero"],
        }
        report.update(
            cpu=cpu,
            gpu_fresh=fresh,
            all_quality_accepted=all(a["status"] == "accepted" for a in (cpu, fresh, canon)),
        )
        return canon

    mod = types.ModuleType("_r80_source_quality")
    mod.__file__ = str(path)
    mod.__dict__.update(_f9_seed=seed, _f9_stock=stock, _f9_quality=quality)
    sys.modules[mod.__name__] = mod
    exec(compile(s, str(path), "exec"), mod.__dict__)
    return mod, sha(s.encode())
